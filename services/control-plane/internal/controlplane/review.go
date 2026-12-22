package controlplane

import (
	"net/http"
	"reflect"
	"time"
)

// A parent is selected only while creating a fresh run. Existing runs have no
// reparent endpoint; walking the lineage additionally rejects corrupted cycles
// or cross-project ancestors rather than extending an invalid experiment tree.
func validateRunParent(s *State, run Run) error {
	seen := map[string]bool{run.ID: true}
	for id := run.ParentRunID; id != ""; {
		if seen[id] {
			return httpError{400, "invalid_parent", "Run lineage must not contain a cycle"}
		}
		seen[id] = true
		parent, ok := s.Runs[id]
		if !ok || parent.ProjectID != run.ProjectID {
			return httpError{400, "invalid_parent", "Parent run and its ancestors must exist in the same project"}
		}
		id = parent.ParentRunID
	}
	return nil
}

func (a *API) approveRun(w http.ResponseWriter, r *http.Request) {
	var in struct {
		Spec *Spec `json:"spec"`
	}
	if !decode(w, r, &in, 1<<20) {
		return
	}
	var out Run
	err := a.Store.Update(func(s *State) error {
		run, ok := s.Runs[r.PathValue("id")]
		if !ok {
			return notFound()
		}
		// The same transaction protects approval, edits and queue visibility.
		// Replays, running jobs and concurrent cancellation cannot requeue work.
		if !run.RequireReview || run.Status != "awaiting_review" {
			return conflict("Only a run awaiting user review can be approved")
		}
		if run.Spec == nil {
			return conflict("The run has no validated plan to review")
		}
		previous := *run.Spec
		approved := previous
		if in.Spec != nil {
			approved = *in.Spec
		}
		if approved.ExecutionMode != run.ExecutionMode || approved.SourceAssetID != run.SourceAssetID {
			return httpError{400, "immutable_policy", "Review cannot change the authorized execution mode or source asset"}
		}
		if run.ParentRunID != "" && run.LineageMaxTrials > 0 {
			parent := s.Runs[run.ParentRunID]
			if parent.Spec == nil || !sameFrozen(approved, *parent.Spec) {
				return httpError{400, "frozen_conditions", "Review cannot alter frozen lineage conditions"}
			}
		}
		if err := ValidateSpec(approved, run.Budget); err != nil {
			return httpError{400, "invalid_spec", err.Error()}
		}
		// Ownership is checked again at the transition that authorizes execution.
		if run.SourceAssetID != "" {
			asset, ok := s.Assets[run.SourceAssetID]
			if !ok || asset.ProjectID != run.ProjectID || (run.ExecutionMode == "lumerical" && asset.Kind != "fsp") {
				return httpError{400, "invalid_source", "The authorized source asset is unavailable or invalid"}
			}
		} else if run.ExecutionMode == "lumerical" {
			return httpError{400, "source_required", "Native execution requires an authorized .fsp source asset"}
		}
		run.Spec = &approved
		run.Status = "queued"
		run.UpdatedAt = time.Now().UTC()
		s.Runs[run.ID] = run
		addEvent(s, run.ID, "approved", "User reviewed and approved the validated experiment plan", map[string]any{
			"actor_kind":  "api_user",
			"edited":      !reflect.DeepEqual(previous, approved),
			"before_spec": previous,
			"after_spec":  approved,
		})
		addEvent(s, run.ID, "queued", "Approved plan queued for a compatible worker", nil)
		out = run
		return nil
	})
	if err != nil {
		handleError(w, err)
		return
	}
	writeJSON(w, http.StatusOK, out)
}
