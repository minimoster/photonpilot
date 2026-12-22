package controlplane

import (
	"bytes"
	"encoding/json"
	"io"
	"math"
	"mime/multipart"
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"
)

const testWorkerToken = "worker-test-token-000000000000"
const testUserToken = "user-test-token-000000000000"

func validSpec() Spec {
	return Spec{Version: "1.0", Template: "mzi-width-sweep", WavelengthNM: Wavelength{1500, 1600, 3}, WidthsUM: []float64{1.5}, ArmLengthUM: 200, WidthErrorNM: 10, InputMode: "TE0", Metric: "output_contrast", DrivePolicy: "fixed_nominal", Goals: Goals{30, 5, 1}, MaxTrials: 3, ExecutionMode: "demo"}
}
func validResult(spec Spec) Result {
	out := Result{FidelityTier: effectiveTier(spec), EstimatedUnitCost: tierCost(effectiveTier(spec)), Provenance: "analytic-demo", ValidationStatus: "demo_only", Summary: "Synthetic fixture, not Lumerical data", Metrics: []Metric{}, Spectra: []Spectrum{}}
	for _, width := range spec.WidthsUM {
		for _, corner := range []float64{-spec.WidthErrorNM, 0, spec.WidthErrorNM} {
			sp := Spectrum{WidthUM: width, CornerNM: corner, Points: []Point{}}
			for i := 0; i < spec.WavelengthNM.Points; i++ {
				p3, p4 := 0.9, 0.0001
				if corner != 0 {
					p4 = 0.0002
				}
				sp.Points = append(sp.Points, Point{WavelengthNM: spec.WavelengthNM.Start + float64(i)*(spec.WavelengthNM.Stop-spec.WavelengthNM.Start)/float64(spec.WavelengthNM.Points-1), P3: p3, P4: p4, ERDB: 10 * math.Log10(p3/p4), ILDB: -10 * math.Log10(p3)})
			}
			out.Spectra = append(out.Spectra, sp)
		}
		out.Metrics = append(out.Metrics, Metric{WidthUM: width, ERMinDB: 10 * math.Log10(9000), ILMaxDB: -10 * math.Log10(.9), ERChangeMaxDB: 10 * math.Log10(2), Passes: true})
	}
	return out
}

type fixture struct {
	t       *testing.T
	api     *API
	server  *httptest.Server
	harness *httptest.Server
	project Project
}

