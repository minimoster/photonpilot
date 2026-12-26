package controlplane

import (
	"context"
	"crypto/rand"
	"crypto/subtle"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log/slog"
	"net"
	"net/http"
	"net/url"
	"os"
	"strconv"
	"strings"
	"sync"
	"time"
)

type Config struct {
	MaxAssetBytes int64
	Addr          string
	DataDir       string
	HarnessURL    string
	HarnessToken  string
	APIToken      string
	WorkerToken   string
	WebOrigin     string
	LeaseDuration time.Duration
}

func env(key, def string) string {
	if v := os.Getenv(key); v != "" {
		return v
	}
	return def
}
func ConfigFromEnv() Config {
	limit, err := strconv.ParseInt(env("MAX_ASSET_BYTES", "268435456"), 10, 64)
	if err != nil || limit <= 0 {
		limit = -1
	}
	return Config{MaxAssetBytes: limit, Addr: env("PHOTONPILOT_ADDR", "127.0.0.1:8080"), DataDir: env("DATA_DIR", ".data"), HarnessURL: env("HARNESS_URL", "http://127.0.0.1:8090"), HarnessToken: os.Getenv("HARNESS_TOKEN"), APIToken: os.Getenv("API_TOKEN"), WorkerToken: os.Getenv("WORKER_TOKEN"), WebOrigin: env("WEB_ORIGIN", "http://localhost:5173,http://127.0.0.1:5173"), LeaseDuration: 90 * time.Second}
}
func (c Config) Validate() error {
	if c.MaxAssetBytes < 0 || c.MaxAssetBytes > 1<<62 {
		return fmt.Errorf("invalid MAX_ASSET_BYTES")
	}
	host, _, err := net.SplitHostPort(c.Addr)
	if err != nil {
		return fmt.Errorf("invalid bind address: %w", err)
	}
	loopback := host == "localhost"
	if ip := net.ParseIP(host); ip != nil {
		loopback = ip.IsLoopback()
	}
	if !loopback && len(c.APIToken) < 16 {
		return errors.New("non-loopback bind requires API_TOKEN of at least 16 characters")
	}
	if len(c.WorkerToken) < 16 {
		return errors.New("WORKER_TOKEN must contain at least 16 characters")
	}
	if c.APIToken != "" && constantEqual(c.APIToken, c.WorkerToken) {
		return errors.New("API_TOKEN and WORKER_TOKEN must be distinct")
	}
	u, err := url.Parse(c.HarnessURL)
	if err != nil || u.Host == "" || (u.Scheme != "http" && u.Scheme != "https") || u.User != nil {
		return errors.New("HARNESS_URL must be an HTTP(S) URL without credentials")
	}
	if c.HarnessToken != "" && len(c.HarnessToken) < 16 {
		return errors.New("HARNESS_TOKEN must be at least 16 characters when enabled")
	}
	if c.HarnessToken != "" && (constantEqual(c.HarnessToken, c.WorkerToken) || constantEqual(c.HarnessToken, c.APIToken)) {
		return errors.New("HARNESS_TOKEN must be distinct from user and worker tokens")
	}
	return nil
}

type API struct {
	Store      *Store
	Config     Config
	client     *http.Client
	ctx        context.Context
	cancel     context.CancelFunc
	planningMu sync.Mutex
	planning   map[string]context.CancelFunc
	wg         sync.WaitGroup
}

