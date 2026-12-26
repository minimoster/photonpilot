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
        hit = dict(miss, first_qualified_cost=166)
        self.assertEqual(compare(skip, hit), "unpaired")
        self.assertEqual(compare(miss, miss), "tie")
        self.assertEqual(compare(miss, hit), "loss")
        self.assertEqual(compare(hit, dict(hit, first_qualified_cost=200)), "win")
        self.assertIsNone(summarize([skip])["success_rate"])
        totals = summarize([skip, miss, hit])
        self.assertEqual((totals["unexecuted"], totals["no_solution"], totals["success_rate"]),
                         (1, 1, .5))
