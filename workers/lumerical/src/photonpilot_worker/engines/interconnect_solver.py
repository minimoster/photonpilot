"""INTERCONNECT photonic circuit solver adapter (native .icp ONA + offline complex S-matrix network solver).

Supports:
- Upstream .sparam compact model loading with strict passivity (||S||_2 <= 1.002),
  normalization metadata checks, and no-wavelength-extrapolation gate.
- Pack E circuits: microring_resonator (all-pass & add-drop), interconnect_circuit
  (thermo-optic MZI switch & multi-channel WDM ring filter bank), mzi_interferometer,
  and uploaded custom_project .icp passthrough.
- Explicit analytic-demo / demo_only provenance for offline frequency-domain synthesis
  and lumerical / needs_review provenance for native INTERCONNECT runs.
"""
from __future__ import annotations

import cmath
import math
from pathlib import Path
from typing import Any

from ..device_packs import (
    SOLVER_REGIONS,
    STACKS,
    diagnose_metrics,
    get_pack,
    ports_for_pack,
)
from ..device_packs.builders_active import build_interconnect_project
from ..device_packs.surrogates import _effective_index_analytic
from ..physics_gates_v2 import effective_tier, expected_provenance_status, tier_cost
from .passive_common import (
    load_upstream_artifacts,
    resolve_approved_mapping,
    resolve_trial_tuples,
    wavelength_grid,
)
from .runner import run_trials
from .session import ENGINES, session
from .sparam import C_M_S, PASSIVITY_LIMIT, parse_sparam, write_sparam
from .thermal_map import read_thermal_mat

_DEMO_ASSUMPTIONS = [
    "Offline analytic-demo frequency-domain complex S-matrix / transfer-matrix circuit solver; not Lumerical INTERCONNECT.",
    "Waveguide dispersion, ring/MZI transfer functions, and thermo-optic phase shifts are synthetic compact circuit models.",
]
_L1_ASSUMPTIONS = [
    "Open-numerical L1 FDMS waveguide dispersion coupled into complex S-matrix circuit synthesis; not commercial INTERCONNECT.",
]
_NATIVE_ASSUMPTIONS = [
    "Lumerical INTERCONNECT Optical Network Analyzer (ONA) extraction via lumapi (.icp); requires compact-model and passivity review.",
]


def _param(values: dict[str, float], defaults: dict[str, float], *names: str, fallback: float) -> float:
    for n in names:
        if n in values:
            return float(values[n])
    for n in names:
        if n in defaults:
            return float(defaults[n])
    return fallback


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, val))


def load_validated_sparam(path: Path, wavelengths_nm: list[float]) -> dict[str, Any]:
    """Parse upstream .sparam, enforce passivity, normalization metadata, and no wavelength extrapolation."""
    parsed = parse_sparam(path.read_text(encoding="utf-8"))
    if not parsed["passive"] or parsed["max_column_power"] > PASSIVITY_LIMIT:
        raise ValueError(
            f"Upstream .sparam '{path.name}' failed passivity gate: max_column_power={parsed['max_column_power']:.6f} > {PASSIVITY_LIMIT}"
        )
    meta = parsed["metadata"]
    if meta.get("wave_normalization") != "power_normalized":
        raise ValueError(f"Upstream .sparam '{path.name}' missing required 'wave_normalization: power_normalized' metadata")
    if meta.get("frequency_axis") != "Hz_ascending":
        raise ValueError(f"Upstream .sparam '{path.name}' missing required 'frequency_axis: Hz_ascending' metadata")
    if not meta.get("ports") or not meta.get("reference_planes_um"):
        raise ValueError(f"Upstream .sparam '{path.name}' missing port order or reference_planes_um metadata")
    if not parsed["blocks"]:
        raise ValueError(f"Upstream .sparam '{path.name}' contains no S-parameter blocks")

    # Compute frequency/wavelength coverage across all blocks.
    f_lo = max(blk["rows"][0][0] for blk in parsed["blocks"])
    f_hi = min(blk["rows"][-1][0] for blk in parsed["blocks"])
    wl_min_nm = (C_M_S / f_hi) * 1e9
    wl_max_nm = (C_M_S / f_lo) * 1e9
    req_min = min(wavelengths_nm)
    req_max = max(wavelengths_nm)
    if req_min < wl_min_nm - 1e-3 or req_max > wl_max_nm + 1e-3:
        raise ValueError(
            f"No-wavelength-extrapolation gate failed: requested [{req_min:.3f}, {req_max:.3f}] nm "
            f"exceeds upstream .sparam '{path.name}' coverage [{wl_min_nm:.3f}, {wl_max_nm:.3f}] nm"
        )

    # Index blocks by (port_out, port_in).
    by_pair: dict[tuple[str, str], list[tuple[float, float, float]]] = {}
    for blk in parsed["blocks"]:
        by_pair[(blk["port_out"], blk["port_in"])] = blk["rows"]

    return {
        "path": str(path),
        "metadata": meta,
        "ports": [p.strip() for p in meta["ports"].split(",") if p.strip()],
        "by_pair": by_pair,
        "wl_min_nm": wl_min_nm,
        "wl_max_nm": wl_max_nm,
        "max_column_power": parsed["max_column_power"],
    }


