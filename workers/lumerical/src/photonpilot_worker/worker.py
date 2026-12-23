"""Authenticated polling worker with leased jobs and bounded child processes."""

from __future__ import annotations

import argparse
from email.message import Message
import hashlib
import json
import os
import re
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlparse


class APIError(RuntimeError):
    def __init__(self, status: int, message: str):
        self.status = status
        super().__init__(message)


class NoCredentialRedirect(urllib.request.HTTPRedirectHandler):
    """Authenticated worker requests must never forward credentials on redirects."""

    def redirect_request(self, request, fp, code, message, headers, new_url):
        raise APIError(code, "Control-plane redirects are disabled for authenticated worker requests")


class Client:
    def __init__(self, base: str, token: str):
        parsed = urlparse(base)
        if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError("CONTROL_PLANE_URL must be an http(s) URL without embedded credentials")
        if not token:
            raise ValueError("WORKER_TOKEN is required")
        self.base = base.rstrip("/")
        self.token = token
        self.opener = urllib.request.build_opener(NoCredentialRedirect())

    def post(self, path: str, body: dict[str, Any]) -> Any:
        request = urllib.request.Request(
            self.base + "/api" + path,
            data=json.dumps(body, allow_nan=False).encode(),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.token}"},
            method="POST",
        )
        try:
            with self.opener.open(request, timeout=15) as response:
                data = response.read(16 * 1024 * 1024)
                return json.loads(data) if data else {}
        except urllib.error.HTTPError as exc:
            raw = exc.read(2000).decode(errors="replace")
            raise APIError(exc.code, f"Control plane returned {exc.code}: {raw}") from exc

    def upload_artifact(self, run_id, worker_id, lease, path):
        roles = {".mat": "temperature_map", ".sparam": "sparam_compact_model",
                 "project_manifest.json": "project_manifest"}
        role = roles.get(path.name) or roles.get(path.suffix)
        if not role or not lease or not re.fullmatch(r"[a-zA-Z0-9_.-]+", path.name):
            raise ValueError("Invalid artifact or lease")
        boundary = os.urandom(24).hex()
        content = path.read_bytes()
        header = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; '
                  f'filename="{path.name}"\r\nContent-Type: application/octet-stream\r\n\r\n')
        request = urllib.request.Request(
            self.base + f"/api/worker/runs/{run_id}/artifacts",
            data=header.encode() + content + f"\r\n--{boundary}--\r\n".encode(),
            headers={"Authorization": f"Bearer {self.token}", "X-Worker-Id": worker_id,
                     "X-Lease-Token": lease, "Content-Type": f"multipart/form-data; boundary={boundary}"})
        with self.opener.open(request, timeout=60) as response:
            asset = json.load(response)
        if asset["run_id"] != run_id or asset["sha256"] != hashlib.sha256(content).hexdigest():
            raise ValueError("Artifact identity mismatch")
        return {"role": role, "asset_id": asset["id"], "sha256": asset["sha256"]}

    def source(self, run_id: str, worker_id: str, lease_token: str, destination: Path) -> tuple[str, Path]:
        request = urllib.request.Request(
            self.base + f"/api/worker/runs/{run_id}/source",
            headers={"Authorization": f"Bearer {self.token}", "X-Worker-Id": worker_id, "X-Lease-Token": lease_token},
        )
        hasher = hashlib.sha256()
        total = 0
        limit = int(os.environ.get("MAX_ASSET_BYTES", 256 << 20))
        with self.opener.open(request, timeout=20) as response, destination.open("wb") as output:
            expected_hash = response.headers.get("X-Content-SHA256", "")
            if not re.fullmatch(r"[a-fA-F0-9]{64}", expected_hash):
                raise ValueError("Source response is missing its SHA-256 integrity header")
            while chunk := response.read(65536):
                total += len(chunk)
                if total > limit:
                    raise ValueError("Source project exceeds MAX_ASSET_BYTES")
                hasher.update(chunk)
                output.write(chunk)
        digest = hasher.hexdigest()
        if digest != expected_hash.lower():
            destination.unlink(missing_ok=True)
            raise ValueError("Downloaded source does not match its stored SHA-256")
        headers = Message()
        headers["Content-Disposition"] = response.headers.get("Content-Disposition", "")
        suffix = Path(headers.get_filename() or "source.fsp").suffix.lower()
        if suffix not in {".fsp", ".lms", ".ldev", ".icp"}:
            destination.unlink(missing_ok=True)
            raise ValueError("Unsupported project extension")
        # Never trust the server filename as a local path.
        source = destination.with_suffix(suffix)
        destination.replace(source)
        return digest, source

    def upstream_artifact(
        self,
        run_id: str,
        worker_id: str,
        lease_token: str,
        asset_id: str,
        role: str,
        destination_dir: Path,
        expected_sha256: str = "",
    ) -> tuple[str, Path]:
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,160}", asset_id):
            raise ValueError("Unsafe upstream asset identifier")
        expected_suffix = {"temperature_map": ".mat", "sparam_compact_model": ".sparam", "project_manifest": ".json"}.get(role)
        if not expected_suffix:
            raise ValueError(f"Unsupported upstream artifact role '{role}'")
        request = urllib.request.Request(
            self.base + f"/api/worker/runs/{run_id}/upstream/{asset_id}",
            headers={"Authorization": f"Bearer {self.token}", "X-Worker-Id": worker_id, "X-Lease-Token": lease_token},
        )
        destination_dir.mkdir(parents=True, exist_ok=True)
        part = destination_dir / f"{asset_id}.part"
        hasher = hashlib.sha256()
        total = 0
        limit = int(os.environ.get("MAX_ASSET_BYTES", 256 << 20))
        try:
            with self.opener.open(request, timeout=30) as response, part.open("wb") as output:
                header_hash = response.headers.get("X-Content-SHA256", "")
                if not re.fullmatch(r"[a-fA-F0-9]{64}", header_hash):
                    raise ValueError("Upstream artifact response is missing its SHA-256 integrity header")
                while chunk := response.read(65536):
                    total += len(chunk)
                    if total > limit:
                        raise ValueError("Upstream artifact exceeds MAX_ASSET_BYTES")
                    hasher.update(chunk)
                    output.write(chunk)
                headers = Message()
                headers["Content-Disposition"] = response.headers.get("Content-Disposition", "")
                suffix = Path(headers.get_filename() or f"{asset_id}{expected_suffix}").suffix.lower()
        except urllib.error.HTTPError as exc:
            part.unlink(missing_ok=True)
            raw = exc.read(2000).decode(errors="replace")
            raise APIError(exc.code, f"Control plane returned {exc.code}: {raw}") from exc
        except BaseException:
            part.unlink(missing_ok=True)
            raise
        digest = hasher.hexdigest()
        if digest != header_hash.lower():
            part.unlink(missing_ok=True)
            raise ValueError("Downloaded upstream artifact does not match X-Content-SHA256")
        if expected_sha256 and digest != expected_sha256.lower():
            part.unlink(missing_ok=True)
            raise ValueError("Downloaded upstream artifact does not match spec pinned SHA-256")
        if suffix != expected_suffix:
            part.unlink(missing_ok=True)
            raise ValueError(f"Upstream artifact extension '{suffix}' does not match role '{role}'")
        target = destination_dir / f"{asset_id}{suffix}"
        part.replace(target)
        return digest, target


