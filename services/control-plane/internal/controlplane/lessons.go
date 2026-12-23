package controlplane

import (
	"fmt"
	"math"
	"net/http"
	"reflect"
	"sort"
)

type Lesson struct {
	SourceRunID string `json:"source_run_id"`
	SHA256      string `json:"artifact_sha256"`
	Template    string `json:"device_template"`
	Tier        string `json:"fidelity_tier"`
	GateID      string `json:"gate_id"`
	Status      string `json:"status"`
}

func saveLessons(st *State, run Run) {
	r := run.Result
	if r == nil || r.Evidence == nil || run.Spec == nil {
		return
	}
	if st.Lessons == nil {
		st.Lessons = map[string]Lesson{}
	}
	tier := run.Spec.FidelityTier
	if tier == "" {
		tier = r.FidelityTier
	}
	if tier == "" {
		tier = "L0_analytic"
		if run.ExecutionMode == "lumerical" {
			tier = "L2_high_fidelity_lumerical"
		}
	}
	for _, g := range r.Evidence.Gates {
		if g.Status == "pass" || g.Status == "fail" {
			// Supersede only a directly comparable experiment, never another device/project.
			key := run.ParentRunID + ":" + g.ID
			if old, ok := st.Lessons[key]; ok {
				prior := st.Runs[old.SourceRunID]
				if prior.Spec != nil && sameFrozen(*run.Spec, *prior.Spec) && reflect.DeepEqual(run.Spec.Candidates, prior.Spec.Candidates) && sameWidths(run.Spec.WidthsUM, prior.Spec.WidthsUM) {
					old.Status = "superseded"
					st.Lessons[key] = old
				}
			}
		}
		if g.Status == "fail" || g.Status == "needs_review" {
			st.Lessons[run.ID+":"+g.ID] = Lesson{run.ID, r.Evidence.SHA256, run.Spec.Template, tier, g.ID, "active"}
		}
	}
}
func sameWidths(a, b []float64) bool {
	if len(a) != len(b) {
		return false
	}
	for i := range a {
		if a[i] != b[i] {
			return false
		}
	}
	return true
}
func sameFrozen(a, b Spec) bool {
	if a.Version == "2.0" {
		a.Candidates, b.Candidates = nil, nil
		a.MaxTrials, b.MaxTrials = 0, 0
		a.Assumptions, b.Assumptions = nil, nil
		return reflect.DeepEqual(a, b)
	}
	return a.Version == b.Version && a.Template == b.Template && a.WavelengthNM == b.WavelengthNM && a.ArmLengthUM == b.ArmLengthUM && a.WidthErrorNM == b.WidthErrorNM && a.InputMode == b.InputMode && a.Metric == b.Metric && a.DrivePolicy == b.DrivePolicy && a.Goals == b.Goals && a.SourceAssetID == b.SourceAssetID && a.ExecutionMode == b.ExecutionMode && a.FidelityTier == b.FidelityTier
}
func treeRoot(s *State, r Run) Run {
	for r.ParentRunID != "" {
		r = s.Runs[r.ParentRunID]
	}
	return r
}
func reserveLineage(s *State, r *Run, requested int) error {
	if requested < 0 || requested > 10000 {
		return httpError{400, "invalid_lineage_budget", "lineage_max_trials must be 0–10000"}
	}
	if r.ParentRunID == "" {
		if requested > 0 && requested < r.Budget.MaxTrials {
			return httpError{400, "invalid_lineage_budget", "Root reservation exceeds lineage budget"}
		}
		r.LineageMaxTrials = requested
		return nil
	}
	root := treeRoot(s, s.Runs[r.ParentRunID])
	if requested != 0 && requested != root.LineageMaxTrials {
		return httpError{400, "immutable_lineage_budget", "Only the root can authorize the lineage budget"}
	}
	if root.LineageMaxTrials == 0 {
		return nil
	}
	parent := s.Runs[r.ParentRunID]
	if parent.Spec == nil || r.SourceAssetID != parent.SourceAssetID || r.ExecutionMode != parent.ExecutionMode {
		return httpError{400, "frozen_conditions", "Budgeted descendants require a parent spec, the same execution mode and the same source"}
	}
	sum := r.Budget.MaxTrials
	for _, existing := range s.Runs {
		if existing.ProjectID != r.ProjectID {
			continue
		}
		if err := validateRunParent(s, existing); err != nil {
			continue
		}
		if treeRoot(s, existing).ID == root.ID {
			sum += existing.Budget.MaxTrials
		}
	}
	if sum > root.LineageMaxTrials {
		return httpError{409, "lineage_budget_exhausted", "Reservations exceed the root lineage budget"}
	}
	r.LineageMaxTrials = root.LineageMaxTrials
	r.RequireReview = true
	return nil
}

type OptimizerRow struct {
	Width  float64  `json:"width_um"`
	Score  *float64 `json:"score"`
	Status string   `json:"physics_status"`
}