func newFixture(t *testing.T, mutate func(*Spec, *string)) *fixture {
	t.Helper()
	h := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path == "/v1/runtimes" {
			writeJSON(w, 200, []RuntimeStatus{{ID: "demo", Name: "Demo", Available: true, Detail: "fixture"}})
			return
		}
		var input struct {
			Runtime string `json:"runtime"`
		}
		_ = json.NewDecoder(r.Body).Decode(&input)
		spec := validSpec()
		runtime := input.Runtime
		if mutate != nil {
			mutate(&spec, &runtime)
		}
		writeJSON(w, 200, map[string]any{"spec": spec, "summary": "plan fixture", "runtime": runtime})
	}))
	cfg := Config{Addr: "127.0.0.1:0", DataDir: t.TempDir(), HarnessURL: h.URL, WorkerToken: testWorkerToken, APIToken: testUserToken, LeaseDuration: time.Minute}
	api, err := New(cfg)
	if err != nil {
		t.Fatal(err)
	}
	server := httptest.NewServer(api.Handler())
	f := &fixture{t: t, api: api, server: server, harness: h}
	t.Cleanup(func() { server.Close(); api.Close(); h.Close() })
	code, b := f.do("POST", "/api/projects", map[string]any{"name": "MZI tests", "description": "fixture"}, testUserToken)
	if code != 201 {
		t.Fatalf("project: %d %s", code, b)
	}
	_ = json.Unmarshal(b, &f.project)
	return f
}
func (f *fixture) do(method, path string, body any, token string) (int, []byte) {
	f.t.Helper()
	var reader io.Reader
	if body != nil {
		b, err := json.Marshal(body)
		if err != nil {
			f.t.Fatal(err)
		}
		reader = bytes.NewReader(b)
	}
	req, err := http.NewRequest(method, f.server.URL+path, reader)
	if err != nil {
		f.t.Fatal(err)
	}
	if body != nil {
		req.Header.Set("Content-Type", "application/json")
	}
	if token != "" {
		req.Header.Set("Authorization", "Bearer "+token)
	}
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		f.t.Fatal(err)
	}
	defer resp.Body.Close()
	b, err := io.ReadAll(resp.Body)
	if err != nil {
		f.t.Fatal(err)
	}
	return resp.StatusCode, b
}
func (f *fixture) run(source string, mode string) Run {
	f.t.Helper()
	payload := map[string]any{"title": "Sweep", "request": "Compare widths", "workflow": "improve", "runtime": "demo", "execution_mode": mode, "budget": Budget{MaxTrials: 3, TimeoutSeconds: 300}}
	if source != "" {
		payload["source_asset_id"] = source
	}
	code, b := f.do("POST", "/api/projects/"+f.project.ID+"/runs", payload, testUserToken)
	if code != 202 {
		f.t.Fatalf("create run %d %s", code, b)
	}
	var run Run
	_ = json.Unmarshal(b, &run)
	deadline := time.Now().Add(3 * time.Second)
	for time.Now().Before(deadline) {
		_, b = f.do("GET", "/api/runs/"+run.ID, nil, testUserToken)
		_ = json.Unmarshal(b, &run)
		if run.Status != "planning" {
			return run
		}
		time.Sleep(5 * time.Millisecond)
	}
	f.t.Fatal("plan timed out")
	return run
}
func (f *fixture) register(id, mode string) {
	f.t.Helper()
	code, b := f.do("POST", "/api/worker/register", map[string]string{"id": id, "name": id, "mode": mode}, testWorkerToken)
	if code != 200 {
		f.t.Fatalf("register: %d %s", code, b)
	}
}
func (f *fixture) claim(id, mode string) (*Run, string) {
	f.t.Helper()
	code, b := f.do("POST", "/api/worker/claim", map[string]string{"worker_id": id, "mode": mode}, testWorkerToken)
	if code != 200 {
		f.t.Fatalf("claim: %d %s", code, b)
	}
	var out struct {
		Run        *Run   `json:"run"`
		LeaseToken string `json:"lease_token"`
	}
	_ = json.Unmarshal(b, &out)
	return out.Run, out.LeaseToken
}
func (f *fixture) upload(name, body string) Asset {
	f.t.Helper()
	var b bytes.Buffer
	mw := multipart.NewWriter(&b)
	file, err := mw.CreateFormFile("file", name)
	if err != nil {
		f.t.Fatal(err)
	}
	_, _ = io.WriteString(file, body)
	_ = mw.Close()
	req, _ := http.NewRequest("POST", f.server.URL+"/api/projects/"+f.project.ID+"/assets", &b)
	req.Header.Set("Content-Type", mw.FormDataContentType())
	req.Header.Set("Authorization", "Bearer "+testUserToken)
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		f.t.Fatal(err)
	}
	defer resp.Body.Close()
	raw, _ := io.ReadAll(resp.Body)
	if resp.StatusCode != 201 {
		f.t.Fatalf("upload %d %s", resp.StatusCode, raw)
	}
	var asset Asset
	_ = json.Unmarshal(raw, &asset)
	return asset
}

