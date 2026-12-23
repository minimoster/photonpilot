package controlplane

import (
	"bytes"
	"encoding/json"
	"io"
	"mime/multipart"
	"net/http"
	"testing"
)

func universalSpec() Spec {
	return Spec{Version: "2.0", Template: "universal-lumerical-v2", Engine: "mode_fde", DevicePack: "strip_waveguide", ExecutionMode: "demo", MaxTrials: 1,
		ProjectSource: &ProjectSource{Mode: "parameterized_builder", BuilderID: "strip", StackID: "soi_220nm"},
		WavelengthNM:  Wavelength{1500, 1600, 3},
		Parameters:    []Parameter{{"width", "core", "x span", "nm", []float64{400, 600}}},
		Candidates:    []Candidate{{"a", map[string]float64{"width": 500}}},
		Corners:       []Corner{{"nominal", map[string]float64{}}},
		GoalsV2:       []GoalV2{{ID: "loss", Metric: "il_db", Comparator: "lte", Threshold: 1}, {ID: "index", Metric: "neff", Comparator: "gte", Threshold: 2}}}
}
func universalResult() Result {
	return Result{SchemaVersion: "2.0", Summary: "Synthetic fixture", Provenance: "analytic-demo", ValidationStatus: "demo_only",
		CandidateResults: []CandidateResult{{CandidateID: "a", CornerID: "nominal", MetricsMap: map[string]float64{"il_db": 1, "neff": 2.4}, GoalVerdicts: map[string]bool{"loss": true, "index": true}, NumericPasses: true}},
		SMatrix:          []SMatrixSample{{"a", "nominal", 1550, "in", map[string][]float64{"out": {0, .8}, "in": {.6, 0}}}}}
}
func TestLegacyEvidenceParity(t *testing.T) {
	s := validSpec()
	r := validResult(s)
	if err := reviewPhysics(&r, s, ""); err != nil {
		t.Fatal(err)
	}
	// Computed independently from 1d42c18.
	if r.Evidence.SHA256 != "6f19d39add56f6727052577b54195a072ec545db8f4af167b1b485bd68d89c77" {
		t.Fatal(r.Evidence)
	}
}
func TestUniversalPlan(t *testing.T) {
	b := Budget{MaxTrials: 3}
	for _, engine := range engines {
		s := universalSpec()
		s.Engine = engine
		if engine == "heat" {
			s.WavelengthNM = Wavelength{}
		}
		if err := ValidateSpec(s, b); err != nil {
			t.Fatal(err)
		}
		wire, err := json.Marshal(s)
		if err != nil || bytes.Contains(wire, []byte("widths_um")) || engine == "heat" && bytes.Contains(wire, []byte("wavelength_nm")) {
			t.Fatal(string(wire), err)
		}
	}
	for name, mutate := range map[string]func(*Spec){
		"grid":              func(s *Spec) { s.WavelengthNM = Wavelength{} },
		"unknown parameter": func(s *Spec) { s.Candidates[0].Values = map[string]float64{"wrong": 2} },
		"nominal":           func(s *Spec) { s.Corners[0].Offsets["width"] = 1 },
		"bounds":            func(s *Spec) { s.Candidates[0].Values["width"] = 999 },
		"trial count":       func(s *Spec) { s.MaxTrials = 3 },
		"source":            func(s *Spec) { s.ProjectSource = &ProjectSource{Mode: "uploaded_asset", AssetID: "bad"} },
		"settings":          func(s *Spec) { n := 9; s.SolverSettings = &SolverSettings{MeshAccuracy: &n} },
		"goal":              func(s *Spec) { s.GoalsV2[0].Comparator = "lt" },
	} {
		t.Run(name, func(t *testing.T) {
			s := universalSpec()
			mutate(&s)
			if ValidateSpec(s, b) == nil {
				t.Fatal("accepted invalid spec")
			}
		})
	}
}
func TestUniversalPhysics(t *testing.T) {
	s := universalSpec()
	for name, mutate := range map[string]func(*Result){
		"passivity":  func(r *Result) { r.SMatrix[0].Outputs["in"][0] = .7 },
		"split":      func(r *Result) { r.SMatrix = append(r.SMatrix, r.SMatrix[0]) },
		"goal":       func(r *Result) { r.CandidateResults[0].GoalVerdicts["index"] = false },
		"numeric":    func(r *Result) { r.CandidateResults[0].NumericPasses = false },
		"corner":     func(r *Result) { r.CandidateResults[0].CornerID = "foreign" },
		"provenance": func(r *Result) { r.Provenance = "lumerical" },
	} {
		t.Run(name, func(t *testing.T) {
			r := universalResult()
			mutate(&r)
			if ValidateResult(r, s) == nil {
				t.Fatal("accepted invalid result")
			}
		})
	}
	r := universalResult()
	r.Telemetry = &PhysicsTelemetry{Residual: ref(.1)}
	r.ModeTable = []ModeRow{{1, 2, 1.1}}
	r.ThermalSummary = &ThermalSummary{400, 300, true}
	if err := reviewPhysics(&r, s, ""); err != nil || len(r.CandidateResults[0].FailedGates) != 3 || r.PhysicsStatus != "physically_invalid" {
		t.Fatal(err, r.Evidence)
	}
	if err := reviewPhysics(&r, s, ""); err != nil {
		t.Fatal(err)
	}
	r.Summary = "tampered"
	if reviewPhysics(&r, s, "") == nil {
		t.Fatal("accepted modified result")
	}
}
func TestUniversalHTTP(t *testing.T) {
	f := newFixture(t, func(s *Spec, _ *string) { *s = universalSpec() })
	run := f.reviewedRun("", "", "demo")
	up := f.upload("temperature.mat", "fixture")
	approve := func(id, hash string) int {
		s := universalSpec()
		s.UpstreamArtifacts = []Artifact{{"temperature_map", id, hash}}
		code, _ := f.do("POST", "/api/runs/"+run.ID+"/approve", map[string]any{"spec": s}, testUserToken)
		return code
	}
	if err := f.api.Store.Update(func(st *State) error {
		a := up
		a.ID = "foreign"
		a.ProjectID = "another"
		st.Assets[a.ID] = a
		return nil
	}); err != nil {
		t.Fatal(err)
	}
	if approve("foreign", "") != 400 || approve(up.ID, "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa") != 400 || approve(up.ID, up.SHA256) != 200 {
		t.Fatal("upstream authorization mismatch")
	}
	code, _ := f.do("POST", "/api/worker/register", map[string]any{"id": "wrong", "name": "wrong", "mode": "demo", "engines": []string{"heat"}}, testWorkerToken)
	if code != 200 {
		t.Fatal(code)
	}
	if got, _ := f.claim("wrong", "demo"); got != nil {
		t.Fatal("incompatible claim")
	}
	f.register("w", "demo")
	code, data := f.do("POST", "/api/worker/claim", map[string]any{"worker_id": "w", "mode": "demo", "engines": []string{"fdtd"}}, testWorkerToken)
	if code != 200 || !bytes.Contains(data, []byte(`"run":null`)) {
		t.Fatal(string(data))
	}
	got, token := f.claim("w", "demo")
	if got == nil || got.ID != run.ID {
		t.Fatal("missing claim")
	}
	base := "/api/worker/runs/" + run.ID
	upload := func(name, lease string, want int) Asset {
		var buf bytes.Buffer
		m := multipart.NewWriter(&buf)
		p, err := m.CreateFormFile("file", name)
		if err != nil {
			t.Fatal(err)
		}
		io.WriteString(p, "sample")
		m.Close()
		req, _ := http.NewRequest("POST", f.server.URL+base+"/artifacts", &buf)
		req.Header.Set("Content-Type", m.FormDataContentType())
		req.Header.Set("Authorization", "Bearer "+testWorkerToken)
		req.Header.Set("X-Worker-Id", "w")
		req.Header.Set("X-Lease-Token", lease)
		resp, err := http.DefaultClient.Do(req)
		if err != nil {
			t.Fatal(err)
		}
		defer resp.Body.Close()
		if resp.StatusCode != want {
			b, _ := io.ReadAll(resp.Body)
			t.Fatalf("upload %d %s", resp.StatusCode, b)
		}
		var a Asset
		if want == 201 {
			if err := json.NewDecoder(resp.Body).Decode(&a); err != nil {
				t.Fatal(err)
			}
		}
		return a
	}
	for id, want := range map[string]int{up.ID: 200, "foreign": 404} {
		req, _ := http.NewRequest("GET", f.server.URL+base+"/artifacts/"+id, nil)
		req.Header.Set("Authorization", "Bearer "+testWorkerToken)
		req.Header.Set("X-Worker-Id", "w")
		req.Header.Set("X-Lease-Token", token)
		resp, err := http.DefaultClient.Do(req)
		if err != nil {
			t.Fatal(err)
		}
		resp.Body.Close()
		if resp.StatusCode != want {
			t.Fatal(resp.StatusCode)
		}
	}
	other := f.upload("other.sparam", "not-authorized-for-run")
	for id, want := range map[string]int{up.ID: 200, other.ID: 403, "foreign": 403} {
		req, _ := http.NewRequest("GET", f.server.URL+base+"/upstream/"+id, nil)
		req.Header.Set("Authorization", "Bearer "+testWorkerToken)
		req.Header.Set("X-Worker-Id", "w")
		req.Header.Set("X-Lease-Token", token)
		resp, err := http.DefaultClient.Do(req)
		if err != nil {
			t.Fatal(err)
		}
		gotHash := resp.Header.Get("X-Content-SHA256")
		bodyBytes, _ := io.ReadAll(resp.Body)
		resp.Body.Close()
		if resp.StatusCode != want {
			t.Fatalf("upstream %s: got %d want %d (%s)", id, resp.StatusCode, want, bodyBytes)
		}
		if want == 200 && (gotHash != up.SHA256 || string(bodyBytes) != "fixture") {
			t.Fatalf("upstream content/hash mismatch: %q %q", gotHash, bodyBytes)
		}
	}
	// Stale lease on /upstream must be rejected with 403.
	staleReq, _ := http.NewRequest("GET", f.server.URL+base+"/upstream/"+up.ID, nil)
	staleReq.Header.Set("Authorization", "Bearer "+testWorkerToken)
	staleReq.Header.Set("X-Worker-Id", "w")
	staleReq.Header.Set("X-Lease-Token", "stale")
	staleResp, err := http.DefaultClient.Do(staleReq)
	if err != nil {
		t.Fatal(err)
	}
	staleResp.Body.Close()
	if staleResp.StatusCode != 403 {
		t.Fatalf("stale upstream lease got %d want 403", staleResp.StatusCode)
	}
	upload("model.sparam", "stale", 403)
	upload("script.lsf", token, 400)
	a := upload("model.sparam", token, 201)
	if a.RunID != run.ID || a.ProjectID != run.ProjectID || len(a.SHA256) != 64 {
		t.Fatal(a)
	}
	r := universalResult()
	complete := func(want int) {
		code, data := f.do("POST", base+"/complete", map[string]any{"worker_id": "w", "lease_token": token, "result": r}, testWorkerToken)
		if code != want {
			t.Fatalf("completion %d %s", code, data)
		}
	}
	r.ProducedArtifacts = []Artifact{{"temperature_map", up.ID, up.SHA256}}
	complete(400)
	r.ProducedArtifacts = []Artifact{{"sparam_compact_model", a.ID, a.SHA256}}
	complete(200)
	upload("late.json", token, 409)
	stored := f.api.Store.Snapshot().Runs[run.ID]
	if stored.Result.Evidence == nil || reviewPhysics(stored.Result, *stored.Spec, "") != nil || len(snapshotParent(stored).CandidateResults) != 1 {
		t.Fatal("persisted evidence mismatch")
	}
}

