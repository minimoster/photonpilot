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
