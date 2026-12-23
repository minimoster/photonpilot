package controlplane

import (
	"fmt"
	"net/http"
	"sort"
	"strings"
	"time"
)

type workerAuth struct {
	WorkerID   string `json:"worker_id"`
	LeaseToken string `json:"lease_token"`
}

func (a *API) registerWorker(w http.ResponseWriter, r *http.Request) {
	var in struct {
		Engines []string `json:"engines"`
		ID      string   `json:"id"`
		Name    string   `json:"name"`
		Mode    string   `json:"mode"`
	}
	if !decode(w, r, &in, 16384) {
		return
	}
	if !validEngines(in.Engines) || strings.TrimSpace(in.ID) == "" || len(in.ID) > 120 || strings.TrimSpace(in.Name) == "" || len(in.Name) > 200 || !member(in.Mode, "demo", "lumerical") {
		writeError(w, 400, "invalid_worker", "Worker id, name and supported mode are required")
		return
	}
	out := WorkerStatus{Engines: in.Engines, ID: in.ID, Name: in.Name, Mode: in.Mode, Status: "idle", LastSeen: time.Now().UTC()}
	err := a.Store.Update(func(s *State) error {
		for id, lease := range s.Leases {
			if lease.WorkerID == in.ID && s.Runs[id].Status == "running" {
				if s.Runs[id].ExecutionMode != in.Mode {
					return conflict("Worker has an active run in another mode")
				}
				out.Status = "busy"
			}
		}
		s.Workers[in.ID] = out
		return nil
	})
	if err != nil {
		handleError(w, err)
		return
	}
	writeJSON(w, 200, out)
}
func (a *API) claim(w http.ResponseWriter, r *http.Request) {
	var in struct {
		Engines  []string `json:"engines"`
		WorkerID string   `json:"worker_id"`
		Mode     string   `json:"mode"`
	}
	if !decode(w, r, &in, 16384) {
		return
	}
	if !validEngines(in.Engines) {
		writeError(w, 400, "invalid_engine", "Unsupported engine")
		return
	}
	var claimed *Run
	token := ""
	err := a.Store.Update(func(s *State) error {
		worker, ok := s.Workers[in.WorkerID]
		if !ok {
			return httpError{400, "worker_not_registered", "Register this worker first"}
		}
		if worker.Mode != in.Mode {
			return httpError{400, "worker_mode_mismatch", "Claim mode does not match registration"}
		}
		now := time.Now().UTC()
		worker.LastSeen = now
		for id, lease := range s.Leases {
			if lease.WorkerID == in.WorkerID && s.Runs[id].Status == "running" {
				return conflict("Worker already owns an active run")
			}
		}
		candidates := []Run{}
		for _, run := range s.Runs {
			if run.Status == "queued" && run.ExecutionMode == in.Mode {
				if spec := run.Spec; spec != nil && spec.Version == "2.0" {
					if len(worker.Engines) > 0 && !member(spec.Engine, worker.Engines...) || len(in.Engines) > 0 && !member(spec.Engine, in.Engines...) {
						continue
					}
				}
				candidates = append(candidates, run)
			}
		}
		sort.Slice(candidates, func(i, j int) bool { return candidates[i].CreatedAt.Before(candidates[j].CreatedAt) })
		if len(candidates) == 0 {
			worker.Status = "idle"
			s.Workers[worker.ID] = worker
			return nil
		}
		run := candidates[0]
		if run.Spec == nil {
			return fmt.Errorf("queued run missing spec")
		}
		run.Status = "running"
		run.UpdatedAt = now
		s.Runs[run.ID] = run
		token = newID("lease")
		deadline := now.Add(time.Duration(run.Budget.TimeoutSeconds) * time.Second)
		expires := now.Add(a.Config.LeaseDuration)
		if expires.After(deadline) {
			expires = deadline
		}
		s.Leases[run.ID] = Lease{WorkerID: in.WorkerID, Token: token, ExpiresAt: expires, Deadline: deadline}
		worker.Status = "busy"
		s.Workers[worker.ID] = worker
		addEvent(s, run.ID, "started", "Worker claimed the validated experiment", map[string]string{"worker_id": worker.ID, "mode": worker.Mode})
		claimed = &run
		return nil
	})
	if err != nil {
		handleError(w, err)
		return
	}
	out := map[string]any{"run": claimed}
	if token != "" {
		out["lease_token"] = token
	}
	writeJSON(w, 200, out)
}
func checkLease(s *State, id string, auth workerAuth, active bool) (Run, Lease, error) {
	run, ok := s.Runs[id]
	if !ok {
		return Run{}, Lease{}, notFound()
	}
	lease, ok := s.Leases[id]
	if !ok || auth.WorkerID == "" || auth.LeaseToken == "" || lease.WorkerID != auth.WorkerID || !constantEqual(lease.Token, auth.LeaseToken) {
		return Run{}, Lease{}, httpError{403, "invalid_lease", "Lease does not belong to this worker"}
	}
	if active {
		if run.Status != "running" {
			return Run{}, Lease{}, conflict("Run is no longer running")
		}
		now := time.Now().UTC()
		if now.After(lease.ExpiresAt) || now.After(lease.Deadline) {
			return Run{}, Lease{}, conflict("Worker lease or run time budget expired")
		}
	}
	return run, lease, nil
}
func (a *API) heartbeat(w http.ResponseWriter, r *http.Request) {
	var in struct {
		workerAuth
		Message string `json:"message"`
	}
	if !decode(w, r, &in, 16384) {
		return
	}
	cancelled := false
	err := a.Store.Update(func(s *State) error {
		run, lease, err := checkLease(s, r.PathValue("id"), in.workerAuth, false)
		if err != nil {
			return err
		}
		if terminal(run.Status) {
			cancelled = run.Status != "completed"
			return nil
		}
		if _, _, err = checkLease(s, run.ID, in.workerAuth, true); err != nil {
			return err
		}
		now := time.Now().UTC()
		lease.ExpiresAt = now.Add(a.Config.LeaseDuration)
		if lease.ExpiresAt.After(lease.Deadline) {
			lease.ExpiresAt = lease.Deadline
		}
		s.Leases[run.ID] = lease
		worker := s.Workers[in.WorkerID]
		worker.LastSeen = now
		worker.Status = "busy"
		s.Workers[worker.ID] = worker
		return nil
	})
	if err != nil {
		handleError(w, err)
		return
	}
	writeJSON(w, 200, map[string]bool{"cancelled": cancelled})
}
func (a *API) workerEvent(w http.ResponseWriter, r *http.Request) {
	var in struct {
		workerAuth
		Type    string `json:"type"`
		Message string `json:"message"`
		Data    any    `json:"data"`
	}
	if !decode(w, r, &in, 65536) {
		return
	}
	if !member(in.Type, "progress", "warning", "diagnostic") || len(in.Message) > 4000 {
		writeError(w, 400, "invalid_event", "Worker events must be progress, warning or diagnostic")
		return
	}
	var event Event
	err := a.Store.Update(func(s *State) error {
		_, _, err := checkLease(s, r.PathValue("id"), in.workerAuth, true)
		if err != nil {
			return err
		}
		event = addEvent(s, r.PathValue("id"), in.Type, in.Message, in.Data)
		return nil
	})
	if err != nil {
		handleError(w, err)
		return
	}
	writeJSON(w, 201, event)
}
func (a *API) complete(w http.ResponseWriter, r *http.Request) {
	var in struct {
		workerAuth
		Result Result `json:"result"`
	}
	if !decode(w, r, &in, 24<<20) {
		return
	}
	var out Run
	err := a.Store.Update(func(s *State) error {
		run, _, err := checkLease(s, r.PathValue("id"), in.workerAuth, false)
		if err != nil {
			return err
		}
		if run.Status == "completed" {
			out = run
			return nil
		}
		if _, _, err = checkLease(s, run.ID, in.workerAuth, true); err != nil {
			return err
		}
		if run.Spec == nil {
			return conflict("Run has no validated spec")
		}
		if err = ValidateResult(in.Result, *run.Spec); err != nil {
			return httpError{400, "invalid_result", err.Error()}
		}
		for _, v := range in.Result.ProducedArtifacts {
			asset, ok := s.Assets[v.AssetID]
			if !ok || asset.ProjectID != run.ProjectID || asset.RunID != run.ID || asset.SHA256 != v.SHA256 || asset.Kind != artifactKinds[v.Role] {
				return httpError{400, "invalid_artifact", "Produced artifact provenance mismatch"}
			}
		}
		if err = reviewPhysics(&in.Result, *run.Spec, s.Assets[run.SourceAssetID].SHA256); err != nil {
			return httpError{400, "invalid_result", err.Error()}
		}
		run.Result = &in.Result
		run.Status = "completed"
		run.UpdatedAt = time.Now().UTC()
		s.Runs[run.ID] = run
		saveLessons(s, run)
		worker := s.Workers[in.WorkerID]
		worker.Status = "idle"
		worker.LastSeen = run.UpdatedAt
		s.Workers[worker.ID] = worker
		addEvent(s, run.ID, "completed", "Result stored after schema and arithmetic checks; scientific status: "+in.Result.ValidationStatus, map[string]string{"provenance": in.Result.Provenance, "validation_status": in.Result.ValidationStatus})
		out = run
		return nil
	})
	if err != nil {
		handleError(w, err)
		return
	}
	writeJSON(w, 200, out)
}
func (a *API) fail(w http.ResponseWriter, r *http.Request) {
	var in struct {
		workerAuth
		Error string `json:"error"`
	}
	if !decode(w, r, &in, 16384) {
		return
	}
	if strings.TrimSpace(in.Error) == "" || len(in.Error) > 8000 {
		writeError(w, 400, "invalid_error", "A failure message of 1–8000 bytes is required")
		return
	}
	var out Run
	err := a.Store.Update(func(s *State) error {
		run, _, err := checkLease(s, r.PathValue("id"), in.workerAuth, false)
		if err != nil {
			return err
		}
		if run.Status == "failed" {
			out = run
			return nil
		}
		if _, _, err = checkLease(s, run.ID, in.workerAuth, true); err != nil {
			return err
		}
		run.Status = "failed"
		run.Error = in.Error
		run.UpdatedAt = time.Now().UTC()
		s.Runs[run.ID] = run
		worker := s.Workers[in.WorkerID]
		worker.Status = "idle"
		worker.LastSeen = run.UpdatedAt
		s.Workers[worker.ID] = worker
		addEvent(s, run.ID, "failed", in.Error, nil)
		out = run
		return nil
	})
	if err != nil {
		handleError(w, err)
		return
	}
	writeJSON(w, 200, out)
}
func (a *API) workerSource(w http.ResponseWriter, r *http.Request) {
	st := a.Store.Snapshot()
	auth := workerAuth{WorkerID: r.Header.Get("X-Worker-Id"), LeaseToken: r.Header.Get("X-Lease-Token")}
	run, _, err := checkLease(&st, r.PathValue("id"), auth, true)
	if err != nil {
		handleError(w, err)
		return
	}
	assetID := run.SourceAssetID
	if id := r.PathValue("asset"); id != "" {
		assetID = ""
		if run.Spec != nil {
			for _, ref := range run.Spec.UpstreamArtifacts {
				if ref.AssetID == id && (ref.SHA256 == "" || ref.SHA256 == st.Assets[id].SHA256) {
					assetID = id
					break
				}
			}
		}
	}
	asset, ok := st.Assets[assetID]
	if !ok || asset.ProjectID != run.ProjectID {
		handleError(w, notFound())
		return
	}
	a.serveAsset(w, r, asset)
}
func (a *API) workerUpstream(w http.ResponseWriter, r *http.Request) {
	st := a.Store.Snapshot()
	auth := workerAuth{WorkerID: r.Header.Get("X-Worker-Id"), LeaseToken: r.Header.Get("X-Lease-Token")}
	run, _, err := checkLease(&st, r.PathValue("id"), auth, true)
	if err != nil {
		handleError(w, err)
		return
	}
	id := r.PathValue("asset")
	var authorized *Artifact
	if run.Spec != nil {
		for i := range run.Spec.UpstreamArtifacts {
			if run.Spec.UpstreamArtifacts[i].AssetID == id {
				authorized = &run.Spec.UpstreamArtifacts[i]
				break
			}
		}
	}
	if authorized == nil {
		writeError(w, 403, "unauthorized_artifact", "Asset is not authorized in spec.upstream_artifacts")
		return
	}
	asset, ok := st.Assets[id]
	if !ok || asset.ProjectID != run.ProjectID {
		writeError(w, 403, "unauthorized_artifact", "Upstream asset does not belong to this project")
		return
	}
	if authorized.SHA256 != "" && !constantEqual(authorized.SHA256, asset.SHA256) {
		writeError(w, 403, "artifact_digest_mismatch", "Upstream asset digest does not match authorized spec")
		return
	}
	a.serveAsset(w, r, asset)
}