func TestUniversalSourcePolicy(t *testing.T) {
	s := universalSpec()
	s.ExecutionMode = "lumerical"
	s.SourceAssetID = "src"
	s.ProjectSource = &ProjectSource{Mode: "uploaded_asset", AssetID: "src"}
	run := Run{ProjectID: "p", ExecutionMode: "lumerical", SourceAssetID: "src"}
	st := State{Assets: map[string]Asset{"src": {ID: "src", ProjectID: "p", Kind: "lms"}}}
	if err := ValidateSpec(s, Budget{MaxTrials: 1}); err != nil {
		t.Fatal(err)
	}
	if err := validateAssets(&st, run, s); err != nil {
		t.Fatal(err)
	}
	s.Engine = "heat"
	if validateAssets(&st, run, s) == nil {
		t.Fatal("accepted incompatible source")
	}
	if ValidateSpecV2(s, Budget{MaxTrials: 1, MaxCostUnits: 99}) == nil {
		t.Fatal("ignored cost budget")
	}
	if ConfigFromEnv().MaxAssetBytes <= 0 {
		t.Fatal("missing default limit")
	}
	t.Setenv("MAX_ASSET_BYTES", "123")
	if ConfigFromEnv().MaxAssetBytes != 123 {
		t.Fatal("ignored upload limit")
	}
}
func TestUniversalStrictNumbers(t *testing.T) {
	for _, data := range []string{`{"id":"a","values":{"x":null}}`, `{"id":"a","values":{"x":2},"script":"no"}`} {
		var c Candidate
		if json.Unmarshal([]byte(data), &c) == nil {
			t.Fatal("accepted malformed candidate")
		}
	}
	var goal GoalV2
	if json.Unmarshal([]byte(`{"id":"a","metric":"x","comparator":"lte"}`), &goal) == nil {
		t.Fatal("accepted missing threshold")
	}
}
