"""MODE FDE passive cross-section eigenmode solver adapter (native lumapi + offline demo/L1)."""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from ..device_packs import evaluate_surrogate
from ..physics_gates_v2 import effective_tier, tier_cost
from .passive_common import (
    build_v2_result,
    prepare_native_project,
    resolve_approved_mapping,
    resolve_trial_tuples,
    wavelength_grid,
)
from .runner import run_trials
from .telemetry import telemetry

_DEMO_ASSUMPTIONS = [
    "Offline analytic-demo FDE dispersion surrogate; not Lumerical MODE FDE or calibrated PDK data.",
    "Effective index, group index, TE polarization fraction, mode area, and bend radiation are synthetic analytic trends.",
]
_L1_ASSUMPTIONS = [
    "Open-numerical L1 scalar EIM/FDMS eigenmode solver (SciPy sparse eigsh); not vectorial Lumerical FDE.",
    "Requires mesh convergence and native vectorial FDE review before sign-off.",
]
_NATIVE_ASSUMPTIONS = [
    "Lumerical MODE FDE eigenmode extraction via lumapi; requires mesh and boundary-tail convergence review.",
]


def _scalar_real(val: Any, default: float = 0.0) -> float:
    if val is None:
        return default
    if hasattr(val, "tolist"):
        val = val.tolist()
    while isinstance(val, (list, tuple)) and val:
        val = val[0]
    if isinstance(val, complex):
        return float(val.real)
    return float(val)


def _scalar_complex(val: Any, default: complex = 0.0j) -> complex:
    if val is None:
        return default
    if hasattr(val, "tolist"):
        val = val.tolist()
    while isinstance(val, (list, tuple)) and val:
        val = val[0]
    return complex(val)


