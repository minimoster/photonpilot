import hashlib
import io
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from photonpilot_worker.worker import APIError, Client, Worker, terminate_tree
from test_science import spec


class FakeClient:
    def __init__(self, cancel=False):
        self.calls = []
        self.cancel = cancel

    def post(self, path, body):
        self.calls.append((path, body))
        return {"cancelled": self.cancel} if path.endswith("/heartbeat") else {}


class WorkerProtocolTests(unittest.TestCase):
    def test_authenticated_source_redirects_are_not_followed(self):
        seen = []

        class RedirectHandler(BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append(self.path)
                self.send_response(302)
                self.send_header("Location", "/credential-sink")
                self.end_headers()

            def log_message(self, *_):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), RedirectHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            client = Client(f"http://127.0.0.1:{server.server_port}", "worker-secret")
            with tempfile.TemporaryDirectory() as directory:
                with self.assertRaises(APIError):
                    client.source("run_a", "worker", "lease-secret", Path(directory) / "source.fsp")
            self.assertEqual(seen, ["/api/worker/runs/run_a/source"])
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_download_preserves_only_project_extension(self):
        client = Client("http://127.0.0.1:8080", "worker-secret")
        with tempfile.TemporaryDirectory() as directory:
            for ext in ("lms", "ldev", "icp", "fsp"):
                response = io.BytesIO(b"verified")
                response.headers = {
                    "X-Content-SHA256": hashlib.sha256(b"verified").hexdigest(),
                    "Content-Disposition": f'attachment; filename="../design.{ext}"',
                }
                with patch.object(client.opener, "open", return_value=response):
                    _, path = client.source("run_a", "worker", "lease", Path(directory) / "source.part")
                    self.assertEqual(path, Path(directory) / f"source.{ext}")
                    self.assertEqual(path.read_bytes(), b"verified")

    def test_source_integrity_is_checked(self):
        class Response(io.BytesIO):
            headers = {"X-Content-SHA256": hashlib.sha256(b"expected").hexdigest()}

        client = Client("http://127.0.0.1:8080", "worker-secret")
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "source.fsp"
            with patch.object(client.opener, "open", return_value=Response(b"corrupted")):
                with self.assertRaisesRegex(ValueError, "SHA-256"):
                    client.source("run_a", "worker", "lease", target)
            self.assertFalse(target.exists())

    def test_cancel_fences_completion_and_scrubs_child_environment(self):
        client = FakeClient(cancel=True)
        captured = {}
        native_popen = subprocess.Popen

        def spawn(*args, **kwargs):
            if args[0][0] == sys.executable:
                captured.update(kwargs["env"])
            return native_popen(*args, **kwargs)

        with tempfile.TemporaryDirectory() as directory:
            worker = Worker(client, "test-worker", "demo", Path(directory))
            run = {"id": "run_cancel", "execution_mode": "demo", "spec": spec(), "budget": {"max_trials": 12, "timeout_seconds": 300}}
            with patch.dict(os.environ, {"OPENAI_API_KEY": "not-for-solver", "WORKER_TOKEN": "not-for-solver", "PYTHONPATH": "workers/lumerical/src"}):
                with patch("photonpilot_worker.worker.subprocess.Popen", side_effect=spawn):
                    worker.run_job(run, "private-lease")
            self.assertFalse(any(path.endswith("/complete") for path, _ in client.calls))
            self.assertNotIn("OPENAI_API_KEY", captured)
            self.assertNotIn("WORKER_TOKEN", captured)
            self.assertEqual(captured["PYTHONIOENCODING"], "utf-8")
            self.assertTrue(all(Path(p).is_absolute() for p in captured["PYTHONPATH"].split(os.pathsep)))
            self.assertIsNone(worker.active)

    def test_timeout_fences_completion(self):
        client = FakeClient()
        with tempfile.TemporaryDirectory() as directory:
            worker = Worker(client, "test-worker", "demo", Path(directory))
            run = {"id": "run_timeout", "execution_mode": "demo", "spec": spec(), "budget": {"max_trials": 12, "timeout_seconds": 300}}
            with patch("photonpilot_worker.worker.time.monotonic", side_effect=[0, 301]):
                worker.run_job(run, "private-lease")
            self.assertFalse(any(path.endswith("/complete") for path, _ in client.calls))
            self.assertTrue(any(path.endswith("/fail") and "budget" in body["error"] for path, body in client.calls))

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux process-group regression")
    def test_group_is_killed_even_if_parent_already_exited(self):
        child_code = "import signal,time;signal.signal(signal.SIGTERM,signal.SIG_IGN);print('ready',flush=True);time.sleep(60)"
        parent_code = (
            "import subprocess,sys;"
            f"p=subprocess.Popen([sys.executable,'-c',{child_code!r}],stdout=subprocess.PIPE,text=True);"
            "p.stdout.readline();print(p.pid,flush=True)"
        )
        process = subprocess.Popen([sys.executable, "-c", parent_code], stdout=subprocess.PIPE, text=True, start_new_session=True)
        try:
            child_pid = int(process.stdout.readline().strip())
            process.wait(timeout=5)
            terminate_tree(process)
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline:
                status = Path(f"/proc/{child_pid}/stat")
                if not status.exists() or status.read_text().split()[2] == "Z":
                    return
                time.sleep(0.01)
            self.fail("Solver descendant survived termination of an exited group leader")
        finally:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait(timeout=5)
            process.stdout.close()


if __name__ == "__main__":
    unittest.main()

class SolverEnvironmentTest(unittest.TestCase):
    def test_secrets_are_not_inherited(self):
        from unittest.mock import patch
        from photonpilot_worker.worker import solver_environment
        with patch.dict("os.environ", dict(WORKER_TOKEN="a", API_TOKEN="b", OPENAI_API_KEY="c",
                                          LUMERICAL_TOKEN="d", LM_LICENSE_FILE="license"), clear=True):
            self.assertEqual(solver_environment(), {"LM_LICENSE_FILE": "license"})
