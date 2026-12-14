// Package poweraudit rechecks exported linear powers. It is intentionally
// independent of the scheduler: a CSV can never become a completed solver run.
package poweraudit

import (
	"bytes"
	"crypto/sha256"
	"encoding/csv"
	"errors"
	"fmt"
	"io"
	"math"
	"regexp"
	"strconv"
	"strings"
	"unicode/utf8"
)

const (
	MaxBytes      = 2 << 20
	gridTolerance = 1e-6 // nm, for unit conversion or printed decimal round-off only
	startNM       = 1500
	stopNM        = 1600
	centerNM      = 1550
	// Screening rules belong to this versioned import profile, not to mzi-width-sweep.
	mmiILMax        = 0.30
	mmiImbalanceMax = 0.20
	centerERMin     = 32
	bandContrastMin = 27
)

var (
	header    = []string{"device", "model_id", "provenance", "points", "state", "drive_mw", "target", "wavelength_nm", "p3", "p4"}
	modelName = regexp.MustCompile(`^[\pL\pN][\pL\pN_.:-]{0,95}$`)
	decimal   = regexp.MustCompile(`^[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?$`)
)

type Source struct {
	AssetID   string `json:"asset_id,omitempty"`
	ProjectID string `json:"project_id,omitempty"`
	Name      string `json:"name"`
	SHA256    string `json:"sha256"`
}

type Report struct {
	SchemaVersion string   `json:"schema_version"`
	Source        Source   `json:"source"`
	Device        string   `json:"device"`
	ModelID       string   `json:"model_id"`
	Provenance    string   `json:"provenance"`
	Validation    string   `json:"validation_status"`
	GridPoints    int      `json:"grid_points"`
	Status        string   `json:"status"`
	Checks        []Check  `json:"checks"`
	Spectra       []Series `json:"spectra"`
}

type Check struct {
	Key        string   `json:"key"`
	Status     string   `json:"status"`
	DB         *float64 `json:"db,omitempty"`
	Wavelength *float64 `json:"wavelength_nm,omitempty"`
	Operator   string   `json:"operator"`
	Limit      *float64 `json:"limit_db,omitempty"`
}

type Series struct {
	State   string    `json:"state"`
	Target  string    `json:"target,omitempty"`
	Drive   *float64  `json:"drive_mw,omitempty"`
	Missing []float64 `json:"missing_nm"`
	Points  []Point   `json:"points"`
}

type Point struct {
	Wavelength float64 `json:"wavelength_nm"`
	P3         float64 `json:"p3"`
	P4         float64 `json:"p4"`
	Ratio      float64 `json:"ratio_db"` // passive: imbalance; active: signed target/leakage
	IL         float64 `json:"il_db"`
}

type samples struct {
	state  string
	target string
	drive  *float64
	rows   map[int]Point
}

func number(s string) (float64, error) {
	if len(s) > 64 || !decimal.MatchString(s) {
		return 0, errors.New("必须是有限十进制数")
	}
	v, err := strconv.ParseFloat(s, 64)
	if err != nil || math.IsNaN(v) || math.IsInf(v, 0) {
		return 0, errors.New("必须是有限十进制数")
	}
	return v, nil
}

func gridNM(index, count int) float64 {
	return startNM + (stopNM-startNM)*float64(index)/float64(count-1)
}

func (r *Report) configure(row []string) ([]*samples, error) {
	r.Device, r.ModelID, r.Provenance = row[0], row[1], row[2]
	if !modelName.MatchString(r.ModelID) {
		return nil, errors.New("model_id 请使用字母、汉字、数字或 . _ : -，以字母、汉字或数字开头，最多 96 字")
	}
	switch r.Provenance {
	case "analytic-demo":
		r.Validation = "demo_only"
	case "external":
		r.Validation = "needs_review"
	default:
		return nil, errors.New("provenance 请填 external 或 analytic-demo")
	}
	switch row[3] {
	case "101", "501", "1001":
		r.GridPoints, _ = strconv.Atoi(row[3])
	default:
		return nil, errors.New("points 必须是 101、501 或 1001；每组使用 1500–1600 nm 等间隔采样")
	}
	makeSet := func(state string) *samples { return &samples{state: state, rows: make(map[int]Point)} }
	switch r.Device {
	case "mmi":
		return []*samples{makeSet("passive")}, nil
	case "mzi":
		return []*samples{makeSet("cold"), makeSet("hot")}, nil
	default:
		return nil, errors.New("device 请填 mmi 或 mzi")
	}
}

