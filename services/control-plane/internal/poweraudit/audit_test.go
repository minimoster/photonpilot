package poweraudit

import (
	"bytes"
	"encoding/json"
	"fmt"
	"math"
	"strconv"
	"strings"
	"testing"
)

const columns = "device,model_id,provenance,points,state,drive_mw,target,wavelength_nm,p3,p4\n"

func synthetic(count int, skip func(string, float64) bool) string {
	// Independent fixture: hot targets P4, cold targets P3. The worst edge
	// is not one of the usual three wavelength anchors.
	var data strings.Builder
	data.WriteString(columns)
	for i := count - 1; i >= 0; i-- {
		nm := 1500 + float64(i)*100/float64(count-1)
		for _, state := range []string{"hot", "cold"} {
			if skip != nil && skip(state, nm) {
				continue
			}
			drive, target, p3, p4 := 0.0, "p3", .8, .00032
			if state == "hot" {
				drive, target, p3, p4 = 24.5, "p4", .0002, .8
			}
			if nm == 1599 {
				if state == "hot" {
					p3 = .0008
				} else {
					p4 = .002
				}
			}
			fmt.Fprintf(&data, "mzi,fixture,external,%d,%s,%g,%s,%g,%g,%g\n", count, state, drive, target, nm, p3, p4)
		}
	}
	return data.String()
}

func read(t *testing.T, data string) *Report {
	t.Helper()
	r, err := Read([]byte(data), Source{Name: "test.csv"})
	if err != nil {
		t.Fatal(err)
	}
	if _, err := json.Marshal(r); err != nil {
		t.Fatal(err)
	}
	return r
}

func check(t *testing.T, r *Report, key, status string) Check {
	t.Helper()
	for _, c := range r.Checks {
		if c.Key != key {
			continue
		}
		if c.Status != status {
			t.Fatalf("%s: want %s, got %s", key, status, c.Status)
		}
		if status == "incomplete" && (c.DB != nil || c.Wavelength != nil) {
			t.Fatalf("invented extrema: %+v", c)
		}
		return c
	}
	t.Fatalf("missing check %s", key)
	return Check{}
}

func assertValue(t *testing.T, r *Report, key string, status string, db, nm float64) {
	t.Helper()
	c := check(t, r, key, status)
	if c.DB == nil || c.Wavelength == nil || math.Abs(*c.DB-db) > 1e-8 || math.Abs(*c.Wavelength-nm) > 1e-8 {
		t.Fatalf("%s expected %g dB @ %g; got %+v", key, db, nm, c)
	}
}

func TestSamePortERIsNotBandContrast(t *testing.T) {
	for _, n := range []int{101, 501, 1001} {
		t.Run(strconv.Itoa(n), func(t *testing.T) {
			data := "\ufeff" + strings.ReplaceAll(synthetic(n, nil), "\n", "\r\n")
			r := read(t, data)
			if r.GridPoints != n || r.Status != "outside" || r.ModelID != "fixture" || r.Provenance != "external" || r.Validation != "needs_review" ||
				r.Source.SHA256 != Digest([]byte(data)) || len(r.Spectra) != 2 || len(r.Checks) != 6 {
				t.Fatal("bad metadata")
			}
			assertValue(t, r, "p3_er", "within", 36.0205999133, 1550)
			assertValue(t, r, "p4_er", "within", 33.9794000867, 1550)
			assertValue(t, r, "cold_contrast", "outside", 26.0205999133, 1599)
			assertValue(t, r, "hot_contrast", "within", 30, 1599)
			assertValue(t, r, "cold_il", "observed", .96910013008, 1500)
			assertValue(t, r, "hot_il", "observed", .96910013008, 1500)
			if r.Spectra[0].Points[0].Wavelength != 1500 || len(r.Spectra[0].Points) != n {
				t.Fatal("not sorted on output")
			}
		})
	}
}
func TestIncompletenessIsLocal(t *testing.T) {
	r := read(t, synthetic(101, func(s string, nm float64) bool { return s == "hot" && nm == 1599 }))
	if r.Status != "incomplete" || len(r.Spectra[1].Missing) != 1 || r.Spectra[1].Missing[0] != 1599 {
		t.Fatal("missing point not reported")
	}
	check(t, r, "hot_contrast", "incomplete")
	check(t, r, "hot_il", "incomplete")
	assertValue(t, r, "cold_contrast", "outside", 26.0205999133, 1599)
	check(t, r, "p3_er", "within")
	check(t, r, "p4_er", "within")
	r = read(t, synthetic(101, func(s string, nm float64) bool { return nm == 1550 }))
	for _, key := range []string{"cold_contrast", "hot_contrast", "p3_er", "p4_er"} {
		check(t, r, key, "incomplete")
	}
	r = read(t, synthetic(101, func(s string, nm float64) bool { return s == "cold" }))
	if r.Spectra[0].Drive != nil || r.Spectra[0].Target != "" || len(r.Spectra[0].Missing) != 101 {
		t.Fatal("fabricated an absent state")
	}
	check(t, r, "p3_er", "incomplete")
	check(t, r, "p4_er", "incomplete")
	check(t, r, "hot_contrast", "within")
}

