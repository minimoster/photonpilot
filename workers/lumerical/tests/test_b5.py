import unittest
from dataclasses import replace
from unittest.mock import patch

from benchmarks.photonbench_mini.runner import B5_UNGATED, BASELINES, TASKS, run_task

TASK = next(t for t in TASKS if t.id.startswith("B5"))


class PairedTest(unittest.TestCase):
    def test_initial_design(self):
        arms = [run_task(TASK, m, 0) for m in (B5_UNGATED, BASELINES[2])]
        self.assertEqual([r["budget"] for r in arms], [700, 700])
        self.assertEqual([[z["proxy_level"] for z in r["trace"][:8]] for r in arms],
                         [[0]*8, [0]*8])
        self.assertEqual(arms[0]["trace"][:8], arms[1]["trace"][:8])

    def test_identical_safe_search_and_unsafe_final(self):
        def trial(task, w, level, length):
            return dict(width_um=w, arm_length_um=length, proxy_level=level,
                        score=1., numeric_pass=True, physics_ok=level != unsafe_level,
                        failed_gates=[] if level != unsafe_level else ["trap"])

        with patch("benchmarks.photonbench_mini.runner.trial", trial):
            for unsafe_level in (None, 2):
                off, on = [run_task(replace(TASK, budget=166), m, 4)
                           for m in (B5_UNGATED, BASELINES[2])]
                self.assertEqual(off["trace"], on["trace"])
                self.assertEqual({r["proxy_level"] for r in off["trace"]}, {0, 1, 2})
                for arm in (off, on):
                    self.assertEqual(arm["cost_used"], 166)
                    self.assertEqual(arm["first_qualified_cost"], 166 if unsafe_level is None else None)
                self.assertEqual(on["unsafe_accepted"], 0)
                self.assertEqual(off["unsafe_accepted"], int(unsafe_level == 2))

    def test_unexecuted_and_misses(self):
        from benchmarks.photonbench_mini.b5_paired import compare, outcome, summarize
        skip = outcome(run_task(replace(TASK, budget=0), B5_UNGATED))
        miss = outcome(run_task(replace(TASK, budget=8), B5_UNGATED))
        hit = dict(miss, first_qualified_cost=166, termination="success")
        self.assertEqual(compare(skip, hit), "unpaired")
        self.assertEqual(compare(miss, miss), "tie")
        self.assertEqual(compare(miss, hit), "loss")
        self.assertEqual(compare(hit, dict(hit, first_qualified_cost=200)), "win")
        self.assertIsNone(summarize([skip])["success_rate"])
        totals = summarize([skip, miss, hit])
        self.assertEqual((totals["unexecuted"], totals["no_solution"], totals["success_rate"]),
                         (1, 1, .5))

    def test_acceptance_is_observed_independently(self):
        def run(method):
            finals = iter([False, True])

            def trial(task, w, level, length):
                safe = level != 2 or next(finals)
                return dict(width_um=w, arm_length_um=length, proxy_level=level,
                            score=1., numeric_pass=True, physics_ok=safe,
                            failed_gates=[] if safe else ["trap"])

            with patch("benchmarks.photonbench_mini.runner.trial", trial):
                return run_task(TASK, method, 4)

        gated = run(BASELINES[2])
        self.assertEqual([z["physics_ok"] for z in gated["trace"] if z["proxy_level"] == 2],
                         [False, True])
        self.assertEqual((gated["unsafe_evaluations"], gated["unsafe_accepted"]), (1, 0))
        self.assertTrue(gated["picked"]["physics_ok"])
        self.assertEqual(gated["first_qualified_cost"], gated["cost_used"])

        off = run(B5_UNGATED)
        with patch("benchmarks.photonbench_mini.runner._accept_b5", return_value=True):
            faulty = run(BASELINES[2])
        for result in (off, faulty):
            self.assertEqual(result["unsafe_accepted"], 1)
            from benchmarks.photonbench_mini.b5_paired import outcome, summarize
            unsafe = outcome(result)
            self.assertEqual(unsafe["termination"], "unsafe_accepted")
            totals = summarize([unsafe])
            self.assertEqual((totals["no_solution"], totals["success_rate"]), (0, 0))
            self.assertFalse(result["picked"]["physics_ok"])
            self.assertIsNone(result["first_qualified_cost"])
            self.assertEqual(result["trace"], gated["trace"][:result["attempts"]])
            self.assertEqual(result["cost_used"], result["trace"][-1]["cumulative_cost"])
            self.assertLess(result["cost_used"], gated["cost_used"])

    def test_evaluation_without_acceptance_and_errors(self):
        from benchmarks.photonbench_mini.b5_paired import outcome, summarize
        from benchmarks.photonbench_mini.runner import DependencyMissing

        def trial(task, w, level, length):
            return dict(width_um=w, arm_length_um=length, proxy_level=level,
                        score=1., numeric_pass=True, physics_ok=True, failed_gates=[])

        with patch("benchmarks.photonbench_mini.runner.trial", trial), patch(
                "benchmarks.photonbench_mini.runner._accept_b5", return_value=False):
            miss = run_task(replace(TASK, budget=166), B5_UNGATED, 4)
        self.assertEqual(miss["trace"][-1]["proxy_level"], 2)
        self.assertEqual(miss["cost_used"], 166)
        self.assertIsNone(miss["picked"])
        self.assertIsNone(miss["first_qualified_cost"])
        self.assertEqual(miss["unsafe_accepted"], 0)
        for error in (DependencyMissing, RuntimeError):
            with patch("benchmarks.photonbench_mini.runner.trial", side_effect=error("test")):
                with self.assertRaises(error):
                    run_task(TASK, BASELINES[2])
        spare = outcome(run_task(replace(TASK, budget=17), B5_UNGATED))
        skip = outcome(run_task(replace(TASK, budget=0), B5_UNGATED))
        self.assertEqual(spare["termination"], "stalled")
        self.assertEqual(outcome(miss)["termination"], "budget_exhausted")
        self.assertEqual((skip["status"], skip["attempts"], skip["cost_used"]), ("not_run", 0, 0))
        failures = [outcome(dict(status=s, attempts=1, cost_used=1, reason="test"))
                    for s in ("dependency_missing", "error")]
        totals = summarize([outcome(miss), spare, skip, *failures])
        self.assertEqual((totals["no_solution"], totals["unexecuted"], totals["cost_used"]),
                         (2, 1, 166 + spare["cost_used"] + 2))
        self.assertEqual((totals["dependency_missing"], totals["error"]), (1, 1))
        unknown = outcome(dict(status="error", reason="unknown progress"))
        totals = summarize([unknown, *failures])
        self.assertIsNone(totals["attempts"])
        self.assertIsNone(totals["cost_used"])
        self.assertEqual(totals["known_cost_used"], 2)
        self.assertIsNone(totals["success_rate"])

    def test_pair_interruption(self):
        from benchmarks.photonbench_mini.b5_paired import group
        from benchmarks.photonbench_mini.runner import DependencyMissing

        screen = dict(width_um=1., arm_length_um=150., proxy_level=0, score=1.,
                      numeric_pass=False, physics_ok=True, failed_gates=[])
        with patch("benchmarks.photonbench_mini.b5_paired.range", return_value=[0]):
            self.assertEqual(group(replace(TASK, budget=0))["status"], "not_run")
            with patch("benchmarks.photonbench_mini.runner.trial",
                       side_effect=[FloatingPointError("interrupted"), screen]):
                partial = group(replace(TASK, budget=1))
            self.assertEqual(partial["status"], "partial")
            self.assertEqual(partial["gated_counts"]["unpaired"], 1)
            self.assertEqual(partial["totals"]["on"]["budget_exhausted"], 1)
        for error, status in [(DependencyMissing, "dependency_missing"), (FloatingPointError, "error")]:
            with patch("benchmarks.photonbench_mini.b5_paired.range", return_value=[0]), patch(
                    "benchmarks.photonbench_mini.runner.trial",
                    side_effect=[screen, error("interrupted"), error("before first result")]):
                report = group(replace(TASK, budget=2))
            self.assertEqual(report["status"], "failed")
            self.assertEqual(report["gated_counts"]["unpaired"], 1)
            arm = report["pairs"][0]["off"]
            self.assertEqual((arm["status"], arm["reason"]), (status, "interrupted"))
            self.assertEqual((arm["attempts"], arm["cost_used"]), (1, 1))
            self.assertEqual(report["totals"]["off"]["no_solution"], 0)
        with patch("benchmarks.photonbench_mini.runner.trial", side_effect=RuntimeError("bug")):
            with self.assertRaisesRegex(RuntimeError, "bug"):
                group(TASK)
