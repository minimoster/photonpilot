package controlplane

import (
	"strings"
	"testing"
)

func TestLineageBudgetAndScopedInspect(t *testing.T) {
	f := newFixture(t, nil)
	f.api.Config.HarnessToken = "test-harness-token-at-least-24"
	spec := validSpec()
	root := Run{ID: "root", ProjectID: f.project.ID, Spec: &spec, ExecutionMode: "demo", Status: "completed", Budget: Budget{MaxTrials: 3, TimeoutSeconds: 300}, LineageMaxTrials: 12}
	if err := f.api.Store.Update(func(s *State) error {
		s.Runs[root.ID] = root
		parent := root
		for _, id := range []string{"round-1", "round-2", "round-3"} {
			r := Run{ID: id, ProjectID: root.ProjectID, Spec: &spec, ExecutionMode: "demo", Status: "planning", Budget: Budget{MaxTrials: 3, TimeoutSeconds: 300}, ParentRunID: parent.ID}
			if e := reserveLineage(s, &r, 0); e != nil {
				return e
			}
			if !r.RequireReview {
				return httpError{500, "review_bypassed", "missing review"}
			}
			s.Runs[id] = r
			parent = r
		}
		s.Runs["foreign"] = Run{ID: "foreign", ProjectID: "other"}
		over := Run{ID: "round-4", ProjectID: root.ProjectID, ExecutionMode: "demo", Budget: Budget{MaxTrials: 3, TimeoutSeconds: 300}, ParentRunID: parent.ID}
		if reserveLineage(s, &over, 0) == nil {
			return httpError{500, "overbudget_accepted", "missing budget control"}
		}
		return nil
	}); err != nil {
		t.Fatal(err)
	}
	path := "/internal/projects/" + root.ProjectID + "/plans/round-3/runs/"
	code, body := f.do("GET", path+"root", nil, f.api.Config.HarnessToken)
	if code != 200 || !strings.Contains(string(body), "root") || strings.Contains(string(body), f.api.Config.HarnessToken) {
		t.Fatalf("%d %s", code, body)
	}
	if code, _ = f.do("GET", path+"foreign", nil, f.api.Config.HarnessToken); code != 404 {
		t.Fatalf("foreign status %d", code)
	}
	if code, _ = f.do("GET", path+"root", nil, testUserToken); code != 401 {
		t.Fatalf("unscoped status %d", code)
	}
}
func TestLessonsRetainRunProof(t *testing.T) {
	s := validSpec()
	r := validResult(s)
	r.TE1Leakage = make([]float64, s.MaxTrials*s.WavelengthNM.Points)
	r.TE1Leakage[0] = .02
	if err := reviewPhysics(&r, s, ""); err != nil {
		t.Fatal(err)
	}
	st := emptyState()
	saveLessons(&st, Run{ID: "evidence-run", Spec: &s, ExecutionMode: "demo", Result: &r})
	got := st.Lessons["evidence-run:higher_order_mode_leakage"]
	if got.SHA256 != r.Evidence.SHA256 || got.SourceRunID != "evidence-run" || got.Status != "active" {
		t.Fatal(got)
	}
}