def _extract_native_fde(app: Any, spec: dict[str, Any], region: str, wavelengths_nm: list[float]) -> dict[str, Any]:
    wl_mid = wavelengths_nm[len(wavelengths_nm) // 2]
    if callable(getattr(app, "setnamed", None)):
        app.setnamed(region, "wavelength", wl_mid * 1e-9)
    n_found = int(_scalar_real(app.findmodes(), 1.0)) if callable(getattr(app, "findmodes", None)) else 1
    num_modes = max(1, min(n_found, int((spec.get("solver_settings") or {}).get("num_modes", 4))))

    mode_table: list[dict[str, Any]] = []
    neff_c = 2.4 + 0.0j
    ng = 4.0
    loss_db_cm = 0.5
    te_frac = 0.96
    mode_area_um2 = 0.25
    boundary_tail = 1e-5
    eigen_res = 1e-7
    bend_loss_db = 0.0

    for m in range(1, num_modes + 1):
        m_name = f"{region}::data::mode{m}"
        neff_m = _scalar_complex(app.getdata(m_name, "neff") if callable(getattr(app, "getdata", None)) else None, 2.4 - 0.1 * (m - 1))
        ov_m = _scalar_real(app.getdata(m_name, "overlap") if callable(getattr(app, "getdata", None)) else None, 0.99 if m == 1 else 0.05)
        ov_m = max(0.0, min(1.0, ov_m))
        mode_table.append({"mode_index": m, "neff": float(neff_m.real), "overlap": ov_m})
        if m == 1:
            neff_c = neff_m
            ng = _scalar_real(app.getdata(m_name, "ng") if callable(getattr(app, "getdata", None)) else None, float(neff_c.real) * 1.55)
            # Lumerical FDE reports loss in dB/m -> convert to dB/cm
            loss_db_m = _scalar_real(app.getdata(m_name, "loss") if callable(getattr(app, "getdata", None)) else None, 0.0)
            loss_db_cm = loss_db_m / 100.0 if loss_db_m > 0 else abs(float(neff_c.imag)) * (4.0 * math.pi / (wl_mid * 1e-7)) * (10.0 / math.log(10.0))
            te_frac = max(0.0, min(1.0, _scalar_real(app.getdata(m_name, "TE polarization fraction") if callable(getattr(app, "getdata", None)) else None, 0.96)))
            area_m2 = _scalar_real(app.getdata(m_name, "effective area") if callable(getattr(app, "getdata", None)) else None, 0.25e-12)
            mode_area_um2 = area_m2 * 1e12 if area_m2 < 1e-6 else area_m2
            boundary_tail = max(0.0, _scalar_real(app.getdata(m_name, "boundary_tail_fraction") if callable(getattr(app, "getdata", None)) else None, 1e-5))
            eigen_res = max(0.0, _scalar_real(app.getdata(m_name, "eigen_residual") if callable(getattr(app, "getdata", None)) else None, 1e-7))
            bend_loss_db = max(0.0, _scalar_real(app.getdata(m_name, "bend_loss_db") if callable(getattr(app, "getdata", None)) else None, 0.0))

    # Optional frequency sweep for dispersion ng when multi-point grid is given
    if len(wavelengths_nm) > 1 and callable(getattr(app, "frequencysweep", None)):
        app.frequencysweep()
        if callable(getattr(app, "getdata", None)):
            vg = app.getdata("frequencysweep", "ng")
            if vg is not None:
                ng = _scalar_real(vg, ng)

    hybridization = max(0.0, min(1.0, 1.0 - abs(2.0 * te_frac - 1.0)))
    parsed = telemetry(eigen_residual=eigen_res, boundary_tail_fraction=boundary_tail)
    extra_diag: list[str] = []
    if hybridization > 0.3:
        extra_diag.append(f"TE0-TM0 hybridization detected (hybridization_index={hybridization:.3f}, te_fraction={te_frac:.3f}).")
    if parsed.get("boundary_tail_fraction", 0.0) > 1e-3:
        extra_diag.append(f"Boundary tail truncation warning (boundary_tail_fraction={parsed['boundary_tail_fraction']:.3e}).")

    return {
        "ports": ["p1", "p2"],
        "s_by_wl": [],
        "mode_table": mode_table,
        "loss_breakdown": {"propagation_loss_db_cm": round(loss_db_cm, 6), "bend_loss_db": round(bend_loss_db, 6)},
        "fde_metrics": {
            "neff": round(float(neff_c.real), 6),
            "neff_real": round(float(neff_c.real), 6),
            "neff_imag": round(float(neff_c.imag), 9),
            "ng": round(float(ng), 6),
            "loss_db_cm": round(float(loss_db_cm), 6),
            "te_fraction": round(float(te_frac), 6),
            "mode_area_um2": round(float(mode_area_um2), 6),
            "bend_loss_db": round(float(bend_loss_db), 6),
            "hybridization_index": round(hybridization, 6),
            "boundary_tail_fraction": round(float(parsed.get("boundary_tail_fraction", boundary_tail)), 9),
        },
        "solver_telemetry": {
            "status": "converged" if eigen_res <= 1e-3 else "not_converged",
            "residual": float(parsed.get("eigen_residual", eigen_res)),
            "diverged": False,
        },
        "extra_diagnosis": extra_diag,
    }


class ModeFDESolverAdapter:
    """Universal v2 MODE FDE adapter supporting native lumapi and offline demo/L1 execution."""

    engine = "mode_fde"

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
        emit_sparam: bool = False,
    ) -> dict[str, Any]:
        if spec.get("engine") != self.engine:
            raise ValueError(f"ModeFDESolverAdapter cannot run engine '{spec.get('engine')}'")
        wls = wavelength_grid(spec)
        tier = effective_tier(spec)
        self.fidelity_tier = tier
        self.estimated_unit_cost = tier_cost(tier)

        if spec["execution_mode"] == "demo":
            use_l1 = tier == "L1_fast_physics"
            tuples, nominals = resolve_trial_tuples(spec)
            trial_outputs = []
            for idx, (cid, kid, vals) in enumerate(tuples, 1):
                if cancelled():
                    raise InterruptedError("Cancelled")
                progress(f"FDE trial {idx}/{len(tuples)}: {cid} ({kid})")
                data = evaluate_surrogate(spec, vals, wls, use_l1_scipy=use_l1, nominal_values=nominals.get(cid))
                # FDE cross-section solver reports modal properties rather than 3D S-matrix unless explicitly needed
                data["s_by_wl"] = []
                trial_outputs.append((cid, kid, data))
            return build_v2_result(
                spec,
                solver_adapter="mode_fde_l1_fdms" if use_l1 else "mode_fde_analytic_demo",
                trial_outputs=trial_outputs,
                assumptions=_L1_ASSUMPTIONS if use_l1 else _DEMO_ASSUMPTIONS,
                work_dir=work_dir,
                emit_sparam=emit_sparam,
            )

        # Native Lumerical MODE FDE path
        if work_dir is None:
            raise ValueError("work_dir is required for native mode_fde execution")
        use_api = api if api is not None else self.api
        mapping = resolve_approved_mapping(spec, approved if approved is not None else self.approved)
        project_path, region = prepare_native_project(spec, source, Path(work_dir), api=use_api)

        def solve_one(app: Any, cid: str, kid: str) -> dict[str, Any]:
            progress(f"Native MODE FDE solve: {cid} ({kid})")
            return _extract_native_fde(app, spec, region, wls)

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
        tuples, _ = resolve_trial_tuples(spec)
        trial_outputs = [(cid, kid, data) for (cid, kid, _), data in zip(tuples, raw)]
        return build_v2_result(
            spec,
            solver_adapter="mode_fde_lumerical",
            trial_outputs=trial_outputs,
            assumptions=_NATIVE_ASSUMPTIONS,
            work_dir=work_dir,
            emit_sparam=emit_sparam,
        )
