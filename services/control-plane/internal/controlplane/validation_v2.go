package controlplane

import (
	"bytes"
	"encoding/json"
	"fmt"
	"regexp"
	"strings"
)

var engines = strings.Fields("fdtd mode_fde mode_eme mode_varfdtd heat interconnect")
var packs = strings.Fields("strip_waveguide rib_waveguide waveguide_bend waveguide_crossing layer_transition y_branch mmi_splitter directional_coupler adiabatic_coupler edge_coupler_ssc grating_coupler bragg_grating mzi_interferometer thermal_phase_shifter microring_resonator interconnect_circuit custom_project")
var artifactKinds = map[string]string{"temperature_map": "mat", "sparam_compact_model": "sparam", "project_manifest": "json"}
var digestPattern = regexp.MustCompile("^[0-9a-f]{64}$")

// The original field order and even zero values are part of v1 evidence.
func (s Spec) MarshalJSON() ([]byte, error) {
	type wire Spec
	if s.Version != "2.0" {
		return json.Marshal(wire(s))
	}
	return json.Marshal(struct {
		wire
		Wavelength  Wavelength `json:"wavelength_nm,omitzero"`
		Widths      any        `json:"widths_um,omitempty"`
		Arm         any        `json:"arm_length_um,omitempty"`
		Offset      any        `json:"width_error_nm,omitempty"`
		Input       any        `json:"input_mode,omitempty"`
		MetricName  any        `json:"metric,omitempty"`
		Drive       any        `json:"drive_policy,omitempty"`
		LegacyGoals any        `json:"goals,omitempty"`
	}{wire: wire(s), Wavelength: s.WavelengthNM})
}
func (r Result) MarshalJSON() ([]byte, error) {
	type wire Result
	if r.SchemaVersion != "2.0" {
		return json.Marshal(wire(r))
	}
	return json.Marshal(struct {
		wire
		LegacyMetrics any `json:"metrics,omitempty"`
		LegacySpectra any `json:"spectra,omitempty"`
	}{wire: wire(r)})
}

func validText(v string) bool { return strings.TrimSpace(v) != "" && len([]rune(v)) <= 160 }
func validEngines(list []string) bool {
	for _, e := range list {
		if !member(e, engines...) {
			return false
		}
	}
	return true
}
func validArtifact(a Artifact) bool {
	return artifactKinds[a.Role] != "" && validText(a.AssetID) && (a.SHA256 == "" || digestPattern.MatchString(a.SHA256))
}
func ValidateSpecV2(s Spec, b Budget) error {
	if err := validateCost(s, b); err != nil {
		return err
	}
	if s.Version != "2.0" || s.Template != "universal-lumerical-v2" || !member(s.Engine, engines...) || !member(s.DevicePack, packs...) || !member(s.ExecutionMode, "demo", "lumerical") {
		return fmt.Errorf("invalid v2 template, engine, device or execution mode")
	}
	if s.WidthsUM != nil || s.ArmLengthUM != 0 || s.WidthErrorNM != 0 || s.InputMode != "" || s.Metric != "" || s.DrivePolicy != "" || s.Goals != (Goals{}) {
		return fmt.Errorf("legacy MZI fields on universal plan")
	}
	p := s.ProjectSource
	if p == nil || !member(p.StackID, "", "soi_220nm", "sin_400nm", "custom") {
		return fmt.Errorf("invalid project source")
	}
	switch p.Mode {
	case "uploaded_asset":
		if !validText(p.AssetID) || p.AssetID != s.SourceAssetID || p.BuilderID != "" {
			return fmt.Errorf("uploaded source mismatch")
		}
	case "parameterized_builder":
		if !validText(p.BuilderID) || p.AssetID != "" || s.SourceAssetID != "" {
			return fmt.Errorf("invalid builder source")
		}
	default:
		return fmt.Errorf("unknown source mode")
	}
	w := s.WavelengthNM
	if s.Engine != "heat" || w != (Wavelength{}) {
		if !finite(w.Start) || !finite(w.Stop) || w.Start <= 0 || w.Stop < w.Start || w.Points < 1 || w.Points > 10001 || (w.Points == 1) != (w.Start == w.Stop) {
			return fmt.Errorf("invalid wavelength grid")
		}
	}
	if len(s.Parameters) < 1 || len(s.Parameters) > 16 || len(s.Candidates) < 1 || len(s.Candidates) > 64 || len(s.Corners) < 1 || len(s.Corners) > 9 || len(s.GoalsV2) < 1 || len(s.GoalsV2) > 16 || len(s.PortMappings) > 128 || len(s.UpstreamArtifacts) > 64 || len(s.Assumptions) > 32 || s.MaxTrials != len(s.Candidates)*len(s.Corners) || s.MaxTrials > b.MaxTrials {
		return fmt.Errorf("invalid v2 dimensions or trial budget")
	}
	for _, v := range s.Assumptions {
		if !validText(v) {
			return fmt.Errorf("invalid assumption")
		}
	}
	params := map[string]bool{}
	for _, v := range s.Parameters {
		if !validText(v.Name) || params[v.Name] || !validText(v.TargetObject) || !validText(v.Property) || !validText(v.Unit) || v.Bounds != nil && (len(v.Bounds) != 2 || !within(v.Bounds[0], v.Bounds[0], v.Bounds[1]) || !finite(v.Bounds[1])) {
			return fmt.Errorf("invalid parameter or bounds")
		}
		params[v.Name] = true
	}
	corners := map[string]bool{}
	for _, c := range s.Corners {
		if !validText(c.ID) || corners[c.ID] || c.Offsets == nil {
			return fmt.Errorf("invalid corner")
		}
		corners[c.ID] = true
		for k, v := range c.Offsets {
			if !params[k] || !finite(v) || c.ID == "nominal" && v != 0 {
				return fmt.Errorf("invalid corner offset")
			}
		}
	}
	if !corners["nominal"] {
		return fmt.Errorf("missing nominal corner")
	}
	ids := map[string]bool{}
	for _, c := range s.Candidates {
		if !validText(c.ID) || ids[c.ID] || len(c.Values) != len(params) {
			return fmt.Errorf("invalid candidate tuple")
		}
		ids[c.ID] = true
		for _, v := range s.Parameters {
			x, ok := c.Values[v.Name]
			for _, corner := range s.Corners {
				y := x + corner.Offsets[v.Name]
				if !ok || !finite(y) || v.Bounds != nil && !within(y, v.Bounds[0], v.Bounds[1]) {
					return fmt.Errorf("missing or out of bounds parameter %s", v.Name)
				}
			}
		}
	}
	if k := s.SolverSettings; k != nil {
		if k.MeshAccuracy != nil && (*k.MeshAccuracy < 1 || *k.MeshAccuracy > 8) || k.NumModes != nil && (*k.NumModes < 1 || *k.NumModes > 128) || k.SimulationTimeFS != nil && (!finite(*k.SimulationTimeFS) || *k.SimulationTimeFS <= 0) || k.AutoShutoffMin != nil && (!within(*k.AutoShutoffMin, 0, 1) || *k.AutoShutoffMin == 0) || k.BoundaryCondition != "" && !validText(k.BoundaryCondition) {
			return fmt.Errorf("invalid solver settings")
		}
	}
	ports := map[string]bool{}
	for _, m := range s.PortMappings {
		if !validText(m.PortID) || ports[m.PortID] || !validText(m.MonitorObject) || !validText(m.ResultDataset) || m.ModeIndex < 1 || m.ModeIndex > 128 || !member(m.Direction, "", "forward", "backward") {
			return fmt.Errorf("invalid port mapping")
		}
		ports[m.PortID] = true
	}
	for _, a := range s.UpstreamArtifacts {
		if !validArtifact(a) {
			return fmt.Errorf("invalid upstream artifact")
		}
	}
	goals := map[string]bool{}
	for _, g := range s.GoalsV2 {
		if !validText(g.ID) || goals[g.ID] || !validText(g.Metric) || !member(g.Comparator, "lte", "gte") || !finite(g.Threshold) || g.BandNM != nil && (len(g.BandNM) != 2 || !within(g.BandNM[0], w.Start, w.Stop) || !within(g.BandNM[1], g.BandNM[0], w.Stop)) {
			return fmt.Errorf("invalid goal or band")
		}
		for _, v := range []string{g.Unit, g.PortIn, g.PortOut} {
			if v != "" && !validText(v) {
				return fmt.Errorf("invalid goal metadata")
			}
		}
		goals[g.ID] = true
	}
	return nil
}

