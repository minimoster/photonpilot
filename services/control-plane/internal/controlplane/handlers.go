package controlplane

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"mime"
	"net/http"
	"os"
	"path/filepath"
	"sort"
	"strconv"
	"strings"
	"time"
	"unicode"
)

func (a *API) listProjects(w http.ResponseWriter, r *http.Request) {
	out := []Project{}
	for _, p := range a.Store.Snapshot().Projects {
		out = append(out, p)
	}
	sort.Slice(out, func(i, j int) bool { return out[i].CreatedAt.After(out[j].CreatedAt) })
	writeJSON(w, 200, out)
}
func (a *API) createProject(w http.ResponseWriter, r *http.Request) {
	var in struct {
		Name        string `json:"name"`
		Description string `json:"description"`
	}
	if !decode(w, r, &in, 1<<20) {
		return
	}
	in.Name = strings.TrimSpace(in.Name)
	if in.Name == "" || len(in.Name) > 160 || len(in.Description) > 4000 {
		writeError(w, 400, "invalid_project", "A name of 1–160 bytes and description up to 4000 bytes are required")
		return
	}
	p := Project{ID: newID("prj"), Name: in.Name, Description: in.Description, CreatedAt: time.Now().UTC()}
	if err := a.Store.Update(func(s *State) error { s.Projects[p.ID] = p; return nil }); err != nil {
		handleError(w, err)
		return
	}
	writeJSON(w, 201, p)
}
func (a *API) getProject(w http.ResponseWriter, r *http.Request) {
	p, ok := a.Store.Snapshot().Projects[r.PathValue("id")]
	if !ok {
		handleError(w, notFound())
		return
	}
	writeJSON(w, 200, p)
}

// planningManifest exposes only a bounded inventory associated by source digest.
// Never forward settings, scripts, file names or arbitrary uploaded JSON.
func (a *API) planningManifest(st State, run Run) map[string]any {
	source, ok := st.Assets[run.SourceAssetID]
	if !ok || source.ProjectID != run.ProjectID || !digestPattern.MatchString(source.SHA256) {
		return nil
	}
	for _, asset := range projectAssets(st, run.ProjectID) {
		if asset.Name != "project_manifest.json" || asset.Size > 262144 || !filepath.IsLocal(asset.ID) || filepath.Base(asset.ID) != asset.ID {
			continue
		}
		f, err := os.Open(filepath.Join(a.Config.DataDir, "assets", asset.ID))
		if err != nil {
			continue
		}
		data, err := io.ReadAll(io.LimitReader(f, 262145))
		f.Close()
		digest := sha256.Sum256(data)
		if err != nil || len(data) > 262144 || hex.EncodeToString(digest[:]) != asset.SHA256 {
			continue
		}
		var m struct {
			Status  string
			Source  string `json:"source_sha256"`
			Objects []struct {
				Name string
				Type string
			}
			Truncated bool
		}
		if json.Unmarshal(data, &m) != nil || m.Status != "ok" || m.Source != source.SHA256 || len(m.Objects) > 129 {
			continue
		}
		objects := []map[string]string{}
		for _, o := range m.Objects {
			if validText(o.Name) && validText(o.Type) && !strings.ContainsAny(o.Name+o.Type, "/\\:\r\n") {
				objects = append(objects, map[string]string{"name": o.Name, "type": o.Type})
			}
		}
		return map[string]any{"asset_id": asset.ID, "source_sha256": source.SHA256, "objects": objects, "truncated": m.Truncated}
	}
	return nil
}

