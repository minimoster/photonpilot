"""Unit and live HTTP Go-Python parity tests for physics_gates_v2 (universal-gates-v2)."""
from __future__ import annotations

import copy
import json
import os
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import unittest
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from photonpilot_worker.physics_gates_v2 import (
    GATE_IDS_V2,
    RUBRIC_V2,
    attach_evidence_v2,
    evaluate_v2,
    validate_result_v2,
)
from photonpilot_worker.worker import Client, Worker


def _sample_spec() -> dict:
    return {
        "version": "2.0",
        "template": "universal-lumerical-v2",
        "execution_mode": "demo",
        "engine": "mode_fde",
        "device_pack": "strip_waveguide",
        "project_source": {"mode": "parameterized_builder", "builder_id": "strip", "stack_id": "soi_220nm"},
        "wavelength_nm": {"start": 1500.0, "stop": 1600.0, "points": 3},
        "parameters": [{"name": "width", "target_object": "core", "property": "x span", "unit": "nm", "bounds": [400.0, 600.0]}],
        "candidates": [{"id": "a", "values": {"width": 500.0}}],
        "corners": [{"id": "nominal", "offsets": {}}],
        "max_trials": 1,
        "goals_v2": [
            {"id": "loss", "metric": "il_db", "comparator": "lte", "threshold": 1.0},
            {"id": "index", "metric": "neff", "comparator": "gte", "threshold": 2.0},
        ],
    }


def _sample_result() -> dict:
    return {
        "schema_version": "2.0",
        "summary": "Synthetic fixture",
        "provenance": "analytic-demo",
        "validation_status": "demo_only",
        "candidate_results": [{
            "candidate_id": "a",
            "corner_id": "nominal",
            "metrics_map": {"il_db": 1.0, "neff": 2.4},
            "goal_verdicts": {"loss": True, "index": True},
            "loss_breakdown": {},
            "numeric_passes": True,
            "physics_ok": False,
            "failed_gates": [],
        }],
        "s_matrix": [{
            "candidate_id": "a",
            "corner_id": "nominal",
            "wavelength_nm": 1550.0,
            "port_in": "in",
            "outputs": {"out": [0.0, 0.8], "in": [0.6, 0.0]},
        }],
    }


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class PhysicsGatesV2UnitTests(unittest.TestCase):
    def test_thermal_safety(self):
        spec = dict(_sample_spec(), engine="heat")
        for low, high, domain, expected in [
            (300, 749.99, True, "needs_review"),
            (300, 750, True, "needs_review"),
            (300, 750.01, True, "fail"),
            (300, 900, True, "fail"),
            (300, 400, False, "fail"),
            (0, 400, True, "fail"),
            (400, 300, True, "fail"),
        ]:
            with self.subTest(low=low, high=high, domain=domain):
                result = _sample_result()
                result["thermal_summary"] = {"min_k": low, "max_k": high, "domain_ok": domain}
                out = attach_evidence_v2(spec, result)
                gates = {g["gate_id"]: g["status"] for g in out["evidence_bundle"]["gates"]}
                self.assertEqual(gates["thermal_safety_and_domain"], expected)
                failed = expected == "fail"
                self.assertEqual(out["physics_status"], "physically_invalid" if failed else "needs_review")
                self.assertEqual(out["evidence_bundle"]["verdict"], "rejected" if failed else "inconclusive")
                self.assertEqual(out["candidate_results"][0]["failed_gates"], ["thermal_safety_and_domain"] if failed else [])

    def test_clean_universal_result_matches_go_semantics(self):
        spec = _sample_spec()
        res = _sample_result()
        out = attach_evidence_v2(spec, res)
        self.assertEqual(out["physics_status"], "needs_review")
        self.assertEqual(out["evidence_bundle"]["rubric_version"], RUBRIC_V2)
        self.assertEqual(out["evidence_bundle"]["verdict"], "inconclusive")
        self.assertEqual([g["gate_id"] for g in out["evidence_bundle"]["gates"]], list(GATE_IDS_V2))
        self.assertEqual(
            [g["status"] for g in out["evidence_bundle"]["gates"]],
            ["needs_review", "pass", "needs_review", "skipped", "pass"],
        )
        self.assertFalse(out["candidate_results"][0]["physics_ok"])
        self.assertEqual(out["candidate_results"][0]["failed_gates"], [])

    def test_validation_rejections_match_go_universal_test(self):
        spec = _sample_spec()
        mutations = {
            "passivity": lambda r: r["s_matrix"][0]["outputs"].__setitem__("in", [0.7, 0.0]),
            "split": lambda r: r["s_matrix"].append(copy.deepcopy(r["s_matrix"][0])),
            "goal": lambda r: r["candidate_results"][0]["goal_verdicts"].__setitem__("index", False),
            "numeric": lambda r: r["candidate_results"][0].__setitem__("numeric_passes", False),
            "corner": lambda r: r["candidate_results"][0].__setitem__("corner_id", "foreign"),
            "provenance": lambda r: r.__setitem__("provenance", "lumerical"),
        }
        for name, mutate in mutations.items():
            with self.subTest(case=name):
                res = _sample_result()
                mutate(res)
                with self.assertRaises(ValueError):
                    validate_result_v2(res, spec)

    def test_three_gate_failure_parity_with_go(self):
        spec = _sample_spec()
        res = _sample_result()
        res["solver_telemetry"] = {"residual": 0.1, "diverged": False, "status": "converged"}
        res["mode_table"] = [{"mode_index": 1, "neff": 2.0, "overlap": 1.1}]
        res["thermal_summary"] = {"min_k": 400.0, "max_k": 300.0, "domain_ok": True}
        out = attach_evidence_v2(spec, res)
        self.assertEqual(out["physics_status"], "physically_invalid")
        self.assertEqual(out["evidence_bundle"]["verdict"], "rejected")
        self.assertEqual(
            out["candidate_results"][0]["failed_gates"],
            ["solver_convergence", "mode_or_boundary_integrity", "thermal_safety_and_domain"],
        )

    def test_heat_engine_without_thermal_summary_is_needs_review(self):
        spec = _sample_spec()
        spec["engine"] = "heat"
        res = _sample_result()
        res.pop("s_matrix")
        gates = evaluate_v2(spec, res)
        by_id = {g["gate_id"]: g["status"] for g in gates}
        self.assertEqual(by_id["passive_energy_passivity"], "skipped")
        self.assertEqual(by_id["thermal_safety_and_domain"], "needs_review")