func TestCancellationFencesCompletion(t *testing.T) {
	f := newFixture(t, nil)
	run := f.run("", "demo")
	if run.Status != "queued" {
		t.Fatalf("%+v", run)
	}
	f.register("worker-a", "demo")
	_, lease := f.claim("worker-a", "demo")
	code, _ := f.do("POST", "/api/runs/"+run.ID+"/cancel", nil, testUserToken)
	if code != 200 {
		t.Fatal(code)
	}
	payload := map[string]any{"worker_id": "worker-a", "lease_token": lease, "result": validResult(*run.Spec)}
	code, b := f.do("POST", "/api/worker/runs/"+run.ID+"/complete", payload, testWorkerToken)
	if code != 409 {
		t.Fatalf("late complete: %d %s", code, b)
	}
	code, b = f.do("POST", "/api/worker/runs/"+run.ID+"/heartbeat", map[string]string{"worker_id": "worker-a", "lease_token": lease}, testWorkerToken)
	if code != 200 || !bytes.Contains(b, []byte(`"cancelled":true`)) {
		t.Fatalf("heartbeat %d %s", code, b)
	}
	code, _ = f.do("POST", "/api/runs/"+run.ID+"/cancel", nil, testUserToken)
	if code != 200 {
		t.Fatal("cancel is not idempotent")
	}
}
func TestAtomicClaimAndInvalidLease(t *testing.T) {
	f := newFixture(t, nil)
	run := f.run("", "demo")
	f.register("one", "demo")
	f.register("two", "demo")
	var wg sync.WaitGroup
	results := make(chan *Run, 2)
	for _, id := range []string{"one", "two"} {
		wg.Add(1)
		go func(id string) { defer wg.Done(); r, _ := f.claim(id, "demo"); results <- r }(id)
	}
	wg.Wait()
	close(results)
	n := 0
	for r := range results {
		if r != nil {
			n++
		}
	}
	if n != 1 {
		t.Fatalf("expected one atomic claim, got %d", n)
	}
	code, b := f.do("POST", "/api/worker/runs/"+run.ID+"/heartbeat", map[string]string{"worker_id": "one", "lease_token": "fake"}, testWorkerToken)
	if code != 403 {
		t.Fatalf("invalid lease %d %s", code, b)
	}
}
func TestValidatedCompletionAndSSEReplay(t *testing.T) {
	f := newFixture(t, nil)
	run := f.run("", "demo")
	f.register("one", "demo")
	_, lease := f.claim("one", "demo")
	result := validResult(*run.Spec)
	payload := map[string]any{"worker_id": "one", "lease_token": lease, "result": result}
	code, b := f.do("POST", "/api/worker/runs/"+run.ID+"/complete", payload, testWorkerToken)
	if code != 200 {
		t.Fatalf("completion %d %s", code, b)
	}
	code, _ = f.do("POST", "/api/worker/runs/"+run.ID+"/complete", payload, testWorkerToken)
	if code != 200 {
		t.Fatal("complete is not idempotent")
	}
	events, _, _ := f.api.Store.eventsAfter(run.ID, 0)
	after := events[0].ID
	req, _ := http.NewRequest("GET", f.server.URL+"/api/runs/"+run.ID+"/events", nil)
	req.Header.Set("Authorization", "Bearer "+testUserToken)
	req.Header.Set("Last-Event-ID", stringInt(after))
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		t.Fatal(err)
	}
	defer resp.Body.Close()
	body, _ := io.ReadAll(resp.Body)
	if !bytes.Contains(body, []byte("event: run_event")) || !bytes.Contains(body, []byte(`"type":"completed"`)) || bytes.Contains(body, []byte(`"type":"planning"`)) {
		t.Fatalf("bad replay %s", body)
	}
	code, b = f.do("GET", "/api/runs/"+run.ID+"/report", nil, testUserToken)
	if code != 200 || bytes.Contains(b, []byte(lease)) {
		t.Fatal("report leaks lease or failed")
	}
}
func stringInt(v int64) string { b, _ := json.Marshal(v); return string(b) }
func TestAuthenticationScopesAndOrigin(t *testing.T) {
	f := newFixture(t, nil)
	for _, tc := range []struct {
		path, token string
		want        int
	}{{"/api/projects", "", 401}, {"/api/projects", testWorkerToken, 403}, {"/api/worker/claim", testUserToken, 401}} {
		method := "GET"
		var body any
		if strings.Contains(tc.path, "claim") {
			method = "POST"
			body = map[string]string{"worker_id": "a", "mode": "demo"}
		}
		code, _ := f.do(method, tc.path, body, tc.token)
		if code != tc.want {
			t.Errorf("%s code %d", tc.path, code)
		}
	}
	req, _ := http.NewRequest("GET", f.server.URL+"/api/projects", nil)
	req.Header.Set("Authorization", "Bearer "+testUserToken)
	req.Header.Set("Origin", "https://untrusted.example")
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		t.Fatal(err)
	}
	resp.Body.Close()
	if resp.StatusCode != 403 {
		t.Fatal("cross-origin request was accepted")
	}
	cfg := f.api.Config
	cfg.Addr = "0.0.0.0:8080"
	cfg.APIToken = ""
	if cfg.Validate() == nil {
		t.Fatal("unauthenticated remote bind accepted")
	}
}

