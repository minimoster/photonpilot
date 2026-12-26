"""Seeded offline regression suite. No native solver or empirical calibration."""
from .report import report_environment
from math import isfinite, log10
from photonpilot_worker.optimizer import suggest_v2
from photonpilot_worker.device_packs import evaluate_surrogate
from photonpilot_worker.engines.heat_solver import _solve_2d_fvm_demo, check_heat_physics_gates
from photonpilot_worker.engines.interconnect_solver import _evaluate_circuit_trial


def run(seed=42):
    report = dict(environment=report_environment(), provenance="analytic-demo", validation_status="demo_only", seed=seed, tasks={})
    tasks = report["tasks"]
    trap = suggest_v2([dict(name="width", bounds=[1, 3])],
                      [dict(values={"width": 2}, failed_gates=["auto_shutoff", "spectral_ripple"])],
                      [dict(metric="loss", comparator="lte", threshold=1)], 4, seed)
    tasks["V1_fdtd_unconverged_ripple_trap"] = dict(engine="fdtd", **trap,
        passed=trap.get("recommended_action") == "fix_setup" and not trap["candidates"])

    def search(name, engine, axes, targets, evaluate, admission=None):
        params = [dict(name=k, bounds=v) for k, v in axes.items()]
        goals = [dict(metric=k, comparator=op, threshold=t) for k, (op,t) in targets.items()]
        history = []
        for _ in range(2):
            for c in suggest_v2(params, history, goals, 5, seed)["candidates"]:
                history.append(dict(values=c["values"], engine=engine, metrics=evaluate(c["values"])))
        # Apply admission only after both batches. Ineligible trials must not
        # dominate eligible ones or trigger fix_setup during sampling.
        def meets_targets(row):
            return all((row["metrics"][k] <= t if op == "lte" else row["metrics"][k] >= t)
                       for k, (op, t) in targets.items())

        pool = history if admission is None else [r for r in history if admission(r) and meets_targets(r)]
        front = suggest_v2(params, pool, goals, 1, seed)["pareto"]
        winners = [r for r in pool if r["values"] in front and meets_targets(r)]
        tasks[name] = dict(engine=engine, goals=goals, trials=history, feasible_front=winners, passed=bool(winners))

    def passive(pack, engine, x):
        spec = dict(device_pack=pack, engine=engine, project_source={})
        samples = evaluate_surrogate(spec, x, [1545,1550,1555])["s_by_wl"]
        powers = [[sum(z*z for z in v) for k,v in ports.items() if k!="p1"] for _,ports in samples]
        return dict(loss=-10*log10(min(map(sum,powers))),
                    imbalance=max(10*log10(max(p)/min(p)) for p in powers))

    search("V2_eme_mmi_2d_length_width","mode_eme",dict(mmi_length=[30,35],mmi_width=[5.8,6.2]),
           dict(loss=("lte",1),imbalance=("lte",1)),lambda x:passive("mmi_splitter","mode_eme",x))
    search("V3_grating_coupler_pitch_duty","mode_varfdtd",dict(pitch=[594,616],duty_cycle=[.4,.6]),
           dict(loss=("lte",4)),lambda x:passive("grating_coupler","mode_varfdtd",x))

    heat_fields = ("boundary_flux_ratio", "max_t_heater_k", "min_t_k",
                   "r_th_k_per_mw", "delta_t_core_k", "p_pi_mw", "crosstalk_pct")

    def thermal(x):
        data = _solve_2d_fvm_demo(**x,waveguide_width_um=.5,heater_width_um=2,
            cladding_thickness_um=2,heater_length_um=200,heater_power_mw=None,
            builder_id="air_trench_shifter",stack_id="soi_220nm")
        return {k: data[k] for k in heat_fields
                if data.get(k) is not None and isfinite(data[k])}

    def admit_thermal(row):
        missing = [k for k in heat_fields if k not in row["metrics"]]
        if missing:
            row.update(heat_status="missing_evidence", heat_issues=missing)
            return False
        ok, issues = check_heat_physics_gates(row["metrics"])
        row.update(heat_status="passed" if ok else "failed", heat_issues=issues)
        return ok

    search("V4_air_trench_thermal_pareto","heat",dict(pitch_um=[6,14],trench_width_um=[.1,4]),
           dict(p_pi_mw=("lte",23),crosstalk_pct=("lte",3.6)),thermal, admit_thermal)

    ring = dict(device_pack="microring_resonator",engine="interconnect",project_source={})
    search("V5_microring_critical_coupling_circuit","interconnect",
           dict(radius_um=[35,50],coupling_gap_nm=[270,440]),dict(extinction_ratio_db=("gte",10)),
           lambda x:_evaluate_circuit_trial(ring,x,[1540+i*.02 for i in range(1001)])["circuit_metrics"])
    return report
