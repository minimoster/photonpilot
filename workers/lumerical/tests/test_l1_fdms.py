import importlib.util,unittest
from unittest.mock import patch
from photonpilot_worker.solvers.l1_fdms import material_indices,solve_modes,thermal,simulate,DependencyMissing,deps
from photonpilot_worker.physics_gates import attach_evidence
from test_science import spec

class FDMS(unittest.TestCase):
    def test_materials_and_dependency(self):
        si,ox=material_indices(1.55)
        self.assertTrue(3.47<si<3.49)
        self.assertTrue(1.44<ox<1.45)
        with patch("builtins.__import__",side_effect=ImportError("fixture")):
            with self.assertRaises(DependencyMissing):deps()
    @unittest.skipUnless(importlib.util.find_spec("scipy") and importlib.util.find_spec("numpy"),"physics dependencies missing")
    def test_eigensolve_thermal_and_evidence(self):
        n,odd,res,*_=solve_modes(.5,1.55)
        w,wodd,wres,*_=solve_modes(2.,1.55)
        self.assertGreater(w,n);self.assertIsNotNone(wodd);self.assertLess(wodd,w)
        self.assertLess(max(res,wres),1e-6)
        fine=solve_modes(2.,1.55,.025)
        self.assertLess(abs(w-fine[0]),.03)
        t=thermal(2.,200);self.assertTrue(0<t["p_pi_mw"]<500)
        self.assertTrue(0<t["relative_thermal_crosstalk"]<1)
        self.assertLess(t["thermal_residual"],1e-6)
        s=spec();s.update(widths_um=[1.95],max_trials=3,width_error_nm=2,fidelity_tier="L1_fast_physics",max_cost_units=30)
        s["wavelength_nm"]["points"]=3
        r=attach_evidence(s,simulate(s))
        self.assertEqual(r["provenance"],"l1-fdms-tmm")
        self.assertEqual(r["validation_status"],"needs_review")
        self.assertEqual(r["evidence_bundle"]["gates"][2]["status"],"pass")
        self.assertTrue(r["mode_data"])

