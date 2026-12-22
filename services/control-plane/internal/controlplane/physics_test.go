package controlplane

import (
	"encoding/json"
	"math"
	"testing"
)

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

func TestEnergyIsStoredRatherThanLost(t *testing.T) {
	f := newFixture(t, nil)
	run := f.run("", "demo")
	f.register("worker-new", "demo")
	_, lease := f.claim("worker-new", "demo")
	s := *run.Spec
	r := validResult(s)
	for i := range r.Spectra {
		for j := range r.Spectra[i].Points {
			p := &r.Spectra[i].Points[j]
			p.P3 = 1.02
			p.ERDB = 10 * math.Log10(p.P3/p.P4)
			p.ILDB = -10 * math.Log10(p.P3)
		}
	}
	r.Metrics[0].ERMinDB = 10 * math.Log10(10200)
	r.Metrics[0].ILMaxDB = -10 * math.Log10(1.02)
	if err := ValidateResult(r, s); err != nil {
		t.Fatal(err)
	}
	if err := reviewPhysics(&r, s, ""); err != nil {
		t.Fatal(err)
	}
	if r.Evidence.Gates[0].Status != "fail" || r.Evidence.Gates[3].Status != "pass" {
		t.Fatal(r.Evidence)
	}
	r.Evidence.Verdict = "supported"
	payload := map[string]any{"worker_id": "worker-new", "lease_token": lease, "result": r}
	path := "/api/worker/runs/" + run.ID + "/complete"
	if code, _ := f.do("POST", path, payload, testWorkerToken); code != 400 {
		t.Fatal(code)
	}
	r.Evidence.Verdict = "rejected"
	payload["result"] = r
	code, b := f.do("POST", path, payload, testWorkerToken)
	if code != 200 {
		t.Fatalf("%d %s", code, b)
	}
	var done Run
	if e := json.Unmarshal(b, &done); e != nil || done.Result == nil || done.Result.PhysicsStatus != "physically_invalid" {
		t.Fatalf("%v %s", e, b)
	}
	if l := f.api.Store.Snapshot().Lessons[run.ID+":energy_conservation"]; l.SourceRunID != run.ID || l.SHA256 == "" {
		t.Fatal("missing persisted lesson")
	}
}
func TestWidthSpecificGate(t *testing.T) {
	s := validSpec()
	s.WidthsUM = []float64{1.2, 1.5, 1.9, 2.8}
	s.MaxTrials = 12
	r := validResult(s)
	r.TE1Leakage = make([]float64, 36)
	r.TE1Leakage[35] = .02
	if err := reviewPhysics(&r, s, ""); err != nil {
		t.Fatal(err)
	}
	for i, m := range r.Metrics {
		if m.PhysicsOK == nil || *m.PhysicsOK != (i < 3) || m.Passes != (i < 3) {
			t.Fatal(m)
		}
	}
}

func TestImplicitTierCannotBypassCost(t *testing.T) {
	s := validSpec()
	if ValidateSpec(s, Budget{MaxTrials: 3, TimeoutSeconds: 30, MaxCostUnits: 2}) == nil {
		t.Fatal("implicit demo bypass")
	}
	s.ExecutionMode = "lumerical"
	if ValidateSpec(s, Budget{MaxTrials: 3, TimeoutSeconds: 30, MaxCostUnits: 299}) == nil {
		t.Fatal("implicit native bypass")
	}
}
