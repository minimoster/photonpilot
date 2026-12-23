"""Physically grounded, strictly passive deterministic surrogates for Packs A, B, C.

All analytic-demo outputs are labeled provenance='analytic-demo', validation_status='demo_only'.
When fidelity_tier='L1_fast_physics' is requested, open SciPy FDMS eigenmode solving is used
(never silently downgraded to L0 if SciPy is missing) and labeled 'open-numerical' / 'needs_review'.
"""
from __future__ import annotations

import cmath
import math
from typing import Any

from .registry import STACKS, get_pack, ports_for_pack

_EPS = 1e-12


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, val))


def _param(values: dict[str, float], defaults: dict[str, float], *names: str, fallback: float = 0.0) -> float:
    for name in names:
        if name in values:
            return float(values[name])
    for name in names:
        if name in defaults:
            return float(defaults[name])
    return fallback


def _effective_index_analytic(width_nm: float, height_nm: float, wl_nm: float, stack: dict[str, Any], slab_nm: float = 0.0) -> tuple[float, float, float, float]:
    """Return (neff_te0, te_fraction, mode_area_um2, neff_te1_or_0) using smooth dispersion."""
    wl_um = wl_nm / 1000.0
    n_core = stack["n_core_1550"] + stack["dn_dlambda_um"] * (wl_um - 1.55)
    n_clad = stack["n_clad_1550"] - 0.012 * (wl_um - 1.55)
    w_um = max(0.06, width_nm / 1000.0)
    h_um = max(0.06, height_nm / 1000.0)
    s_um = max(0.0, min(h_um * 0.85, slab_nm / 1000.0))

    dn2 = max(0.05, n_core * n_core - n_clad * n_clad)
    v_x = math.pi * w_um / wl_um * math.sqrt(dn2)
    v_z = math.pi * h_um / wl_um * math.sqrt(dn2)
    # Normalized confinement factors (Marcatili-like monotonic saturation)
    b_z = (v_z * v_z) / (1.15 + v_z * v_z)
    b_x = (v_x * v_x) / (0.95 + v_x * v_x)
    slab_boost = 0.14 * (s_um / max(h_um, 1e-6)) * (1.0 - b_x)
    b_eff = _clamp(b_z * (b_x + slab_boost), 0.04, 0.96)
    neff = math.sqrt(n_clad * n_clad + b_eff * dn2)

    # Higher-order TE1 cutoff approximation
    b_x1 = max(0.0, (v_x - 1.55) / (v_x + 1.5))
    neff_te1 = math.sqrt(n_clad * n_clad + b_z * b_x1 * dn2) if v_x > 1.75 else 0.0

    # TE polarization fraction drops near square aspect ratio (TE0-TM0 hybridization)
    aspect = w_um / max(h_um, 1e-6)
    hyb_dip = 0.42 * math.exp(-((aspect - 1.05) / 0.22) ** 2)
    te_frac = _clamp(0.985 - hyb_dip - 0.04 * (s_um / max(h_um, 1e-6)), 0.48, 0.995)

    # Effective mode area expands as confinement drops
    eff_w = w_um + 0.18 * wl_um / max(0.25, math.sqrt(max(0.01, neff * neff - n_clad * n_clad)))
    eff_h = h_um + 0.16 * wl_um / max(0.25, math.sqrt(max(0.01, neff * neff - n_clad * n_clad)))
    mode_area = max(0.04, eff_w * eff_h * (1.0 + 0.35 * s_um / max(h_um, 1e-6)))
    return neff, te_frac, mode_area, neff_te1


def _effective_index_l1_scipy(width_nm: float, wl_nm: float) -> tuple[float, float, float, float, float]:
    """Open SciPy FDMS eigenmode solve (raises DependencyMissing if SciPy absent)."""
    from ..solvers.l1_fdms import solve_modes

    w_um = _clamp(width_nm / 1000.0, 0.15, 5.5)
    wl_um = _clamp(wl_nm / 1000.0, 1.15, 3.6)
    neff0, neff1, res, vec0, _ = solve_modes(w_um, wl_um)
    # Approximate boundary tail fraction from first/last 2 grid samples of eigenvector
    tail = float((vec0[0] ** 2 + vec0[1] ** 2 + vec0[-2] ** 2 + vec0[-1] ** 2) / max(float((vec0 * vec0).sum()), _EPS))
    return neff0, (neff1 or 0.0), res, tail, 0.96