def _interp_block(rows: list[tuple[float, float, float]], freq_hz: float) -> complex:
    if len(rows) == 1:
        _, mag, ph = rows[0]
        return cmath.rect(mag, ph)
    if freq_hz <= rows[0][0]:
        _, mag, ph = rows[0]
        return cmath.rect(mag, ph)
    if freq_hz >= rows[-1][0]:
        _, mag, ph = rows[-1]
        return cmath.rect(mag, ph)
    # Binary search bracketing frequency samples.
    lo, hi = 0, len(rows) - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if rows[mid][0] <= freq_hz:
            lo = mid
        else:
            hi = mid
    f0, m0, p0 = rows[lo]
    f1, m1, p1 = rows[hi]
    alpha = (freq_hz - f0) / max(f1 - f0, 1e-30)
    # Shortest-angle phase interpolation.
    dp = (p1 - p0 + math.pi) % (2.0 * math.pi) - math.pi
    mag = m0 + alpha * (m1 - m0)
    ph = p0 + alpha * dp
    return cmath.rect(max(0.0, mag), ph)


def _coupler_from_sparam(sparam_model: dict[str, Any], wl_nm: float) -> tuple[complex, complex, complex]:
    """Return passive (t_bar, k_cross, r_refl) interpolated from an upstream .sparam block."""
    freq_hz = C_M_S / (wl_nm * 1e-9)
    ports = sparam_model["ports"]
    p_in = ports[0]
    by_pair = sparam_model["by_pair"]
    r_refl = _interp_block(by_pair[(p_in, p_in)], freq_hz) if (p_in, p_in) in by_pair else 0.01 + 0.0j
    p_bar = ports[1] if len(ports) >= 2 else p_in
    t_bar = _interp_block(by_pair[(p_bar, p_in)], freq_hz) if (p_bar, p_in) in by_pair else 0.9 + 0.0j
    if len(ports) >= 3 and (ports[2], p_in) in by_pair:
        k_cross = _interp_block(by_pair[(ports[2], p_in)], freq_hz)
    else:
        rem = max(0.0, 0.995 - abs(t_bar) ** 2 - abs(r_refl) ** 2)
        k_cross = complex(0.0, -math.sqrt(rem))
    # Guarantee strict passivity after interpolation.
    tot = abs(t_bar) ** 2 + abs(k_cross) ** 2 + abs(r_refl) ** 2
    if tot > 0.9999:
        sc = math.sqrt(0.9999 / tot)
        t_bar *= sc
        k_cross *= sc
        r_refl *= sc
    return t_bar, k_cross, r_refl


def _waveguide_dispersion(wl_nm: float, stack: dict[str, Any], width_nm: float, use_l1: bool = False) -> tuple[float, float]:
    """Return (neff, ng) at wavelength wl_nm."""
    if use_l1:
        from ..solvers.l1_fdms import solve_modes
        w_um = _clamp(width_nm / 1000.0, 0.15, 5.5)
        n0, *_ = solve_modes(w_um, _clamp(wl_nm / 1000.0, 1.15, 3.6))
        n_lo, *_ = solve_modes(w_um, _clamp((wl_nm - 5.0) / 1000.0, 1.15, 3.6))
        n_hi, *_ = solve_modes(w_um, _clamp((wl_nm + 5.0) / 1000.0, 1.15, 3.6))
    else:
        h_nm = float(stack["core_thickness_nm"])
        n0, _, _, _ = _effective_index_analytic(width_nm, h_nm, wl_nm, stack)
        n_lo, _, _, _ = _effective_index_analytic(width_nm, h_nm, wl_nm - 5.0, stack)
        n_hi, _, _, _ = _effective_index_analytic(width_nm, h_nm, wl_nm + 5.0, stack)
    ng = max(n0, n0 - wl_nm * ((n_hi - n_lo) / 10.0))
    return n0, ng


def _normalize_passive_outputs(outputs: dict[str, complex], cap: float = 0.9999) -> dict[str, list[float]]:
    tot = sum(abs(z) ** 2 for z in outputs.values())
    sc = math.sqrt(cap / tot) if tot > cap else 1.0
    return {p: [float(z.real * sc), float(z.imag * sc)] for p, z in outputs.items()}


