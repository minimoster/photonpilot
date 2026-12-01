package controlplane

import (
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"sync"
)

// Store deliberately supports one process. It is a durable development store,
// not a distributed database. Every transaction writes a full atomic snapshot.
type Store struct {
	mu    sync.RWMutex
	dir   string
	state State
}

func emptyState() State {
	return State{Version: 1, Projects: map[string]Project{}, Assets: map[string]Asset{}, Runs: map[string]Run{}, Workers: map[string]WorkerStatus{}, Leases: map[string]Lease{}, Events: []Event{}}
}
func OpenStore(dir string) (*Store, error) {
	if err := os.MkdirAll(filepath.Join(dir, "assets"), 0700); err != nil {
		return nil, err
	}
	s := &Store{dir: dir, state: emptyState()}
	b, err := os.ReadFile(filepath.Join(dir, "state.json"))
	if errors.Is(err, os.ErrNotExist) {
		return s, nil
	}
	if err != nil {
		return nil, err
	}
	if err = json.Unmarshal(b, &s.state); err != nil {
		return nil, fmt.Errorf("invalid state.json: %w", err)
	}
	if s.state.Version != 1 || s.state.Projects == nil || s.state.Assets == nil || s.state.Runs == nil || s.state.Workers == nil || s.state.Leases == nil {
		return nil, errors.New("unsupported or incomplete state snapshot")
	}
	if s.state.Events == nil {
		s.state.Events = []Event{}
	}
	return s, nil
}
func cloneState(st State) (State, error) {
	b, err := json.Marshal(st)
	if err != nil {
		return State{}, err
	}
	var out State
	err = json.Unmarshal(b, &out)
	return out, err
}
func (s *Store) Snapshot() State {
	s.mu.RLock()
	defer s.mu.RUnlock()
	st, err := cloneState(s.state)
	if err != nil {
		panic("persisted state is not JSON serializable")
	}
	return st
}
func (s *Store) Update(fn func(*State) error) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	next, err := cloneState(s.state)
	if err != nil {
		return err
	}
	if err = fn(&next); err != nil {
		return err
	}
	b, err := json.Marshal(next)
	if err != nil {
		return err
	}
	f, err := os.CreateTemp(s.dir, ".state-*")
	if err != nil {
		return err
	}
	name := f.Name()
	defer os.Remove(name)
	if err = f.Chmod(0600); err == nil {
		_, err = f.Write(b)
	}
	if err == nil {
		err = f.Sync()
	}
	if closeErr := f.Close(); err == nil {
		err = closeErr
	}
	if err != nil {
		return err
	}
	if err = os.Rename(name, filepath.Join(s.dir, "state.json")); err != nil {
		return err
	}
	// Persist the rename on Unix filesystems. Directory fsync is not supported
	// everywhere; the successfully renamed, synced file is still authoritative.
	if d, openErr := os.Open(s.dir); openErr == nil {
		_ = d.Sync()
		_ = d.Close()
	}
	s.state = next
	return nil
}
func (s *Store) eventsAfter(runID string, after int64) ([]Event, string, bool) {
	s.mu.RLock()
	defer s.mu.RUnlock()
	r, ok := s.state.Runs[runID]
	events := []Event{}
	for _, e := range s.state.Events {
		if e.RunID == runID && e.ID > after {
			events = append(events, e)
		}
	}
	return events, r.Status, ok
}
