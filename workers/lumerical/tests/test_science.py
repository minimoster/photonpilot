import copy
import json
import math
import unittest
from pathlib import Path

from photonpilot_worker import demo
from photonpilot_worker.lumerical import _vector, interpolate
from photonpilot_worker.science import power_point, summarize, validate_spec


def spec():
    return {"version": "1.0", "template": "mzi-width-sweep", "wavelength_nm": {"start": 1500, "stop": 1600, "points": 11}, "widths_um": [1.35, 1.5, 1.75, 2.0], "arm_length_um": 200, "width_error_nm": 10, "input_mode": "TE0", "metric": "output_contrast", "drive_policy": "fixed_nominal", "goals": {"nominal_er_db": 30, "max_delta_er_db": 5, "max_il_db": 1}, "max_trials": 12, "execution_mode": "demo"}


class ScientificContractTest(unittest.TestCase):
    def test_demo_is_labeled_and_conserves_passive_power(self):
        result = demo.simulate(spec(), delay=0)
        self.assertEqual(result["provenance"], "analytic-demo")
        self.assertEqual(result["validation_status"], "demo_only")
        self.assertEqual(len(result["spectra"]), 12)
        for spectrum in result["spectra"]:
            for point in spectrum["points"]:
                self.assertLessEqual(point["p3"] + point["p4"], 1)
                self.assertTrue(math.isfinite(point["er_db"]))

    def test_paired_er_difference_is_not_difference_of_minima(self):
        s = spec()
        s["widths_um"], s["max_trials"], s["wavelength_nm"]["points"] = [2.0], 3, 3
        def row(w, er):
            ratio = 10 ** (er / 10)
            return power_point(w, 0.9 * ratio / (1 + ratio), 0.9 / (1 + ratio))
        spectra = []
        for corner, ers in [(0, [20, 30, 40]), (-10, [40, 30, 20]), (10, [20, 30, 40])]:
            spectra.append({"width_um": 2.0, "corner_nm": corner, "points": [row(w, er) for w, er in zip([1500, 1550, 1600], ers)]})
        result = summarize(s, spectra, "analytic-demo")
        self.assertAlmostEqual(result["metrics"][0]["er_change_max_db"], 20)
        self.assertAlmostEqual(result["metrics"][0]["er_min_db"], 20)

    def test_missing_corner_and_altered_derived_metric_rejected(self):
        result = demo.simulate(spec(), delay=0)
        with self.assertRaises(ValueError):
            summarize(spec(), result["spectra"][:-1], "analytic-demo")
        result["spectra"][0]["points"][0]["er_db"] += 1
        with self.assertRaises(ValueError):
            summarize(spec(), result["spectra"], "analytic-demo")

    def test_no_port_switching_or_zero_floor_fabrication(self):
        self.assertLess(power_point(1550, 0.1, 0.8)["er_db"], 0)
        with self.assertRaises(ValueError):
            power_point(1550, 0.9, 0)

    def test_finite_budget_and_drive_policy(self):
        for key, value in [("width_error_nm", float("nan")), ("max_trials", 4), ("drive_policy", "retune_each_corner")]:
            bad = spec()
            bad[key] = value
            with self.assertRaises(ValueError):
                validate_spec(bad)

    def test_mode_columns_require_explicit_selection(self):
        with self.assertRaises(ValueError):
            _vector([[0.8, 0.1], [0.7, 0.2]])
        self.assertEqual(_vector([[0.8, 0.1], [0.7, 0.2]], 0), [0.8, 0.7])

    def test_spectrum_interpolation_does_not_extrapolate(self):
        self.assertAlmostEqual(interpolate([1500, 1600], [0.8, 0.9], 1550), 0.85)
        with self.assertRaises(ValueError):
            interpolate([1500, 1600], [0.8, 0.9], 1650)

    def test_live_run_never_falls_back_to_demo(self):
        s = spec()
        s["execution_mode"] = "lumerical"
        with self.assertRaises(ValueError):
            demo.simulate(s, delay=0)

    def test_nan_metrics_and_shifted_whole_grid_are_rejected(self):
        result = demo.simulate(spec(), delay=0)
        result["spectra"][0]["points"][0]["er_db"] = float("nan")
        with self.assertRaises(ValueError):
            summarize(spec(), result["spectra"], "analytic-demo")
        result = demo.simulate(spec(), delay=0)
        for spectrum in result["spectra"]:
            for point in spectrum["points"]:
                point["wavelength_nm"] += 1
        with self.assertRaises(ValueError):
            summarize(spec(), result["spectra"], "analytic-demo")
        with self.assertRaises(ValueError):
            power_point(float("nan"), 0.8, 0.1)

    def test_numeric_contract_matches_go_types_and_provenance(self):
        s = spec()
        s["max_trials"] = 12.0
        with self.assertRaises(ValueError):
            validate_spec(s)
        result = demo.simulate(spec(), delay=0)
        with self.assertRaises(ValueError):
            summarize(spec(), result["spectra"], "lumerical")


if __name__ == "__main__":
    unittest.main()