def solver_environment() -> dict[str, str]:
    allowed = {"PATH", "PYTHONPATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR", "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "LD_LIBRARY_PATH", "DISPLAY", "QT_QPA_PLATFORM"}
    return  {key: value for key, value in os.environ.items() if key in allowed or key.startswith(("LUMERICAL_", "ANSYS", "LM_LICENSE")) and not any(part in key.upper() for part in ("TOKEN", "SECRET", "PASSWORD", "KEY"))}


def terminate_tree(process: subprocess.Popen) -> None:
    if os.name == "nt":
        if process.poll() is not None:
            return
        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], env=solver_environment(), capture_output=True, timeout=15, check=False)
    else:
        # The group may outlive its leader. Never skip group cleanup merely
        # because the Python job process already exited.
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            return
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass
        # A native solver child may ignore SIGTERM after its Python parent
        # exits. Fence the remaining group even when wait() succeeded.
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        raise RuntimeError("Could not confirm local job-process termination")


class Worker:
    def __init__(self, client: Client, worker_id: str, mode: str, work_root: Path):
        if mode not in ("demo", "lumerical"):
            raise ValueError("WORKER_MODE must be demo or lumerical")
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", worker_id):
            raise ValueError("Invalid WORKER_ID")
        self.client, self.id, self.mode = client, worker_id, mode
        self.work_root = work_root.resolve()
        self.work_root.mkdir(parents=True, exist_ok=True)
        self.stopping = False
        self.active: subprocess.Popen | None = None

    def stop(self, *_):
        self.stopping = True
        if self.active is not None:
            terminate_tree(self.active)

    def run_job(self, run: dict[str, Any], lease: str) -> None:
        run_id = run["id"]
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", run_id):
            raise ValueError("Unsafe run identifier")
        if run["execution_mode"] != self.mode:
            raise ValueError("Claimed job does not match this worker mode")
        # Lease-specific directories prevent an old attempt overwriting a new one.
        work_dir = self.work_root / run_id / hashlib.sha256(lease.encode()).hexdigest()[:16]
        work_dir.mkdir(parents=True, exist_ok=True)
        credentials = {"worker_id": self.id, "lease_token": lease}
        endpoint = f"/worker/runs/{run_id}"
        try:
            source = work_dir / "source.fsp"
            if self.mode == "lumerical" and run.get("spec", {}).get("project_source", {}).get("mode") != "parameterized_builder":
                if not run.get("source_asset_id"):
                    raise ValueError("A real existing-project run needs an uploaded source asset")
                source_hash, source = self.client.source(run_id, self.id, lease, work_dir / "source.part")
                (work_dir / "source-sha256.txt").write_text(source_hash + "\n", encoding="utf-8")
            spec = run.get("spec") or {}
            if spec.get("version") == "2.0" and spec.get("upstream_artifacts"):
                upstream_dir = work_dir / "upstream"
                manifest: list[dict[str, str]] = []
                for ref in spec["upstream_artifacts"]:
                    digest, local_path = self.client.upstream_artifact(
                        run_id,
                        self.id,
                        lease,
                        ref["asset_id"],
                        ref["role"],
                        upstream_dir,
                        expected_sha256=ref.get("sha256", ""),
                    )
                    manifest.append({
                        "role": ref["role"],
                        "asset_id": ref["asset_id"],
                        "sha256": digest,
                        "path": str(local_path.resolve()),
                    })
                (upstream_dir / "manifest.json").write_text(
                    json.dumps(manifest, allow_nan=False, indent=2), encoding="utf-8"
                )
            job_file = work_dir / "job.json"
            result_file = work_dir / "result.json"
            result_file.unlink(missing_ok=True)
            job_file.write_text(json.dumps(run, allow_nan=False, ensure_ascii=False), encoding="utf-8")
            self.client.post(endpoint + "/events", {**credentials, "type": "progress", "message": "Starting isolated analytic demonstration" if self.mode == "demo" else "Starting native experiment"})
            python_bin=sys.executable
            if run.get("spec",{}).get("fidelity_tier")=="L1_fast_physics" and run["spec"]["execution_mode"]=="demo":
                # Host-controlled path, never supplied by user spec or model.
                python_bin=os.environ.get("PHOTONPILOT_L1_PYTHON") or python_bin
            command = [python_bin, "-m", "photonpilot_worker.execute", "--job-file", str(job_file), "--result-file", str(result_file), "--work-dir", str(work_dir), "--source-file", str(source.resolve())]
            # Provider and control-plane tokens are not passed to the solver child.
            child_env = solver_environment()
            # Progress includes µm; redirected logs must also work on Windows GBK hosts.
            child_env["PYTHONIOENCODING"] = "utf-8"
            # The job cwd differs from the worker cwd; preserve import/config
            # resolution without leaking provider credentials into the child.
            source_root = str(Path(__file__).resolve().parents[1])
            inherited_paths = [str(Path(path).resolve()) for path in child_env.get("PYTHONPATH", "").split(os.pathsep) if path]
            child_env["PYTHONPATH"] = os.pathsep.join([source_root, *inherited_paths])
            for key in ("LUMERICAL_MAPPING_FILE", "LUMERICAL_PYTHON_PATH"):
                if key in child_env:
                    child_env[key] = str(Path(child_env[key]).resolve())
            child_env["PYTHONUNBUFFERED"] = "1"
            kwargs: dict[str, Any] = {"start_new_session": True} if os.name != "nt" else {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
            start = time.monotonic()
            timeout = run["budget"]["timeout_seconds"]
            with (work_dir / "solver.log").open("wb") as log:
                self.active = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT, cwd=str(work_dir), env=child_env, **kwargs)
                next_heartbeat = 0.0
                while self.active.poll() is None:
                    if self.stopping:
                        raise RuntimeError("Worker is stopping")
                    now = time.monotonic()
                    if now - start > timeout:
                        raise TimeoutError("Authorized solver time budget exhausted")
                    if now >= next_heartbeat:
                        # On a lost control connection, stop instead of executing beyond an uncertain lease.
                        reply = self.client.post(endpoint + "/heartbeat", {**credentials, "message": "Solver job process is active"})
                        if reply.get("cancelled"):
                            terminate_tree(self.active)
                            return
                        next_heartbeat = now + 2
                    time.sleep(0.2)
                returncode = self.active.returncode
            if self.stopping:
                raise RuntimeError("Worker stopped before result submission")
            heartbeat = self.client.post(endpoint + "/heartbeat", credentials)
            if heartbeat.get("cancelled"):
                return
            if not result_file.exists():
                raise RuntimeError(f"Solver process exited {returncode} without a result envelope")
            payload = json.loads(result_file.read_text(encoding="utf-8"))
            if payload.get("error"):
                raise RuntimeError(payload["error"])
            if returncode != 0:
                raise RuntimeError(f"Solver process exited {returncode}")
            submit_result = payload["result"]
            if run.get("spec", {}).get("version") == "2.0":
                artifacts = work_dir / "artifacts"
                if artifacts.is_dir() and not artifacts.is_symlink():
                    refs = []
                    for path in sorted(artifacts.iterdir()):
                        if path.is_symlink() or not path.is_file() or path.resolve().parent != artifacts.resolve():
                            raise ValueError("Invalid artifact path")
                        refs.append(self.client.upload_artifact(run_id, self.id, lease, path))
                    if refs:
                        submit_result = {**submit_result, "produced_artifacts": refs}
                # Per v2 contract, omit local evidence_bundle on initial submission so Go seals
                # the canonical SHA-256 over Go's typed JSON including produced_artifacts.
                submit_result = {k: v for k, v in submit_result.items() if k != "evidence_bundle"}
            self.client.post(endpoint + "/complete", {**credentials, "result": submit_result})
            print(f"Completed {run_id} ({self.mode})", flush=True)
        except Exception as exc:
            if self.active is not None:
                terminate_tree(self.active)
            try:
                self.client.post(endpoint + "/fail", {**credentials, "error": str(exc)[:1500]})
            except (APIError, urllib.error.URLError):
                # A cancelled/expired lease must remain terminal. Never retry completion.
                pass
            print(f"Job {run_id} stopped: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
        finally:
            self.active = None

    def serve(self, once: bool = False):
        from .engines import ALL_V2_ENGINES
        from .engines.runner import ADAPTERS
        from .engines.session import probe_capabilities
        engines = sorted(ALL_V2_ENGINES) if self.mode == "demo" else []
        if self.mode == "lumerical" and ADAPTERS:
            available = probe_capabilities()["engines"]
            engines = sorted({key[0] for key in ADAPTERS if key[0] in available})
        last_registration = 0.0
        while not self.stopping:
            try:
                if time.monotonic() - last_registration >= 10:
                    self.client.post("/worker/register", {"id": self.id, "name": f"{socket.gethostname()} · {self.mode}", "mode": self.mode, "engines": engines})
                    last_registration = time.monotonic()
                claim = self.client.post("/worker/claim", {"worker_id": self.id, "mode": self.mode, "engines": engines})
                if claim.get("run"):
                    self.run_job(claim["run"], claim["lease_token"])
                    if once:
                        return
                elif once:
                    return
                else:
                    time.sleep(1)
            except (APIError, urllib.error.URLError, TimeoutError, OSError) as exc:
                print(f"Worker connection: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
                if once:
                    raise
                time.sleep(2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="Claim and process at most one job")
    args = parser.parse_args()
    mode = os.environ.get("WORKER_MODE", "demo")
    client = Client(os.environ.get("CONTROL_PLANE_URL", "http://127.0.0.1:8080"), os.environ.get("WORKER_TOKEN", ""))
    worker = Worker(client, os.environ.get("WORKER_ID", f"local-{mode}-worker"), mode, Path(os.environ.get("PHOTONPILOT_WORK_DIR", ".data/worker")))
    signal.signal(signal.SIGINT, worker.stop)
    signal.signal(signal.SIGTERM, worker.stop)
    print(f"PhotonPilot worker mode={mode}; synthetic mode does not require a Lumerical license", flush=True)
    worker.serve(args.once)


if __name__ == "__main__":
    main()