func validateAssets(st *State, run Run, s Spec) error {
	if s.Version == "1.0" && s.ExecutionMode == "lumerical" && s.SourceAssetID == "" {
		return fmt.Errorf("native v1 requires a source asset")
	}
	if s.SourceAssetID != "" {
		a, ok := st.Assets[s.SourceAssetID]
		kind := "fsp"
		if s.Version == "2.0" {
			switch s.Engine {
			case "heat":
				kind = "ldev"
			case "interconnect":
				kind = "icp"
			case "mode_fde", "mode_eme", "mode_varfdtd":
				kind = "lms"
			}
		}
		if !ok || a.ProjectID != run.ProjectID || s.ExecutionMode == "lumerical" && a.Kind != kind {
			return fmt.Errorf("missing, foreign or incompatible project source")
		}
	}
	for _, v := range s.UpstreamArtifacts {
		a, ok := st.Assets[v.AssetID]
		if !ok || a.ProjectID != run.ProjectID || a.Kind != artifactKinds[v.Role] || v.SHA256 != "" && v.SHA256 != a.SHA256 {
			return fmt.Errorf("invalid upstream artifact ownership, type or digest")
		}
	}
	return nil
}

// encoding/json otherwise silently converts null numeric entries to zero.
// Keep strict unknown-field handling when decoding the nested v2 records.
func decodeRecord(data []byte, target any, required ...string) error {
	d := json.NewDecoder(bytes.NewReader(data))
	d.DisallowUnknownFields()
	if err := d.Decode(target); err != nil {
		return err
	}
	var fields map[string]any
	if err := json.Unmarshal(data, &fields); err != nil {
		return err
	}
	for _, key := range required {
		if fields[key] == nil {
			return fmt.Errorf("missing %s", key)
		}
	}
	for key, value := range fields {
		if value == nil && key != "failed_gates" {
			return fmt.Errorf("null %s", key)
		}
		switch v := value.(type) {
		case map[string]any:
			for _, element := range v {
				if element == nil {
					return fmt.Errorf("null entry in %s", key)
				}
			}
		case []any:
			for _, element := range v {
				if element == nil {
					return fmt.Errorf("null entry in %s", key)
				}
			}
		}
	}
	return nil
}
func (g *GoalV2) UnmarshalJSON(data []byte) error {
	type plain GoalV2
	return decodeRecord(data, (*plain)(g), "threshold")
}
func (c *Candidate) UnmarshalJSON(data []byte) error {
	type plain Candidate
	return decodeRecord(data, (*plain)(c), "values")
}
func (c *Corner) UnmarshalJSON(data []byte) error {
	type plain Corner
	return decodeRecord(data, (*plain)(c), "offsets")
}
func (c *CandidateResult) UnmarshalJSON(data []byte) error {
	type plain CandidateResult
	return decodeRecord(data, (*plain)(c), "numeric_passes", "metrics_map", "goal_verdicts")
}
