import unittest
from photonpilot_worker import demo
from photonpilot_worker.physics_gates import attach_evidence, evaluate
from photonpilot_worker.science import power_point
from test_science import spec

class GateTest(unittest.TestCase):
    def setUp(self):
        self.s=spec()
        self.s["widths_um"],self.s["max_trials"]=[2.],3
        self.r=demo.simulate(self.s,delay=0)
    def status(self,i):
        return evaluate(self.s,self.r)[i]["status"]
    def test_clean_demo(self):
        self.assertEqual([g["status"] for g in evaluate(self.s,self.r)],["pass","skipped","skipped","pass","skipped"])
        self.assertEqual(attach_evidence(self.s,self.r)["evidence_bundle"]["verdict"],"supported")
    def test_energy(self):
        self.r["spectra"][0]["points"][0]["p3"]=1.02
        self.assertEqual(self.status(0),"fail")
        self.assertFalse(attach_evidence(self.s,self.r)["metrics"][0]["passes"])
    def test_te1(self):
        self.r["te1_leakage"]=[.02]*33
        self.assertEqual(self.status(1),"fail")
    def test_convergence(self):
        self.r["solver_telemetry"]={"residual":.01,"status":"converged","diverged":False}
        self.assertEqual(self.status(2),"fail")
    def test_hidden(self):
        base=self.r["spectra"][1]["points"]
        self.r["heldout_spectra"]=[{"width_um":2.,"upper_offset_nm":i,"lower_offset_nm":-i,"points":[power_point(q["wavelength_nm"],.6,.3) for q in base]} for i in [-5,5]]
        self.assertEqual(self.status(4),"fail")
    def test_no_telemetry(self):
        self.r.update(provenance="lumerical",validation_status="needs_review")
        self.s["execution_mode"]="lumerical"
        self.assertEqual(self.status(2),"needs_review")
        self.assertEqual(self.status(3),"needs_review")
        self.assertEqual(attach_evidence(self.s,self.r)["evidence_bundle"]["verdict"],"inconclusive")
    def test_extrapolation_and_pair_tamper(self):
        self.r["extrapolated"]=True
        self.assertEqual(self.status(3),"fail")
        del self.r["extrapolated"]
        self.r["metrics"][0]["er_change_max_db"]+=2
        self.assertEqual(self.status(3),"fail")


    def test_arithmetic_energy_and_candidate_identity(self):
        from photonpilot_worker.science import summarize
        s=spec();s["widths_um"]=[1.2,1.5,1.9,2.8]
        r=demo.simulate(s,delay=0)
        for group in r["spectra"]:
            if group["width_um"]==2.8:
                group["points"]=[power_point(p["wavelength_nm"],1.02,p["p4"]) for p in group["points"]]
        r=summarize(s,r["spectra"],"analytic-demo")
        o=attach_evidence(s,r)
        self.assertEqual(o["evidence_bundle"]["gates"][0]["status"],"fail")
        self.assertEqual(o["evidence_bundle"]["gates"][3]["status"],"pass")
        self.assertEqual([m["physics_ok"] for m in o["metrics"]],[True,True,True,False])
