import importlib.util,unittest
from unittest.mock import patch
from photonpilot_worker.solvers.l1_fdms import material_indices,solve_modes,thermal,simulate,DependencyMissing,deps,interface_overlap,taper_efficiency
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

    @unittest.skipUnless(importlib.util.find_spec("scipy") and importlib.util.find_spec("numpy"),"physics dependencies missing")
    def test_adiabatic_thermal_subpixel_continuity(self):
        a,b,c=(thermal(w,200) for w in (.90,.925,.95))
        for key in ("p_pi_mw","relative_thermal_crosstalk"):
            self.assertNotEqual(a[key],b[key]);self.assertNotEqual(b[key],c[key])
            self.assertLess(abs(b[key]-(a[key]+c[key])/2),abs(c[key]-a[key])/2)
        for r in (a,b,c,thermal(2.,200)):
            self.assertTrue(15<r["p_pi_mw"]<25)
            self.assertTrue(0<r["relative_thermal_crosstalk"]<1)
            self.assertLess(r["thermal_residual"],1e-6)
        coarse=thermal(2.,200);fine=thermal(2.,200,step=.125)
        self.assertLess(abs(coarse["p_pi_mw"]-fine["p_pi_mw"])/fine["p_pi_mw"],.05)

    @unittest.skipUnless(importlib.util.find_spec("scipy") and importlib.util.find_spec("numpy"),"physics dependencies missing")
    def test_taper_and_asymmetric_mode_gate(self):
        cutoff=interface_overlap(.3,1.55)
        self.assertIsNone(cutoff[1]);self.assertEqual(cutoff[4],0.)
        centered=interface_overlap(3.,1.55,delta_x=0.)
        stress=interface_overlap(3.,1.55)
        self.assertLess(centered[4],1e-12)
        self.assertGreater(stress[4],.01)
        self.assertLess(interface_overlap(3.,1.55,delta_x=.025)[4],stress[4])
        self.assertLessEqual(taper_efficiency(stress[3],stress[4])+stress[4],1.)
        s=spec();s.update(widths_um=[2.,2.6,3.],arm_length_um=200.,max_trials=9,width_error_nm=5,fidelity_tier="L1_fast_physics",max_cost_units=90)
        s["wavelength_nm"]["points"]=3
        r=attach_evidence(s,simulate(s))
        self.assertTrue(.2<r["metrics"][0]["il_max_db"]<1.)
        for m in r["metrics"][1:]:
            self.assertIn("higher_order_mode_leakage",m["failed_gates"])
        self.assertEqual(r["evidence_bundle"]["gates"][1]["status"],"fail")
        self.assertEqual(r["evidence_bundle"]["gates"][0]["status"],"pass")
        self.assertEqual(r["validation_status"],"needs_review")