func TestReversedRoutingRetainsSign(t *testing.T) {
	data := strings.ReplaceAll(synthetic(101, nil), "cold,0,p3", "cold,0,p4")
	data = strings.ReplaceAll(data, "hot,24.5,p4", "hot,24.5,p3")
	r := read(t, data)
	assertValue(t, r, "cold_contrast", "outside", -33.9794000867, 1500)
	assertValue(t, r, "hot_contrast", "outside", -36.0205999133, 1500)
	check(t, r, "p3_er", "within")
}

func TestMMIUsesLinearPowerAndIndependentExtrema(t *testing.T) {
	var data strings.Builder
	data.WriteString(columns)
	for nm := 1500; nm <= 1600; nm++ {
		p3, p4 := .49, .49
		if nm == 1508 {
			p3, p4 = .45, .45
		}
		if nm == 1571 {
			p3, p4 = .48, .51
		}
		fmt.Fprintf(&data, "mmi,模型A,external,101,passive,0,sum,%d,%g,%g\n", nm, p3, p4)
	}
	r := read(t, data.String())
	if len(r.Checks) != 2 || len(r.Spectra) != 1 {
		t.Fatal("MMI treated as switch")
	}
	assertValue(t, r, "mmi_il", "outside", -10*math.Log10(.9), 1508)
	assertValue(t, r, "mmi_imbalance", "outside", 10*math.Log10(.51/.48), 1571)
	r = read(t, strings.Replace(data.String(), "mmi,模型A,external,101,passive,0,sum,1508,0.45,0.45\n", "", 1))
	check(t, r, "mmi_il", "incomplete")
	check(t, r, "mmi_imbalance", "incomplete")
}

func TestMalformedOrMixedEvidenceRejected(t *testing.T) {
	good := synthetic(101, nil)
	changes := [][2]string{
		{"model_id", "something_else"}, {"external", "lumerical"}, {"101", "102"}, {"hot,24.5", "hot,23"},
		{"hot,24.5", "hot,0"}, {"hot,24.5,p4", "hot,24.5,p3"}, {"cold,0", "cold,4"}, {"mzi", "mmi"},
		{"fixture", "another-model"}, {"external", "analytic-demo"}, {"101", "501"}, {"fixture", "=1+2"},
		{"1600", "1601"}, {"1600", "1599.9"}, {"1600", "1599"}, {"1600", "NaN"}, {"hot", "unknown"},
		{"0.0002", "-1"}, {"0.0002", "0"}, {"0.0002", "Inf"}, {"0.0002", "NaN"}, {"0.0002", "0.5"},
		{"0.0002", "0x1p-3"}, {"0.0002", ""}, {"0.0002", "5.0,6.0"}, {"0.0002", "\""},
	}
	for _, pair := range changes {
		changed := strings.Replace(good, pair[0], pair[1], 1)
		if changed == good {
			t.Fatal("missing case: ", pair)
		}
		if _, err := Read([]byte(changed), Source{}); err == nil {
			t.Errorf("accepted %q", pair)
		}
	}
	same := strings.ReplaceAll(good, "hot,24.5,p4", "hot,24.5,p3")
	if _, err := Read([]byte(same), Source{}); err == nil {
		t.Fatal("accepted matching targets")
	}
	for _, data := range [][]byte{nil, []byte(columns), {0xff}, bytes.Repeat([]byte("a"), MaxBytes+1)} {
		if _, err := Read(data, Source{}); err == nil {
			t.Fatal("empty/oversized/non-UTF8 data accepted")
		}
	}
}
func TestExamplesStaySynthetic(t *testing.T) {
	for _, d := range []string{"mzi", "mmi"} {
		r := read(t, string(Example(d)))
		if r.Validation != "demo_only" || r.Provenance != "analytic-demo" || r.Source.AssetID != "" {
			t.Fatal("demo source was elevated")
		}
		if d == "mzi" {
			assertValue(t, r, "cold_contrast", "outside", 26.0205999133, 1600)
		} else if r.Status != "within" {
			t.Fatal(r.Status)
		}
	}
	if Example("unknown") != nil {
		t.Fatal("fallback to another device")
	}
}
func TestInclusiveLimitAndNoRoundingBeforeGate(t *testing.T) {
	var r Report
	for _, v := range []float64{27, 26.99999} {
		r.add(Check{Key: "cold_contrast", Operator: "gte", DB: ptr(v), Limit: ptr(27)})
	}
	if r.Checks[0].Status != "within" || r.Checks[1].Status != "outside" {
		t.Fatal("rounded before screening")
	}
}
