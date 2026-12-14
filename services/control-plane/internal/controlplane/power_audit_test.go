package controlplane

import (
	"bytes"
	"encoding/json"
	"github.com/minimoster/photonpilot/services/control-plane/internal/poweraudit"
	"net/http/httptest"
	"os"
	"path/filepath"
	"testing"
)

func TestPowerAssetAuditIsReadOnlyAndBoundToSource(t *testing.T) {
	f := newFixture(t, nil)
	const sampleURL = "/api/power-audits/examples/mzi"
	code, data := f.do("GET", sampleURL+"?format=csv", nil, testUserToken)
	if code != 200 || !bytes.Equal(data, poweraudit.Example("mzi")) {
		t.Fatalf("unexpected template: %d", code)
	}
	asset := f.upload("switch.CSV", string(data))
	path := "/api/assets/" + asset.ID + "/power-audit"
	for _, u := range []string{sampleURL, path} {
		for token, want := range map[string]int{"": 401, testWorkerToken: 403} {
			if code, _ := f.do("GET", u, nil, token); code != want {
				t.Fatalf("%s: %d", u, code)
			}
		}
	}
	var report poweraudit.Report
	code, r := f.do("GET", path, nil, testUserToken)
	if code != 200 || json.Unmarshal(r, &report) != nil {
		t.Fatalf("audit: %d %s", code, r)
	}
	if report.Source.AssetID != asset.ID || report.Source.ProjectID != f.project.ID || report.Source.SHA256 != asset.SHA256 || report.Status != "outside" || report.Validation != "demo_only" {
		t.Fatal("source, status or provenance was lost")
	}
	cfg := f.api.Config
	f.server.Close()
	f.api.Close()
	other, err := New(cfg)
	if err != nil {
		t.Fatal(err)
	}
	defer other.Close()
	reopened := httptest.NewServer(other.Handler())
	defer reopened.Close()
	f.server = reopened
	if code, again := f.do("GET", path, nil, testUserToken); code != 200 || !bytes.Equal(again, r) {
		t.Fatal("non-reproducible report after restart")
	}
	if len(other.Store.Snapshot().Runs) != 0 || len(f.api.Store.Snapshot().Runs) != 0 {
		t.Fatal("audit mutated run history")
	}
	// Same byte count but different content: recheck the digest on every read.
	data[len(data)-2] = ' '
	if err := os.WriteFile(filepath.Join(cfg.DataDir, "assets", asset.ID), data, 0600); err != nil {
		t.Fatal(err)
	}
	code, _ = f.do("GET", path, nil, testUserToken)
	if code != 409 {
		t.Fatalf("changed source accepted: %d", code)
	}
}

func TestPowerResponsesRejectInvalidFiles(t *testing.T) {
	f := newFixture(t, nil)
	wrong := f.upload("notes.txt", "no")
	csv := f.upload("partial.csv", "device,unrecognized\n")
	huge := f.upload("large.csv", string(bytes.Repeat([]byte("a"), poweraudit.MaxBytes+1)))
	for path, want := range map[string]int{
		"/api/assets/none/power-audit":             404,
		"/api/assets/" + wrong.ID + "/power-audit": 400,
		"/api/assets/" + csv.ID + "/power-audit":   422,
		"/api/assets/" + huge.ID + "/power-audit":  413,
		"/api/power-audits/examples/mzi?format=x":  400,
		"/api/power-audits/examples/other":         404,
	} {
		if code, _ := f.do("GET", path, nil, testUserToken); code != want {
			t.Errorf("%s: got %d want %d", path, code, want)
		}
	}
}
