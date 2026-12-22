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
        self.assertLess(f["photonpilot_gated_multifidelity"],f["grid_or_random"])
        # This seed does not beat the deterministic optimizer's lucky first L2-only sample.
        self.assertIsNotNone(f["optimizer_no_gates"])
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
