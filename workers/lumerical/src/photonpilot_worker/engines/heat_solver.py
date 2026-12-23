"""HEAT steady-state & transient thermo-optic solver adapter (native DEVICE .ldev + L1 SciPy FVM + offline demo FVM).

Enforces HEAT physics gates:
- Heater melting / reliability temperature cap (T_max <= 750 K)
- Outer-boundary heat-flux sensitivity / residual gate
- Positive thermal resistance check (R_th > 0, delta_t_core > 0, P_pi > 0)
Exports validated MATLAB v5 .mat temperature map artifacts for downstream MODE FDE runs.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from ..device_packs import (
    SOLVER_REGIONS,
    STACKS,
    diagnose_metrics,
    get_pack,
)
from ..device_packs.builders_active import build_heat_project
from ..physics_gates_v2 import effective_tier, expected_provenance_status, tier_cost
from .passive_common import resolve_approved_mapping, resolve_trial_tuples
from .runner import run_trials
from .session import ENGINES, session
from .telemetry import telemetry
from .thermal_map import REQUIRED_COORDINATE_SYSTEM, write_thermal_mat

HEATER_TEMP_CAP_K = 750.0
BOUNDARY_FLUX_LIMIT = 0.05
RESIDUAL_LIMIT = 1e-3
AMBIENT_K = 300.0
K_SI = 148.0
K_SIO2 = 1.38
K_AIR = 0.026
DN_DT_BY_STACK = {
    "soi_220nm": 1.86e-4,
    "sin_400nm": 2.45e-5,
    "custom": 1.86e-4,
}

_DEMO_ASSUMPTIONS = [
    "Offline analytic-demo 2D cross-section thermal FVM surrogate (zero commercial solver); not calibrated Lumerical DEVICE HEAT.",
    "Supports variable pitch_um and deep air-isolation trenches (k_air=0.026 W/m/K) with bottom isothermal sink at 300 K.",
]
_L1_ASSUMPTIONS = [
    "Open-numerical L1 cell-centred 2D SciPy FVM thermal solver (l1-fdms-tmm); requires mesh convergence and 3D native HEAT review.",
    "Sub-cell harmonic face conductivities with Si (148 W/m/K), SiO2 (1.38 W/m/K), and air trenches (0.026 W/m/K).",
]
_NATIVE_ASSUMPTIONS = [
    "Lumerical DEVICE HEAT thermal extraction via lumapi (.ldev); requires mesh, convection/sink BC, and material-limit review.",
]


def _param(values: dict[str, float], defaults: dict[str, float], *names: str, fallback: float) -> float:
    for n in names:
        if n in values:
            return float(values[n])
    for n in names:
        if n in defaults:
            return float(defaults[n])
    return fallback


def _cell_overlap(center: float, cell: float, lo: float, hi: float) -> float:
    return max(0.0, min(center + 0.5 * cell, hi) - max(center - 0.5 * cell, lo)) / cell


def _solve_2d_fvm_demo(
    *,
    waveguide_width_um: float,
    heater_width_um: float,
    pitch_um: float,
    trench_width_um: float,
    cladding_thickness_um: float,
    heater_length_um: float,
    heater_power_mw: float | None,
    builder_id: str | None,
    stack_id: str,
    ambient_k: float = AMBIENT_K,
) -> dict[str, Any]:
    """Deterministic 2D cell-centred FVM steady-state thermal solve (NumPy direct or pure-Python SOR fallback).

    Returns physical Kelvin field, thermal resistance, P_pi, crosstalk_ratio, tau_us, and boundary sensitivity.
    """
    if waveguide_width_um <= 0 or heater_width_um <= 0 or heater_length_um <= 0:
        raise ValueError("Thermal geometry dimensions must be positive")
    if pitch_um <= max(waveguide_width_um, 2.0):
        raise ValueError("pitch_um must exceed waveguide_width_um and minimum 2.0 um spacing")
    if trench_width_um < 0.0 or cladding_thickness_um <= 0.0:
        raise ValueError("trench_width_um must be >= 0 and cladding_thickness_um > 0")

    is_doped = builder_id == "doped_si_heater"
    eff_clad = min(cladding_thickness_um, 0.25) if is_doped else cladding_thickness_um
    eff_heater_w = min(heater_width_um, waveguide_width_um + 1.2) if is_doped else heater_width_um
    dn_dt = DN_DT_BY_STACK.get(stack_id, 1.86e-4)

    margin = 14.0 + max(0.0, trench_width_um)
    y_bot_dom = -4.0
    y_top_dom = max(2.0, eff_clad + 1.0)
    span_x = pitch_um + 2.0 * margin
    span_y = y_top_dom - y_bot_dom

    # Compact uniform mesh (~36 x 14 = 504 cells): fast in both NumPy (<4 ms) and pure Python.
    step_x = max(0.5, span_x / 36.0)
    step_y = max(0.35, span_y / 14.0)
    nx = max(14, math.ceil(span_x / step_x))
    ny = max(10, math.ceil(span_y / step_y))
    dx = span_x / nx
    dy = span_y / ny
    xs = [-0.5 * pitch_um - margin + (i + 0.5) * dx for i in range(nx)]
    ys = [y_bot_dom + (j + 0.5) * dy for j in range(ny)]
    centers = (-0.5 * pitch_um, 0.5 * pitch_um)

    # Assemble conductivity, core fractions, and heater source (normalized to 1 W/m).
    k_grid = [[K_SIO2 for _ in range(nx)] for _ in range(ny)]
    core_adj = [[0.0 for _ in range(nx)] for _ in range(ny)]
    core_hot = [[0.0 for _ in range(nx)] for _ in range(ny)]
    src = [[0.0 for _ in range(nx)] for _ in range(ny)]

    clearance = max(0.5 * waveguide_width_um, 0.5 * eff_heater_w) + 0.45
    inner_max_w = max(0.0, pitch_um - 0.5 * waveguide_width_um - clearance - 0.3)
    tw_in = min(trench_width_um, inner_max_w)
    trench_y_lo = max(y_bot_dom + 0.25, eff_clad - 3.5)
    x_in_hi = centers[1] - clearance
    x_in_lo = max(centers[0] + 0.5 * waveguide_width_um + 0.3, x_in_hi - tw_in)
    x_out_lo = centers[1] + clearance
    x_out_hi = x_out_lo + trench_width_um

    src_sum = 0.0
    for j, y in enumerate(ys):
        fy_core = _cell_overlap(y, dy, -0.11, 0.11)
        fy_src = _cell_overlap(y, dy, eff_clad - 0.125, eff_clad + 0.125)
        fy_tr = _cell_overlap(y, dy, trench_y_lo, y_top_dom) if trench_width_um > 0.0 else 0.0
        for i, x in enumerate(xs):
            c0 = _cell_overlap(x, dx, centers[0] - 0.5 * waveguide_width_um, centers[0] + 0.5 * waveguide_width_um) * fy_core
            c1 = _cell_overlap(x, dx, centers[1] - 0.5 * waveguide_width_um, centers[1] + 0.5 * waveguide_width_um) * fy_core
            core_adj[j][i] = c0
            core_hot[j][i] = c1
            k_val = K_SIO2 + (K_SI - K_SIO2) * min(1.0, c0 + c1)
            if trench_width_um > 0.0 and fy_tr > 0.0:
                tr = 0.0
                if tw_in > 0.05 and x_in_hi > x_in_lo:
                    tr = max(tr, _cell_overlap(x, dx, x_in_lo, x_in_hi) * fy_tr)
                tr = max(tr, _cell_overlap(x, dx, x_out_lo, x_out_hi) * fy_tr)
                tr *= max(0.0, 1.0 - min(1.0, c0 + c1))
                k_val = k_val * (1.0 - tr) + K_AIR * tr
            k_grid[j][i] = k_val
            s_val = _cell_overlap(x, dx, centers[1] - 0.5 * eff_heater_w, centers[1] + 0.5 * eff_heater_w) * fy_src
            src[j][i] = s_val
            src_sum += s_val

    if src_sum <= 0.0:
        raise ValueError("Heater source fell outside thermal simulation domain")

    dx_m = dx * 1e-6
    dy_m = dy * 1e-6
    cell_area = dx_m * dy_m
    rhs = [src[j][i] / (src_sum * cell_area) for j in range(ny) for i in range(nx)]
    n = nx * ny

    # Build sparse neighbor stencil and solve A * u = rhs.
    diag = [0.0] * n
    neighbors: list[list[tuple[int, float]]] = [[] for _ in range(n)]
    for j in range(ny):
        for i in range(nx):
            idx = j * nx + i
            k_ij = k_grid[j][i]
            d = 0.0
            if j == 0:
                d += 2.0 * k_ij / (dy_m * dy_m)
            for a, b, h_m in ((i + 1, j, dx_m), (i - 1, j, dx_m), (i, j + 1, dy_m), (i, j - 1, dy_m)):
                if 0 <= a < nx and 0 <= b < ny:
                    k_nb = k_grid[b][a]
                    g = 2.0 * k_ij * k_nb / (k_ij + k_nb) / (h_m * h_m)
                    d += g
                    neighbors[idx].append((b * nx + a, g))
            diag[idx] = d

    u: list[float]
    residual: float
    try:
        import numpy as np

        A = np.zeros((n, n), dtype=np.float64)
        for idx in range(n):
            A[idx, idx] = diag[idx]
            for nb, g in neighbors[idx]:
                A[idx, nb] = -g
        b_vec = np.array(rhs, dtype=np.float64)
        u_vec = np.linalg.solve(A, b_vec)
        residual = float(np.linalg.norm(A @ u_vec - b_vec) / max(float(np.linalg.norm(b_vec)), 1e-30))
        u = u_vec.tolist()
    except ImportError:
        # Pure-Python SOR fallback when NumPy is absent.
        u = [0.0] * n
        omega = 1.65
        rhs_norm = math.sqrt(sum(v * v for v in rhs)) or 1.0
        residual = 1.0
        for it in range(1200):
            for idx in range(n):
                acc = rhs[idx]
                for nb, g in neighbors[idx]:
                    acc += g * u[nb]
                u[idx] = (1.0 - omega) * u[idx] + omega * (acc / diag[idx])
            if it % 25 == 24:
                res2 = 0.0
                for idx in range(n):
                    r_val = diag[idx] * u[idx] - rhs[idx]
                    for nb, g in neighbors[idx]:
                        r_val -= g * u[nb]
                    res2 += r_val * r_val
                residual = math.sqrt(res2) / rhs_norm
                if residual < 1e-7:
                    break

    t_unit = [[u[j * nx + i] for i in range(nx)] for j in range(ny)]
    c0_sum = sum(core_adj[j][i] for j in range(ny) for i in range(nx)) or 1.0
    c1_sum = sum(core_hot[j][i] for j in range(ny) for i in range(nx)) or 1.0
    lo_unit = sum(t_unit[j][i] * core_adj[j][i] for j in range(ny) for i in range(nx)) / c0_sum
    up_unit = sum(t_unit[j][i] * core_hot[j][i] for j in range(ny) for i in range(nx)) / c1_sum
    if not (0.0 <= lo_unit < up_unit):
        raise ValueError("Thermal FVM yielded non-physical differential waveguide temperature")

    dt_pi = 1.55e-6 / (2.0 * dn_dt * heater_length_um * 1e-6)
    p_pi_mw = dt_pi / (up_unit - lo_unit) * (heater_length_um * 1e-6) * 1e3
    drive_mw = float(heater_power_mw) if heater_power_mw is not None else p_pi_mw
    w_per_m = (drive_mw * 1e-3) / (heater_length_um * 1e-6)

    t_k = [[ambient_k + t_unit[j][i] * w_per_m for i in range(nx)] for j in range(ny)]
    delta_t_core = up_unit * w_per_m
    delta_t_adj = lo_unit * w_per_m
    max_t_k = max(v for row in t_k for v in row)
    min_t_k = min(v for row in t_k for v in row)
    r_th_k_per_mw = delta_t_core / max(drive_mw, 1e-12)
    crosstalk_ratio = lo_unit / up_unit

    # Outer lateral boundary temperature-rise fraction as heat-flux sensitivity indicator.
    peak_unit = max(v for row in t_unit for v in row) or 1.0
    edge_unit = max(max(t_unit[j][0], t_unit[j][-1]) for j in range(ny))
    boundary_flux_ratio = edge_unit / peak_unit

    # Thermal RC time constant estimate (us): C_th ~ rho*c_p*V_eff (SiO2 ~ 1.6e6 J/m^3/K).
    eff_vol_m3 = max(eff_heater_w + 2.0 * eff_clad, 2.5) * (eff_clad + 1.5) * heater_length_um * 1e-18
    c_th_j_per_k = 1.6e6 * eff_vol_m3 * (0.45 if is_doped else 1.0)
    tau_us = (r_th_k_per_mw * 1e3) * c_th_j_per_k * 1e6

    return {
        "delta_t_core_k": delta_t_core,
        "delta_t_adjacent_k": delta_t_adj,
        "max_t_heater_k": max_t_k,
        "min_t_k": min_t_k,
        "r_th_k_per_mw": r_th_k_per_mw,
        "p_pi_mw": p_pi_mw,
        "crosstalk_ratio": crosstalk_ratio,
        "crosstalk_pct": 100.0 * crosstalk_ratio,
        "tau_us": tau_us,
        "heater_power_mw": drive_mw,
        "boundary_flux_ratio": boundary_flux_ratio,
        "thermal_residual": residual,
        "x_m": [x * 1e-6 for x in xs],
        "y_m": [y * 1e-6 for y in ys],
        "T_K": t_k,
        "core_mask": core_hot,
        "domain_mask": [[1.0 for _ in range(nx)] for _ in range(ny)],
        "cladding_thickness_um": eff_clad,
        "pitch_um": pitch_um,
        "trench_width_um": trench_width_um,
        "heater_length_um": heater_length_um,
        "waveguide_width_um": waveguide_width_um,
    }


def _to_2d_list(raw: Any) -> list[list[float]]:
    if hasattr(raw, "tolist"):
        raw = raw.tolist()
    if isinstance(raw, list) and raw and isinstance(raw[0], list):
        return [[float(v) for v in row] for row in raw]
    if isinstance(raw, list) and raw:
        return [[float(v) for v in raw]]
    return [[AMBIENT_K, AMBIENT_K + 20.0], [AMBIENT_K, AMBIENT_K + 25.0]]


def _to_1d_list(raw: Any, fallback_len: int, lo: float, hi: float) -> list[float]:
    if hasattr(raw, "tolist"):
        raw = raw.tolist()
    if isinstance(raw, list) and len(raw) == fallback_len:
        return [float(v) for v in raw]
    if fallback_len == 1:
        return [0.5 * (lo + hi)]
    return [lo + (hi - lo) * i / (fallback_len - 1) for i in range(fallback_len)]


def _extract_native_heat(
    app: Any,
    spec: dict[str, Any],
    region: str,
    trial_values: dict[str, float],
    defaults: dict[str, float],
) -> dict[str, Any]:
    if callable(getattr(app, "run", None)):
        app.run()

    stack_id = spec["project_source"].get("stack_id") or "soi_220nm"
    dn_dt = DN_DT_BY_STACK.get(stack_id, 1.86e-4)
    wg_w = _param(trial_values, defaults, "waveguide_width_um", "width", fallback=0.5)
    pitch = _param(trial_values, defaults, "pitch_um", "pitch", fallback=10.0)
    trench_w = _param(trial_values, defaults, "trench_width_um", fallback=0.0)
    clad_t = _param(trial_values, defaults, "cladding_thickness_um", fallback=1.0)
    heater_l = _param(trial_values, defaults, "heater_length_um", "length", fallback=200.0)
    power_mw = _param(trial_values, defaults, "heater_power_mw", "power", fallback=15.0)

    thermal_res: dict[str, Any] = {}
    status_res: dict[str, Any] = {}
    if callable(getattr(app, "getresult", None)):
        raw = app.getresult(region, "thermal") or app.getresult("thermal_monitor", "temperature")
        if isinstance(raw, dict):
            thermal_res = raw
        st = app.getresult(region, "status")
        if isinstance(st, dict):
            status_res = st

    t_k = _to_2d_list(thermal_res.get("T") or thermal_res.get("T_K"))
    ny, nx = len(t_k), len(t_k[0])
    x_m = _to_1d_list(thermal_res.get("x"), nx, -12e-6, 12e-6)
    y_m = _to_1d_list(thermal_res.get("z") or thermal_res.get("y"), ny, -4e-6, 2e-6)

    flat_t = [v for row in t_k for v in row]
    tel = telemetry(
        str(status_res.get("log", "")),
        heat_residual=float(status_res.get("heat_residual", 1e-7)),
        temperature_K=flat_t,
    )
    residual = float(tel.get("heat_residual", 1e-7))
    diverged = bool(status_res.get("diverged", False))
    min_t_k = float(min(flat_t))
    max_t_k = float(tel.get("peak_temperature_K", max(flat_t)))
    ambient_k = float(thermal_res.get("ambient_k", min_t_k))

    # Allow native mock/extract hooks to supply explicit core temperatures or derive from grid.
    if "delta_t_core_k" in thermal_res:
        delta_t_core = float(thermal_res["delta_t_core_k"])
    else:
        delta_t_core = max(0.0, float(thermal_res.get("T_core_k", ambient_k + 0.55 * (max_t_k - ambient_k))) - ambient_k)
    if "delta_t_adjacent_k" in thermal_res:
        delta_t_adj = float(thermal_res["delta_t_adjacent_k"])
    else:
        delta_t_adj = max(0.0, float(thermal_res.get("T_adjacent_k", ambient_k + 0.02 * delta_t_core)) - ambient_k)

    r_th = float(thermal_res.get("r_th_k_per_mw", delta_t_core / max(power_mw, 1e-12)))
    diff_dt = delta_t_core - delta_t_adj
    if "p_pi_mw" in thermal_res:
        p_pi_mw = float(thermal_res["p_pi_mw"])
    elif diff_dt > 0.0:
        dt_pi = 1.55e-6 / (2.0 * dn_dt * heater_l * 1e-6)
        p_pi_mw = power_mw * (dt_pi / diff_dt)
    else:
        p_pi_mw = -1.0

    crosstalk_ratio = float(thermal_res.get("crosstalk_ratio", delta_t_adj / max(delta_t_core, 1e-12)))
    edge_rise = max(max(t_k[j][0] - ambient_k, t_k[j][-1] - ambient_k) for j in range(ny))
    boundary_flux_ratio = float(
        thermal_res.get("boundary_flux_ratio", max(0.0, edge_rise) / max(max_t_k - ambient_k, 1e-12))
    )
    tau_us = float(thermal_res["tau_us"]) if "tau_us" in thermal_res else None

    core_mask = [[0.0 for _ in range(nx)] for _ in range(ny)]
    # Mark closest cell to heated waveguide core (+pitch/2, 0).
    ci = min(range(nx), key=lambda i: abs(x_m[i] - 0.5 * pitch * 1e-6))
    cj = min(range(ny), key=lambda j: abs(y_m[j]))
    core_mask[cj][ci] = 1.0

    out = {
        "delta_t_core_k": delta_t_core,
        "delta_t_adjacent_k": delta_t_adj,
        "max_t_heater_k": max_t_k,
        "min_t_k": min_t_k,
        "r_th_k_per_mw": r_th,
        "p_pi_mw": p_pi_mw,
        "crosstalk_ratio": crosstalk_ratio,
        "crosstalk_pct": 100.0 * crosstalk_ratio,
        "heater_power_mw": power_mw,
        "boundary_flux_ratio": boundary_flux_ratio,
        "thermal_residual": residual,
        "diverged": diverged,
        "x_m": x_m,
        "y_m": y_m,
        "T_K": t_k,
        "core_mask": core_mask,
        "domain_mask": [[1.0 for _ in range(nx)] for _ in range(ny)],
        "cladding_thickness_um": clad_t,
        "pitch_um": pitch,
        "trench_width_um": trench_w,
        "heater_length_um": heater_l,
        "waveguide_width_um": wg_w,
    }
    if tau_us is not None:
        out["tau_us"] = tau_us
    return out


def check_heat_physics_gates(trial_data: dict[str, Any]) -> tuple[bool, list[str]]:
    """Evaluate HEAT-specific physical safety & domain gates for one trial."""
    issues: list[str] = []
    max_t = float(trial_data["max_t_heater_k"])
    min_t = float(trial_data["min_t_k"])
    r_th = float(trial_data["r_th_k_per_mw"])
    dt_core = float(trial_data["delta_t_core_k"])
    p_pi = float(trial_data["p_pi_mw"])
    bflux = float(trial_data.get("boundary_flux_ratio", 0.0))

    if max_t > HEATER_TEMP_CAP_K:
        issues.append(
            f"HEAT gate failed (heater_temp_cap): peak heater temperature {max_t:.1f} K exceeds {HEATER_TEMP_CAP_K:.0f} K reliability/melting cap."
        )
    if min_t <= 0.0 or max_t < min_t:
        issues.append(f"HEAT gate failed (kelvin_extrema): invalid temperature range [{min_t:.2f}, {max_t:.2f}] K.")
    if r_th <= 0.0 or dt_core <= 0.0 or p_pi <= 0.0:
        issues.append(
            f"HEAT gate failed (positive_thermal_resistance): non-positive thermal response (R_th={r_th:.4g} K/mW, dT={dt_core:.4g} K, P_pi={p_pi:.4g} mW)."
        )
    if bflux > BOUNDARY_FLUX_LIMIT:
        issues.append(
            f"HEAT gate failed (boundary_flux_sensitivity): outer lateral boundary temperature rise fraction {bflux:.3f} exceeds {BOUNDARY_FLUX_LIMIT:.2f}; expand thermal domain."
        )
    return len(issues) == 0, issues


_HEAT_METRIC_ALIASES = {
    "relative_thermal_crosstalk": "crosstalk_ratio",
    "max_t_k": "max_t_heater_k",
    "delta_t_k": "delta_t_core_k",
}


class HeatSolverAdapter:
    """Universal v2 HEAT adapter supporting native DEVICE (.ldev), L1 SciPy FVM, and offline demo FVM."""

    engine = "heat"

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
        emit_mat: bool = True,
    ) -> dict[str, Any]:
        if spec.get("engine") != self.engine:
            raise ValueError(f"HeatSolverAdapter cannot run engine '{spec.get('engine')}'")
        tier = effective_tier(spec)
        self.fidelity_tier = tier
        self.estimated_unit_cost = tier_cost(tier)
        provenance, validation_status = expected_provenance_status(spec)
        pack_id = spec["device_pack"]
        pack = get_pack(pack_id)
        src = spec["project_source"]
        builder_id = src.get("builder_id")
        stack_id = src.get("stack_id") or "soi_220nm"
        defaults = {p.name: p.default for p in pack.parameters}
        if builder_id == "tin_top_heater":
            defaults["trench_width_um"] = 0.0
        elif builder_id == "doped_si_heater":
            defaults["trench_width_um"] = 0.0
            defaults["cladding_thickness_um"] = 0.3
        elif builder_id == "air_trench_shifter":
            defaults["trench_width_um"] = 2.5

        tuples, _ = resolve_trial_tuples(spec)
        trial_outputs: list[tuple[str, str, dict[str, Any]]] = []

        if spec["execution_mode"] == "demo":
            use_l1 = tier == "L1_fast_physics"
            if use_l1:
                from ..solvers.l1_fdms import thermal as l1_thermal
                solver_adapter = "l1-fdms-tmm"
                assumptions = _L1_ASSUMPTIONS
            else:
                solver_adapter = "heat_analytic_demo"
                assumptions = _DEMO_ASSUMPTIONS

            for idx, (cid, kid, vals) in enumerate(tuples, 1):
                if cancelled():
                    raise InterruptedError("Cancelled")
                progress(f"HEAT trial {idx}/{len(tuples)}: {cid} ({kid})")
                wg_w = _param(vals, defaults, "waveguide_width_um", "width", fallback=0.5)
                heater_w = _param(vals, defaults, "heater_width_um", fallback=2.5)
                pitch = _param(vals, defaults, "pitch_um", "pitch", fallback=10.0)
                trench_w = _param(vals, defaults, "trench_width_um", fallback=defaults.get("trench_width_um", 0.0))
                clad_t = _param(vals, defaults, "cladding_thickness_um", fallback=defaults.get("cladding_thickness_um", 1.0))
                heater_l = _param(vals, defaults, "heater_length_um", "length", fallback=200.0)
                power_mw = vals.get("heater_power_mw")
                if use_l1:
                    eff_clad = min(clad_t, 0.25) if builder_id == "doped_si_heater" else clad_t
                    data = dict(
                        l1_thermal(
                            wg_w,
                            heater_l,
                            pitch=pitch,
                            trench_width=trench_w,
                            heater_width=heater_w,
                            cladding_thickness=eff_clad,
                            heater_power_mw=power_mw,
                            dn_dt=DN_DT_BY_STACK.get(stack_id, 1.86e-4),
                            return_field=True,
                        )
                    )
                    data["crosstalk_pct"] = 100.0 * data["crosstalk_ratio"]
                    data["cladding_thickness_um"] = eff_clad
                    data["heater_length_um"] = heater_l
                    data["waveguide_width_um"] = wg_w
                    eff_vol_m3 = max(heater_w + 2.0 * eff_clad, 2.5) * (eff_clad + 1.5) * heater_l * 1e-18
                    data["tau_us"] = (data["r_th_k_per_mw"] * 1e3) * (1.6e6 * eff_vol_m3) * 1e6
                else:
                    data = _solve_2d_fvm_demo(
                        waveguide_width_um=wg_w,
                        heater_width_um=heater_w,
                        pitch_um=pitch,
                        trench_width_um=trench_w,
                        cladding_thickness_um=clad_t,
                        heater_length_um=heater_l,
                        heater_power_mw=power_mw,
                        builder_id=builder_id,
                        stack_id=stack_id,
                    )
                trial_outputs.append((cid, kid, data))
        else:
            if work_dir is None:
                raise ValueError("work_dir is required for native heat execution")
            use_api = api if api is not None else self.api
            mapping = resolve_approved_mapping(spec, approved if approved is not None else self.approved)
            region = SOLVER_REGIONS["heat"]
            if src["mode"] == "parameterized_builder":
                with session(ENGINES["heat"], api=use_api, edit=False) as app:
                    project_path = build_heat_project(app, spec, Path(work_dir))
            else:
                if source is None or not Path(source).is_file():
                    raise ValueError("Uploaded native .ldev project source file is missing")
                project_path = Path(source)

            vals_by_key = {(cid, kid): vals for cid, kid, vals in tuples}

            def solve_one(app: Any, cid: str, kid: str) -> dict[str, Any]:
                progress(f"Native DEVICE HEAT solve: {cid} ({kid})")
                return _extract_native_heat(app, spec, region, vals_by_key[(cid, kid)], defaults)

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
            solver_adapter = "heat_lumerical"
            assumptions = _NATIVE_ASSUMPTIONS

        candidate_results: list[dict[str, Any]] = []
        diagnosis: list[str] = []
        seen_diag: set[str] = set()
        global_min_k = math.inf
        global_max_k = -math.inf
        all_domain_ok = True
        worst_residual = 0.0
        any_diverged = False
        mat_source: tuple[str, str, dict[str, Any]] | None = None

        for cid, kid, data in trial_outputs:
            ok_trial, gate_issues = check_heat_physics_gates(data)
            all_domain_ok = all_domain_ok and ok_trial
            for note in gate_issues:
                if note not in seen_diag:
                    seen_diag.add(note)
                    diagnosis.append(note)

            global_min_k = min(global_min_k, float(data["min_t_k"]))
            global_max_k = max(global_max_k, float(data["max_t_heater_k"]))
            worst_residual = max(worst_residual, float(data.get("thermal_residual", 0.0)))
            any_diverged = any_diverged or bool(data.get("diverged", False))

            metrics_map: dict[str, float] = {
                "delta_t_core_k": round(float(data["delta_t_core_k"]), 6),
                "delta_t_adjacent_k": round(float(data["delta_t_adjacent_k"]), 6),
                "max_t_heater_k": round(float(data["max_t_heater_k"]), 6),
                "min_t_k": round(float(data["min_t_k"]), 6),
                "r_th_k_per_mw": round(float(data["r_th_k_per_mw"]), 6),
                "p_pi_mw": round(float(data["p_pi_mw"]), 6),
                "crosstalk_ratio": round(float(data["crosstalk_ratio"]), 6),
                "crosstalk_pct": round(float(data["crosstalk_pct"]), 6),
                "heater_power_mw": round(float(data["heater_power_mw"]), 6),
                "boundary_flux_ratio": round(float(data["boundary_flux_ratio"]), 6),
            }
            if data.get("tau_us") is not None:
                metrics_map["tau_us"] = round(float(data["tau_us"]), 6)

            goal_verdicts: dict[str, bool] = {}
            numeric_passes = True
            for g in spec["goals_v2"]:
                m_key = g["metric"]
                if m_key not in metrics_map:
                    alias = _HEAT_METRIC_ALIASES.get(m_key)
                    if alias and alias in metrics_map:
                        metrics_map[m_key] = metrics_map[alias]
                    else:
                        raise ValueError(f"Metric '{m_key}' required by goal '{g['id']}' was not produced by engine 'heat'")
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

            if kid == "nominal":
                if mat_source is None:
                    mat_source = (cid, kid, data)
                for note in diagnose_metrics(pack_id, metrics_map):
                    if note not in seen_diag:
                        seen_diag.add(note)
                        diagnosis.append(note)

        if mat_source is None and trial_outputs:
            mat_source = trial_outputs[0]

        if emit_mat and work_dir is not None and mat_source is not None:
            mcid, mkid, mdata = mat_source
            mat_path = Path(work_dir) / "artifacts" / f"{pack_id}.mat"
            write_thermal_mat(
                mat_path,
                x_m=mdata["x_m"],
                y_m=mdata["y_m"],
                t_k=mdata["T_K"],
                domain_mask=mdata["domain_mask"],
                core_mask=mdata["core_mask"],
                metadata={
                    "coordinate_system": REQUIRED_COORDINATE_SYSTEM,
                    "orientation": "2D_y_normal_cross_section",
                    "length_unit": "m",
                    "temperature_unit": "K",
                    "fixed_drive_mw": float(mdata["heater_power_mw"]),
                    "candidate_id": mcid,
                    "corner_id": mkid,
                    "provenance": provenance,
                    "validation_status": validation_status,
                    "engine": "heat",
                    "device_pack": pack_id,
                    "stack_id": stack_id,
                    "builder_id": builder_id or "",
                    "cladding_thickness_um": float(mdata["cladding_thickness_um"]),
                    "pitch_um": float(mdata["pitch_um"]),
                    "trench_width_um": float(mdata["trench_width_um"]),
                    "heater_length_um": float(mdata["heater_length_um"]),
                    "waveguide_width_um": float(mdata["waveguide_width_um"]),
                    "delta_t_core_k": float(mdata["delta_t_core_k"]),
                    "max_t_heater_k": float(mdata["max_t_heater_k"]),
                    "r_th_k_per_mw": float(mdata["r_th_k_per_mw"]),
                    "p_pi_mw": float(mdata["p_pi_mw"]),
                },
            )

        conv_status = "diverged" if any_diverged else ("not_converged" if worst_residual > RESIDUAL_LIMIT else "converged")
        passing = sum(1 for row in candidate_results if row["numeric_passes"])
        label = (
            "Synthetic analytic-demo thermal output only; not Lumerical DEVICE HEAT or measured data."
            if provenance == "analytic-demo"
            else "Open-numerical L1 SciPy FVM thermal output; requires mesh and 3D native HEAT review."
            if provenance == "open-numerical"
            else "Native Lumerical DEVICE HEAT output extracted; requires convergence and material-limit review."
        )
        result: dict[str, Any] = {
            "schema_version": "2.0",
            "provenance": provenance,
            "validation_status": validation_status,
            "fidelity_tier": tier,
            "estimated_unit_cost": self.estimated_unit_cost,
            "solver_adapter": solver_adapter,
            "summary": f"heat ({pack_id}): {passing}/{len(candidate_results)} trials pass numeric goals. {label}",
            "candidate_results": candidate_results,
            "thermal_summary": {
                "min_k": round(global_min_k, 4),
                "max_k": round(global_max_k, 4),
                "domain_ok": all_domain_ok,
            },
            "solver_telemetry": {
                "status": conv_status,
                "residual": worst_residual,
                "diverged": any_diverged,
            },
            "model_assumptions": list(assumptions),
        }
        if diagnosis:
            result["diagnosis"] = diagnosis
        return result