func (a *API) inspectLineage(w http.ResponseWriter, r *http.Request) {
	if a.Config.HarnessToken == "" || !constantEqual(r.Header.Get("Authorization"), "Bearer "+a.Config.HarnessToken) {
		writeError(w, 401, "unauthorized", "Harness authentication required")
		return
	}
	st := a.Store.Snapshot()
	current, ok := st.Runs[r.PathValue("plan")]
	if !ok || current.Status != "planning" || current.ProjectID != r.PathValue("project") || current.ParentRunID == "" || validateRunParent(&st, current) != nil {
		handleError(w, notFound())
		return
	}
	wanted := r.PathValue("run")
	rows := []OptimizerRow{}
	lessons := []Lesson{}
	ids := map[string]bool{}
	var target Run
	for id := current.ParentRunID; id != ""; id = st.Runs[id].ParentRunID {
		x := st.Runs[id]
		ids[id] = true
		if x.ID == wanted {
			target = x
		}
		if x.Result == nil || x.Status != "completed" || x.Spec == nil {
			continue
		}
		base := st.Runs[current.ParentRunID]
		if base.Spec == nil || !sameFrozen(*base.Spec, *x.Spec) {
			continue
		}
		for _, m := range x.Result.Metrics {
			if len(rows) >= 96 {
				break
			}
			status := x.Result.PhysicsStatus
			if m.PhysicsOK != nil {
				if *m.PhysicsOK {
					status = "screened"
				} else {
					status = "physically_invalid"
				}
			}
			if status == "" || (x.Result.Provenance == "lumerical" || x.Result.Provenance == "l1-fdms-tmm") {
				if status != "physically_invalid" {
					status = "needs_review"
				}
			}
			var score *float64
			if status == "screened" {
				v := m.ERMinDB - m.ERChangeMaxDB - 6*m.ILMaxDB
				score = &v
			}
			rows = append(rows, OptimizerRow{m.WidthUM, score, status})
		}
	}
	if target.ID == "" {
		handleError(w, notFound())
		return
	}
	for _, l := range st.Lessons {
		if ids[l.SourceRunID] {
			lessons = append(lessons, l)
		}
	}
	sort.Slice(lessons, func(i, j int) bool {
		return lessons[i].SourceRunID+lessons[i].GateID < lessons[j].SourceRunID+lessons[j].GateID
	})
	if len(lessons) > 64 {
		lessons = lessons[:64]
	}
	out := map[string]any{"run_id": target.ID, "parent_run_id": target.ParentRunID, "status": target.Status, "history": rows, "lessons": lessons}
	if target.Spec != nil {
		x := *target.Spec
		x.Assumptions = nil
		out["spec"] = x
	}
	if target.Result != nil {
		z := target.Result
		if z.SchemaVersion == "2.0" {
			out["candidate_results"] = z.CandidateResults[:min(32, len(z.CandidateResults))]
			out["physics_status"] = z.PhysicsStatus
			out["evidence_bundle"] = z.Evidence
			writeJSON(w, 200, out)
			return
		}
		out["metrics"] = z.Metrics
		out["physics_status"] = z.PhysicsStatus
		out["evidence_bundle"] = z.Evidence
		// Derive the worst paired wavelength from raw spectra instead of forwarding them.
		worst := 0.
		wavelength := 0.
		bases := map[float64][]Point{}
		for _, sp := range z.Spectra {
			if sp.CornerNM == 0 {
				bases[sp.WidthUM] = sp.Points
			}
		}
		for _, sp := range z.Spectra {
			if sp.CornerNM == 0 {
				continue
			}
			base := bases[sp.WidthUM]
			for j, p := range sp.Points {
				if j < len(base) && math.Abs(p.ERDB-base[j].ERDB) > worst {
					worst = math.Abs(p.ERDB - base[j].ERDB)
					wavelength = p.WavelengthNM
				}
			}
		}
		parent := st.Runs[target.ParentRunID]
		diffs := []map[string]float64{}
		if parent.Result != nil && parent.Spec != nil && target.Spec != nil && sameFrozen(*parent.Spec, *target.Spec) {
			for _, m := range z.Metrics {
				for _, prior := range parent.Result.Metrics {
					if near(m.WidthUM, prior.WidthUM) {
						diffs = append(diffs, map[string]float64{"width_um": m.WidthUM, "delta_er_min_db": m.ERMinDB - prior.ERMinDB, "delta_il_max_db": m.ILMaxDB - prior.ILMaxDB, "delta_er_change_max_db": m.ERChangeMaxDB - prior.ERChangeMaxDB})
					}
				}
			}
		}
		out["diagnostics"] = map[string]any{"worst_paired_er_change_db": worst, "worst_paired_wavelength_nm": wavelength, "parent_metric_differences": diffs, "parent_frozen_conditions_changed": parent.Spec != nil && target.Spec != nil && !sameFrozen(*target.Spec, *parent.Spec), "reference": fmt.Sprint(target.ID)}
	}
	writeJSON(w, 200, out)
}