func TestTokenFreeLocalModeRejectsReboundHosts(t *testing.T) {
	f := newFixture(t, nil)
	cfg := f.api.Config
	cfg.DataDir = t.TempDir()
	cfg.APIToken = ""
	a, err := New(cfg)
	if err != nil {
		t.Fatal(err)
	}
	defer a.Close()
	for _, tc := range []struct {
		host string
		want int
	}{{"attacker.example:8080", 403}, {"localhost:8080", 200}, {"127.0.0.1:8080", 200}, {"[::1]:8080", 200}} {
		req := httptest.NewRequest("GET", "/api/projects", nil)
		req.Host = tc.host
		req.Header.Set("Origin", "http://"+tc.host)
		recorder := httptest.NewRecorder()
		a.Handler().ServeHTTP(recorder, req)
		if recorder.Code != tc.want {
			t.Errorf("Host %s: got %d, want %d", tc.host, recorder.Code, tc.want)
		}
	}
}
func TestAssetScopeAndSafeStorage(t *testing.T) {
	f := newFixture(t, nil)
	asset := f.upload("../../outside.fsp", "fake fixture bytes")
	if asset.Name != "outside.fsp" || asset.Size != 18 || len(asset.SHA256) != 64 {
		t.Fatalf("bad metadata %+v", asset)
	}
	code, b := f.do("GET", "/api/assets/"+asset.ID+"/content", nil, testUserToken)
	if code != 200 || string(b) != "fake fixture bytes" {
		t.Fatalf("download %d %s", code, b)
	}
	run := f.run(asset.ID, "lumerical")
	f.register("real", "lumerical")
	_, lease := f.claim("real", "lumerical")
	req, _ := http.NewRequest("GET", f.server.URL+"/api/worker/runs/"+run.ID+"/source", nil)
	req.Header.Set("Authorization", "Bearer "+testWorkerToken)
	req.Header.Set("X-Worker-Id", "real")
	req.Header.Set("X-Lease-Token", lease)
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		t.Fatal(err)
	}
	raw, _ := io.ReadAll(resp.Body)
	resp.Body.Close()
	if resp.StatusCode != 200 || string(raw) != "fake fixture bytes" {
		t.Fatalf("scoped source %d %s", resp.StatusCode, raw)
	}
	code, _ = f.do("GET", "/api/assets/"+asset.ID+"/content", nil, testWorkerToken)
	if code != 403 {
		t.Fatal("worker accessed user asset API")
	}
	_, b = f.do("POST", "/api/projects", map[string]string{"name": "Other"}, testUserToken)
	var other Project
	_ = json.Unmarshal(b, &other)
	code, _ = f.do("POST", "/api/projects/"+other.ID+"/runs", map[string]any{"title": "Scope", "request": "test", "workflow": "improve", "runtime": "demo", "execution_mode": "lumerical", "source_asset_id": asset.ID}, testUserToken)
	if code != 400 {
		t.Fatal("cross-project source accepted")
	}
	nonProject := f.upload("pretend.fsp.txt", "not a solver project")
	code, _ = f.do("POST", "/api/projects/"+f.project.ID+"/runs", map[string]any{"title": "Bad source", "request": "test", "workflow": "improve", "runtime": "demo", "execution_mode": "lumerical", "source_asset_id": nonProject.ID}, testUserToken)
	if code != 400 {
		t.Fatal("non-.fsp source accepted for Lumerical execution")
	}
	code, _ = f.do("POST", "/api/runs/"+run.ID+"/cancel", nil, testUserToken)
	if code != 200 {
		t.Fatal("could not cancel source run")
	}
	resp, err = http.DefaultClient.Do(req)
	if err != nil {
		t.Fatal(err)
	}
	resp.Body.Close()
	if resp.StatusCode != 409 {
		t.Fatal("cancelled run could still download a source using its old lease")
	}
}

