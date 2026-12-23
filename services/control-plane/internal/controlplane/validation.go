package controlplane

import (
	"fmt"
	"math"
)

func finite(v float64) bool         { return !math.IsNaN(v) && !math.IsInf(v, 0) }
func within(v, lo, hi float64) bool { return finite(v) && v >= lo && v <= hi }
func near(a, b float64) bool        { return finite(a) && finite(b) && math.Abs(a-b) <= 1e-5 }
func tierCost(t string) int {
	switch t {
	case "L0_analytic":
		return 1
	case "L1_fast_physics":
		return 10
	case "L2_high_fidelity_lumerical":
		return 100
	}
	return 0
}
func effectiveTier(s Spec) string {
	if s.FidelityTier != "" {
		return s.FidelityTier
	}
	if s.ExecutionMode == "demo" {
		return "L0_analytic"
	}
	return "L2_high_fidelity_lumerical"
}
func validateCost(s Spec, b Budget) error {
	if b.MaxCostUnits > 0 && (tierCost(effectiveTier(s)) == 0 || s.MaxTrials > b.MaxCostUnits/tierCost(effectiveTier(s))) {
		return fmt.Errorf("plan exceeds authorized effective cost budget")
	}
	if s.FidelityTier != "" || s.MaxCostUnits != 0 {
		cost := tierCost(s.FidelityTier)
		if cost == 0 || ((s.ExecutionMode == "demo") != (cost == 1) && !(cost == 10 && s.ExecutionMode == "demo")) || s.MaxCostUnits < 1 || s.MaxCostUnits > 1000000 || s.MaxCostUnits > b.MaxCostUnits || s.MaxTrials > s.MaxCostUnits/cost {
			return fmt.Errorf("fidelity plan exceeds the authorized cost budget")
		}
	}
	return nil
}
func ValidateSpec(s Spec, b Budget) error {
	if s.Version == "2.0" {
		return ValidateSpecV2(s, b)
	}
	if err := validateCost(s, b); err != nil {
		return err
	}
	if s.Engine != "" || s.ProjectSource != nil || s.DevicePack != "" || s.Parameters != nil || s.Candidates != nil || s.Corners != nil || s.GoalsV2 != nil || s.UpstreamArtifacts != nil || s.PortMappings != nil || s.SolverSettings != nil {
		return fmt.Errorf("v2 fields on v1 plan")
	}
	if s.Version != "1.0" || s.Template != "mzi-width-sweep" {
		return fmt.Errorf("unsupported spec version or template")
	}
	if s.InputMode != "TE0" || s.Metric != "output_contrast" || s.DrivePolicy != "fixed_nominal" {
		return fmt.Errorf("TE0, output_contrast and fixed_nominal are required")
	}
	if s.ExecutionMode != "demo" && s.ExecutionMode != "lumerical" {
		return fmt.Errorf("invalid execution_mode")
	}
	w := s.WavelengthNM
	if !within(w.Start, 200, 10000) || !within(w.Stop, w.Start+0.01, 10000) || w.Points < 3 || w.Points > 2001 {
		return fmt.Errorf("invalid wavelength range or point count")
	}
	if len(s.WidthsUM) < 1 || len(s.WidthsUM) > 32 {
		return fmt.Errorf("expected 1–32 widths")
	}
	if s.MaxTrials != 3*len(s.WidthsUM) || s.MaxTrials > b.MaxTrials {
		return fmt.Errorf("each width requires 3 corners within max_trials budget")
	}
	if s.MaxTrials*w.Points > 100000 {
		return fmt.Errorf("result point budget exceeds 100000")
	}
	if !within(s.ArmLengthUM, 1, 10000) || !within(s.WidthErrorNM, 0.01, 100) {
		return fmt.Errorf("invalid arm length or width error")
	}
	for i, v := range s.WidthsUM {
		if !within(v, 0.1, 20) || v-s.WidthErrorNM/1000 <= 0 {
			return fmt.Errorf("invalid width")
		}
		for _, prior := range s.WidthsUM[:i] {
			if near(v, prior) {
				return fmt.Errorf("duplicate width")
			}
		}
	}
	if !within(s.Goals.NominalERDB, 0, 100) || !within(s.Goals.MaxDeltaERDB, 0, 100) || !within(s.Goals.MaxILDB, 0, 100) {
		return fmt.Errorf("invalid metric goals")
	}
	if len(s.Assumptions) > 50 {
		return fmt.Errorf("too many assumptions")
	}
	for _, a := range s.Assumptions {
		if len(a) > 2000 {
			return fmt.Errorf("assumption too long")
		}
	}
	return nil
}

