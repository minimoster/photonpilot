package controlplane

import (
	"encoding/json"
	"net/http/httptest"
	"reflect"
	"sync"
	"testing"
	"time"
)

func (f *fixture) reviewedRun(parent, source, mode string) Run {
	f.t.Helper()
	payload := map[string]any{
		"title": "Review this experiment", "request": "Compare widths", "workflow": "improve",
		"runtime": "demo", "execution_mode": mode, "budget": Budget{MaxTrials: 3, TimeoutSeconds: 300},
		"require_review": true, "parent_run_id": parent, "source_asset_id": source,
	}
	code, body := f.do("POST", "/api/projects/"+f.project.ID+"/runs", payload, testUserToken)
	if code != 202 {
		f.t.Fatalf("create reviewed run: %d %s", code, body)
	}
	var run Run
	if err := json.Unmarshal(body, &run); err != nil {
		f.t.Fatal(err)
	}
	deadline := time.Now().Add(3 * time.Second)
	for time.Now().Before(deadline) {
		code, body = f.do("GET", "/api/runs/"+run.ID, nil, testUserToken)
		if code != 200 {
			f.t.Fatalf("get reviewed run: %d %s", code, body)
		}
		if err := json.Unmarshal(body, &run); err != nil {
			f.t.Fatal(err)
		}
		if run.Status != "planning" {
			if run.Status != "awaiting_review" || !run.RequireReview || run.Spec == nil {
				f.t.Fatalf("expected stored review plan: %+v", run)
			}
			return run
		}
		time.Sleep(5 * time.Millisecond)
	}
	f.t.Fatal("review plan timed out")
	return run
}

func eventCount(events []Event, kind string) int {
	n := 0
	for _, event := range events {
		if event.Type == kind {
			n++
		}
	}
	return n
}

func TestReviewBlocksClaimUntilApproval(t *testing.T) {
	f := newFixture(t, nil)
	run := f.reviewedRun("", "", "demo")
	f.register("review-worker", "demo")
	if claimed, _ := f.claim("review-worker", "demo"); claimed != nil {
		t.Fatal("worker claimed an unapproved plan")
	}
	events, _, _ := f.api.Store.eventsAfter(run.ID, 0)
	if eventCount(events, "awaiting_review") != 1 || eventCount(events, "queued") != 0 {
		t.Fatalf("review plan was prematurely queued: %+v", events)
	}
	code, body := f.do("POST", "/api/runs/"+run.ID+"/approve", map[string]any{}, testWorkerToken)
	if code != 403 {
		t.Fatalf("worker credential approved a run: %d %s", code, body)
	}
	code, body = f.do("POST", "/api/runs/"+run.ID+"/approve", map[string]any{}, testUserToken)
	if code != 200 {
		t.Fatalf("approve: %d %s", code, body)
	}
	approved := f.api.Store.Snapshot().Runs[run.ID]
	if approved.Status != "queued" || !reflect.DeepEqual(run.Spec, approved.Spec) {
		t.Fatalf("approval changed the plan or failed to queue: %+v", approved)
	}
	claimed, _ := f.claim("review-worker", "demo")
	if claimed == nil || claimed.ID != run.ID {
		t.Fatal("approved run was not available to its worker")
	}
	code, _ = f.do("POST", "/api/runs/"+run.ID+"/approve", map[string]any{"spec": validSpec()}, testUserToken)
	if code != 409 {
		t.Fatal("a running run accepted a plan edit")
	}
	f.register("another-review-worker", "demo")
	if again, _ := f.claim("another-review-worker", "demo"); again != nil {
		t.Fatal("run dispatched more than once")
	}
	events, _, _ = f.api.Store.eventsAfter(run.ID, 0)
	if eventCount(events, "approved") != 1 || eventCount(events, "queued") != 1 {
		t.Fatalf("approval audit was not unique: %+v", events)
	}
}