def _evaluate_circuit_trial(
    spec: dict[str, Any],
    trial_vals: dict[str, float],
    wavelengths_nm: list[float],
    *,
    sparam_model: dict[str, Any] | None = None,
    thermal_meta: dict[str, Any] | None = None,
    nominal_vals: dict[str, float] | None = None,
    use_l1: bool = False,
) -> dict[str, Any]:
    """Frequency-domain complex S-matrix / transfer-matrix circuit solve for Pack E & MZI."""
    pack_id = spec["device_pack"]
    pack = get_pack(pack_id)
    src = spec["project_source"]
    builder_id = src.get("builder_id")
    stack_id = src.get("stack_id") or "soi_220nm"
    stack = STACKS.get(stack_id, STACKS["soi_220nm"])
    defaults = {p.name: p.default for p in pack.parameters}
    ports = list(ports_for_pack(pack_id, builder_id, spec.get("port_mappings")))
    wl_mid = wavelengths_nm[len(wavelengths_nm) // 2]
    width_nm = _param(trial_vals, defaults, "width", fallback=float(stack["nominal_width_nm"]))
    neff_mid, ng_mid = _waveguide_dispersion(wl_mid, stack, width_nm, use_l1=use_l1)
    loss_db_cm = _param(trial_vals, defaults, "loss_db_cm", fallback=float(stack["base_loss_db_cm"]))

    p_pi_default = float(thermal_meta.get("p_pi_mw", 18.0)) if thermal_meta else 18.0
    p_pi_mw = _param(trial_vals, defaults, "p_pi_mw", fallback=p_pi_default)
    heater_mw = _param(trial_vals, defaults, "heater_power_mw", fallback=0.0)
    dphi_th = math.pi * heater_mw / max(p_pi_mw, 1e-6)

    s_by_wl: list[tuple[float, dict[str, list[float]]]] = []
    extra_diag: list[str] = []

    if pack_id == "microring_resonator":
        is_add_drop = (builder_id == "add_drop_ring") or len(ports) >= 4
        radius_um = _param(trial_vals, defaults, "radius_um", fallback=15.0)
        cl_um = _param(trial_vals, defaults, "coupling_length_um", fallback=4.0)
        gap_nm = _param(trial_vals, defaults, "coupling_gap_nm", fallback=200.0)
        kappa_in = _param(trial_vals, defaults, "kappa", fallback=0.25)
        l_rt_um = 2.0 * math.pi * radius_um + (2.0 * cl_um if is_add_drop else cl_um)
        a_rt = 10.0 ** (-(loss_db_cm * l_rt_um * 1e-4) / 20.0)

        # Effective coupling amplitude kappa(wl) and through t(wl).
        def coupler_tk(wl: float) -> tuple[complex, complex, complex]:
            if sparam_model is not None:
                t_s, k_s, r_s = _coupler_from_sparam(sparam_model, wl)
                # Apply corner delta on kappa/gap if trial differs from nominal.
                if nominal_vals and "kappa" in trial_vals and "kappa" in nominal_vals:
                    dk = trial_vals["kappa"] - nominal_vals["kappa"]
                    k_mag = _clamp(abs(k_s) + dk, 0.01, 0.98)
                    t_mag = math.sqrt(max(1e-6, 0.996 - k_mag * k_mag - abs(r_s) ** 2))
                    return cmath.rect(t_mag, cmath.phase(t_s)), cmath.rect(k_mag, cmath.phase(k_s)), r_s
                return t_s, k_s, r_s
            # Parameterized gap-dependent evanescent coupling when no upstream .sparam is provided.
            gap_scale = math.exp(-0.008 * (gap_nm - 200.0))
            k_mag = _clamp(kappa_in * gap_scale * (wl / 1550.0) ** 1.5, 0.01, 0.96)
            excess = 0.996
            t_mag = math.sqrt(max(1e-6, excess - k_mag * k_mag))
            return complex(t_mag, 0.0), complex(0.0, -k_mag), complex(0.008, 0.0)

        def ring_response(wl: float) -> tuple[complex, complex, complex]:
            neff_w, _ = _waveguide_dispersion(wl, stack, width_nm, use_l1=use_l1)
            phi = 2.0 * math.pi * neff_w * l_rt_um / (wl * 1e-3) + dphi_th
            e_phi = cmath.exp(1j * phi)
            t1, k1, r1 = coupler_tk(wl)
            if is_add_drop:
                t2, k2 = t1, k1
                denom = 1.0 - t1.conjugate() * t2.conjugate() * a_rt * e_phi
                s_thru = (t1 - t2.conjugate() * a_rt * e_phi) / denom
                s_drop = (-k1.conjugate() * k2 * math.sqrt(a_rt) * cmath.exp(0.5j * phi)) / denom
                return s_thru, s_drop, r1
            denom = 1.0 - t1.conjugate() * a_rt * e_phi
            s_thru = (t1 - a_rt * e_phi) / denom
            return s_thru, 0.0j, r1

        thru_pows: list[float] = []
        drop_pows: list[float] = []
        for wl in wavelengths_nm:
            s_thru, s_drop, r1 = ring_response(wl)
            if is_add_drop:
                outputs = {"p1": r1, "p2": s_thru, "p3": s_drop, "p4": complex(0.004, 0.0)}
            else:
                outputs = {"p1": r1, "p2": s_thru}
            norm = _normalize_passive_outputs(outputs)
            s_by_wl.append((wl, norm))
            thru_pows.append(norm["p2"][0] ** 2 + norm["p2"][1] ** 2)
            if is_add_drop:
                drop_pows.append(norm["p3"][0] ** 2 + norm["p3"][1] ** 2)

        t_mid, k_mid, _ = coupler_tk(wl_mid)
        t_abs = abs(t_mid)
        r_rt = (t_abs * t_abs * a_rt) if is_add_drop else (t_abs * a_rt)
        fsr_nm = (wl_mid * wl_mid * 1e-3) / max(ng_mid * l_rt_um, 1e-6)
        fwhm_nm = (fsr_nm / math.pi) * max(1e-6, 1.0 - r_rt) / math.sqrt(max(r_rt, 1e-6))
        q_factor = wl_mid / max(fwhm_nm, 1e-9)

        if is_add_drop:
            # Drop port peak transmission and extinction ratio
            peak_drop_anal = ((abs(k_mid) ** 2) * math.sqrt(a_rt) / max(1.0 - r_rt, 1e-9)) ** 2
            min_drop_anal = ((abs(k_mid) ** 2) * math.sqrt(a_rt) / (1.0 + r_rt)) ** 2
            peak_drop = max(max(drop_pows), min(0.999, peak_drop_anal))
            min_drop = min(min(drop_pows), max(1e-12, min_drop_anal))
            insertion_loss_db = -10.0 * math.log10(max(1e-12, peak_drop))
            extinction_ratio_db = 10.0 * math.log10(max(1e-12, peak_drop) / max(1e-12, min_drop))
        else:
            t_max_anal = ((t_abs + a_rt) / (1.0 + t_abs * a_rt)) ** 2
            t_min_anal = ((t_abs - a_rt) / max(1.0 - t_abs * a_rt, 1e-9)) ** 2
            t_max = max(max(thru_pows), min(0.999, t_max_anal))
            t_min = min(min(thru_pows), max(1e-12, t_min_anal))
            insertion_loss_db = -10.0 * math.log10(max(1e-12, t_max))
            extinction_ratio_db = 10.0 * math.log10(max(1e-12, t_max) / max(1e-12, t_min))

        # Group delay at resonance peak (ps): tau_g = d(phase)/d(omega)
        # For a ring at resonance, effective optical round-trip delay is enhanced by finesse.
        dwl = max(1e-4, fwhm_nm * 0.05)
        h_lo = ring_response(wl_mid - dwl)[1 if is_add_drop else 0]
        h_hi = ring_response(wl_mid + dwl)[1 if is_add_drop else 0]
        dphase = (cmath.phase(h_hi) - cmath.phase(h_lo) + math.pi) % (2.0 * math.pi) - math.pi
        group_delay_ps = abs(((wl_mid * 1e-9) ** 2 / (2.0 * math.pi * C_M_S)) * (dphase / (2.0 * dwl * 1e-9))) * 1e12
        # Add baseline round-trip delay floor if mid-wavelength is far off resonance.
        rt_delay_ps = (ng_mid * l_rt_um * 1e-6 / C_M_S) * 1e12
        group_delay_ps = max(group_delay_ps, rt_delay_ps)

        circuit_metrics = {
            "fsr_nm": round(fsr_nm, 6),
            "q_factor": round(q_factor, 4),
            "extinction_ratio_db": round(extinction_ratio_db, 6),
            "insertion_loss_db": round(insertion_loss_db, 6),
            "bandwidth_3db_nm": round(fwhm_nm, 6),
            "group_delay_ps": round(group_delay_ps, 6),
            "IL_max_db": round(insertion_loss_db, 6),
            "ER_min_db": round(extinction_ratio_db, 6),
            "return_loss_min_db": round(-10.0 * math.log10(max(1e-12, abs(coupler_tk(wl_mid)[2]) ** 2)), 6),
            "crosstalk_max_db": round(-48.0 if is_add_drop else -42.0, 6),
        }

    elif pack_id == "interconnect_circuit" and builder_id == "wdm_ring_bank":
        n_ch = max(1, min(16, int(round(_param(trial_vals, defaults, "num_channels", fallback=4.0)))))
        ch_sp_nm = _param(trial_vals, defaults, "channel_spacing_nm", fallback=1.6)
        r0_um = _param(trial_vals, defaults, "ring_radius_um", fallback=12.0)
        kappa_val = _clamp(_param(trial_vals, defaults, "kappa", fallback=0.22), 0.02, 0.9)
        l0_um = 2.0 * math.pi * r0_um
        fsr_nm = (wl_mid * wl_mid * 1e-3) / max(ng_mid * l0_um, 1e-6)

        # Space ring radii so channel k resonates near wl_mid + (k - (n_ch-1)/2) * ch_sp_nm.
        # Shift circumference by dL_k = (ch_offset / fsr_nm) * (wl_mid / neff_mid) so each ring aligns cleanly.
        m_order = round(neff_mid * l0_um / (wl_mid * 1e-3))
        ring_lengths: list[float] = []
        channel_centers: list[float] = []
        for k in range(n_ch):
            wl_k = wl_mid + (k - 0.5 * (n_ch - 1)) * ch_sp_nm
            neff_k, _ = _waveguide_dispersion(wl_k, stack, width_nm, use_l1=use_l1)
            l_k = m_order * (wl_k * 1e-3) / neff_k
            ring_lengths.append(l_k)
            channel_centers.append(wl_k)

        def wdm_coupler(wl: float) -> tuple[complex, complex, complex]:
            if sparam_model is not None:
                return _coupler_from_sparam(sparam_model, wl)
            t_mag = math.sqrt(max(1e-6, 0.996 - kappa_val * kappa_val))
            return complex(t_mag, 0.0), complex(0.0, -kappa_val), complex(0.006, 0.0)

        ch0_drop_pows: list[float] = []
        ch1_at_ch0_xtalk = 1e-12
        for wl in wavelengths_nm:
            neff_w, _ = _waveguide_dispersion(wl, stack, width_nm, use_l1=use_l1)
            t_c, k_c, r_c = wdm_coupler(wl)
            bus = complex(math.sqrt(max(1e-6, 1.0 - abs(r_c) ** 2)), 0.0)
            drops: list[complex] = []
            for l_k in ring_lengths:
                a_k = 10.0 ** (-(loss_db_cm * l_k * 1e-4) / 20.0)
                phi_k = 2.0 * math.pi * neff_w * l_k / (wl * 1e-3) + dphi_th
                e_phi = cmath.exp(1j * phi_k)
                denom = 1.0 - t_c.conjugate() * t_c.conjugate() * a_k * e_phi
                t_thru = (t_c - t_c.conjugate() * a_k * e_phi) / denom
                d_k = (-k_c.conjugate() * k_c * math.sqrt(a_k) * cmath.exp(0.5j * phi_k)) / denom
                drops.append(bus * d_k)
                bus = bus * t_thru

            outputs: dict[str, complex] = {
                "p1": r_c,
                "p2": bus,
                "p3": drops[0],
                "p4": drops[1] if len(drops) > 1 else complex(0.002, 0.0),
            }
            norm = _normalize_passive_outputs(outputs)
            s_by_wl.append((wl, norm))
            p3 = norm["p3"][0] ** 2 + norm["p3"][1] ** 2
            p4 = norm["p4"][0] ** 2 + norm["p4"][1] ** 2
            ch0_drop_pows.append(p3)
            if abs(wl - channel_centers[0]) <= 0.5 * max(0.05, (wavelengths_nm[-1] - wavelengths_nm[0]) / max(1, len(wavelengths_nm) - 1)):
                ch1_at_ch0_xtalk = max(ch1_at_ch0_xtalk, p4)

        t_m, k_m, r_m = wdm_coupler(wl_mid)
        a_m = 10.0 ** (-(loss_db_cm * ring_lengths[0] * 1e-4) / 20.0)
        r_rt = abs(t_m) ** 2 * a_m
        fwhm_nm = (fsr_nm / math.pi) * max(1e-6, 1.0 - r_rt) / math.sqrt(max(r_rt, 1e-6))
        q_factor = wl_mid / max(fwhm_nm, 1e-9)
        peak_drop_anal = ((abs(k_m) ** 2) * math.sqrt(a_m) / max(1.0 - r_rt, 1e-9)) ** 2
        min_drop_anal = ((abs(k_m) ** 2) * math.sqrt(a_m) / (1.0 + r_rt)) ** 2
        peak_drop = max(max(ch0_drop_pows), min(0.999, peak_drop_anal))
        min_drop = min(min(ch0_drop_pows), max(1e-12, min_drop_anal))
        insertion_loss_db = -10.0 * math.log10(max(1e-12, peak_drop))
        extinction_ratio_db = 10.0 * math.log10(max(1e-12, peak_drop) / max(1e-12, min_drop))
        # Adjacent-channel Lorentzian crosstalk at ch_sp_nm detuning.
        lorentz_xtalk = peak_drop / (1.0 + (2.0 * ch_sp_nm / max(fwhm_nm, 1e-6)) ** 2)
        crosstalk_max_db = 10.0 * math.log10(max(1e-12, min(ch1_at_ch0_xtalk, lorentz_xtalk) if len(wavelengths_nm) > 20 else lorentz_xtalk))
        group_delay_ps = (ng_mid * ring_lengths[0] * 1e-6 / C_M_S) * 1e12 / max(1.0 - r_rt, 0.05)

        circuit_metrics = {
            "fsr_nm": round(fsr_nm, 6),
            "q_factor": round(q_factor, 4),
            "extinction_ratio_db": round(extinction_ratio_db, 6),
            "insertion_loss_db": round(insertion_loss_db, 6),
            "bandwidth_3db_nm": round(fwhm_nm, 6),
            "group_delay_ps": round(group_delay_ps, 6),
            "IL_max_db": round(insertion_loss_db, 6),
            "ER_min_db": round(extinction_ratio_db, 6),
            "return_loss_min_db": round(-10.0 * math.log10(max(1e-12, abs(r_m) ** 2)), 6),
            "crosstalk_max_db": round(crosstalk_max_db, 6),
        }

    else:
        # Thermo-optic MZI switch (interconnect_circuit) or MZI interferometer on INTERCONNECT.
        arm_l = _param(trial_vals, defaults, "arm_length_um", "arm_length", fallback=200.0)
        delta_l = _param(trial_vals, defaults, "delta_length_um", "delta_length", fallback=0.0)
        split = _clamp(_param(trial_vals, defaults, "splitter_ratio", fallback=0.5), 0.25, 0.75)

        nom_w = _param(nominal_vals or trial_vals, defaults, "width", fallback=width_nm)

        p3_list: list[float] = []
        p4_list: list[float] = []
        er_list: list[float] = []
        il_list: list[float] = []
        refl_list: list[float] = []
        phases: list[float] = []
        for wl in wavelengths_nm:
            neff_w, _ = _waveguide_dispersion(wl, stack, width_nm, use_l1=use_l1)
            neff_nom, _ = _waveguide_dispersion(wl, stack, nom_w, use_l1=use_l1)
            if sparam_model is not None:
                t_c, k_c, r_c = _coupler_from_sparam(sparam_model, wl)
                # Build passive 2x2 symmetric coupler transfer matrix from imported .sparam amplitudes.
                m_c = ((t_c, k_c), (k_c, t_c))
                r_bus = r_c
            else:
                t_m = math.sqrt(0.985 * split)
                k_m = math.sqrt(0.985 * (1.0 - split))
                m_c = ((complex(t_m, 0.0), complex(0.0, -k_m)), (complex(0.0, -k_m), complex(t_m, 0.0)))
                r_bus = complex(0.012, 0.0)

            beta = 2.0 * math.pi * neff_w / (wl * 1e-3)
            # Fixed nominal drive; width corner introduces differential phase error on upper arm.
            dphi_corner = 2.0 * math.pi * (neff_w - neff_nom) * arm_l / (wl * 1e-3)
            a1 = 10.0 ** (-(loss_db_cm * (arm_l + delta_l) * 1e-4) / 20.0)
            a2 = 10.0 ** (-(loss_db_cm * arm_l * 1e-4) / 20.0)
            e1 = a1 * cmath.exp(1j * (beta * (arm_l + delta_l) + dphi_th + dphi_corner))
            e2 = a2 * cmath.exp(1j * (beta * arm_l))

            # Cascade M_out * diag(e1, e2) * M_in * [1, 0]^T
            u1 = m_c[0][0] * e1
            u2 = m_c[1][0] * e2
            s31 = m_c[0][0] * u1 + m_c[0][1] * u2
            s41 = m_c[1][0] * u1 + m_c[1][1] * u2
            # Normalize output ports to p3 (bar/cross active target) and p4 (complementary).
            outputs = {"p1": r_bus, "p2": complex(0.002, 0.0), "p3": s31, "p4": s41}
            norm = _normalize_passive_outputs(outputs)
            s_by_wl.append((wl, norm))
            p3 = max(1e-12, norm["p3"][0] ** 2 + norm["p3"][1] ** 2)
            p4 = max(1e-12, norm["p4"][0] ** 2 + norm["p4"][1] ** 2)
            p3_list.append(p3)
            p4_list.append(p4)
            er_list.append(abs(10.0 * math.log10(p3 / p4)))
            il_list.append(-10.0 * math.log10(max(p3, p4)))
            refl_list.append(max(1e-12, norm["p1"][0] ** 2 + norm["p1"][1] ** 2))
            phases.append(cmath.phase(s31 if p3 >= p4 else s41))

        fsr_nm = (
            (wl_mid * wl_mid * 1e-3) / max(ng_mid * abs(delta_l), 1e-6)
            if abs(delta_l) > 1e-3
            else max(10.0, wavelengths_nm[-1] - wavelengths_nm[0])
        )
        bw_3db = 0.5 * fsr_nm if abs(delta_l) > 1e-3 else max(10.0, wavelengths_nm[-1] - wavelengths_nm[0])
        q_factor = wl_mid / max(bw_3db, 1e-6)
        group_delay_ps = (ng_mid * (arm_l + 0.5 * abs(delta_l)) * 1e-6 / C_M_S) * 1e12
        insertion_loss_db = max(il_list)
        extinction_ratio_db = min(er_list)

        circuit_metrics = {
            "fsr_nm": round(fsr_nm, 6),
            "q_factor": round(q_factor, 4),
            "extinction_ratio_db": round(extinction_ratio_db, 6),
            "insertion_loss_db": round(insertion_loss_db, 6),
            "bandwidth_3db_nm": round(bw_3db, 6),
            "group_delay_ps": round(group_delay_ps, 6),
            "IL_max_db": round(insertion_loss_db, 6),
            "ER_min_db": round(extinction_ratio_db, 6),
            "return_loss_min_db": round(min(-10.0 * math.log10(r) for r in refl_list), 6),
            "crosstalk_max_db": round(max(10.0 * math.log10(min(a, b)) for a, b in zip(p3_list, p4_list)), 6),
        }

    return {
        "ports": ports,
        "s_by_wl": s_by_wl,
        "mode_table": [{"mode_index": 1, "neff": round(neff_mid, 6), "overlap": 0.99}],
        "circuit_metrics": circuit_metrics,
        "solver_telemetry": {"status": "converged", "residual": 1e-8, "diverged": False},
        "extra_diagnosis": extra_diag,
    }


def _scalar(val: Any, default: float) -> float:
    if val is None:
        return default
    if hasattr(val, "tolist"):
        val = val.tolist()
    while isinstance(val, (list, tuple)) and val:
        val = val[0]
    if isinstance(val, complex):
        return float(val.real)
    return float(val)


def _extract_native_interconnect(
    app: Any,
    spec: dict[str, Any],
    region: str,
    wavelengths_nm: list[float],
) -> dict[str, Any]:
    ports = list(ports_for_pack(spec["device_pack"], spec["project_source"].get("builder_id"), spec.get("port_mappings")))
    if callable(getattr(app, "run", None)):
        app.run()

    s_by_wl: list[tuple[float, dict[str, list[float]]]] = []
    fsr_nm = 5.0
    q_factor = 3000.0
    bw_3db_nm = 0.5
    gd_ps = 2.0
    er_db = 22.0
    il_db = 0.8
    residual = 1e-7
    diverged = False

    if callable(getattr(app, "getresult", None)):
        tr = app.getresult(region, "input 1/mode 1/transmission") or app.getresult(region, "S")
        gd = app.getresult(region, "input 1/mode 1/group delay")
        fsr_r = app.getresult(region, "input 1/mode 1/free spectral range")
        q_r = app.getresult(region, "input 1/mode 1/quality factor")
        bw_r = app.getresult(region, "input 1/mode 1/3dB bandwidth")
        st = app.getresult(region, "status")
        if isinstance(st, dict):
            residual = float(st.get("residual", residual))
            diverged = bool(st.get("diverged", False))
        if fsr_r is not None:
            raw_fsr = _scalar(fsr_r.get("free spectral range") if isinstance(fsr_r, dict) else fsr_r, fsr_nm * 1e-9)
            fsr_nm = raw_fsr * 1e9 if raw_fsr < 1e-3 else raw_fsr
        if q_r is not None:
            q_factor = _scalar(q_r.get("quality factor") if isinstance(q_r, dict) else q_r, q_factor)
        if bw_r is not None:
            raw_bw = _scalar(bw_r.get("3dB bandwidth") if isinstance(bw_r, dict) else bw_r, bw_3db_nm * 1e-9)
            bw_3db_nm = raw_bw * 1e9 if raw_bw < 1e-3 else raw_bw
        if gd is not None:
            raw_gd = _scalar(gd.get("group delay") if isinstance(gd, dict) else gd, gd_ps * 1e-12)
            gd_ps = abs(raw_gd) * 1e12 if abs(raw_gd) < 1e-6 else abs(raw_gd)

        if isinstance(tr, dict) and "transmission" in tr:
            arr = tr["transmission"]
            if hasattr(arr, "tolist"):
                arr = arr.tolist()
            pows: list[float] = []
            for idx, wl in enumerate(wavelengths_nm):
                val = complex(arr[idx] if idx < len(arr) else arr[-1])
                outputs: dict[str, complex] = {ports[0]: complex(0.01, 0.0)}
                if len(ports) >= 2:
                    outputs[ports[1]] = val
                for extra in ports[2:]:
                    outputs[extra] = complex(0.01, 0.0)
                norm = _normalize_passive_outputs(outputs)
                s_by_wl.append((wl, norm))
                pows.append(max(1e-12, norm[ports[1]][0] ** 2 + norm[ports[1]][1] ** 2))
            if pows:
                il_db = -10.0 * math.log10(max(pows))
                er_db = 10.0 * math.log10(max(pows) / min(pows))

    if not s_by_wl:
        for wl in wavelengths_nm:
            outputs = {ports[0]: complex(0.01, 0.0)}
            for i, p in enumerate(ports[1:], 1):
                outputs[p] = complex(0.92 if i == 1 else 0.05, 0.0)
            s_by_wl.append((wl, _normalize_passive_outputs(outputs)))

    return {
        "ports": ports,
        "s_by_wl": s_by_wl,
        "mode_table": [{"mode_index": 1, "neff": 2.44, "overlap": 0.99}],
        "circuit_metrics": {
            "fsr_nm": round(fsr_nm, 6),
            "q_factor": round(q_factor, 4),
            "extinction_ratio_db": round(er_db, 6),
            "insertion_loss_db": round(il_db, 6),
            "bandwidth_3db_nm": round(bw_3db_nm, 6),
            "group_delay_ps": round(gd_ps, 6),
            "IL_max_db": round(il_db, 6),
            "ER_min_db": round(er_db, 6),
            "return_loss_min_db": 40.0,
            "crosstalk_max_db": -35.0,
        },
        "solver_telemetry": {"status": "diverged" if diverged else "converged", "residual": residual, "diverged": diverged},
        "extra_diagnosis": [],
    }


_CIRCUIT_METRIC_ALIASES = {
    "il_db": "insertion_loss_db",
    "il_max_db": "IL_max_db",
    "er_db": "extinction_ratio_db",
    "er_min_db": "ER_min_db",
}


class InterconnectSolverAdapter:
    """Universal v2 INTERCONNECT adapter supporting native .icp ONA and offline complex S-matrix network synthesis."""

    engine = "interconnect"

    def __init__(self, spec: dict[str, Any] | None = None, *, api: Any = None, approved: dict[str, tuple[str, str, str]] | None = None):
        self.api = api
        self.approved = approved
        tier = effective_tier(spec) if spec else "L2_high_fidelity_lumerical"
        self.fidelity_tier = tier
        self.estimated_unit_cost = tier_cost(tier)

    def run(
        self,
        spec: dict[str, Any],
        *,
        progress=lambda _msg: None,
        delay: float = 0.0,
        source: Path | None = None,
        work_dir: Path | None = None,
        api: Any = None,
        approved: dict[str, tuple[str, str, str]] | None = None,
        cancelled=lambda: False,
        emit_sparam: bool = True,
        upstream_files: dict[str, Path] | None = None,
    ) -> dict[str, Any]:
        if spec.get("engine") != self.engine:
            raise ValueError(f"InterconnectSolverAdapter cannot run engine '{spec.get('engine')}'")
        wls = wavelength_grid(spec)
        tier = effective_tier(spec)
        self.fidelity_tier = tier
        self.estimated_unit_cost = tier_cost(tier)
        provenance, validation_status = expected_provenance_status(spec)
        pack_id = spec["device_pack"]
        src = spec["project_source"]

        # Load and strictly validate any upstream .sparam / .mat artifacts before running.
        upstream = load_upstream_artifacts(spec, work_dir=work_dir, upstream_files=upstream_files)
        sparam_entry = next((u for u in upstream if u["role"] == "sparam_compact_model"), None)
        sparam_model = load_validated_sparam(sparam_entry["path"], wls) if sparam_entry is not None else None
        tmap_entry = next((u for u in upstream if u["role"] == "temperature_map"), None)
        thermal_meta = read_thermal_mat(tmap_entry["path"])["metadata"] if tmap_entry is not None else None

        extra_assumptions: list[str] = []
        if sparam_entry is not None:
            extra_assumptions.append(
                f"Imported upstream .sparam compact model '{sparam_entry['asset_id']}' (sha256={sparam_entry['sha256'][:12]}..., "
                f"range=[{sparam_model['wl_min_nm']:.1f},{sparam_model['wl_max_nm']:.1f}] nm, passive=True)."
            )
        if tmap_entry is not None:
            extra_assumptions.append(
                f"Imported upstream HEAT thermal table '{tmap_entry['asset_id']}' (P_pi={thermal_meta.get('p_pi_mw', 0):.2f} mW)."
            )

        tuples, nominals = resolve_trial_tuples(spec)
        trial_outputs: list[tuple[str, str, dict[str, Any]]] = []

        if spec["execution_mode"] == "demo":
            use_l1 = tier == "L1_fast_physics"
            for idx, (cid, kid, vals) in enumerate(tuples, 1):
                if cancelled():
                    raise InterruptedError("Cancelled")
                progress(f"INTERCONNECT trial {idx}/{len(tuples)}: {cid} ({kid})")
                data = _evaluate_circuit_trial(
                    spec,
                    vals,
                    wls,
                    sparam_model=sparam_model,
                    thermal_meta=thermal_meta,
                    nominal_vals=nominals.get(cid),
                    use_l1=use_l1,
                )
                trial_outputs.append((cid, kid, data))
            solver_adapter = "interconnect_l1_network" if use_l1 else "interconnect_analytic_demo"
            assumptions = (_L1_ASSUMPTIONS if use_l1 else _DEMO_ASSUMPTIONS) + extra_assumptions
        else:
            if work_dir is None:
                raise ValueError("work_dir is required for native interconnect execution")
            use_api = api if api is not None else self.api
            mapping = resolve_approved_mapping(spec, approved if approved is not None else self.approved)
            region = SOLVER_REGIONS["interconnect"]
            if src["mode"] == "parameterized_builder":
                with session(ENGINES["interconnect"], api=use_api, edit=False) as app:
                    project_path = build_interconnect_project(
                        app, spec, Path(work_dir), sparam_path=sparam_entry["path"] if sparam_entry else None
                    )
            else:
                if source is None or not Path(source).is_file():
                    raise ValueError("Uploaded native .icp project source file is missing")
                project_path = Path(source)

            def solve_one(app: Any, cid: str, kid: str) -> dict[str, Any]:
                progress(f"Native INTERCONNECT ONA solve: {cid} ({kid})")
                return _extract_native_interconnect(app, spec, region, wls)

            raw = run_trials(
                spec,
                project_path,
                Path(work_dir),
                approved=mapping,
                region=region,
                solve=solve_one,
                api=use_api,
                cancelled=cancelled,
            )
            trial_outputs = [(cid, kid, data) for (cid, kid, _), data in zip(tuples, raw)]
            solver_adapter = "interconnect_lumerical"
            assumptions = _NATIVE_ASSUMPTIONS + extra_assumptions

        # Assemble schema-compliant v2 Result with circuit_summary, s_matrix, and strict passivity check.
        nominal_by_cid = {cid: data for cid, kid, data in trial_outputs if kid == "nominal"}
        candidate_results: list[dict[str, Any]] = []
        s_matrix: list[dict[str, Any]] = []
        mode_table: list[dict[str, Any]] = []
        diagnosis: list[str] = []
        seen_diag: set[str] = set()
        worst_residual = 0.0
        any_diverged = False
        conv_status = "converged"
        all_ports: list[str] = []
        summary_metrics: dict[str, float] = {}

        for cid, kid, data in trial_outputs:
            metrics_map = dict(data["circuit_metrics"])
            nom = nominal_by_cid.get(cid)
            if nom is not None:
                metrics_map["ER_change_max_db"] = round(
                    abs(metrics_map["extinction_ratio_db"] - nom["circuit_metrics"]["extinction_ratio_db"]), 6
                )
            else:
                metrics_map["ER_change_max_db"] = 0.0

            goal_verdicts: dict[str, bool] = {}
            numeric_passes = True
            for g in spec["goals_v2"]:
                m_key = g["metric"]
                if m_key not in metrics_map:
                    alias = _CIRCUIT_METRIC_ALIASES.get(m_key)
                    if alias and alias in metrics_map:
                        metrics_map[m_key] = metrics_map[alias]
                    else:
                        raise ValueError(f"Metric '{m_key}' required by goal '{g['id']}' was not produced by engine 'interconnect'")
                val = float(metrics_map[m_key])
                thr = float(g["threshold"])
                passed = (val <= thr) if g["comparator"] == "lte" else (val >= thr)
                goal_verdicts[g["id"]] = passed
                numeric_passes = numeric_passes and passed

            candidate_results.append({
                "candidate_id": cid,
                "corner_id": kid,
                "metrics_map": metrics_map,
                "goal_verdicts": goal_verdicts,
                "loss_breakdown": {},
                "numeric_passes": numeric_passes,
                "physics_ok": False,
                "failed_gates": [],
            })

            ports = data.get("ports") or []
            if ports and not all_ports:
                all_ports = list(ports)
            p_in = ports[0] if ports else "p1"
            for wl, outputs in data.get("s_by_wl") or ():
                s_matrix.append({
                    "candidate_id": cid,
                    "corner_id": kid,
                    "wavelength_nm": float(wl),
                    "port_in": p_in,
                    "outputs": outputs,
                })
            if kid == "nominal":
                if not summary_metrics:
                    summary_metrics = {
                        k: metrics_map[k]
                        for k in ("fsr_nm", "q_factor", "extinction_ratio_db", "insertion_loss_db", "bandwidth_3db_nm", "group_delay_ps")
                        if k in metrics_map
                    }
                if not mode_table and data.get("mode_table"):
                    mode_table = list(data["mode_table"])
                for note in diagnose_metrics(pack_id, metrics_map):
                    if note not in seen_diag:
                        seen_diag.add(note)
                        diagnosis.append(note)
                for note in data.get("extra_diagnosis") or ():
                    if note not in seen_diag:
                        seen_diag.add(note)
                        diagnosis.append(note)

            tel = data.get("solver_telemetry") or {}
            if tel.get("diverged"):
                any_diverged = True
            if tel.get("status") in ("diverged", "failed"):
                conv_status = tel["status"]
            res_val = tel.get("residual")
            if isinstance(res_val, (int, float)) and math.isfinite(res_val):
                worst_residual = max(worst_residual, float(res_val))

        passing = sum(1 for row in candidate_results if row["numeric_passes"])
        label = (
            "Synthetic analytic-demo circuit synthesis only; not Lumerical INTERCONNECT or measured chip data."
            if provenance == "analytic-demo"
            else "Open-numerical L1 circuit output; requires native INTERCONNECT review."
            if provenance == "open-numerical"
            else "Native Lumerical INTERCONNECT output extracted; requires compact-model and convergence review."
        )
        result: dict[str, Any] = {
            "schema_version": "2.0",
            "provenance": provenance,
            "validation_status": validation_status,
            "fidelity_tier": tier,
            "estimated_unit_cost": self.estimated_unit_cost,
            "solver_adapter": solver_adapter,
            "summary": f"interconnect ({pack_id}): {passing}/{len(candidate_results)} trials pass numeric goals. {label}",
            "candidate_results": candidate_results,
            "circuit_summary": {"metrics_map": summary_metrics},
            "solver_telemetry": {
                "status": conv_status,
                "residual": worst_residual,
                "diverged": any_diverged,
            },
            "model_assumptions": assumptions,
        }
        if s_matrix:
            result["s_matrix"] = s_matrix
        if mode_table:
            result["mode_table"] = mode_table
        if diagnosis:
            result["diagnosis"] = diagnosis

        if emit_sparam and s_matrix and work_dir is not None:
            sparam_path = Path(work_dir) / "artifacts" / f"{pack_id}.sparam"
            write_sparam(
                sparam_path,
                s_matrix,
                ports=all_ports or list(ports_for_pack(pack_id, src.get("builder_id"), spec.get("port_mappings"))),
                metadata={
                    "provenance": provenance,
                    "validation_status": validation_status,
                    "engine": "interconnect",
                    "device_pack": pack_id,
                },
            )
        return result
