import json
import tempfile
from unittest.mock import patch
import unittest
from pathlib import Path
from benchmarks.photonbench_mini.report import markdown,write_reports
from benchmarks.photonbench_mini.runner import build_report, run_task
from photonpilot_worker.solvers.l1_fdms import DependencyMissing


class EnvironmentTest(unittest.TestCase):
    def test_v2_source(self):
        from benchmarks.photonbench_mini.v2 import run
        data = run(seed=42)
        self.assertEqual(data["validation_status"], "demo_only")
        self.assertIn("git_dirty", data["environment"])
        self.assertIn("os_version", data["environment"])

    def test_git_state(self):
        from benchmarks.photonbench_mini.report import report_environment
        sha = "a" * 40
        for status, dirty in [(b"", False), (b"?? private", True), (OSError(), None)]:
            with patch("subprocess.check_output", side_effect=[b"", sha.encode(), status]):
                env = report_environment()
                self.assertEqual(env["git_sha"], sha)
                self.assertIs(env["git_dirty"], dirty)
                self.assertNotIn("private", str(env))
        for outputs in [[FileNotFoundError()], [b"nested/"], [b"", b"invalid"]]:
            with patch("subprocess.check_output", side_effect=outputs):
                env = report_environment()
                self.assertIsNone(env["git_sha"])
                self.assertIsNone(env["git_dirty"])


class ThermalReportTest(unittest.TestCase):
    def test_b6_execution_and_selection(self):
        # Skip the unrelated 20-seed optimizer sweep in this reporting test.
        def run(task, method, *args):
            if task.id.startswith("B5") and args:
                return dict(first_qualified_cost=None, cost_used=0, attempts=0,
                            unsafe_accepted=0, trace=[])
            return run_task(task, method, *args)

        for power, verdict in [(None, "dependency_missing"), (24, "no candidate"), (20, "pass")]:
            missing = power is None
            def thermal(width, length):
                if missing:
                    raise DependencyMissing("SciPy unavailable")
                return dict(p_pi_mw=power, relative_thermal_crosstalk=.01)

            with self.subTest(verdict=verdict), patch(
                "photonpilot_worker.solvers.l1_fdms.thermal", thermal
            ), patch("benchmarks.photonbench_mini.runner.run_task", run):
                report = build_report()
                data = json.loads(json.dumps(report, allow_nan=False))
                md = markdown(report)
                self.assertEqual(data["status"], "partial" if missing else "ok")
                self.assertIn("Status: " + data["status"], md)
                task = next(t for t in data["tasks"] if t["task_id"].startswith("B6"))
                for name, result in task["baselines"].items():
                    row = next(s for s in md.splitlines() if s.startswith(f"| B6_") and f"| {name} |" in s)
                    if name == "photonpilot_pi_live":
                        self.assertEqual(result["status"], "not_run")
                        self.assertIn("not_run", row)
                        continue
                    self.assertIn(f"| {verdict} |", row)
                    self.assertEqual(result["status"], "dependency_missing" if missing else "ok")
                    self.assertEqual(result["attempts"], 0 if missing else task["budget"])
                    self.assertEqual(result["cost_used"], result["attempts"])
                    self.assertEqual(len(result["trace"]), result["attempts"])
                    self.assertEqual(result["unsafe_evaluations"], sum(not z["physics_ok"] for z in result["trace"]))
                    self.assertEqual(result["picked"] is not None, verdict == "pass")
                    self.assertEqual(result["first_qualified_cost"] is not None, verdict == "pass")
                    if missing:
                        self.assertEqual(result["unsafe_accepted"], 0)
                        self.assertIn("SciPy", result["reason"])
                        self.assertIn("dependency_missing", md.split("## B6:")[1])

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
        self.assertEqual(self.a["validation_status"], "demo_only")
        self.assertIn("git_dirty", self.a["environment"])
        self.assertIn("os_version", self.a["environment"])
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
