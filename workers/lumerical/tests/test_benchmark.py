import tempfile
import unittest
from pathlib import Path
from benchmarks.photonbench_mini.report import markdown,write_reports
from benchmarks.photonbench_mini.runner import build_report

class BenchmarkTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.a=build_report();cls.b=build_report()
    def test_deterministic_scope_and_budget(self):
        self.assertEqual(self.a["tasks"],self.b["tasks"])
        self.assertEqual(len(self.a["tasks"]),7)
        self.assertLess(self.a["elapsed_seconds"],60)
        for task in self.a["tasks"]:
            for name,b in task["baselines"].items():
                if name=="photonpilot_pi_live":self.assertEqual(b["status"],"not_run");continue
                self.assertLessEqual(b["cost_used"],task["budget"])
                self.assertEqual(b["cost_used"],sum(r["cost"] for r in b["trace"]))
    def test_traps_and_realized_cost(self):
        findings=self.a["findings"]
        for counts in findings["gate_traps"].values():
            self.assertGreater(counts["gated_encountered"],0)
            self.assertGreater(counts["optimizer_accepted"],0)
            self.assertEqual(counts["gated_accepted"],0)
        f=findings["b5_first_qualified_cost"]
        # A single seed can fail or hit early. Assert all seed records and
        # recomputed success rather than demanding a fabricated win.
        self.assertEqual([r["seed"] for r in self.a["b5_seed_runs"]],list(range(20)))
        for method,stats in self.a["b5_statistics"].items():
            self.assertEqual(stats["success_at_cap"],sum(r["outcomes"][method]["first_qualified_cost"] is not None for r in self.a["b5_seed_runs"])/20)
        gated="photonpilot_gated_multifidelity"
        outcomes=[r["outcomes"][gated] for r in self.a["b5_seed_runs"]]
        for v in outcomes:
            self.assertEqual(v["unsafe_accepted"],0)
            self.assertEqual(v["budget_utilization"],v["cost_used"]/700)
            self.assertGreaterEqual(v["rounds"],1)
            if v["first_qualified_cost"] is None:self.assertGreaterEqual(v["cost_used"],600)
        self.assertTrue(any(v["rounds"]>1 for v in outcomes))
        self.assertGreaterEqual(self.a["b5_statistics"][gated]["success_at_cap"],.75)
        # Compare fixed seeds and never change task parameters to improve results.
        self.assertIn("optimizer_no_gates",f)
    def test_report_output_and_provenance(self):
        with tempfile.TemporaryDirectory() as d:
            write_reports(self.a,d)
            write_reports(self.b,d)
            self.assertIn("not_run",(Path(d)/"latest_report.md").read_text(encoding="utf-8"))
            self.assertIn("compact-physics-l0",(Path(d)/"latest_report.json").read_text(encoding="utf-8"))
            p=Path(d)/"latest_report.md";p.write_text("unrelated")
            with self.assertRaisesRegex(ValueError,"unrelated"):write_reports(self.a,d)


    def test_single_cause_b4(self):
        from benchmarks.photonbench_mini.tasks import TASKS,trial
        for prefix,gate in (("B4a","energy_conservation"),("B4b","solver_convergence")):
            t=next(t for t in TASKS if t.id.startswith(prefix))
            self.assertEqual(trial(t,1.8)["failed_gates"],[gate])