func TestPiIsTheOnlyAgentFramework(t *testing.T) {
	f := newFixture(t, nil)
	for _, runtime := range []string{"codex", "claude", "deepseek", "unknown"} {
		code, body := f.do("POST", "/api/projects/"+f.project.ID+"/runs", map[string]any{
			"title": "Unsupported runtime", "request": "test", "workflow": "design", "runtime": runtime, "execution_mode": "demo",
		}, testUserToken)
		if code != 400 {
			t.Fatalf("unsupported runtime %s accepted: %d %s", runtime, code, body)
		}
	}
	code, body := f.do("POST", "/api/projects/"+f.project.ID+"/runs", map[string]any{
		"title": "Pi plan", "request": "test", "workflow": "design", "runtime": "pi", "execution_mode": "demo",
	}, testUserToken)
	if code != 202 {
		t.Fatalf("Pi rejected: %d %s", code, body)
	}
	discovery := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		writeJSON(w, 200, []RuntimeStatus{{ID: "pi", Name: "Pi", Available: true}, {ID: "demo", Name: "Offline fixture", Available: true}, {ID: "retired-provider", Name: "Legacy", Available: true}})
	}))
	defer discovery.Close()
	cfg := f.api.Config
	cfg.HarnessURL = discovery.URL
	cfg.DataDir = t.TempDir()
	a, err := New(cfg)
	if err != nil {
		t.Fatal(err)
	}
	defer a.Close()
	recorder := httptest.NewRecorder()
	req := httptest.NewRequest("GET", "/api/runtimes", nil)
	req.Header.Set("Authorization", "Bearer "+testUserToken)
	a.Handler().ServeHTTP(recorder, req)
	if recorder.Code != 200 || strings.Contains(recorder.Body.String(), "retired-provider") {
		t.Fatalf("runtime capabilities not filtered: %d %s", recorder.Code, recorder.Body.String())
	}
}
func TestPlanValidationAndPrivilegeFreeze(t *testing.T) {
	f := newFixture(t, func(s *Spec, runtime *string) { s.ExecutionMode = "lumerical"; s.SourceAssetID = "arbitrary-host-file" })
	run := f.run("", "demo")
	if run.Status != "queued" || run.Spec.ExecutionMode != "demo" || run.Spec.SourceAssetID != "" {
		t.Fatalf("untrusted plan changed privileges %+v", run)
	}
	f2 := newFixture(t, func(s *Spec, runtime *string) { s.WidthsUM = []float64{1.35, 1.5}; s.MaxTrials = 6 })
	bad := f2.run("", "demo")
	if bad.Status != "failed" || !strings.Contains(bad.Error, "budget") {
		t.Fatalf("oversized plan accepted %+v", bad)
	}
	f3 := newFixture(t, func(s *Spec, runtime *string) { *runtime = "pi" })
	bad = f3.run("", "demo")
	if bad.Status != "failed" {
		t.Fatal("runtime substitution accepted")
	}
}
func TestRecoveryAndAtomicPersistence(t *testing.T) {
	f := newFixture(t, nil)
	run := f.run("", "demo")
	st, err := OpenStore(f.api.Config.DataDir)
	if err != nil {
		t.Fatal(err)
	}
	if st.Snapshot().Runs[run.ID].Status != "queued" {
		t.Fatal("queued job not persisted")
	}
	// Use a separate store for restart recovery, without two writers in one dir.
	dir := t.TempDir()
	store, err := OpenStore(dir)
	if err != nil {
		t.Fatal(err)
	}
	err = store.Update(func(s *State) error { r := run; r.Status = "planning"; s.Runs[r.ID] = r; return nil })
	if err != nil {
		t.Fatal(err)
	}
	cfg := f.api.Config
	cfg.DataDir = dir
	recovered, err := New(cfg)
	if err != nil {
		t.Fatal(err)
	}
	defer recovered.Close()
	if recovered.Store.Snapshot().Runs[run.ID].Status != "failed" {
		t.Fatal("in-flight planner was silently replayed")
	}
	store2, err := OpenStore(t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	store2.dir = filepath.Join(store2.dir, "does-not-exist")
	err = store2.Update(func(s *State) error { s.Projects["phantom"] = Project{ID: "phantom"}; return nil })
	if err == nil || len(store2.Snapshot().Projects) != 0 {
		t.Fatal("failed persistence changed memory state")
	}
}
func TestNumericalIntegrity(t *testing.T) {
	spec := validSpec()
	if err := ValidateSpec(spec, Budget{MaxTrials: 3, TimeoutSeconds: 300}); err != nil {
		t.Fatal(err)
	}
	bad := spec
	bad.WidthsUM = []float64{math.NaN()}
	if ValidateSpec(bad, Budget{MaxTrials: 3, TimeoutSeconds: 300}) == nil {
		t.Fatal("NaN accepted")
	}
	result := validResult(spec)
	if err := ValidateResult(result, spec); err != nil {
		t.Fatal(err)
	}
	result.Metrics[0].ERChangeMaxDB = 0
	if ValidateResult(result, spec) == nil {
		t.Fatal("incorrect paired ER metric accepted")
	}
	result = validResult(spec)
	result.Provenance = "lumerical"
	if ValidateResult(result, spec) == nil {
		t.Fatal("synthetic result accepted as Lumerical")
	}
	result = validResult(spec)
	result.Spectra[0].Points[1].P3 = 1.2
	if ValidateResult(result, spec) == nil {
		t.Fatal("unphysical normalized power accepted")
	}
}

func TestExpiredLeaseCannotCompleteOrBeReclaimed(t *testing.T) {
	f := newFixture(t, nil)
	run := f.run("", "demo")
	f.register("original", "demo")
	f.register("replacement", "demo")
	_, token := f.claim("original", "demo")
	if err := f.api.Store.Update(func(s *State) error {
		lease := s.Leases[run.ID]
		lease.ExpiresAt = time.Now().Add(-time.Second)
		s.Leases[run.ID] = lease
		return nil
	}); err != nil {
		t.Fatal(err)
	}
	code, body := f.do("POST", "/api/worker/runs/"+run.ID+"/complete", map[string]any{
		"worker_id": "original", "lease_token": token, "result": validResult(*run.Spec),
	}, testWorkerToken)
	if code != 409 {
		t.Fatalf("expired lease completion: %d %s", code, body)
	}
	claimed, _ := f.claim("replacement", "demo")
	if claimed != nil {
		t.Fatal("potentially still-running solver was automatically requeued")
	}
	deadline := time.Now().Add(2 * time.Second)
	for time.Now().Before(deadline) {
		current := f.api.Store.Snapshot().Runs[run.ID]
		if current.Status == "failed" {
			if !strings.Contains(current.Error, "unknown") {
				t.Fatal("expiry did not preserve uncertainty about solver state")
			}
			return
		}
		time.Sleep(10 * time.Millisecond)
	}
	t.Fatal("lease reaper did not mark the expired run failed")
}