func projectAssets(st State, id string) []Asset {
	out := []Asset{}
	for _, asset := range st.Assets {
		if asset.ProjectID == id {
			out = append(out, asset)
		}
	}
	sort.Slice(out, func(i, j int) bool { return out[i].CreatedAt.Before(out[j].CreatedAt) })
	return out
}
func (a *API) listAssets(w http.ResponseWriter, r *http.Request) {
	st := a.Store.Snapshot()
	id := r.PathValue("id")
	if _, ok := st.Projects[id]; !ok {
		handleError(w, notFound())
		return
	}
	writeJSON(w, 200, projectAssets(st, id))
}
func (a *API) uploadAsset(w http.ResponseWriter, r *http.Request) {
	projectID := r.PathValue("id")
	if _, ok := a.Store.Snapshot().Projects[projectID]; !ok {
		handleError(w, notFound())
		return
	}
	a.storeUpload(w, r, projectID, "", workerAuth{})
}
func (a *API) workerArtifact(w http.ResponseWriter, r *http.Request) {
	st := a.Store.Snapshot()
	auth := workerAuth{WorkerID: r.Header.Get("X-Worker-Id"), LeaseToken: r.Header.Get("X-Lease-Token")}
	run, _, err := checkLease(&st, r.PathValue("id"), auth, true)
	if err != nil {
		handleError(w, err)
		return
	}
	a.storeUpload(w, r, run.ProjectID, run.ID, auth)
}
func (a *API) storeUpload(w http.ResponseWriter, r *http.Request, projectID, runID string, auth workerAuth) {
	maxBytes := a.Config.MaxAssetBytes
	r.Body = http.MaxBytesReader(w, r.Body, maxBytes+(1<<20))
	if err := r.ParseMultipartForm(1 << 20); err != nil {
		writeError(w, 413, "invalid_upload", "Invalid or oversized multipart upload")
		return
	}
	defer r.MultipartForm.RemoveAll()
	f, header, err := r.FormFile("file")
	if err != nil {
		writeError(w, 400, "missing_file", "Upload requires a file field named file")
		return
	}
	defer f.Close()
	name := filepath.Base(strings.ReplaceAll(header.Filename, "\\", "/"))
	if name == "." || name == "" || len(name) > 240 || strings.IndexFunc(name, unicode.IsControl) >= 0 {
		writeError(w, 400, "invalid_filename", "Invalid file name")
		return
	}
	if runID != "" && !member(strings.ToLower(filepath.Ext(name)), ".mat", ".json", ".sparam") {
		writeError(w, 400, "invalid_artifact", "Unsupported artifact extension")
		return
	}
	id := newID("asset")
	dst := filepath.Join(a.Config.DataDir, "assets", id)
	out, err := os.OpenFile(dst, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
	if err != nil {
		handleError(w, err)
		return
	}
	hash := sha256.New()
	n, copyErr := io.Copy(io.MultiWriter(out, hash), io.LimitReader(f, maxBytes+1))
	syncErr := out.Sync()
	closeErr := out.Close()
	if copyErr != nil || syncErr != nil || closeErr != nil || n > maxBytes {
		_ = os.Remove(dst)
		if n > maxBytes {
			writeError(w, 413, "file_too_large", "File exceeds MAX_ASSET_BYTES")
		} else {
			writeError(w, 500, "upload_failed", "Could not store the uploaded file")
		}
		return
	}
	asset := Asset{RunID: runID, ID: id, ProjectID: projectID, Name: name, Kind: strings.TrimPrefix(strings.ToLower(filepath.Ext(name)), "."), Size: n, SHA256: hex.EncodeToString(hash.Sum(nil)), CreatedAt: time.Now().UTC()}
	if err = a.Store.Update(func(s *State) error {
		if runID != "" {
			if _, _, err := checkLease(s, runID, auth, true); err != nil {
				return err
			}
			addEvent(s, runID, "artifact", "Worker artifact stored", asset)
		}
		s.Assets[id] = asset
		return nil
	}); err != nil {
		_ = os.Remove(dst)
		handleError(w, err)
		return
	}
	writeJSON(w, 201, asset)
}
func (a *API) serveAsset(w http.ResponseWriter, r *http.Request, asset Asset) {
	f, err := os.Open(filepath.Join(a.Config.DataDir, "assets", asset.ID))
	if err != nil {
		writeError(w, 404, "asset_missing", "Asset content is unavailable")
		return
	}
	defer f.Close()
	info, err := f.Stat()
	if err != nil {
		handleError(w, err)
		return
	}
	w.Header().Set("Content-Type", "application/octet-stream")
	w.Header().Set("Content-Disposition", mime.FormatMediaType("attachment", map[string]string{"filename": asset.Name}))
	w.Header().Set("X-Content-SHA256", asset.SHA256)
	http.ServeContent(w, r, asset.Name, info.ModTime(), f)
}
func (a *API) downloadAsset(w http.ResponseWriter, r *http.Request) {
	asset, ok := a.Store.Snapshot().Assets[r.PathValue("id")]
	if !ok {
		handleError(w, notFound())
		return
	}
	a.serveAsset(w, r, asset)
}
func (a *API) listRuns(w http.ResponseWriter, r *http.Request) {
	st := a.Store.Snapshot()
	id := r.PathValue("id")
	if _, ok := st.Projects[id]; !ok {
		handleError(w, notFound())
		return
	}
	out := []Run{}
	for _, run := range st.Runs {
		if run.ProjectID == id {
			out = append(out, run)
		}
	}
	sort.Slice(out, func(i, j int) bool { return out[i].CreatedAt.After(out[j].CreatedAt) })
	writeJSON(w, 200, out)
}
func (a *API) getRun(w http.ResponseWriter, r *http.Request) {
	run, ok := a.Store.Snapshot().Runs[r.PathValue("id")]
	if !ok {
		handleError(w, notFound())
		return
	}
	writeJSON(w, 200, run)
}
func member(v string, values ...string) bool {
	for _, x := range values {
		if v == x {
			return true
		}
	}
	return false
}
func (a *API) createRun(w http.ResponseWriter, r *http.Request) {
	var in struct {
		Title            string `json:"title"`
		Request          string `json:"request"`
		Workflow         string `json:"workflow"`
		Runtime          string `json:"runtime"`
		ExecutionMode    string `json:"execution_mode"`
		Budget           Budget `json:"budget"`
		SourceAssetID    string `json:"source_asset_id"`
		ParentRunID      string `json:"parent_run_id"`
		RequireReview    bool   `json:"require_review"`
		SpecVersion      string `json:"spec_version"`
		LineageMaxTrials int    `json:"lineage_max_trials"`
	}
	if !decode(w, r, &in, 1<<20) {
		return
	}
	in.Title = strings.TrimSpace(in.Title)
	in.Request = strings.TrimSpace(in.Request)
	in.ParentRunID = strings.TrimSpace(in.ParentRunID)
	if in.Title == "" || len(in.Title) > 240 || in.Request == "" || len(in.Request) > 20000 {
		writeError(w, 400, "invalid_run", "Title (1–240 bytes) and request (1–20000 bytes) are required")
		return
	}
	if !member(in.Workflow, "improve", "reproduce", "design") || !member(in.Runtime, "demo", "pi") || !member(in.ExecutionMode, "demo", "lumerical") {
		writeError(w, 400, "invalid_run", "Unsupported workflow, runtime or execution mode")
		return
	}
	if in.Budget.MaxTrials == 0 {
		in.Budget.MaxTrials = 12
	}
	if in.Budget.TimeoutSeconds == 0 {
		in.Budget.TimeoutSeconds = 300
	}
	if !member(in.SpecVersion, "", "1.0", "2.0") {
		writeError(w, 400, "invalid_version", "Unsupported spec version")
		return
	}
	minTrials, maxTrials := 3, 96
	if in.SpecVersion == "2.0" {
		minTrials, maxTrials = 1, 576
		in.RequireReview = true
	}
	if in.Budget.MaxTrials < minTrials || in.Budget.MaxTrials > maxTrials || in.Budget.TimeoutSeconds < 5 || in.Budget.TimeoutSeconds > 86400 || in.Budget.MaxCostUnits < 0 || in.Budget.MaxCostUnits > 1000000 {
		writeError(w, 400, "invalid_budget", "Invalid trial budget or timeout_seconds 5–86400")
		return
	}
	if in.SpecVersion != "2.0" && in.ExecutionMode == "lumerical" && in.SourceAssetID == "" {
		writeError(w, 400, "source_required", "The Lumerical bridge requires an uploaded source .fsp project")
		return
	}
	now := time.Now().UTC()
	run := Run{ID: newID("run"), ProjectID: r.PathValue("id"), Title: in.Title, Request: in.Request, Workflow: in.Workflow, Runtime: in.Runtime, ExecutionMode: in.ExecutionMode, Status: "planning", Budget: in.Budget, SourceAssetID: in.SourceAssetID, ParentRunID: in.ParentRunID, RequireReview: in.RequireReview, CreatedAt: now, UpdatedAt: now}
	err := a.Store.Update(func(s *State) error {
		if _, ok := s.Projects[run.ProjectID]; !ok {
			return notFound()
		}
		if err := validateRunParent(s, run); err != nil {
			return err
		}
		if err := reserveLineage(s, &run, in.LineageMaxTrials); err != nil {
			return err
		}
		if run.ParentRunID != "" {
			run.ParentEvidence = snapshotParent(s.Runs[run.ParentRunID])
		}
		if run.SourceAssetID != "" {
			asset, ok := s.Assets[run.SourceAssetID]
			if !ok || asset.ProjectID != run.ProjectID {
				return httpError{400, "invalid_source", "Source asset must belong to this project"}
			}
			if run.ExecutionMode == "lumerical" && asset.Kind != "fsp" && (in.SpecVersion != "2.0" || !member(asset.Kind, "lms", "ldev", "icp")) {
				return httpError{400, "invalid_source", "Unsupported project extension"}
			}
		}
		s.Runs[run.ID] = run
		addEvent(s, run.ID, "planning", "Preparing a typed experiment plan", map[string]any{"runtime": run.Runtime, "require_review": run.RequireReview, "parent_run_id": run.ParentRunID})
		return nil
	})
	if err != nil {
		handleError(w, err)
		return
	}
	a.wg.Add(1)
	go func() { defer a.wg.Done(); a.plan(run, in.SpecVersion) }()
	writeJSON(w, 202, run)
}
func (a *API) plan(run Run, version string) {
	ctx, cancel := context.WithTimeout(a.ctx, 120*time.Second)
	defer cancel()
	a.planningMu.Lock()
	a.planning[run.ID] = cancel
	a.planningMu.Unlock()
	defer func() { a.planningMu.Lock(); delete(a.planning, run.ID); a.planningMu.Unlock() }()
	st := a.Store.Snapshot()
	if st.Runs[run.ID].Status != "planning" {
		return
	}
	payload := map[string]any{"run_id": run.ID, "request": run.Request, "workflow": run.Workflow, "runtime": run.Runtime, "execution_mode": run.ExecutionMode, "budget": run.Budget, "assets": projectAssets(st, run.ProjectID)}
	if version == "2.0" {
		payload["spec_version"] = version
		if manifest := a.planningManifest(st, run); manifest != nil {
			payload["project_manifest"] = manifest
		}
	}
	if run.ParentEvidence != nil {
		payload["parent_evidence"] = run.ParentEvidence
		if run.LineageMaxTrials > 0 || (version == "2.0" && st.Runs[run.ParentRunID].Spec != nil) {
			payload["project_id"] = run.ProjectID
			frozen := *st.Runs[run.ParentRunID].Spec
			frozen.Assumptions = nil
			if frozen.FidelityTier != "" {
				frozen.MaxCostUnits = run.Budget.MaxCostUnits
			}
			payload["frozen_spec"] = frozen
		}
	}
	if run.SourceAssetID != "" {
		payload["source_asset_id"] = run.SourceAssetID
	}
	b, _ := json.Marshal(payload)
	req, err := http.NewRequestWithContext(ctx, "POST", strings.TrimRight(a.Config.HarnessURL, "/")+"/v1/plan", bytes.NewReader(b))
	if err != nil {
		a.planFailed(run.ID, "Could not build harness request")
		return
	}
	req.Header.Set("Content-Type", "application/json")
	if a.Config.HarnessToken != "" {
		req.Header.Set("Authorization", "Bearer "+a.Config.HarnessToken)
	}
	resp, err := a.client.Do(req)
	if err != nil {
		a.planFailed(run.ID, "Harness request failed; check service availability or provider configuration")
		return
	}
	defer resp.Body.Close()
	if resp.StatusCode != 200 {
		var problem struct {
			Error string `json:"error"`
			Code  string `json:"code"`
		}
		_ = json.NewDecoder(io.LimitReader(resp.Body, 16384)).Decode(&problem)
		a.planFailed(run.ID, fmt.Sprintf("Harness returned %d: %s", resp.StatusCode, limitText(problem.Error, 2000)))
		return
	}
	var out struct {
		Spec    Spec   `json:"spec"`
		Summary string `json:"summary"`
		Runtime string `json:"runtime"`
	}
	d := json.NewDecoder(io.LimitReader(resp.Body, 1<<20))
	d.DisallowUnknownFields()
	if err = d.Decode(&out); err != nil {
		a.planFailed(run.ID, "Harness returned an invalid plan schema: "+limitText(err.Error(), 300))
		return
	}
	if err = d.Decode(new(any)); err != io.EOF {
		a.planFailed(run.ID, "Harness returned trailing data after the plan")
		return
	}
	if out.Runtime != run.Runtime {
		a.planFailed(run.ID, "Harness changed the requested runtime; no silent provider fallback is allowed")
		return
	}
	// Execution privileges and the source are authored by the caller, not the LLM.
	out.Spec.ExecutionMode = run.ExecutionMode
	out.Spec.SourceAssetID = run.SourceAssetID
	if version != "" && out.Spec.Version != version {
		a.planFailed(run.ID, "Harness returned wrong spec version")
		return
	}
	if err = ValidateSpec(out.Spec, run.Budget); err != nil {
		a.planFailed(run.ID, "Plan validation failed: "+err.Error())
		return
	}
	err = a.Store.Update(func(s *State) error {
		r := s.Runs[run.ID]
		if r.Status != "planning" {
			return nil
		}
		if err := validateAssets(s, r, out.Spec); err != nil {
			return err
		}
		if out.Spec.Version == "2.0" {
			r.RequireReview = true
		}
		if r.ParentRunID != "" && r.LineageMaxTrials > 0 {
			parent := s.Runs[r.ParentRunID]
			if parent.Spec == nil || !sameFrozen(out.Spec, *parent.Spec) {
				r.Status = "failed"
				r.Error = "Derived plan changed frozen conditions"
				r.UpdatedAt = time.Now().UTC()
				s.Runs[r.ID] = r
				addEvent(s, r.ID, "failed", r.Error, nil)
				return nil
			}
		}
		r.Spec = &out.Spec
		r.Status = "queued"
		if r.RequireReview {
			r.Status = "awaiting_review"
		}
		r.UpdatedAt = time.Now().UTC()
		s.Runs[r.ID] = r
		addEvent(s, r.ID, "plan_ready", limitText(out.Summary, 4000), out.Spec)
		if r.RequireReview {
			addEvent(s, r.ID, "awaiting_review", "Plan validated; awaiting user review before execution", nil)
		} else {
			addEvent(s, r.ID, "queued", "Plan validated; waiting for a compatible worker", nil)
		}
		return nil
	})
	if err != nil {
		a.planFailed(run.ID, "Could not persist the validated plan")
	}
}
func (a *API) planFailed(id, message string) {
	_ = a.Store.Update(func(s *State) error {
		r, ok := s.Runs[id]
		if !ok || r.Status != "planning" {
			return nil
		}
		r.Status = "failed"
		r.Error = message
		r.UpdatedAt = time.Now().UTC()
		s.Runs[id] = r
		addEvent(s, id, "failed", message, nil)
		return nil
	})
}
func (a *API) cancelRun(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	var result Run
	err := a.Store.Update(func(s *State) error {
		run, ok := s.Runs[id]
		if !ok {
			return notFound()
		}
		if !terminal(run.Status) {
			run.Status = "cancelled"
			run.UpdatedAt = time.Now().UTC()
			s.Runs[id] = run
			addEvent(s, id, "cancelled", "Cancellation requested; workers must stop and cannot complete this run", nil)
		}
		result = run
		return nil
	})
	if err != nil {
		handleError(w, err)
		return
	}
	a.planningMu.Lock()
	if cancel, ok := a.planning[id]; ok {
		cancel()
	}
	a.planningMu.Unlock()
	writeJSON(w, 200, result)
}
func (a *API) streamEvents(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	after := int64(0)
	cursor := r.Header.Get("Last-Event-ID")
	if cursor == "" {
		cursor = r.URL.Query().Get("after")
	}
	if cursor != "" {
		var err error
		after, err = strconv.ParseInt(cursor, 10, 64)
		if err != nil || after < 0 {
			writeError(w, 400, "invalid_cursor", "Last-Event-ID must be a non-negative integer")
			return
		}
	}
	if _, _, ok := a.Store.eventsAfter(id, after); !ok {
		handleError(w, notFound())
		return
	}
	flusher, ok := w.(http.Flusher)
	if !ok {
		writeError(w, 500, "stream_unavailable", "Streaming unsupported")
		return
	}
	w.Header().Set("Content-Type", "text/event-stream")
	w.Header().Set("Cache-Control", "no-cache")
	w.Header().Set("X-Accel-Buffering", "no")
	w.WriteHeader(200)
	flusher.Flush()
	ticker := time.NewTicker(300 * time.Millisecond)
	defer ticker.Stop()
	lastPing := time.Now()
	for {
		events, status, _ := a.Store.eventsAfter(id, after)
		for _, e := range events {
			b, _ := json.Marshal(e)
			if _, err := fmt.Fprintf(w, "id: %d\nevent: run_event\ndata: %s\n\n", e.ID, b); err != nil {
				return
			}
			after = e.ID
		}
		if len(events) > 0 {
			flusher.Flush()
		}
		if terminal(status) {
			return
		}
		if time.Since(lastPing) > 10*time.Second {
			if _, err := fmt.Fprint(w, ": heartbeat\n\n"); err != nil {
				return
			}
			flusher.Flush()
			lastPing = time.Now()
		}
		select {
		case <-r.Context().Done():
			return
		case <-a.ctx.Done():
			return
		case <-ticker.C:
		}
	}
}
func (a *API) report(w http.ResponseWriter, r *http.Request) {
	st := a.Store.Snapshot()
	run, ok := st.Runs[r.PathValue("id")]
	if !ok {
		handleError(w, notFound())
		return
	}
	events := []Event{}
	for _, e := range st.Events {
		if e.RunID == run.ID {
			events = append(events, e)
		}
	}
	w.Header().Set("Content-Disposition", fmt.Sprintf("attachment; filename=\"%s-report.json\"", run.ID))
	version := "1.0"
	if run.Spec != nil {
		version = run.Spec.Version
	}
	writeJSON(w, 200, map[string]any{"schema_version": version, "run": run, "events": events, "assets": projectAssets(st, run.ProjectID), "exported_at": time.Now().UTC()})
}
func (a *API) runtimes(w http.ResponseWriter, r *http.Request) {
	ctx, cancel := context.WithTimeout(r.Context(), 4*time.Second)
	defer cancel()
	req, _ := http.NewRequestWithContext(ctx, "GET", strings.TrimRight(a.Config.HarnessURL, "/")+"/v1/runtimes", nil)
	if a.Config.HarnessToken != "" {
		req.Header.Set("Authorization", "Bearer "+a.Config.HarnessToken)
	}
	resp, err := a.client.Do(req)
	if err == nil {
		defer resp.Body.Close()
		if resp.StatusCode == 200 {
			var list []RuntimeStatus
			if json.NewDecoder(io.LimitReader(resp.Body, 65536)).Decode(&list) == nil {
				// Pi is the only agent framework. Demo is an offline fixture, not
				// another harness; an older harness cannot reintroduce providers.
				filtered := []RuntimeStatus{}
				for _, runtime := range list {
					if member(runtime.ID, "pi", "demo") {
						filtered = append(filtered, runtime)
					}
				}
				writeJSON(w, 200, filtered)
				return
			}
		}
	}
	list := []RuntimeStatus{}
	for _, id := range []string{"demo", "pi"} {
		list = append(list, RuntimeStatus{ID: id, Name: id, Available: false, Detail: "Harness service is unavailable; check HARNESS_URL and HARNESS_TOKEN"})
	}
	writeJSON(w, 200, list)
}
func (a *API) workers(w http.ResponseWriter, r *http.Request) {
	list := []WorkerStatus{}
	for _, worker := range a.Store.Snapshot().Workers {
		if time.Since(worker.LastSeen) > a.Config.LeaseDuration {
			worker.Status = "offline"
		}
		list = append(list, worker)
	}
	sort.Slice(list, func(i, j int) bool { return list[i].ID < list[j].ID })
	writeJSON(w, 200, list)
}
