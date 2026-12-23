package controlplane

import (
	"crypto/sha256"
	"encoding/json"
	"fmt"
	"math"
	"slices"
	"sort"
)

type PhysicsGate struct {
	ID        string   `json:"gate_id"`
	Status    string   `json:"status"`
	Measured  *float64 `json:"measured"`
	Threshold *float64 `json:"threshold"`
	Message   string   `json:"message"`
}
type PhysicsClaim struct {
	Metric  string   `json:"metric"`
	GateIDs []string `json:"gate_ids"`
}
type PhysicsEvidence struct {
	Version string         `json:"rubric_version"`
	Claims  []PhysicsClaim `json:"claims"`
	Gates   []PhysicsGate  `json:"gates"`
	SHA256  string         `json:"artifact_sha256"`
	Verdict string         `json:"verdict"`
}
type NativeSpectrum struct {
	Width  float64   `json:"width_um"`
	Corner float64   `json:"corner_nm"`
	Wave3  []float64 `json:"p3_wavelength_nm"`
	Wave4  []float64 `json:"p4_wavelength_nm"`
	P3     []float64 `json:"p3"`
	P4     []float64 `json:"p4"`
}
type HeldoutSpectrum struct {
	Width  float64 `json:"width_um"`
	Upper  float64 `json:"upper_offset_nm"`
	Lower  float64 `json:"lower_offset_nm"`
	Points []Point `json:"points"`
}
type PhysicsTelemetry struct {
	Residual *float64 `json:"residual"`
	Diverged *bool    `json:"diverged"`
	Status   string   `json:"status"`
}

