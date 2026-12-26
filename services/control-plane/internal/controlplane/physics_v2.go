package controlplane

import (
	"crypto/sha256"
	"encoding/json"
	"fmt"
	"maps"
	"reflect"
	"slices"
	"strings"
)

func validMetrics(m map[string]float64) bool {
	if len(m) > 128 {
		return false
	}
	for k, x := range m {
		if !validText(k) || !finite(x) {
			return false
		}
	}
	return true
}

func ValidateResultV2(r Result, s Spec) error {
	if s.Version != "2.0" || r.SchemaVersion != "2.0" || len(r.CandidateResults) != s.MaxTrials || strings.TrimSpace(r.Summary) == "" || len(r.Summary) > 12000 || r.Metrics != nil || r.Spectra != nil || r.ModeData != nil || r.ThermalEstimates != nil || r.Native != nil || r.Heldout != nil || r.TE1Leakage != nil || r.Extrapolated {
		return fmt.Errorf("invalid universal result envelope")
	}
	tier := effectiveTier(s)
	provenance, status := "analytic-demo", "demo_only"
	if s.ExecutionMode == "lumerical" {
		provenance, status = "lumerical", "needs_review"
	} else if tier == "L1_fast_physics" {
		provenance, status = "open-numerical", "needs_review"
	}
	if r.Provenance != provenance || r.ValidationStatus != status || r.FidelityTier != "" && r.FidelityTier != tier || r.EstimatedUnitCost != 0 && r.EstimatedUnitCost != tierCost(tier) {
		return fmt.Errorf("invalid result provenance or cost")
	}
	type trial struct{ candidate, corner string }
	seen := map[trial]bool{}
	for _, c := range s.Candidates {
		for _, k := range s.Corners {
			seen[trial{c.ID, k.ID}] = false
		}
	}
	for _, row := range r.CandidateResults {
		key := trial{row.CandidateID, row.CornerID}
		if done, ok := seen[key]; !ok || done || !validMetrics(row.MetricsMap) || !validMetrics(row.LossBreakdown) || len(row.GoalVerdicts) != len(s.GoalsV2) {
			return fmt.Errorf("invalid or duplicate trial")
		}
		seen[key] = true
		passes := true
		for _, g := range s.GoalsV2 {
			v, ok := row.MetricsMap[g.Metric]
			got, reported := row.GoalVerdicts[g.ID]
			want := g.Comparator == "lte" && v <= g.Threshold || g.Comparator == "gte" && v >= g.Threshold
			if !ok || !reported || got != want {
				return fmt.Errorf("goal_verdict_consistency: %s", g.ID)
			}
			passes = passes && want
		}
		if passes != row.NumericPasses {
			return fmt.Errorf("goal_verdict_consistency: numeric_passes mismatch")
		}
	}
	if len(seen) != len(r.CandidateResults) {
		return fmt.Errorf("incomplete trial set")
	}
	type column struct {
		trial
		wave  float64
		input string
	}
	columns := map[column]bool{}
	for _, sample := range r.SMatrix {
		key := column{trial{sample.CandidateID, sample.CornerID}, sample.WavelengthNM, sample.PortIn}
		if columns[key] || !seen[key.trial] || !within(key.wave, s.WavelengthNM.Start, s.WavelengthNM.Stop) || key.wave <= 0 || !validText(key.input) || len(sample.Outputs) == 0 {
			return fmt.Errorf("invalid or split S column")
		}
		columns[key] = true
		for port, z := range sample.Outputs {
			if !validText(port) || len(z) != 2 || !finite(z[0]) || !finite(z[1]) {
				return fmt.Errorf("invalid complex amplitude")
			}
		}
	}
	if peakPower(r.SMatrix) > 1.002 {
		return fmt.Errorf("passive_energy_passivity: column power exceeds 1.002")
	}
	for _, a := range r.ProducedArtifacts {
		if !validArtifact(a) || a.SHA256 == "" {
			return fmt.Errorf("invalid produced artifact")
		}
	}
	if r.CircuitSummary != nil && !validMetrics(r.CircuitSummary.MetricsMap) {
		return fmt.Errorf("invalid circuit summary")
	}
	return nil
}