func New(c Config) (*API, error) {
	if err := c.Validate(); err != nil {
		return nil, err
	}
	if c.MaxAssetBytes == 0 {
		c.MaxAssetBytes = 256 << 20
	}
	if c.LeaseDuration <= 0 {
		c.LeaseDuration = 90 * time.Second
	}
	st, err := OpenStore(c.DataDir)
	if err != nil {
		return nil, err
	}
	ctx, cancel := context.WithCancel(context.Background())
	a := &API{Store: st, Config: c, client: &http.Client{Timeout: 120 * time.Second}, ctx: ctx, cancel: cancel, planning: map[string]context.CancelFunc{}}
	err = st.Update(func(s *State) error {
		for id, r := range s.Runs {
			if r.Status == "planning" {
				r.Status = "failed"
				r.Error = "Control plane restarted during planning; create a new run to retry."
				r.UpdatedAt = time.Now().UTC()
				s.Runs[id] = r
				addEvent(s, id, "failed", r.Error, nil)
			}
		}
		return nil
	})
	if err != nil {
		cancel()
		return nil, err
	}
	a.wg.Add(1)
	go a.reaper()
	return a, nil
}
func (a *API) Close() {
	a.cancel()
	a.planningMu.Lock()
	for _, cancel := range a.planning {
		cancel()
	}
	a.planningMu.Unlock()
	a.wg.Wait()
}
func (a *API) Handler() http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /health", func(w http.ResponseWriter, r *http.Request) {
		writeJSON(w, 200, map[string]string{"status": "ok", "version": "0.3.2", "store": "file"})
	})
	mux.HandleFunc("GET /projects", a.listProjects)
	mux.HandleFunc("POST /projects", a.createProject)
	mux.HandleFunc("GET /projects/{id}", a.getProject)
	mux.HandleFunc("GET /projects/{id}/assets", a.listAssets)
	mux.HandleFunc("POST /projects/{id}/assets", a.uploadAsset)
	mux.HandleFunc("GET /assets/{id}/content", a.downloadAsset)
	mux.HandleFunc("GET /assets/{id}/power-audit", a.auditPowerAsset)
	mux.HandleFunc("GET /power-audits/examples/{device}", a.examplePowerAudit)
	mux.HandleFunc("GET /projects/{id}/runs", a.listRuns)
	mux.HandleFunc("POST /projects/{id}/runs", a.createRun)
	mux.HandleFunc("GET /runs/{id}", a.getRun)
	mux.HandleFunc("POST /runs/{id}/approve", a.approveRun)
	mux.HandleFunc("POST /runs/{id}/cancel", a.cancelRun)
	mux.HandleFunc("GET /runs/{id}/events", a.streamEvents)
	mux.HandleFunc("GET /runs/{id}/report", a.report)
	mux.HandleFunc("GET /runtimes", a.runtimes)
	mux.HandleFunc("GET /workers", a.workers)
	mux.HandleFunc("POST /worker/register", a.registerWorker)
	mux.HandleFunc("POST /worker/claim", a.claim)
	mux.HandleFunc("POST /worker/runs/{id}/heartbeat", a.heartbeat)
	mux.HandleFunc("POST /worker/runs/{id}/events", a.workerEvent)
	mux.HandleFunc("POST /worker/runs/{id}/complete", a.complete)
	mux.HandleFunc("POST /worker/runs/{id}/fail", a.fail)
	mux.HandleFunc("POST /worker/runs/{id}/artifacts", a.workerArtifact)
	mux.HandleFunc("GET /worker/runs/{id}/source", a.workerSource)
	mux.HandleFunc("GET /worker/runs/{id}/artifacts/{asset}", a.workerSource)
	mux.HandleFunc("GET /worker/runs/{id}/upstream/{asset}", a.workerUpstream)
	root := http.NewServeMux()
	root.Handle("/api/", http.StripPrefix("/api", mux))
	root.Handle("/worker/", mux)
	root.Handle("/health", mux)
	root.HandleFunc("GET /internal/projects/{project}/plans/{plan}/runs/{run}", a.inspectLineage)
	return a.middleware(root)
}
func constantEqual(a, b string) bool { return subtle.ConstantTimeCompare([]byte(a), []byte(b)) == 1 }
func loopbackHost(authority string) bool {
	host, _, err := net.SplitHostPort(authority)
	if err != nil {
		host = strings.Trim(authority, "[]")
	}
	host = strings.TrimSuffix(strings.ToLower(host), ".")
	if host == "localhost" {
		return true
	}
	ip := net.ParseIP(host)
	return ip != nil && ip.IsLoopback()
}
func (a *API) middleware(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("X-Content-Type-Options", "nosniff")
		w.Header().Set("Referrer-Policy", "no-referrer")
		w.Header().Set("Cache-Control", "no-store")
		// Loopback binding alone does not prevent a browser from reaching the
		// service through a DNS-rebound hostname. Token-free local mode also
		// limits Host; authenticated reverse-proxy deployments can use any Host.
		if a.Config.APIToken == "" && !loopbackHost(r.Host) {
			writeError(w, 403, "host_denied", "Token-free local mode requires a localhost or loopback Host")
			return
		}
		origin := r.Header.Get("Origin")
		if origin != "" {
			allowed := origin == "http://"+r.Host || origin == "https://"+r.Host
			for _, o := range strings.Split(a.Config.WebOrigin, ",") {
				if origin == strings.TrimSpace(o) {
					allowed = true
				}
			}
			if !allowed {
				writeError(w, 403, "origin_denied", "Origin is not allowed")
				return
			}
			w.Header().Set("Access-Control-Allow-Origin", origin)
			w.Header().Set("Vary", "Origin")
			w.Header().Set("Access-Control-Allow-Headers", "Authorization, Content-Type, Last-Event-ID, X-Worker-Id, X-Lease-Token")
			w.Header().Set("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
		}
		if r.Method == http.MethodOptions {
			w.WriteHeader(204)
			return
		}
		if r.URL.Path == "/health" || r.URL.Path == "/api/health" {
			next.ServeHTTP(w, r)
			return
		}
		if strings.HasPrefix(r.URL.Path, "/internal/") {
			next.ServeHTTP(w, r)
			return
		}
		worker := strings.HasPrefix(r.URL.Path, "/api/worker/") || strings.HasPrefix(r.URL.Path, "/worker/")
		want := a.Config.APIToken
		if worker {
			want = a.Config.WorkerToken
		}
		provided := strings.TrimPrefix(r.Header.Get("Authorization"), "Bearer ")
		// Even in local no-user-token mode, worker credentials cannot access user APIs.
		if !worker && r.Header.Get("Authorization") != "" && constantEqual(provided, a.Config.WorkerToken) {
			writeError(w, 403, "wrong_token_scope", "Worker credentials are not valid for project APIs")
			return
		}
		if want != "" && (!strings.HasPrefix(r.Header.Get("Authorization"), "Bearer ") || !constantEqual(provided, want)) {
			writeError(w, 401, "unauthorized", "A valid bearer token is required")
			return
		}
		next.ServeHTTP(w, r)
	})
}

