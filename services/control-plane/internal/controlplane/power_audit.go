package controlplane

import (
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"

	"github.com/minimoster/photonpilot/services/control-plane/internal/poweraudit"
)

func (a *API) auditPowerAsset(w http.ResponseWriter, r *http.Request) {
	asset, ok := a.Store.Snapshot().Assets[r.PathValue("id")]
	if !ok {
		handleError(w, notFound())
		return
	}
	if asset.Kind != "csv" {
		writeError(w, 400, "invalid_power_asset", "光谱复核仅接受 CSV 文件")
		return
	}
	if asset.Size > poweraudit.MaxBytes {
		writeError(w, 413, "power_asset_too_large", "请使用不超过 2 MiB 的 CSV 文件")
		return
	}
	f, err := os.Open(filepath.Join(a.Config.DataDir, "assets", asset.ID))
	if err != nil {
		writeError(w, 404, "asset_missing", "项目中的原始 CSV 已不可用")
		return
	}
	defer f.Close()
	data, err := io.ReadAll(io.LimitReader(f, poweraudit.MaxBytes+1))
	if err != nil {
		writeError(w, 500, "asset_read_error", "读取已保存的 CSV 失败")
		return
	}
	if r.Context().Err() != nil {
		return
	}
	if int64(len(data)) != asset.Size || poweraudit.Digest(data) != asset.SHA256 {
		writeError(w, 409, "asset_changed", "文件内容与上传时的指纹不符，请核对原件")
		return
	}
	sendAudit(w, data, poweraudit.Source{AssetID: asset.ID, ProjectID: asset.ProjectID, Name: asset.Name})
}

func (a *API) examplePowerAudit(w http.ResponseWriter, r *http.Request) {
	device := r.PathValue("device")
	data := poweraudit.Example(device)
	if data == nil {
		handleError(w, notFound())
		return
	}
	name := device + "-example.csv"
	switch r.URL.Query().Get("format") {
	case "csv":
		w.Header().Set("Content-Disposition", fmt.Sprintf(`attachment; filename="%s"`, name))
		w.Header().Set("Content-Type", "text/csv; charset=utf-8")
		w.Header().Set("X-Content-SHA256", poweraudit.Digest(data))
		_, _ = w.Write(data)
	case "", "json":
		sendAudit(w, data, poweraudit.Source{Name: name})
	default:
		writeError(w, 400, "invalid_format", "format 须为 csv 或 json")
	}
}

func sendAudit(w http.ResponseWriter, data []byte, source poweraudit.Source) {
	report, err := poweraudit.Read(data, source)
	if err != nil {
		writeError(w, 422, "invalid_power_table", err.Error())
		return
	}
	writeJSON(w, 200, report)
}
