package poweraudit

import (
	"bytes"
	"encoding/csv"
	"math"
	"strconv"
)

// Example returns a deterministic, explicitly synthetic table. Both preview
// and export pass through exactly the same CSV format and audit path.
func Example(device string) []byte {
	if device != "mmi" && device != "mzi" {
		return nil
	}
	var out bytes.Buffer
	writer := csv.NewWriter(&out)
	_ = writer.Write(header)
	for wl := startNM; wl <= stopNM; wl++ {
		x := float64(wl-centerNM) / 50
		write := func(state, drive, target string, p3, p4 float64) {
			_ = writer.Write([]string{device, "example-" + device, "analytic-demo", "101", state, drive, target,
				strconv.Itoa(wl), strconv.FormatFloat(p3, 'g', 12, 64), strconv.FormatFloat(p4, 'g', 12, 64)})
		}
		if device == "mmi" {
			total := .98 - .025*x*x
			imbalance := .08 + .09*x*x + .02*x
			p4 := total / (1 + math.Pow(10, imbalance/10))
			write("passive", "0", "sum", total-p4, p4)
		} else {
			// A weak band edge in the cold state, despite good same-port ER.
			write("cold", "0", "p3", .8, .00032+.00168*x*x*(.72+.28*x))
			write("hot", "25", "p4", .0002+.0006*x*x*(.75-.25*x), .8)
		}
	}
	writer.Flush()
	return out.Bytes()
}
