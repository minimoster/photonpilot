package controlplane

import (
	"crypto/sha256"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestPlanningManifestSourceAndRedaction(t *testing.T) {
	dir := t.TempDir()
	if err := os.Mkdir(filepath.Join(dir, "assets"), 0700); err != nil {
		t.Fatal(err)
	}
	source := strings.Repeat("a", 64)
	raw := []byte(fmt.Sprintf(`{"status":"ok","source_sha256":"%s","objects":[{"name":"body","type":"group","settings":{"script":"discard"}},{"name":"C:/local","type":"model"}]}`, source))
	if err := os.WriteFile(filepath.Join(dir, "assets", "m"), raw, 0600); err != nil {
		t.Fatal(err)
	}
	api := API{Config: Config{DataDir: dir}}
	st := State{Assets: map[string]Asset{
		"s": {ID: "s", ProjectID: "p", SHA256: source},
		"m": {ID: "m", ProjectID: "p", Name: "project_manifest.json", SHA256: fmt.Sprintf("%x", sha256.Sum256(raw))},
	}}
	run := Run{ProjectID: "p", SourceAssetID: "s"}
	inventory := api.planningManifest(st, run)
	objects, ok := inventory["objects"].([]map[string]string)
	if !ok || len(objects) != 1 || len(objects[0]) != 2 || objects[0]["name"] != "body" {
		t.Fatal(inventory)
	}
	st.Assets["s"] = Asset{ID: "s", ProjectID: "p", SHA256: strings.Repeat("b", 64)}
	if api.planningManifest(st, run) != nil {
		t.Fatal("unrelated manifest")
	}
}
