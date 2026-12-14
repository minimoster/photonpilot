package poweraudit

import "math"

func ptr(v float64) *float64 { return &v }

// A partial trace cannot establish a full-band extremum. A missing band-edge
// point does not erase an independently verifiable pair at the center.
func (r *Report) add(check Check) {
	switch {
	case check.DB == nil:
		check.Status = "incomplete"
		r.Status = "incomplete"
	case check.Operator == "observe":
		check.Status = "observed"
	default:
		check.Status = "within"
		// Suppress only floating-point round-off at an inclusive boundary.
		margin := *check.DB - *check.Limit
		if check.Operator == "lte" {
			margin = -margin
		}
		if margin < -1e-10 {
			check.Status = "outside"
			if r.Status != "incomplete" {
				r.Status = "outside"
			}
		}
	}
	r.Checks = append(r.Checks, check)
}

func (r *Report) evaluate(groups []*samples) {
	for _, g := range groups {
		s := Series{State: g.state, Drive: g.drive, Target: g.target, Points: []Point{}, Missing: []float64{}}
		var worstRatio, worstIL Point
		for i := 0; i < r.GridPoints; i++ {
			row, ok := g.rows[i]
			if !ok {
				s.Missing = append(s.Missing, gridNM(i, r.GridPoints))
				continue
			}
			if len(s.Points) == 0 || row.IL > worstIL.IL {
				worstIL = row
			}
			if len(s.Points) == 0 || r.Device == "mmi" && row.Ratio > worstRatio.Ratio || r.Device == "mzi" && row.Ratio < worstRatio.Ratio {
				worstRatio = row
			}
			s.Points = append(s.Points, row)
		}
		r.Spectra = append(r.Spectra, s)
		il := Check{Key: g.state + "_il", Operator: "observe"}
		ratio := Check{Key: g.state + "_contrast", Operator: "gte", Limit: ptr(bandContrastMin)}
		if r.Device == "mmi" {
			il = Check{Key: "mmi_il", Operator: "lte", Limit: ptr(mmiILMax)}
			ratio = Check{Key: "mmi_imbalance", Operator: "lte", Limit: ptr(mmiImbalanceMax)}
		}
		if len(s.Missing) == 0 {
			il.DB, il.Wavelength = &worstIL.IL, &worstIL.Wavelength
			ratio.DB, ratio.Wavelength = &worstRatio.Ratio, &worstRatio.Wavelength
		}
		r.add(ratio)
		r.add(il)
	}
	if r.Device == "mzi" {
		cold, coldOK := groups[0].rows[r.GridPoints/2]
		hot, hotOK := groups[1].rows[r.GridPoints/2]
		for _, port := range []struct {
			key       string
			cold, hot float64
		}{
			{"p3_er", cold.P3, hot.P3}, {"p4_er", cold.P4, hot.P4},
		} {
			er := Check{Key: port.key, Operator: "gte", Limit: ptr(centerERMin)}
			if coldOK && hotOK {
				er.Wavelength = ptr(centerNM)
				er.DB = ptr(10 * math.Abs(math.Log10(port.cold)-math.Log10(port.hot)))
			}
			r.add(er)
		}
	}
}