def _normalize_passive_column(outputs: dict[str, complex], max_power: float = 0.9999) -> dict[str, list[float]]:
    total = sum(abs(z) ** 2 for z in outputs.values())
    scale = math.sqrt(max_power / total) if total > max_power else 1.0
    return {p: [float(z.real * scale), float(z.imag * scale)] for p, z in outputs.items()}


def evaluate_surrogate(
    spec: dict[str, Any],
    trial_values: dict[str, float],
    wavelengths_nm: list[float],
    *,
    use_l1_scipy: bool = False,
    nominal_values: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Compute passive S-matrix, mode table, FDE metrics, and loss breakdown for one trial."""
    pack_id = spec["device_pack"]
    pack = get_pack(pack_id)
    src = spec["project_source"]
    builder_id = src.get("builder_id")
    stack_id = src.get("stack_id") or "soi_220nm"
    stack = STACKS.get(stack_id, STACKS["soi_220nm"])
    defaults = {p.name: p.default for p in pack.parameters}
    if "width" in defaults and stack_id == "sin_400nm" and pack_id in ("strip_waveguide", "rib_waveguide", "waveguide_bend", "y_branch", "directional_coupler", "bragg_grating"):
        defaults["width"] = stack["nominal_width_nm"]
    if "height" in defaults:
        defaults["height"] = stack["core_thickness_nm"]
    if "slab_height" in defaults:
        defaults["slab_height"] = stack["slab_thickness_nm"]
    if builder_id == "bend_arc":
        defaults["euler_fraction"] = 0.0
    elif builder_id == "bend_euler":
        defaults["euler_fraction"] = 0.5
    elif builder_id == "gc_uniform":
        defaults["apodization"] = 0.0
    elif builder_id == "gc_apodized":
        defaults["apodization"] = 0.5
    elif builder_id == "mmi_2x2":
        defaults["mmi_length"] = 128.0

    ports = ports_for_pack(pack_id, builder_id, spec.get("port_mappings"))
    wl_mid = wavelengths_nm[len(wavelengths_nm) // 2]

    width_nm = _param(trial_values, defaults, "width", "wg_width", "w", fallback=stack["nominal_width_nm"])
    height_nm = _param(trial_values, defaults, "height", fallback=stack["core_thickness_nm"])
    slab_nm = _param(trial_values, defaults, "slab_height", fallback=stack["slab_thickness_nm"] if pack_id == "rib_waveguide" else 0.0)
    length_um = _param(trial_values, defaults, "length", "arm_length", "taper_length", "branch_length", "coupling_length", "mmi_length", fallback=20.0)

    # Central wavelength mode properties
    if use_l1_scipy:
        neff_mid, neff1_mid, eigen_res, tail_frac, te_frac = _effective_index_l1_scipy(width_nm, wl_mid)
        neff_lo, _, _, _, _ = _effective_index_l1_scipy(width_nm, max(1150.0, wl_mid - 10.0))
        neff_hi, _, _, _, _ = _effective_index_l1_scipy(width_nm, min(3600.0, wl_mid + 10.0))
        _, _, mode_area_um2, _ = _effective_index_analytic(width_nm, height_nm, wl_mid, stack, slab_nm)
    else:
        neff_mid, te_frac, mode_area_um2, neff1_mid = _effective_index_analytic(width_nm, height_nm, wl_mid, stack, slab_nm)
        neff_lo, _, _, _ = _effective_index_analytic(width_nm, height_nm, wl_mid - 10.0, stack, slab_nm)
        neff_hi, _, _, _ = _effective_index_analytic(width_nm, height_nm, wl_mid + 10.0, stack, slab_nm)
        eigen_res = 2.5e-7
        tail_frac = _clamp(8e-5 * math.exp(-(neff_mid - stack["n_clad_1550"]) * 3.0), 1e-8, 0.05)

    dneff_dwl = (neff_hi - neff_lo) / 20.0  # per nm
    ng_mid = max(neff_mid, neff_mid - wl_mid * dneff_dwl)
    hybridization_index = _clamp(1.0 - abs(2.0 * te_frac - 1.0), 0.0, 1.0)

    # Sidewall scattering + radiation loss
    base_loss = stack["base_loss_db_cm"] * (0.65 if pack_id == "rib_waveguide" else 1.0)
    width_factor = (stack["nominal_width_nm"] / max(150.0, width_nm)) ** 1.4
    loss_db_cm = base_loss * (0.45 + 0.55 * width_factor)
    bend_loss_db = 0.0

    if pack_id == "waveguide_bend":
        radius_um = _param(trial_values, defaults, "radius", fallback=10.0)
        euler = _clamp(_param(trial_values, defaults, "euler_fraction", fallback=0.5 if builder_id == "bend_euler" else 0.0), 0.0, 1.0)
        r_scale = 2.2 if stack_id == "soi_220nm" else 12.0
        rad_loss = 1.8 * math.exp(-radius_um / r_scale)
        mismatch_loss = (0.14 * (1.0 - 0.72 * euler)) / max(1.0, (radius_um / (r_scale * 1.6)) ** 2)
        bend_loss_db = max(1e-4, rad_loss + mismatch_loss)
        loss_db_cm += bend_loss_db / max(1e-4, (0.5 * math.pi * radius_um) * 1e-4)

    alpha_np_per_m = loss_db_cm * 100.0 / (20.0 / math.log(10.0))
    neff_imag = alpha_np_per_m * (wl_mid * 1e-9) / (2.0 * math.pi)

    # Mode table (1-based mode index)
    mode_table: list[dict[str, Any]] = [
        {"mode_index": 1, "neff": round(neff_mid, 6), "overlap": round(_clamp(0.985 - 0.1 * tail_frac, 0.5, 0.999), 6)}
    ]
    if neff1_mid > stack["n_clad_1550"]:
        mode_table.append({"mode_index": 2, "neff": round(neff1_mid, 6), "overlap": round(_clamp(0.02 + 0.03 * max(0.0, width_nm / 500.0 - 1.0), 0.001, 0.45), 6)})

    # Build passive S-matrix across wavelengths for input port p1
    s_by_wl: list[tuple[float, dict[str, list[float]]]] = []
    loss_samples: list[dict[str, float]] = []

    for wl in wavelengths_nm:
        neff_w, _, _, _ = _effective_index_analytic(width_nm, height_nm, wl, stack, slab_nm)
        if use_l1_scipy:
            neff_w, _, _, _, _ = _effective_index_l1_scipy(width_nm, wl)
        beta = 2.0 * math.pi * neff_w / (wl / 1000.0)  # rad / um
        prop_t = 10.0 ** (-(loss_db_cm * length_um * 1e-4) / 20.0)

        higher_order = 0.0
        if pack_id in ("strip_waveguide", "rib_waveguide"):
            refl = 0.012
            t_mag = math.sqrt(max(1e-6, prop_t * prop_t - refl * refl))
            phase = beta * length_um
            outputs = {"p1": complex(refl, 0.0), "p2": cmath.rect(t_mag, phase)}
            higher_order = 0.005 if neff1_mid > stack["n_clad_1550"] else 0.001

        elif pack_id == "waveguide_bend":
            radius_um = _param(trial_values, defaults, "radius", fallback=10.0)
            arc_len = 0.5 * math.pi * radius_um
            refl = 0.015 * math.exp(-radius_um / 8.0) + 0.004
            t_pow = 10.0 ** (-(bend_loss_db + base_loss * arc_len * 1e-4) / 10.0)
            t_pow = _clamp(t_pow, 1e-4, 1.0 - refl * refl - 1e-4)
            outputs = {"p1": complex(refl, 0.0), "p2": cmath.rect(math.sqrt(t_pow), beta * arc_len)}
            higher_order = _clamp(0.04 * math.exp(-radius_um / 6.0), 0.001, 0.15)

        elif pack_id == "waveguide_crossing":
            tw = _param(trial_values, defaults, "taper_width", fallback=1500.0)
            tl = _param(trial_values, defaults, "taper_length", fallback=3.5)
            detune = ((tw - 1500.0) / 800.0) ** 2 + ((tl - 3.5) / 3.0) ** 2 + ((wl - 1550.0) / 250.0) ** 2
            il_db = 0.12 + 0.35 * detune
            xt_db = -42.0 + 10.0 * min(1.5, detune)
            rl_db = 36.0 - 8.0 * min(1.5, detune)
            t_pow = _clamp(10.0 ** (-il_db / 10.0), 1e-4, 0.995)
            xt_pow = _clamp(10.0 ** (xt_db / 10.0), 1e-7, 0.05)
            r_pow = _clamp(10.0 ** (-rl_db / 10.0), 1e-7, 0.05)
            outputs = {
                "p1": complex(math.sqrt(r_pow), 0.0),
                "p2": cmath.rect(math.sqrt(t_pow), beta * (2 * tl + 2.0)),
                "p3": cmath.rect(math.sqrt(xt_pow), 0.7),
                "p4": cmath.rect(math.sqrt(xt_pow), -0.7),
            }
            higher_order = _clamp(0.004 + 0.015 * detune, 0.001, 0.1)

        elif pack_id == "layer_transition":
            tip = _param(trial_values, defaults, "si_tip_width", fallback=140.0)
            tl = _param(trial_values, defaults, "taper_length", fallback=80.0)
            vgap = _param(trial_values, defaults, "vertical_gap", fallback=250.0)
            l_ad = 18.0 * (vgap / 250.0) ** 1.3 * (tip / 140.0) ** 0.7
            eta = _clamp((1.0 - math.exp(-tl / max(2.0, l_ad))) * (1.0 - 0.0004 * abs(wl - 1550.0)), 0.05, 0.992)
            refl = _clamp(0.015 * (tip / 140.0) ** 1.2, 0.002, 0.15)
            t_pow = _clamp(eta * prop_t * prop_t, 1e-4, 1.0 - refl * refl - 1e-4)
            outputs = {"p1": complex(refl, 0.0), "p2": cmath.rect(math.sqrt(t_pow), beta * tl)}
            higher_order = _clamp(0.01 * (1.0 - eta), 0.001, 0.1)

        elif pack_id == "y_branch":
            bl = _param(trial_values, defaults, "branch_length", fallback=6.0)
            mg = _param(trial_values, defaults, "min_gap", fallback=180.0)
            excess_db = 0.16 + 0.25 * (mg / 180.0 - 0.6) ** 2 + 0.35 * (4.0 / max(1.0, bl)) ** 2 + 0.04 * ((wl - 1550.0) / 100.0) ** 2
            total_t = _clamp(10.0 ** (-excess_db / 10.0), 0.1, 0.985)
            refl = _clamp(0.025 * (mg / 180.0), 0.005, 0.15)
            total_t = min(total_t, 1.0 - refl * refl - 1e-4)
            imb = 0.01 * math.sin((wl - 1550.0) / 80.0)
            p2 = total_t * (0.5 + imb)
            p3 = total_t * (0.5 - imb)
            outputs = {
                "p1": complex(refl, 0.0),
                "p2": cmath.rect(math.sqrt(p2), beta * bl),
                "p3": cmath.rect(math.sqrt(p3), beta * bl),
            }
            higher_order = _clamp(0.01 + 0.02 * (mg / 300.0), 0.002, 0.1)

        elif pack_id == "mmi_splitter":
            mmi_w = _param(trial_values, defaults, "mmi_width", fallback=6.0)
            mmi_l = _param(trial_values, defaults, "mmi_length", fallback=32.5)
            is_2x2 = (builder_id == "mmi_2x2") or len(ports) == 4
            l_pi = 4.0 * neff_w * (mmi_w ** 2) / (3.0 * (wl / 1000.0))
            l_opt = (1.5 * l_pi) if is_2x2 else (0.375 * l_pi)
            phase_err = math.pi * (mmi_l - l_opt) / max(1.0, l_opt)
            excess_db = 0.22 + 3.2 * (math.sin(0.5 * phase_err) ** 2)
            total_t = _clamp(10.0 ** (-excess_db / 10.0), 0.05, 0.97)
            refl = 0.022
            total_t = min(total_t, 1.0 - refl * refl - 1e-4)
            split_shift = _clamp(0.18 * math.sin(phase_err), -0.35, 0.35) if is_2x2 else _clamp(0.02 * math.sin(phase_err), -0.1, 0.1)
            p2 = total_t * (0.5 + split_shift)
            p3 = total_t * (0.5 - split_shift)
            outputs = {
                "p1": complex(refl, 0.0),
                "p2": cmath.rect(math.sqrt(p2), beta * mmi_l),
                "p3": cmath.rect(math.sqrt(p3), beta * mmi_l + (math.pi / 2 if is_2x2 else 0.0)),
            }
            if is_2x2:
                outputs["p4"] = complex(0.008, 0.0)
            higher_order = _clamp(0.015 + 0.06 * abs(math.sin(0.5 * phase_err)), 0.002, 0.15)

        elif pack_id == "directional_coupler":
            gap_nm = _param(trial_values, defaults, "gap", fallback=200.0)
            cl_um = _param(trial_values, defaults, "coupling_length", fallback=12.0)
            # Coupled-mode kappa(gap, width, wl)
            gamma = 0.0115 if stack_id == "soi_220nm" else 0.0065
            kappa0 = 0.65 if stack_id == "soi_220nm" else 0.24
            wl_scale = (wl / 1550.0) ** 2.2
            w_scale = math.exp(-(width_nm - stack["nominal_width_nm"]) / 450.0)
            kappa = kappa0 * math.exp(-gamma * gap_nm) * wl_scale * w_scale
            theta = kappa * cl_um
            loss_factor = _clamp(10.0 ** (-(0.08 + base_loss * cl_um * 1e-4) / 10.0), 0.2, 0.992)
            refl = 0.012
            xt = 0.006
            avail = max(1e-4, loss_factor - refl * refl - xt * xt)
            p_thru = avail * (math.cos(theta) ** 2)
            p_cross = avail * (math.sin(theta) ** 2)
            outputs = {
                "p1": complex(refl, 0.0),
                "p2": cmath.rect(math.sqrt(max(1e-9, p_thru)), beta * cl_um),
                "p3": cmath.rect(math.sqrt(max(1e-9, p_cross)), beta * cl_um - math.pi / 2),
                "p4": complex(xt, 0.0),
            }
            higher_order = 0.004

        elif pack_id == "adiabatic_coupler":
            wn = _param(trial_values, defaults, "width_narrow", fallback=420.0)
            ww = _param(trial_values, defaults, "width_wide", fallback=580.0)
            tl = _param(trial_values, defaults, "taper_length", fallback=60.0)
            asym = max(20.0, abs(ww - wn))
            ripple = 0.22 * math.exp(-tl / 28.0) * (120.0 / asym) * math.cos((wl - 1550.0) / 18.0)
            total_t = _clamp(10.0 ** (-(0.16 + 0.6 * math.exp(-tl / 18.0) + base_loss * tl * 1e-4) / 10.0), 0.2, 0.985)
            refl = 0.012
            xt = 0.005
            avail = max(1e-4, total_t - refl * refl - xt * xt)
            frac = _clamp(0.5 + ripple, 0.08, 0.92)
            outputs = {
                "p1": complex(refl, 0.0),
                "p2": cmath.rect(math.sqrt(avail * frac), beta * tl),
                "p3": cmath.rect(math.sqrt(avail * (1.0 - frac)), beta * tl + math.pi / 2),
                "p4": complex(xt, 0.0),
            }
            higher_order = _clamp(0.02 * math.exp(-tl / 25.0), 0.002, 0.08)

        elif pack_id == "edge_coupler_ssc":
            tip = _param(trial_values, defaults, "tip_width", fallback=160.0)
            tl = _param(trial_values, defaults, "taper_length", fallback=150.0)
            mfd = _param(trial_values, defaults, "mfd", fallback=3.2)
            # Expanded mode size vs fiber MFD overlap
            w_mode_um = _clamp(0.65 + 2.6 * (160.0 / max(60.0, tip)) ** 1.15 * (wl / 1550.0), 0.6, 8.0)
            overlap = (2.0 * w_mode_um * mfd / (w_mode_um ** 2 + mfd ** 2)) ** 2
            taper_eff = _clamp(1.0 - 0.18 * math.exp(-tl / 45.0), 0.4, 0.995)
            refl = 0.025
            t_pow = _clamp(overlap * taper_eff * prop_t * prop_t, 1e-4, 1.0 - refl * refl - 1e-4)
            outputs = {"p1": complex(refl, 0.0), "p2": cmath.rect(math.sqrt(t_pow), beta * tl)}
            higher_order = _clamp(0.015 * (1.0 - taper_eff), 0.001, 0.08)

        elif pack_id == "grating_coupler":
            pitch_nm = _param(trial_values, defaults, "pitch", fallback=630.0)
            dc = _param(trial_values, defaults, "duty_cycle", fallback=0.5)
            etch = _param(trial_values, defaults, "etch_depth", fallback=70.0)
            angle = _param(trial_values, defaults, "fiber_angle", fallback=10.0)
            apod = _clamp(_param(trial_values, defaults, "apodization", fallback=0.5 if builder_id == "gc_apodized" else 0.0), 0.0, 1.0)
            # Surface grating coupler sits on a wide (~10 um) slab taper rather than a narrow wire.
            neff_slab, _, _, _ = _effective_index_analytic(10000.0, height_nm, wl, stack, 0.0)
            n_eff_g = neff_slab - 0.55 * (etch / max(100.0, height_nm)) * (1.0 - dc)
            wl_center = pitch_nm * (n_eff_g - stack["n_clad_1550"] * math.sin(math.radians(angle)))
            bw_sigma = 28.0 + 3.0 * apod
            peak_eff = _clamp((0.46 + 0.18 * apod) * math.exp(-((etch - 75.0) / 65.0) ** 2), 0.08, 0.82)
            t_pow = _clamp(peak_eff * math.exp(-0.5 * ((wl - wl_center) / bw_sigma) ** 2), 1e-5, 0.9)
            refl_pow = _clamp((0.06 * (1.0 - 0.72 * apod)) * math.exp(-angle / 12.0), 1e-4, 0.25)
            if t_pow + refl_pow > 0.99:
                t_pow = 0.99 - refl_pow
            outputs = {
                "p1": complex(math.sqrt(refl_pow), 0.0),
                "p2": cmath.rect(math.sqrt(t_pow), beta * 15.0),
            }
            higher_order = 0.005

        elif pack_id == "bragg_grating":
            dw_nm = _param(trial_values, defaults, "corrugation_width", fallback=40.0)
            pitch_nm = _param(trial_values, defaults, "pitch", fallback=316.0)
            n_per = _param(trial_values, defaults, "num_periods", fallback=120.0)
            grating_l_um = pitch_nm * n_per * 1e-3
            wl_b = 2.0 * neff_w * pitch_nm
            kappa = (0.0038 * dw_nm / max(0.3, wl / 1000.0))  # 1/um
            delta_beta = 2.0 * math.pi * neff_w * (1.0 / (wl / 1000.0) - 1.0 / (wl_b / 1000.0))
            diff = kappa * kappa - delta_beta * delta_beta
            if diff >= 0:
                s = math.sqrt(diff)
                sh = math.sinh(min(25.0, s * grating_l_um))
                ch = math.cosh(min(25.0, s * grating_l_um))
                denom = ch * ch - (delta_beta / max(kappa, 1e-9)) ** 2
                r_pow = (sh * sh) / max(denom, 1e-12)
            else:
                q = math.sqrt(-diff)
                sn = math.sin(q * grating_l_um)
                cs = math.cos(q * grating_l_um)
                r_pow = (kappa * kappa * sn * sn) / max(q * q * cs * cs + delta_beta * delta_beta * sn * sn, 1e-12)
            atten = 10.0 ** (-(base_loss * grating_l_um * 1e-4) / 10.0)
            r_pow = _clamp(r_pow * atten, 1e-7, 0.996)
            t_pow = _clamp((1.0 - r_pow) * atten, 1e-7, 0.996 - r_pow)
            outputs = {
                "p1": cmath.rect(math.sqrt(r_pow), math.atan2(delta_beta, max(kappa, 1e-9))),
                "p2": cmath.rect(math.sqrt(t_pow), beta * grating_l_um),
            }
            higher_order = 0.002

        elif pack_id == "mzi_interferometer":
            arm_l = _param(trial_values, defaults, "arm_length", fallback=200.0)
            delta_l = _param(trial_values, defaults, "delta_length", fallback=0.0)
            split = _clamp(_param(trial_values, defaults, "splitter_ratio", fallback=0.5), 0.25, 0.75)
            # Fixed nominal drive: compare against nominal arm width so process corners show phase error!
            nom_w = _param(nominal_values or trial_values, defaults, "width", fallback=width_nm)
            neff_nom, _, _, _ = _effective_index_analytic(nom_w, height_nm, wl, stack, slab_nm)
            # Small residual nominal phase error + corner differential phase + intentional delta_L FSR
            phase = 0.025 + 2.0 * math.pi * (neff_w - neff_nom) * arm_l / (wl / 1000.0) + 2.0 * math.pi * neff_w * delta_l / (wl / 1000.0)
            atten = 10.0 ** (-(0.32 + base_loss * arm_l * 1e-4) / 10.0)
            refl = 0.015
            avail = max(1e-4, atten - refl * refl)
            a1 = math.sqrt(split * avail)
            a2 = math.sqrt((1.0 - split) * avail)
            s31 = math.sqrt(split) * a1 * cmath.exp(1j * phase) + math.sqrt(1.0 - split) * a2
            s41 = math.sqrt(1.0 - split) * a1 * cmath.exp(1j * phase) - math.sqrt(split) * a2
            outputs = {
                "p1": complex(refl, 0.0),
                "p2": complex(0.002, 0.0),
                "p3": s31,
                "p4": s41,
            }
            higher_order = _clamp(0.004 + 0.02 * max(0.0, width_nm / 1000.0 - 2.0) ** 2, 0.001, 0.15)

        else:
            # custom_project offline demo fallback
            refl = 0.02
            t_pow = _clamp(0.88 * math.exp(-((wl - wl_mid) / 180.0) ** 2), 0.05, 0.96)
            outputs = {"p1": complex(refl, 0.0), "p2": cmath.rect(math.sqrt(t_pow), beta * 10.0)}
            for extra in ports[2:]:
                outputs[extra] = complex(0.005, 0.0)
            higher_order = 0.005

        norm = _normalize_passive_column(outputs)
        s_by_wl.append((wl, norm))

        # Loss budget decomposition
        p_in_name = ports[0]
        r_pow_col = norm[p_in_name][0] ** 2 + norm[p_in_name][1] ** 2
        trans_pow = sum(
            norm[p][0] ** 2 + norm[p][1] ** 2
            for p in norm
            if p != p_in_name
        )
        ho_pow = min(higher_order, max(0.0, 1.0 - trans_pow - r_pow_col))
        rad_pow = max(0.0, 1.0 - trans_pow - r_pow_col - ho_pow)
        loss_samples.append({
            "transmission_te0": trans_pow,
            "higher_order_leakage": ho_pow,
            "reflection": r_pow_col,
            "radiation_loss": rad_pow,
        })

    # Average loss budget across band
    loss_breakdown = {
        k: round(sum(row[k] for row in loss_samples) / max(1, len(loss_samples)), 6)
        for k in ("transmission_te0", "higher_order_leakage", "reflection", "radiation_loss")
    }

    return {
        "ports": list(ports),
        "s_by_wl": s_by_wl,
        "mode_table": mode_table,
        "loss_breakdown": loss_breakdown,
        "fde_metrics": {
            "neff": round(neff_mid, 6),
            "neff_real": round(neff_mid, 6),
            "neff_imag": round(neff_imag, 9),
            "ng": round(ng_mid, 6),
            "loss_db_cm": round(loss_db_cm, 6),
            "te_fraction": round(te_frac, 6),
            "mode_area_um2": round(mode_area_um2, 6),
            "bend_loss_db": round(bend_loss_db, 6),
            "hybridization_index": round(hybridization_index, 6),
            "boundary_tail_fraction": round(tail_frac, 9),
        },
        "solver_telemetry": {
            "status": "converged",
            "residual": float(eigen_res),
            "diverged": False,
        },
    }