@unittest.skipUnless(shutil.which("go"), "go toolchain required for live Go-Python HTTP parity test")
class GoPythonV2ParityHTTPTest(unittest.TestCase):
    """Spins up the real Go control-plane HTTP server + Python Worker and verifies exact v2 gate parity."""

    def test_live_go_http_worker_execution_and_gate_parity(self):
        repo_root = Path(__file__).resolve().parents[3]
        go_dir = repo_root / "services" / "control-plane"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            binary = root / ("control-plane.exe" if os.name == "nt" else "control-plane")
            build = subprocess.run(
                ["go", "build", "-buildvcs=false", "-o", str(binary), "./cmd/server"],
                cwd=str(go_dir), capture_output=True, text=True, timeout=60,
            )
            self.assertEqual(build.returncode, 0, msg=build.stderr)

            # Plan queue served by mock harness HTTP server
            planned_specs: list[dict] = [
                {
                    "version": "2.0",
                    "template": "universal-lumerical-v2",
                    "execution_mode": "demo",
                    "engine": "fdtd",
                    "device_pack": "mmi_splitter",
                    "project_source": {"mode": "parameterized_builder", "builder_id": "mmi_1x2", "stack_id": "soi_220nm"},
                    "wavelength_nm": {"start": 1520.0, "stop": 1580.0, "points": 5},
                    "parameters": [{"name": "mmi_length", "target_object": "mmi_body", "property": "x span", "unit": "um", "bounds": [10.0, 80.0]}],
                    "candidates": [{"id": "c1", "values": {"mmi_length": 32.5}}],
                    "corners": [{"id": "nominal", "offsets": {}}, {"id": "long", "offsets": {"mmi_length": 0.5}}],
                    "max_trials": 2,
                    "goals_v2": [
                        {"id": "il", "metric": "IL_max_db", "comparator": "lte", "threshold": 5.0},
                        {"id": "imb", "metric": "imbalance_max_db", "comparator": "lte", "threshold": 1.0},
                    ],
                },
                _sample_spec(),
            ]

            class MockHarness(BaseHTTPRequestHandler):
                def do_POST(self):
                    length = int(self.headers.get("Content-Length", "0"))
                    _ = self.rfile.read(length)
                    spec = planned_specs.pop(0)
                    body = json.dumps({"spec": spec, "summary": "Fixture v2 plan", "runtime": "demo"}).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(body)

                def log_message(self, *_):
                    pass

            harness_port = _free_port()
            harness = ThreadingHTTPServer(("127.0.0.1", harness_port), MockHarness)
            h_thread = threading.Thread(target=harness.serve_forever, daemon=True)
            h_thread.start()

            api_port = _free_port()
            api_token = "user-token-for-v2-parity-test-1234"
            worker_token = "worker-token-for-v2-parity-test-5678"
            harness_token = "harness-token-for-v2-parity-test-9012"
            api_base = f"http://127.0.0.1:{api_port}"

            env = dict(os.environ)
            env.update({
                "PHOTONPILOT_ADDR": f"127.0.0.1:{api_port}",
                "DATA_DIR": str(root / "data"),
                "HARNESS_URL": f"http://127.0.0.1:{harness_port}",
                "HARNESS_TOKEN": harness_token,
                "API_TOKEN": api_token,
                "WORKER_TOKEN": worker_token,
                "WEB_ORIGIN": "http://127.0.0.1:5173",
            })
            server_proc = subprocess.Popen([str(binary)], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            try:
                # Wait for /api/health
                deadline = time.monotonic() + 15.0
                while time.monotonic() < deadline:
                    try:
                        with urllib.request.urlopen(f"{api_base}/api/health", timeout=1) as resp:
                            if resp.status == 200:
                                break
                    except Exception:
                        time.sleep(0.1)
                else:
                    self.fail("Go control-plane failed to start")

                def api_req(method: str, path: str, body: dict | None = None, token: str = api_token) -> dict:
                    data = json.dumps(body).encode("utf-8") if body is not None else None
                    req = urllib.request.Request(
                        f"{api_base}/api{path}",
                        data=data,
                        method=method,
                        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                    )
                    with urllib.request.urlopen(req, timeout=10) as resp:
                        return json.loads(resp.read().decode("utf-8"))

                # 1) Create project & run #1 (FDTD MMI splitter executed end-to-end by real Python Worker)
                proj = api_req("POST", "/projects", {"name": "V2 Parity", "description": "Go-Python gate parity"})
                run1 = api_req("POST", f"/projects/{proj['id']}/runs", {
                    "title": "V2 FDTD MMI",
                    "request": "Run FDTD MMI splitter",
                    "workflow": "design",
                    "runtime": "demo",
                    "execution_mode": "demo",
                    "spec_version": "2.0",
                    "require_review": True,
                    "budget": {"max_trials": 4, "timeout_seconds": 60},
                })
                for _ in range(50):
                    cur = api_req("GET", f"/runs/{run1['id']}")
                    if cur["status"] == "awaiting_review":
                        break
                    time.sleep(0.05)
                self.assertEqual(cur["status"], "awaiting_review")
                api_req("POST", f"/runs/{run1['id']}/approve", {})

                worker = Worker(Client(api_base, worker_token), "parity-worker", "demo", root / "work")
                worker.serve(once=True)

                done1 = api_req("GET", f"/runs/{run1['id']}")
                self.assertEqual(done1["status"], "completed", msg=done1.get("error"))
                go_res = done1["result"]
                # Verify .sparam artifact was uploaded by worker and recorded by Go
                self.assertEqual(len(go_res.get("produced_artifacts", [])), 1)
                self.assertEqual(go_res["produced_artifacts"][0]["role"], "sparam_compact_model")

                # Recompute evidence in Python on the exact same result (without Go's evidence_bundle)
                py_res = copy.deepcopy(go_res)
                py_res.pop("evidence_bundle", None)
                py_res = attach_evidence_v2(done1["spec"], py_res)

                # Assert exact Go-Python v2 gate parity!
                self.assertEqual(go_res["physics_status"], py_res["physics_status"])
                self.assertEqual(go_res["evidence_bundle"]["rubric_version"], py_res["evidence_bundle"]["rubric_version"])
                self.assertEqual(go_res["evidence_bundle"]["verdict"], py_res["evidence_bundle"]["verdict"])
                self.assertEqual(go_res["evidence_bundle"]["claims"], py_res["evidence_bundle"]["claims"])
                for go_g, py_g in zip(go_res["evidence_bundle"]["gates"], py_res["evidence_bundle"]["gates"]):
                    self.assertEqual(go_g["gate_id"], py_g["gate_id"])
                    self.assertEqual(go_g["status"], py_g["status"])
                    self.assertEqual(go_g["message"], py_g["message"])
                    self.assertEqual(go_g["threshold"], py_g["threshold"])
                    if go_g["measured"] is None:
                        self.assertIsNone(py_g["measured"])
                    else:
                        self.assertAlmostEqual(go_g["measured"], py_g["measured"], places=9)
                for go_row, py_row in zip(go_res["candidate_results"], py_res["candidate_results"]):
                    self.assertEqual(go_row["physics_ok"], py_row["physics_ok"])
                    self.assertEqual(go_row["failed_gates"], py_row["failed_gates"])

                # 2) Run #2: Submit a physically-invalid v2 result (bad residual + bad mode overlap) directly via worker protocol
                run2 = api_req("POST", f"/projects/{proj['id']}/runs", {
                    "title": "V2 Invalid Parity",
                    "request": "Verify rejected gate parity",
                    "workflow": "design",
                    "runtime": "demo",
                    "execution_mode": "demo",
                    "spec_version": "2.0",
                    "require_review": True,
                    "budget": {"max_trials": 2, "timeout_seconds": 60},
                })
                for _ in range(50):
                    cur2 = api_req("GET", f"/runs/{run2['id']}")
                    if cur2["status"] == "awaiting_review":
                        break
                    time.sleep(0.05)
                api_req("POST", f"/runs/{run2['id']}/approve", {})
                claim = api_req("POST", "/worker/claim", {"worker_id": "parity-worker", "mode": "demo", "engines": ["mode_fde"]}, token=worker_token)
                self.assertEqual(claim["run"]["id"], run2["id"])
                bad_result = _sample_result()
                bad_result["solver_telemetry"] = {"status": "converged", "residual": 0.05, "diverged": False}
                bad_result["mode_table"] = [{"mode_index": 1, "neff": 2.4, "overlap": 1.25}]
                bad_result["thermal_summary"] = {"min_k": 300, "max_k": 900, "domain_ok": True}
                attach_evidence_v2(claim["run"]["spec"], bad_result)
                bad_result.pop("evidence_bundle")  # Initial worker submission uses Go's canonical seal.
                api_req(
                    "POST",
                    f"/worker/runs/{run2['id']}/complete",
                    {"worker_id": "parity-worker", "lease_token": claim["lease_token"], "result": bad_result},
                    token=worker_token,
                )
                done2 = api_req("GET", f"/runs/{run2['id']}")
                go_bad = done2["result"]
                self.assertIn("thermal_safety_and_domain", go_bad["candidate_results"][0]["failed_gates"])
                py_bad = attach_evidence_v2(done2["spec"], copy.deepcopy(bad_result))
                self.assertEqual(go_bad["physics_status"], "physically_invalid")
                self.assertEqual(go_bad["physics_status"], py_bad["physics_status"])
                self.assertEqual(go_bad["evidence_bundle"]["verdict"], "rejected")
                self.assertEqual(go_bad["evidence_bundle"]["verdict"], py_bad["evidence_bundle"]["verdict"])
                self.assertEqual(
                    [g["status"] for g in go_bad["evidence_bundle"]["gates"]],
                    [g["status"] for g in py_bad["evidence_bundle"]["gates"]],
                )
                self.assertEqual(
                    go_bad["candidate_results"][0]["failed_gates"],
                    py_bad["candidate_results"][0]["failed_gates"],
                )
            finally:
                server_proc.terminate()
                try:
                    server_proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    server_proc.kill()
                    server_proc.wait(timeout=5)
                if server_proc.stdout:
                    server_proc.stdout.close()
                if server_proc.stderr:
                    server_proc.stderr.close()
                harness.shutdown()
                harness.server_close()


if __name__ == "__main__":
    unittest.main()