// Stable summation order keeps evidence hashes reproducible across restarts.
func peakPower(samples []SMatrixSample) float64 {
	peak := 0.
	for _, sample := range samples {
		power := 0.
		for _, port := range slices.Sorted(maps.Keys(sample.Outputs)) {
			z := sample.Outputs[port]
			power += z[0]*z[0] + z[1]*z[1]
		}
		peak = max(peak, power)
	}
	return peak
}

func reviewPhysicsV2(r *Result, s Spec, sourceSHA string) error {
	if err := ValidateResultV2(*r, s); err != nil {
		return err
	}
	supplied := r.Evidence
	var gates []PhysicsGate
	var ids []string
	failed := []string{}
	add := func(id, status string, value, limit *float64, message string) {
		ids = append(ids, id)
		gates = append(gates, PhysicsGate{id, status, value, limit, message})
		if status == "fail" {
			failed = append(failed, id)
		}
	}
	convergence := "needs_review"
	var residual *float64
	if t := r.Telemetry; t != nil {
		residual = t.Residual
		if t.Status == "diverged" || t.Status == "failed" || t.Diverged != nil && *t.Diverged || residual != nil && !within(*residual, 0, 1e-3) {
			convergence = "fail"
		} else if t.Status == "converged" && t.Diverged != nil && residual != nil {
			convergence = "pass"
		}
	}
	add("solver_convergence", convergence, residual, ref(1e-3), "Normalized solver residual and divergence flag")
	if len(r.SMatrix) > 0 {
		add("passive_energy_passivity", "pass", ref(peakPower(r.SMatrix)), ref(1.002), "Maximum supplied power-normalized input column")
	} else {
		add("passive_energy_passivity", "skipped", nil, nil, "No S columns supplied")
	}
	mode := "needs_review"
	if len(r.ModeTable) > 0 {
		mode = "pass"
		for _, m := range r.ModeTable {
			if m.ModeIndex < 1 || !finite(m.Neff) || m.Neff <= 0 || !within(m.Overlap, 0, 1) {
				mode = "fail"
			}
		}
	}
	add("mode_or_boundary_integrity", mode, nil, nil, "Positive effective index and normalized overlap")
	thermal := "skipped"
	if s.Engine == "heat" {
		thermal = "needs_review"
	}
	if t := r.ThermalSummary; t != nil {
		thermal = "needs_review"
		if !t.DomainOK || !finite(t.MinK) || !finite(t.MaxK) || t.MinK <= 0 || t.MaxK < t.MinK || t.MaxK > 750 {
			thermal = "fail"
		}
	}
	add("thermal_safety_and_domain", thermal, nil, nil, "Kelvin extrema and domain integrity. Material limits require review.")
	add("goal_verdict_consistency", "pass", nil, nil, "All trial comparisons recomputed")
	verdict, status := "inconclusive", "needs_review"
	if len(failed) > 0 {
		verdict, status = "rejected", "physically_invalid"
	}
	if supplied != nil && r.PhysicsStatus != status {
		return fmt.Errorf("physics status mismatch")
	}
	r.PhysicsStatus = status
	for i := range r.CandidateResults {
		row := &r.CandidateResults[i]
		if supplied != nil && (row.PhysicsOK || !reflect.DeepEqual(row.FailedGates, failed)) {
			return fmt.Errorf("trial physics mismatch")
		}
		row.PhysicsOK = false
		row.FailedGates = failed
	}
	r.Evidence = nil
	payload, err := json.Marshal(struct {
		Spec      Spec    `json:"spec"`
		SourceSHA string  `json:"source_sha256,omitempty"`
		Result    *Result `json:"result"`
	}{s, sourceSHA, r})
	if err != nil {
		return err
	}
	r.Evidence = &PhysicsEvidence{"universal-gates-v2", []PhysicsClaim{{"universal_numeric_screen", ids}}, gates, fmt.Sprintf("%x", sha256.Sum256(payload)), verdict}
	if supplied != nil && !reflect.DeepEqual(supplied, r.Evidence) {
		return fmt.Errorf("evidence bundle or SHA-256 mismatch")
	}
	return nil
}