func (s *samples) add(row []string, count int) error {
	drive, err := number(row[5])
	if err != nil || s.state == "hot" && drive <= 0 || s.state != "hot" && drive != 0 {
		return errors.New("drive_mw 必须是固定功率：cold / passive 填 0，hot 填正数")
	}
	target := row[6]
	if s.state == "passive" && target != "sum" || s.state != "passive" && target != "p3" && target != "p4" {
		return errors.New("target 不符：MMI 填 sum，MZI 填 p3 或 p4")
	}
	if s.drive != nil && (*s.drive != drive || s.target != target) {
		return errors.New("同一状态的驱动功率和目标端口必须全带固定，不可逐点重调")
	}
	wl, err := number(row[7])
	if err != nil || wl < startNM-gridTolerance || wl > stopNM+gridTolerance {
		return errors.New("wavelength_nm 需要在 1500–1600 nm 范围内")
	}
	index := int(math.Round((wl - startNM) * float64(count-1) / (stopNM - startNM)))
	if math.Abs(gridNM(index, count)-wl) > gridTolerance {
		return errors.New("波长不在声明的等间隔网格上；不自动插值")
	}
	if _, ok := s.rows[index]; ok {
		return fmt.Errorf("%s 的 %g nm 采样重复", s.state, gridNM(index, count))
	}
	p3, e3 := number(row[8])
	p4, e4 := number(row[9])
	if e3 != nil || e4 != nil || p3 <= 0 || p4 <= 0 || p3+p4 > 1 {
		return errors.New("p3、p4 必须是正的归一化线性功率且总和 ≤ 1；零暗口需先核对分辨率")
	}
	if s.drive == nil {
		s.drive = &drive
		s.target = target
	}
	// Subtract logs instead of dividing powers first (very small dark ports).
	ratio := 10 * (math.Log10(p3) - math.Log10(p4))
	output := p3
	switch target {
	case "sum":
		ratio = math.Abs(ratio)
		output = p3 + p4
	case "p4":
		ratio = -ratio
		output = p4
	}
	s.rows[index] = Point{Wavelength: gridNM(index, count), P3: p3, P4: p4, Ratio: ratio, IL: -10 * math.Log10(output)}
	return nil
}

func Digest(data []byte) string { return fmt.Sprintf("%x", sha256.Sum256(data)) }

// Read never infers a complete grid from the number of observed rows. The
// declared sample count lets us detect a missing wavelength in *both* states.
func Read(data []byte, source Source) (*Report, error) {
	if len(data) > MaxBytes || !utf8.Valid(data) {
		return nil, errors.New("请使用不超过 2 MiB 的 UTF-8 CSV 文件")
	}
	source.SHA256 = Digest(data)
	reader := csv.NewReader(bytes.NewReader(bytes.TrimPrefix(data, []byte{0xef, 0xbb, 0xbf})))
	reader.FieldsPerRecord = len(header)
	reader.ReuseRecord = true
	columns, err := reader.Read()
	if err != nil {
		return nil, fmt.Errorf("CSV 需要 10 列，表头：%s", strings.Join(header, ","))
	}
	for i, col := range columns {
		if strings.TrimSpace(col) != header[i] {
			return nil, fmt.Errorf("表头第 %d 列应为 %s，请按示例顺序填写", i+1, header[i])
		}
	}
	r := &Report{SchemaVersion: "power-audit/1", Source: source, Status: "within"}
	var groups []*samples
	for {
		row, err := reader.Read()
		if err == io.EOF {
			break
		}
		if err != nil {
			var parse *csv.ParseError
			if errors.As(err, &parse) {
				return nil, fmt.Errorf("第 %d 行：列数或引号格式错误，请与表头对齐", parse.Line)
			}
			return nil, errors.New("读取 CSV 失败")
		}
		line, _ := reader.FieldPos(0)
		for i, v := range row {
			row[i] = strings.TrimSpace(v)
		}
		if groups == nil {
			groups, err = r.configure(row)
			if err != nil {
				return nil, fmt.Errorf("第 %d 行：%w", line, err)
			}
		}
		if row[0] != r.Device || row[1] != r.ModelID || row[2] != r.Provenance || row[3] != strconv.Itoa(r.GridPoints) {
			return nil, fmt.Errorf("第 %d 行：器件、模型、来源或采样网格不一致，请分文件复核", line)
		}
		var group *samples
		for _, g := range groups {
			if g.state == row[4] {
				group = g
				break
			}
		}
		if group == nil {
			return nil, fmt.Errorf("第 %d 行：MMI 仅接受 passive，MZI 仅接受 cold / hot", line)
		}
		if err := group.add(row, r.GridPoints); err != nil {
			return nil, fmt.Errorf("第 %d 行：%w", line, err)
		}
	}
	if groups == nil {
		return nil, errors.New("CSV 中没有功率采样行")
	}
	if r.Device == "mzi" && groups[0].target != "" && groups[0].target == groups[1].target {
		return nil, errors.New("MZI 的 cold 和 hot 必须选择相反的目标端口")
	}
	r.evaluate(groups)
	return r, nil
}