type httpError struct {
	status        int
	code, message string
}

func (e httpError) Error() string { return e.message }
func handleError(w http.ResponseWriter, err error) {
	var h httpError
	if errors.As(err, &h) {
		writeError(w, h.status, h.code, h.message)
	} else {
		slog.Error("request failed", "error", err)
		writeError(w, 500, "storage_error", "The operation could not be persisted")
	}
}
func notFound() error               { return httpError{404, "not_found", "Resource not found"} }
func conflict(message string) error { return httpError{409, "state_conflict", message} }
func writeJSON(w http.ResponseWriter, status int, v any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(v)
}
func writeError(w http.ResponseWriter, status int, code, message string) {
	writeJSON(w, status, map[string]string{"error": message, "code": code})
}
func decode(w http.ResponseWriter, r *http.Request, v any, limit int64) bool {
	r.Body = http.MaxBytesReader(w, r.Body, limit)
	d := json.NewDecoder(r.Body)
	d.DisallowUnknownFields()
	if err := d.Decode(v); err != nil {
		writeError(w, 400, "invalid_json", "Invalid or oversized JSON body: "+err.Error())
		return false
	}
	if err := d.Decode(new(any)); err != io.EOF {
		writeError(w, 400, "invalid_json", "Expected one JSON value")
		return false
	}
	return true
}
func newID(prefix string) string {
	b := make([]byte, 16)
	if _, err := rand.Read(b); err != nil {
		panic(err)
	}
	return prefix + "_" + hex.EncodeToString(b)
}
func limitText(s string, max int) string {
	if len(s) > max {
		return s[:max]
	}
	return s
}

func (a *API) reaper() {
	defer a.wg.Done()
	ticker := time.NewTicker(time.Second)
	defer ticker.Stop()
	for {
		select {
		case <-a.ctx.Done():
			return
		case <-ticker.C:
			now := time.Now().UTC()
			st := a.Store.Snapshot()
			needed := false
			for id, l := range st.Leases {
				if st.Runs[id].Status == "running" && (now.After(l.ExpiresAt) || now.After(l.Deadline)) {
					needed = true
					break
				}
			}
			if !needed {
				continue
			}
			if err := a.Store.Update(func(s *State) error {
				for id, l := range s.Leases {
					r := s.Runs[id]
					if r.Status == "running" && (now.After(l.ExpiresAt) || now.After(l.Deadline)) {
						r.Status = "failed"
						r.Error = "Worker lease or run time budget expired. External solver state is unknown; this run will not be automatically retried."
						r.UpdatedAt = now
						s.Runs[id] = r
						addEvent(s, id, "failed", r.Error, nil)
					}
				}
				return nil
			}); err != nil {
				slog.Error("lease reaper persist failed", "error", err)
			}
		}
	}
}
