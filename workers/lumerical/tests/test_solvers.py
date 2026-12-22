import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from photonpilot_worker.physics_gates import evaluate
from photonpilot_worker.optimizer import select_promotions
from photonpilot_worker.solvers import select
from photonpilot_worker.solvers.l0_compact import evaluate_compact,sensitivity
from photonpilot_worker.solvers.l1_fast import geometry_preflight
from test_science import spec

class SolverTest(unittest.TestCase):
    def compact(self,w=2.):
        s=spec()
        s.update(widths_um=[w],max_trials=3,fidelity_tier="L0_analytic",max_cost_units=3)
        return s
    def test_compact_physics_trends(self):
        self.assertLess(sensitivity(2),sensitivity(1))
        narrow,wider=(evaluate_compact(self.compact(w)) for w in (1.,2.))
        self.assertLess(wider["metrics"][0]["er_change_max_db"],narrow["metrics"][0]["er_change_max_db"])
        r=evaluate_compact(self.compact(2.8))
        self.assertEqual(evaluate(self.compact(2.8),r)[1]["status"],"fail")
        good=evaluate_compact(self.compact())
        self.assertEqual(good["provenance"],"compact-physics-l0")
        self.assertGreater(evaluate(self.compact(),good)[4]["measured"],0)
    def test_missing_dependency(self):
        with patch("photonpilot_worker.solvers.l1_fast.find_spec",return_value=None):
            self.assertEqual(geometry_preflight({})["status"],"dependency_missing")
    def test_preflight(self):
        s=self.compact();s.update(fidelity_tier="L1_fast_physics",max_cost_units=30,execution_mode="lumerical")
        with tempfile.TemporaryDirectory() as d:
            d=Path(d)
            a=select(s);f=d/"schema.lms"
            m={"product":"FDE","upper_arm":"a","lower_arm":"b","length_property":"x span","width_property":"y span","solver_object":"FDE","monitor":"out","result":"neff"}
            with self.assertRaisesRegex(ValueError,"existing"):a.preflight(s,f,m,d)
            f.write_text("synthetic path fixture, never opened")
            with self.assertRaisesRegex(ValueError,"mapping"):a.preflight(s,f,{},d)
            self.assertEqual(a.preflight(s,f,m,d).status,"not_run")
            with self.assertRaisesRegex(RuntimeError,"not_run"):a.run(s)
            s["max_cost_units"]=29
            with self.assertRaisesRegex(ValueError,"cost"):a.preflight(s,f,m,d)
    def test_budgeted_promotion(self):
        safe=self.compact(1.95)
        safe["width_error_nm"]=2.0
        r=evaluate_compact(safe)
        g=evaluate(safe,r)
        # An excessive hidden corner must not be promoted.
        bad=evaluate(self.compact(2.8),evaluate_compact(self.compact(2.8)))
        rows=[dict(candidate_id=k,score=score,fidelity_tier="L0_analytic",physics_status="screened",gates=gs) for k,score,gs in (("ok",1,g),("bad",2,bad))]
        self.assertEqual(select_promotions(rows,"L1_fast_physics",9,2)["promoted"],[])
        self.assertEqual(select_promotions(rows,"L1_fast_physics",10,2)["promoted"],["ok"])