func TestReviewEditsAreValidatedAndAudited(t *testing.T) {
	f := newFixture(t, nil)
	source := f.upload("source.fsp", "test project")
	other := f.upload("other.fsp", "another test project")
	run := f.reviewedRun("", source.ID, "lumerical")
	path := "/api/runs/" + run.ID + "/approve"
	for _, tc := range []struct {
		name   string
		mutate func(*Spec)
	}{
		{"over_budget", func(s *Spec) { s.WidthsUM = []float64{1.5, 1.7}; s.MaxTrials = 6 }},
		{"corner_count", func(s *Spec) { s.MaxTrials = 2 }},
		{"invalid_numeric_range", func(s *Spec) { s.WavelengthNM.Start = -1 }},
		{"duplicate_widths", func(s *Spec) { s.WidthsUM = []float64{1.5, 1.5}; s.MaxTrials = 6 }},
		{"mode_change", func(s *Spec) { s.ExecutionMode = "demo" }},
		{"source_change", func(s *Spec) { s.SourceAssetID = other.ID }},
		{"source_removal", func(s *Spec) { s.SourceAssetID = "" }},
	} {
		t.Run(tc.name, func(t *testing.T) {
			spec := *run.Spec
			tc.mutate(&spec)
			code, body := f.do("POST", path, map[string]any{"spec": spec}, testUserToken)
			if code != 400 {
				t.Fatalf("invalid review accepted: %d %s", code, body)
			}
			current := f.api.Store.Snapshot().Runs[run.ID]
			if current.Status != "awaiting_review" || !reflect.DeepEqual(run.Spec, current.Spec) {
				t.Fatal("rejected review mutated the persisted plan")
			}
		})
	}
	code, _ := f.do("POST", path, map[string]any{"spec": run.Spec, "budget": Budget{MaxTrials: 96, TimeoutSeconds: 300}}, testUserToken)
	if code != 400 {
		t.Fatal("approval accepted a budget change")
	}
	edited := *run.Spec
	edited.WidthsUM = []float64{1.75}
	edited.Goals.NominalERDB = 35
	code, body := f.do("POST", path, map[string]any{"spec": edited}, testUserToken)
	if code != 200 {
		t.Fatalf("valid edited plan rejected: %d %s", code, body)
	}
	current := f.api.Store.Snapshot().Runs[run.ID]
	if current.Status != "queued" || !reflect.DeepEqual(&edited, current.Spec) || current.Budget != run.Budget || current.SourceAssetID != source.ID {
		t.Fatalf("edited plan did not preserve authorized policy: %+v", current)
	}
	events, _, _ := f.api.Store.eventsAfter(run.ID, 0)
	if eventCount(events, "approved") != 1 || eventCount(events, "queued") != 1 {
		t.Fatalf("invalid requests produced approval events: %+v", events)
	}
	for _, event := range events {
		if event.Type != "approved" {
			continue
		}
		data, err := json.Marshal(event.Data)
		if err != nil {
			t.Fatal(err)
		}
		var audit struct {
			ActorKind  string `json:"actor_kind"`
			Edited     bool   `json:"edited"`
			BeforeSpec Spec   `json:"before_spec"`
			AfterSpec  Spec   `json:"after_spec"`
		}
		if err := json.Unmarshal(data, &audit); err != nil {
			t.Fatal(err)
		}
		if audit.ActorKind != "api_user" || !audit.Edited || !reflect.DeepEqual(audit.BeforeSpec, *run.Spec) || !reflect.DeepEqual(audit.AfterSpec, edited) {
			t.Fatalf("incomplete audit record: %+v", audit)
		}
	}
	code, _ = f.do("POST", path, map[string]any{}, testUserToken)
	if code != 409 {
		t.Fatal("repeat approval requeued an existing job")
	}
	f.register("native-review-worker", "lumerical")
	claimed, _ := f.claim("native-review-worker", "lumerical")
	if claimed == nil || !reflect.DeepEqual(claimed.Spec, &edited) {
		t.Fatal("worker did not receive the approved edited spec")
	}
}