func ref(v float64) *float64 { return &v }
func reviewPhysics(result *Result, s Spec, sourceSHA string) error {
	if s.Version == "2.0" {
		return reviewPhysicsV2(result, s, sourceSHA)
	}
	gates := []PhysicsGate{}
	add := func(id, status string, measured, limit *float64, msg string) {
		gates = append(gates, PhysicsGate{id, status, measured, limit, msg})
	}
	n := 0
	total := 0.
	good := true
	count := func(ps []Point) {
		for _, p := range ps {
			n++
			total = math.Max(total, p.P3+p.P4)
			good = good && finite(p.P3) && finite(p.P4) && p.P3 >= 0 && p.P4 >= 0
		}
	}
	nominal := map[float64][]Point{}
	keys := map[[2]float64][]Point{}
	for _, sp := range result.Spectra {
		count(sp.Points)
		keys[[2]float64{sp.WidthUM, sp.CornerNM}] = sp.Points
		if sp.CornerNM == 0 {
			nominal[sp.WidthUM] = sp.Points
		}
	}
	for _, sp := range result.Heldout {
		count(sp.Points)
	}
	status := "pass"
	if !good || n == 0 || total > 1.001 {
		status = "fail"
	}
	measured := ref(total)
	if !good || n == 0 || !finite(total) {
		measured = nil
	}
	add("energy_conservation", status, measured, ref(1.001), "Maximum normalized P3 + P4")
	status = "skipped"
	var pmax *float64
	if result.TE1Leakage != nil {
		status = "pass"
		m := 0.
		valid := true
		for _, v := range result.TE1Leakage {
			m = math.Max(m, v)
			if !within(v, 0, 1) {
				valid = false
				status = "fail"
			}
		}
		if len(result.TE1Leakage) != n || m > .01 {
			status = "fail"
		}
		if valid && len(result.TE1Leakage) == n && n > 0 {
			pmax = ref(m)
		}
	}
	add("higher_order_mode_leakage", status, pmax, ref(.01), "Maximum TE1 leakage")
	real := result.Provenance == "lumerical" || result.Provenance == "l1-fdms-tmm"
	status = "skipped"
	pmax = nil
	if t := result.Telemetry; t != nil {
		status = "fail"
		pmax = t.Residual
		if t.Residual != nil && within(*t.Residual, 0, 1e-6) && t.Diverged != nil && !*t.Diverged && t.Status == "converged" {
			status = "pass"
		}
	} else if real {
		status = "needs_review"
	}
	add("solver_convergence", status, pmax, ref(1e-6), "Residual and termination status")
	status = "pass"
	if result.Extrapolated {
		status = "fail"
	} else if result.Native == nil && real {
		status = "needs_review"
	} else if result.Native != nil {
		if len(result.Native) != len(keys) {
			status = "fail"
		}
		axisOK := func(x, y []float64) bool {
			if len(x) != len(y) || len(x) < 2 || len(x) > 20001 || x[0] > s.WavelengthNM.Start+1e-6 || x[len(x)-1] < s.WavelengthNM.Stop-1e-6 {
				return false
			}
			for i, v := range x {
				if !finite(v) || !within(y[i], 0, 1e6) || (i > 0 && x[i-1] >= v) {
					return false
				}
			}
			return true
		}
		sample := func(x, y []float64, w float64) float64 {
			i := sort.SearchFloat64s(x, w)
			if i == 0 {
				return y[0]
			}
			if i == len(x) {
				return y[len(y)-1]
			}
			return y[i-1] + (y[i]-y[i-1])*(w-x[i-1])/(x[i]-x[i-1])
		}
		for _, a := range result.Native {
			key := [2]float64{a.Width, a.Corner}
			points, found := keys[key]
			if !found || !axisOK(a.Wave3, a.P3) || !axisOK(a.Wave4, a.P4) {
				status = "fail"
			} else {
				for _, p := range points {
					if math.Abs(sample(a.Wave3, a.P3, p.WavelengthNM)-p.P3) > 1e-8 || math.Abs(sample(a.Wave4, a.P4, p.WavelengthNM)-p.P4) > 1e-8 {
						status = "fail"
						break
					}
				}
			}
			delete(keys, key)
		}
	}
	add("spectral_contract_integrity", status, nil, nil, "Fixed-drive grid and native coverage; arithmetic independently checked")
	status = "skipped"
	pmax = nil
	if len(result.Heldout) > 0 {
		status = "pass"
		worst := 0.
		seen := map[[2]float64]bool{}
		for _, h := range result.Heldout {
			k := [2]float64{h.Width, h.Upper}
			p, ok := nominal[h.Width]
			if !ok || seen[k] || math.Abs(math.Abs(h.Upper)-s.WidthErrorNM/2) > 1e-8 || math.Abs(h.Upper+h.Lower) > 1e-8 || len(p) != len(h.Points) {
				status = "fail"
				continue
			}
			// Opposite signed variants must be unique even for near-equal float offsets.
			k[1] = math.Copysign(1, h.Upper)
			if seen[k] {
				status = "fail"
				continue
			}
			seen[k] = true
			for j, q := range h.Points {
				if math.Abs(p[j].WavelengthNM-q.WavelengthNM) > 1e-8 || !within(q.P3, 1e-300, 1e6) || !within(q.P4, 1e-300, 1e6) {
					status = "fail"
					continue
				}
				worst = math.Max(worst, math.Abs(10*math.Log10(q.P3/q.P4)-p[j].ERDB))
			}
		}
		if len(seen) != 2*len(nominal) || worst > s.Goals.MaxDeltaERDB {
			status = "fail"
		}
		pmax = ref(worst)
	}
	add("heldout_corner_check", status, pmax, ref(s.Goals.MaxDeltaERDB), "Matched-wavelength ER change on opposite-arm corners")
	verdict, phys := "supported", "screened"
	if real {
		verdict, phys = "inconclusive", "needs_review"
	}
	ids := make([]string, 0, len(gates))
	for _, g := range gates {
		ids = append(ids, g.ID)
		if g.Status == "needs_review" && verdict != "rejected" {
			verdict, phys = "inconclusive", "needs_review"
		}
		if g.Status == "fail" {
			verdict, phys = "rejected", "physically_invalid"
		}
	}
	if supplied := result.Evidence; supplied != nil {
		if supplied.Version != "mzi-gates-v1" || supplied.Verdict != verdict || result.PhysicsStatus != phys || len(supplied.Gates) != len(gates) {
			return fmt.Errorf("physics verdict disagrees with independently checked evidence")
		}
		for i, g := range supplied.Gates {
			if g.ID != gates[i].ID || g.Status != gates[i].Status {
				return fmt.Errorf("physics gate %s disagrees with independently checked evidence", g.ID)
			}
		}
	}
	result.PhysicsStatus = phys
	for i := range result.Metrics {
		m := &result.Metrics[i]
		numeric := m.Passes
		if m.NumericPasses != nil {
			numeric = *m.NumericPasses
		}
		m.NumericPasses = &numeric
		failed := []string{}
		if len(s.WidthsUM) == 1 {
			for _, g := range gates {
				if g.Status == "fail" {
					failed = append(failed, g.ID)
				}
			}
		} else {
			local := Result{Provenance: result.Provenance, ValidationStatus: result.ValidationStatus, Metrics: []Metric{*m}, Telemetry: result.Telemetry, Extrapolated: result.Extrapolated}
			local.Metrics[0].PhysicsOK = nil
			local.Metrics[0].FailedGates = nil
			off := 0
			validLeaks := result.TE1Leakage != nil && len(result.TE1Leakage) == n
			if validLeaks {
				local.TE1Leakage = []float64{}
			}
			for _, p := range result.Spectra {
				end := off + len(p.Points)
				if p.WidthUM == m.WidthUM {
					local.Spectra = append(local.Spectra, p)
					if validLeaks {
						local.TE1Leakage = append(local.TE1Leakage, result.TE1Leakage[off:end]...)
					}
				}
				off = end
			}
			for _, p := range result.Heldout {
				end := off + len(p.Points)
				if p.Width == m.WidthUM {
					local.Heldout = append(local.Heldout, p)
					if validLeaks {
						local.TE1Leakage = append(local.TE1Leakage, result.TE1Leakage[off:end]...)
					}
				}
				off = end
			}
			if result.Native != nil {
				local.Native = []NativeSpectrum{}
				for _, p := range result.Native {
					if p.Width == m.WidthUM {
						local.Native = append(local.Native, p)
					}
				}
			}
			localSpec := s
			localSpec.WidthsUM = []float64{m.WidthUM}
			localSpec.MaxTrials = 3
			if err := reviewPhysics(&local, localSpec, sourceSHA); err != nil {
				return err
			}
			for _, g := range gates {
				if g.ID == "solver_convergence" || g.ID == "spectral_contract_integrity" {
					if g.Status == "fail" {
						failed = append(failed, g.ID)
					}
				} else if slices.Contains(local.Metrics[0].FailedGates, g.ID) || (g.ID == "higher_order_mode_leakage" && result.TE1Leakage != nil && !validLeaks) {
					failed = append(failed, g.ID)
				}
			}
		}
		ok := len(failed) == 0
		if result.Evidence != nil && (m.PhysicsOK == nil || *m.PhysicsOK != ok || !slices.Equal(m.FailedGates, failed)) {
			return fmt.Errorf("candidate physics verdict disagrees with evidence")
		}
		m.PhysicsOK = &ok
		m.FailedGates = failed
		m.Passes = numeric && ok
	}
	result.Evidence = nil
	artifact, err := json.Marshal(struct {
		Spec      Spec    `json:"spec"`
		SourceSHA string  `json:"source_sha256,omitempty"`
		Result    *Result `json:"result"`
	}{s, sourceSHA, result})
	if err != nil {
		return err
	}
	result.Evidence = &PhysicsEvidence{"mzi-gates-v1", []PhysicsClaim{{"mzi_numeric_screen", ids}}, gates, fmt.Sprintf("%x", sha256.Sum256(artifact)), verdict}
	return nil
}