// ValidateResult checks data integrity, not whether a physical model is correct.
// Scientific validation stays demo_only or needs_review in this foundation.
func ValidateResult(result Result, s Spec) error {
	if s.Version == "2.0" {
		return ValidateResultV2(result, s)
	}
	if result.SchemaVersion != "" || result.CandidateResults != nil || result.SMatrix != nil || result.ModeTable != nil || result.ThermalSummary != nil || result.CircuitSummary != nil || result.ProducedArtifacts != nil || result.Diagnosis != nil {
		return fmt.Errorf("v2 fields on v1 result")
	}
	if s.ExecutionMode == "demo" && s.FidelityTier == "L1_fast_physics" {
		if result.Provenance != "l1-fdms-tmm" || result.ValidationStatus != "needs_review" || result.SolverAdapter != "l1-fdms-tmm" {
			return fmt.Errorf("open numerical L1 requires explicit review provenance")
		}
	} else if s.ExecutionMode == "demo" {
		if (result.Provenance != "analytic-demo" && !(result.Provenance == "compact-physics-l0" && s.FidelityTier == "L0_analytic" && result.SolverAdapter == "compact_mzi_v1")) || result.ValidationStatus != "demo_only" {
			return fmt.Errorf("demo results must be labelled analytic-demo/demo_only")
		}
	} else if result.Provenance != "lumerical" || result.ValidationStatus != "needs_review" {
		return fmt.Errorf("real solver results require lumerical/needs_review provenance")
	}
	if result.FidelityTier != effectiveTier(s) || result.EstimatedUnitCost != tierCost(effectiveTier(s)) {
		return fmt.Errorf("result fidelity/cost mismatch")
	}
	if len(result.Summary) > 12000 {
		return fmt.Errorf("summary too long")
	}
	if len(result.Metrics) != len(s.WidthsUM) || len(result.Spectra) != 3*len(s.WidthsUM) {
		return fmt.Errorf("incomplete metrics or corner spectra")
	}
	for _, width := range s.WidthsUM {
		var metric *Metric
		for i := range result.Metrics {
			if near(result.Metrics[i].WidthUM, width) {
				if metric != nil {
					return fmt.Errorf("duplicate metric width")
				}
				metric = &result.Metrics[i]
			}
		}
		if metric == nil {
			return fmt.Errorf("missing width metric")
		}
		corners := map[int]*Spectrum{}
		for i := range result.Spectra {
			sp := &result.Spectra[i]
			if !near(sp.WidthUM, width) {
				continue
			}
			corner := 99
			if near(sp.CornerNM, 0) {
				corner = 0
			} else if near(sp.CornerNM, -s.WidthErrorNM) {
				corner = -1
			} else if near(sp.CornerNM, s.WidthErrorNM) {
				corner = 1
			}
			if corner == 99 || corners[corner] != nil {
				return fmt.Errorf("invalid or duplicate corner")
			}
			corners[corner] = sp
			if len(sp.Points) != s.WavelengthNM.Points {
				return fmt.Errorf("wrong number of wavelength points")
			}
			for j, p := range sp.Points {
				want := s.WavelengthNM.Start + (s.WavelengthNM.Stop-s.WavelengthNM.Start)*float64(j)/float64(s.WavelengthNM.Points-1)
				if !near(p.WavelengthNM, want) || !within(p.P3, 1e-300, 1e6) || !within(p.P4, 1e-300, 1e6) {
					return fmt.Errorf("invalid wavelength or passive normalized power")
				}
				if !near(p.ERDB, 10*math.Log10(p.P3/p.P4)) || !near(p.ILDB, -10*math.Log10(p.P3)) {
					return fmt.Errorf("ER/IL inconsistent with raw powers")
				}
			}
		}
		if len(corners) != 3 {
			return fmt.Errorf("missing required corner")
		}
		erMin, ilMax, delta := math.Inf(1), math.Inf(-1), 0.0
		for i, p := range corners[0].Points {
			erMin = math.Min(erMin, p.ERDB)
			ilMax = math.Max(ilMax, p.ILDB)
			delta = math.Max(delta, math.Abs(corners[-1].Points[i].ERDB-p.ERDB))
			delta = math.Max(delta, math.Abs(corners[1].Points[i].ERDB-p.ERDB))
		}
		passes := erMin >= s.Goals.NominalERDB && ilMax <= s.Goals.MaxILDB && delta <= s.Goals.MaxDeltaERDB
		if !near(metric.ERMinDB, erMin) || !near(metric.ILMaxDB, ilMax) || !near(metric.ERChangeMaxDB, delta) || numericPasses(*metric) != passes {
			return fmt.Errorf("summary metric is inconsistent with paired raw spectra")
		}
	}
	return nil
}

func numericPasses(metric Metric) bool {
	if metric.NumericPasses != nil {
		return *metric.NumericPasses
	}
	return metric.Passes
}
