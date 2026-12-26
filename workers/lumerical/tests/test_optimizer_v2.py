import unittest
from photonpilot_worker.optimizer import suggest_v2
from photonpilot_worker.mcp_server import dispatch
from photonpilot_worker.cli import execute_bench
from test_physics_gates_v2 import _sample_spec, _sample_result


class TestOptimizerV2(unittest.TestCase):
    def test_pareto_and_gate(self):
        parameters = [dict(name="x",bounds=[0,10],type="integer")]
        goals = [dict(metric=k,threshold=3,comparator="lte") for k in ("loss","imbalance")]
        history = [dict(values={"x":i},metrics=dict(loss=a,imbalance=b),engine="mode_eme",
                        failed_gates=["higher_order_mode_leakage"] if i==3 else [])
                   for i,(a,b) in enumerate([(1,2),(2,1),(3,3),(0,0)])]
        args = dict(parameters=parameters,history=history,goals_v2=goals,budget=3,seed=2)
        result = dispatch("suggest_v2_candidates",args,None)
        self.assertEqual(result,suggest_v2(**args))
        self.assertEqual(len(result["promotions"]),2)
        self.assertEqual(result["pareto"],[{"x":0},{"x":1}])
        self.assertTrue(all(c["values"]["x"] in range(4,11) for c in result["candidates"]))
        with self.assertRaises(ValueError):
            dispatch("suggest_v2_candidates",dict(args,path="../x"),None)
        self.assertEqual(len(dispatch("list_device_packs",{},None)),17)
        self.assertEqual(len(dispatch("evaluate_v2_gates",dict(spec=_sample_spec(),result=_sample_result()),None)["gates"]),5)

    def test_bench(self):
        tasks = execute_bench("v2")["tasks"]
        self.assertEqual(len(tasks),5)
        for name, task in tasks.items():
            self.assertTrue(task["passed"],name)
        for row in tasks["V4_air_trench_thermal_pareto"]["feasible_front"]:
            self.assertLessEqual(row["metrics"]["p_pi_mw"],23)
            self.assertLessEqual(row["metrics"]["crosstalk_pct"],3.6)

    def test_v4_heat_evidence(self):
        report = execute_bench("v2")
        self.assertEqual((report["provenance"], report["validation_status"]), ("analytic-demo", "demo_only"))
        task = report["tasks"]["V4_air_trench_thermal_pareto"]
        rows = task["trials"]
        self.assertEqual(len(rows), 10)
        self.assertEqual([i for i, r in enumerate(rows) if r["heat_status"] == "failed"], [0, 3])
        for i, row in enumerate(rows):
            self.assertEqual(row["metrics"]["boundary_flux_ratio"] > .05, i in (0, 3))
            self.assertEqual(row["heat_status"], "failed" if i in (0, 3) else "passed")
            self.assertEqual("boundary_flux_sensitivity" in str(row["heat_issues"]), i in (0, 3))
        self.assertEqual(task["feasible_front"], [rows[6], rows[9]])

    def test_v4_boundary_admission(self):
        from unittest.mock import patch
        from benchmarks.photonbench_mini import v2
        data = dict(p_pi_mw=10, crosstalk_pct=1, max_t_heater_k=330, min_t_k=300,
                    delta_t_core_k=20, r_th_k_per_mw=2)
        for ratio, status in ((.049, "passed"), (.05, "passed"), (.050001, "failed"),
                              (None, "missing_evidence")):
            trial = dict(data)
            if ratio is not None:
                trial["boundary_flux_ratio"] = ratio
            with self.subTest(ratio=ratio), patch.object(v2, "_solve_2d_fvm_demo", return_value=trial):
                task = v2.run()["tasks"]["V4_air_trench_thermal_pareto"]
                self.assertEqual({r["heat_status"] for r in task["trials"]}, {status})
                self.assertEqual(bool(task["feasible_front"]), status == "passed")
                self.assertEqual(task["passed"], status == "passed")

    def test_v4_gate_before_dominance(self):
        from unittest.mock import patch
        from benchmarks.photonbench_mini import v2

        valid = dict(p_pi_mw=15, crosstalk_pct=2, boundary_flux_ratio=.02,
                     max_t_heater_k=330, min_t_k=300, delta_t_core_k=20, r_th_k_per_mw=2)
        best = dict(valid, p_pi_mw=10, crosstalk_pct=1)
        unsafe = dict(best, boundary_flux_ratio=.08)
        missing = best.copy()
        missing.pop("boundary_flux_ratio")

        def check(samples, expected, status):
            with patch.object(v2, "_solve_2d_fvm_demo", side_effect=samples):
                task = v2.run()["tasks"]["V4_air_trench_thermal_pareto"]
            rows = task["trials"]
            self.assertEqual(len(rows), 10)
            self.assertEqual(rows[0]["heat_status"], status)
            self.assertEqual([rows.index(r) for r in task["feasible_front"]], expected)
            self.assertEqual(task["passed"], bool(expected))

        for first in (unsafe, missing, dict(best, boundary_flux_ratio=float("nan")),
                      dict(best, boundary_flux_ratio=float("inf"))):
            with self.subTest(first=first):
                check([first] + [valid] * 9, list(range(1, 10)),
                      "failed" if first is unsafe else "missing_evidence")
        with self.subTest(case="partial dominance"):
            check([unsafe, dict(valid, p_pi_mw=12, crosstalk_pct=1.5),
                   dict(valid, p_pi_mw=18, crosstalk_pct=.8)] + [valid] * 7, [1, 2], "failed")
        with self.subTest(case="valid dominance"):
            check([best] + [valid] * 9, [0], "passed")
        with self.subTest(case="no eligible points"):
            check([unsafe, missing] + [dict(valid, p_pi_mw=24)] * 8, [], "failed")
