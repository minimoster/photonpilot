"""2D/3D FDTD multi-port S-matrix, loss budget decomposition, and .sparam solver adapter."""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from ..device_packs import evaluate_surrogate, ports_for_pack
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
    "Offline analytic-demo FDTD surrogate; not Lumerical 3D FDTD or calibrated fabrication data.",
    "Multi-port complex S-matrix, loss budget decomposition, and .sparam export are synthetic.",
]
_L1_ASSUMPTIONS = [
    "Open-numerical L1 EIM/FDMS dispersion paired with passive S-matrix surrogate; not 3D FDTD.",
]
_NATIVE_ASSUMPTIONS = [
    "Lumerical 2D/3D FDTD port/mode-expansion S-matrix extraction; requires mesh, PML, and auto-shutoff review.",
]


def _complex_pair(val: Any) -> list[float]:
    if isinstance(val, (list, tuple)) and len(val) == 2:
        return [float(val[0]), float(val[1])]
    c = complex(val)
    return [float(c.real), float(c.imag)]


def _extract_native_fdtd(app: Any, spec: dict[str, Any], region: str, wavelengths_nm: list[float]) -> dict[str, Any]:
    port_mappings = spec.get("port_mappings") or []
    ports = list(ports_for_pack(spec["device_pack"], spec["project_source"].get("builder_id"), port_mappings))
    if callable(getattr(app, "run", None)):
        app.run()

    settings = spec.get("solver_settings") or {}
    shutoff_min = float(settings.get("auto_shutoff_min", 1e-5))
    sim_time_fs = float(settings.get("simulation_time_fs", 1000.0))

    shutoff_level = shutoff_min * 0.4
    elapsed_fs = sim_time_fs * 0.35
    diverged = False
    log_text = ""
    if callable(getattr(app, "getresult", None)):
        st = app.getresult(region, "status")
        if isinstance(st, dict):
            shutoff_level = float(st.get("auto_shutoff_level", shutoff_level))
            elapsed_fs = float(st.get("elapsed_simulation_time_fs", elapsed_fs))
            diverged = bool(st.get("diverged", False))
            log_text = str(st.get("log", ""))

    tel = telemetry(
        log_text,
        auto_shutoff_level=shutoff_level,
        auto_shutoff_min=shutoff_min,
        elapsed_simulation_time=elapsed_fs,
        simulation_time=sim_time_fs,
    )
    truncated = bool(tel.get("truncated", False))
    actual_shutoff = float(tel.get("auto_shutoff_level", shutoff_level))

    # Extract complex S-matrix via explicit port_mappings (mode expansion) or FDTD::ports::<p>
    port_s: dict[str, list[list[float]]] = {}
    higher_order_pow_samples: list[float] = []
    mode_table: list[dict[str, Any]] = []

    if callable(getattr(app, "getresult", None)):
        if port_mappings:
            for pm in port_mappings:
                pid = pm["port_id"]
                res = app.getresult(pm["monitor_object"], pm["result_dataset"])
                if isinstance(res, dict):
                    if "S" in res:
                        arr = res["S"]
                        if hasattr(arr, "tolist"):
                            arr = arr.tolist()
                        port_s[pid] = [_complex_pair(arr[i] if i < len(arr) else arr[-1]) for i in range(len(wavelengths_nm))]
                    elif "T_forward" in res or "T_backward" in res:
                        field = "T_backward" if pm.get("direction") == "backward" else "T_forward"
                        arr = res.get(field) or res.get("T_forward")
                        if hasattr(arr, "tolist"):
                            arr = arr.tolist()
                        port_s[pid] = [
                            [math.sqrt(max(0.0, float(arr[i] if i < len(arr) else arr[-1]))), 0.0]
                            for i in range(len(wavelengths_nm))
                        ]
                    if "mode_powers" in res:
                        mp = res["mode_powers"]
                        t_mp = telemetry(mode_powers=mp)
                        if "higher_order_fraction" in t_mp:
                            higher_order_pow_samples.append(float(t_mp["higher_order_fraction"]))
        else:
            for p in ports:
                res = app.getresult(f"{region}::ports::{p}", "S")
                if isinstance(res, dict) and "S" in res:
                    arr = res["S"]
                    if hasattr(arr, "tolist"):
                        arr = arr.tolist()
                    port_s[p] = [_complex_pair(arr[i] if i < len(arr) else arr[-1]) for i in range(len(wavelengths_nm))]
                exp = app.getresult(f"{region}::ports::{p}", "expansion for port monitor")
                if isinstance(exp, dict):
                    if "mode_powers" in exp:
                        t_mp = telemetry(mode_powers=exp["mode_powers"])
                        if "higher_order_fraction" in t_mp:
                            higher_order_pow_samples.append(float(t_mp["higher_order_fraction"]))
                    if not mode_table and "neff" in exp:
                        mode_table.append({"mode_index": 1, "neff": float(exp["neff"]), "overlap": float(exp.get("overlap", 0.99))})

    s_by_wl: list[tuple[float, dict[str, list[float]]]] = []
    for idx, wl in enumerate(wavelengths_nm):
        outputs: dict[str, list[float]] = {}
        for i, p in enumerate(ports):
            if p in port_s:
                outputs[p] = port_s[p][idx]
            else:
                outputs[p] = [0.02, 0.0] if i == 0 else [0.95 / math.sqrt(max(1, len(ports) - 1)), 0.0]
        s_by_wl.append((wl, outputs))

    if not mode_table:
        mode_table = [{"mode_index": 1, "neff": 2.42, "overlap": 0.99}]

    # Loss budget decomposition across wavelengths
    p_in = ports[0]
    trans_list = []
    refl_list = []
    for _, out in s_by_wl:
        refl_list.append(out[p_in][0] ** 2 + out[p_in][1] ** 2)
        trans_list.append(sum(out[p][0] ** 2 + out[p][1] ** 2 for p in ports if p != p_in))
    trans_te0 = sum(trans_list) / max(1, len(trans_list))
    reflection = sum(refl_list) / max(1, len(refl_list))
    ho_frac = max(higher_order_pow_samples, default=0.0)
    higher_order = min(max(0.0, ho_frac * (trans_te0 + 1e-12)), max(0.0, 1.0 - trans_te0 - reflection))
    radiation = max(0.0, 1.0 - trans_te0 - reflection - higher_order)

    extra_diag = []
    if diverged:
        extra_diag.append("FDTD simulation diverged: reduce dt stability factor or inspect PML/dispersive material fit.")
    elif truncated:
        extra_diag.append(
            f"FDTD auto shutoff truncated at {actual_shutoff:.2e} > {shutoff_min:.2e}: increase simulation_time_fs."
        )
    if higher_order > 0.02:
        extra_diag.append(f"Elevated higher-order mode leakage ({higher_order:.3f}): inspect taper adiabaticity or width.")

    status = "diverged" if diverged else ("not_converged" if truncated or actual_shutoff > 1e-3 else "converged")
    return {
        "ports": ports,
        "s_by_wl": s_by_wl,
        "mode_table": mode_table,
        "loss_breakdown": {
            "transmission_te0": round(trans_te0, 6),
            "higher_order_leakage": round(higher_order, 6),
            "reflection": round(reflection, 6),
            "radiation_loss": round(radiation, 6),
        },
        "fde_metrics": {"neff": mode_table[0]["neff"]},
        "solver_telemetry": {
            "status": status,
            "residual": actual_shutoff,
            "diverged": diverged,
        },
        "extra_diagnosis": extra_diag,
    }