func TestParentRunMustBeExistingSameProjectLineage(t *testing.T) {
	f := newFixture(t, nil)
	parent := f.reviewedRun("", "", "demo")
	child := f.reviewedRun(parent.ID, "", "demo")
	grandchild := f.reviewedRun(child.ID, "", "demo")
	if child.ParentRunID != parent.ID || grandchild.ParentRunID != child.ID {
		t.Fatal("run lineage was not retained")
	}
	code, body := f.do("POST", "/api/projects", map[string]string{"name": "Other project"}, testUserToken)
	if code != 201 {
		t.Fatalf("other project: %d %s", code, body)
	}
	var other Project
	if err := json.Unmarshal(body, &other); err != nil {
		t.Fatal(err)
	}
	payload := map[string]any{
		"title": "Branch", "request": "Compare widths", "workflow": "improve", "runtime": "demo",
		"execution_mode": "demo", "budget": Budget{MaxTrials: 3, TimeoutSeconds: 300}, "require_review": true,
	}
	before := len(f.api.Store.Snapshot().Runs)
	for _, tc := range []struct{ project, parent string }{{f.project.ID, "run-missing"}, {other.ID, parent.ID}} {
		payload["parent_run_id"] = tc.parent
		code, body = f.do("POST", "/api/projects/"+tc.project+"/runs", payload, testUserToken)
		if code != 400 {
			t.Fatalf("invalid parent accepted: %d %s", code, body)
		}
	}
	code, _ = f.do("POST", "/api/runs/"+child.ID+"/approve", map[string]any{"parent_run_id": grandchild.ID}, testUserToken)
	if code != 400 {
		t.Fatal("approval allowed reparenting an existing run")
	}
	after := f.api.Store.Snapshot()
	if len(after.Runs) != before || after.Runs[child.ID].ParentRunID != parent.ID {
		t.Fatal("invalid lineage request changed stored state")
	}
	// Existing records are immutable through HTTP, but refuse to extend a
	// corrupted snapshot containing a cycle or a foreign ancestor as well.
	for _, parents := range []map[string]Run{
		{"a": {ID: "a", ProjectID: "p", ParentRunID: "b"}, "b": {ID: "b", ProjectID: "p", ParentRunID: "a"}},
		{"a": {ID: "a", ProjectID: "p", ParentRunID: "b"}, "b": {ID: "b", ProjectID: "foreign"}},
		{"a": {ID: "a", ProjectID: "p", ParentRunID: "new"}},
	} {
		state := emptyState()
		state.Runs = parents
		if err := validateRunParent(&state, Run{ID: "new", ProjectID: "p", ParentRunID: "a"}); err == nil {
			t.Fatal("accepted an invalid ancestor chain")
		}
	}
}

func TestConcurrentApprovalAndCancelCannotResurrectRun(t *testing.T) {
	f := newFixture(t, nil)
	f.register("cancel-review-worker", "demo")
	for iteration := 0; iteration < 12; iteration++ {
		run := f.reviewedRun("", "", "demo")
		start := make(chan struct{})
		results := make(chan int, 3)
		var wg sync.WaitGroup
		for _, action := range []string{"approve", "approve", "cancel"} {
			wg.Add(1)
			go func(action string) {
				defer wg.Done()
				<-start
				code, _ := f.do("POST", "/api/runs/"+run.ID+"/"+action, map[string]any{}, testUserToken)
				results <- code
			}(action)
		}
		close(start)
		wg.Wait()
		close(results)
		for code := range results {
			if code != 200 && code != 409 {
				t.Fatalf("unexpected racing transition response: %d", code)
			}
		}
		current := f.api.Store.Snapshot().Runs[run.ID]
		if current.Status != "cancelled" {
			t.Fatalf("approval crossed cancellation: %+v", current)
		}
		events, _, _ := f.api.Store.eventsAfter(run.ID, 0)
		approved := eventCount(events, "approved")
		if approved > 1 || eventCount(events, "queued") != approved || eventCount(events, "cancelled") != 1 {
			t.Fatalf("racing requests duplicated dispatch: %+v", events)
		}
		if claimed, _ := f.claim("cancel-review-worker", "demo"); claimed != nil {
			t.Fatal("cancelled approval left claimable work")
		}
		code, _ := f.do("POST", "/api/runs/"+run.ID+"/approve", map[string]any{}, testUserToken)
		if code != 409 {
			t.Fatal("cancelled run was approved after the race")
		}
	}
}

