package controlplane

import "testing"

func TestPhysicsPreventsFabricatedPass(t *testing.T) {
	s := validSpec()
	r := validResult(s)
	r.TE1Leakage = make([]float64, s.MaxTrials*s.WavelengthNM.Points)
	r.TE1Leakage[0] = .02
	r.Metrics[0].Passes = true
	if err := reviewPhysics(&r, s, ""); err != nil {
		t.Fatal(err)
	}
	if r.Metrics[0].Passes || r.PhysicsStatus != "physically_invalid" || r.Evidence.Verdict != "rejected" || len(r.Evidence.SHA256) != 64 {
		t.Fatal("unsafe result was not disqualified")
	}
	r.Evidence.Verdict = "supported"
	if reviewPhysics(&r, s, "") == nil {
		t.Fatal("fabricated supported verdict accepted")
	}
}