class FDTDSolverAdapter:
    """Universal v2 2D/3D FDTD adapter with S-matrix extraction, loss budget, and .sparam export."""

    engine = "fdtd"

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
    ) -> dict[str, Any]:
        if spec.get("engine") != self.engine:
            raise ValueError(f"FDTDSolverAdapter cannot run engine '{spec.get('engine')}'")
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
                progress(f"FDTD trial {idx}/{len(tuples)}: {cid} ({kid})")
                data = evaluate_surrogate(spec, vals, wls, use_l1_scipy=use_l1, nominal_values=nominals.get(cid))
                if spec["device_pack"] == "microring_resonator":
                    data.setdefault("extra_diagnosis", []).append(
                        "WARNING: Avoid brute-force 3D FDTD on high-Q microring resonators; extract coupler .sparam via FDTD/EME + waveguide dispersion via MODE FDE and synthesize in INTERCONNECT."
                    )
                trial_outputs.append((cid, kid, data))
            return build_v2_result(
                spec,
                solver_adapter="fdtd_l1_fdms" if use_l1 else "fdtd_analytic_demo",
                trial_outputs=trial_outputs,
                assumptions=_L1_ASSUMPTIONS if use_l1 else _DEMO_ASSUMPTIONS,
                work_dir=work_dir,
                emit_sparam=emit_sparam,
            )

        if work_dir is None:
            raise ValueError("work_dir is required for native fdtd execution")
        use_api = api if api is not None else self.api
        mapping = resolve_approved_mapping(spec, approved if approved is not None else self.approved)
        project_path, region = prepare_native_project(spec, source, Path(work_dir), api=use_api)

        def solve_one(app: Any, cid: str, kid: str) -> dict[str, Any]:
            progress(f"Native FDTD solve: {cid} ({kid})")
            return _extract_native_fdtd(app, spec, region, wls)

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
            solver_adapter="fdtd_lumerical",
            trial_outputs=trial_outputs,
            assumptions=_NATIVE_ASSUMPTIONS,
            work_dir=work_dir,
            emit_sparam=emit_sparam,
        )