func TestAwaitingReviewAndLineageSurviveRestart(t *testing.T) {
	f := newFixture(t, nil)
	parent := f.reviewedRun("", "", "demo")
	run := f.reviewedRun(parent.ID, "", "demo")
	if parent.ParentEvidence != nil || run.ParentEvidence == nil || run.ParentEvidence.RunID != parent.ID ||
		run.ParentEvidence.Status != "awaiting_review" || run.ParentEvidence.Result != nil {
		t.Fatal("unexpected evidence for root or pending parent")
	}
	if code, _ := f.do("POST", "/api/runs/"+parent.ID+"/cancel", nil, testUserToken); code != 200 {
		t.Fatal("could not cancel parent after derivation")
	}
	beforeEvents, _, _ := f.api.Store.eventsAfter(run.ID, 0)
	cfg := f.api.Config
	f.server.Close()
	f.api.Close()
	recovered, err := New(cfg)
	if err != nil {
		t.Fatal(err)
	}
	server := httptest.NewServer(recovered.Handler())
	t.Cleanup(func() { server.Close(); recovered.Close() })
	f.api, f.server = recovered, server
	persisted := recovered.Store.Snapshot().Runs[run.ID]
	if !reflect.DeepEqual(persisted, run) {
		t.Fatalf("restart changed the review run: before=%+v after=%+v", run, persisted)
	}
	events, _, _ := f.api.Store.eventsAfter(run.ID, 0)
	beforeJSON, err := json.Marshal(beforeEvents)
	if err != nil {
		t.Fatal(err)
	}
	afterJSON, err := json.Marshal(events)
	if err != nil {
		t.Fatal(err)
	}
	// Data is held as typed values before persistence and generic JSON after
	// reload; compare JSON values independently of Go types and object order.
	var beforeValue, afterValue any
	if err := json.Unmarshal(beforeJSON, &beforeValue); err != nil {
		t.Fatal(err)
	}
	if err := json.Unmarshal(afterJSON, &afterValue); err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(afterValue, beforeValue) {
		t.Fatal("restart changed review audit history")
	}
	f.register("recovered-review-worker", "demo")
	if claimed, _ := f.claim("recovered-review-worker", "demo"); claimed != nil {
		t.Fatal("restart bypassed required review")
	}
	code, body := f.do("POST", "/api/runs/"+run.ID+"/approve", map[string]any{}, testUserToken)
	if code != 200 {
		t.Fatalf("persisted review cannot be approved: %d %s", code, body)
	}
	claimed, _ := f.claim("recovered-review-worker", "demo")
	if claimed == nil || claimed.ID != run.ID || claimed.ParentRunID != parent.ID || !claimed.RequireReview {
		t.Fatalf("recovered approved run lost lineage or review policy: %+v", claimed)
	}
	if recovered.Store.Snapshot().Runs[parent.ID].Status != "cancelled" {
		t.Fatal("approving a child changed its parent's cancelled state")
	}
}

func TestReviewOmissionKeepsLegacyQueueBehavior(t *testing.T) {
	f := newFixture(t, nil)
	run := f.run("", "demo")
	if run.RequireReview || run.ParentRunID != "" || run.Status != "queued" {
		t.Fatalf("legacy create changed behavior: %+v", run)
	}
	code, _ := f.do("POST", "/api/runs/"+run.ID+"/approve", map[string]any{}, testUserToken)
	if code != 409 {
		t.Fatal("approval accepted a legacy run without review")
	}
}
