package controlplane

import (
	"slices"
	"testing"
)

func TestThermalSafetyV2(t *testing.T) {
	const id = "thermal_safety_and_domain"
	for _, tc := range []struct {
		name, engine string
		summary      *ThermalSummary
		want         string
	}{
		{"contradictory domain", "heat", &ThermalSummary{300, 900, true}, "fail"},
		{"below", "heat", &ThermalSummary{300, 749.99, true}, "needs_review"},
		{"equal", "heat", &ThermalSummary{300, 750, true}, "needs_review"},
		{"above", "heat", &ThermalSummary{300, 750.01, true}, "fail"},
		{"coupled mode", "mode_fde", &ThermalSummary{300, 751, true}, "fail"},
		{"missing", "heat", nil, "needs_review"},
		{"not applicable", "mode_fde", nil, "skipped"},
		{"invalid domain", "heat", &ThermalSummary{300, 400, false}, "fail"},
		{"invalid minimum", "heat", &ThermalSummary{0, 400, true}, "fail"},
		{"reversed", "heat", &ThermalSummary{400, 300, true}, "fail"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			s, r := universalSpec(), universalResult()
			s.Engine, r.ThermalSummary = tc.engine, tc.summary
			if err := reviewPhysicsV2(&r, s, ""); err != nil {
				t.Fatal(err)
			}
			var got string
			for _, g := range r.Evidence.Gates {
				if g.ID == id {
					got = g.Status
				}
			}
			status, verdict := "needs_review", "inconclusive"
			var failed []string
			if tc.want == "fail" {
				status, verdict = "physically_invalid", "rejected"
				failed = []string{id}
			}
			row := r.CandidateResults[0]
			if got != tc.want || r.PhysicsStatus != status || r.Evidence.Verdict != verdict || !slices.Equal(row.FailedGates, failed) || row.PhysicsOK {
				t.Fatalf("thermal=%s status=%s verdict=%s failed=%v physicsOK=%t", got, r.PhysicsStatus, r.Evidence.Verdict, row.FailedGates, row.PhysicsOK)
			}
		})
	}
}

func TestThermalV2RejectsStaleEvidence(t *testing.T) {
	s, r := universalSpec(), universalResult()
	r.ThermalSummary = &ThermalSummary{300, 900, true}
	r.PhysicsStatus = "needs_review"
	r.Evidence = &PhysicsEvidence{Verdict: "inconclusive"}
	if err := reviewPhysicsV2(&r, s, ""); err == nil || err.Error() != "physics status mismatch" {
		t.Fatalf("expected stale status rejection, got %v", err)
	}
}
