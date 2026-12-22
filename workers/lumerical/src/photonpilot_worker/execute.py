"""Isolated per-job process. The parent owns heartbeat, cancellation and timeout."""

from __future__ import annotations

import argparse
import json
import traceback
from pathlib import Path

from . import demo, lumerical
from .physics_gates import attach_evidence


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--job-file", required=True)
    parser.add_argument("--result-file", required=True)
    parser.add_argument("--work-dir", required=True)
    args = parser.parse_args()
    destination = Path(args.result_file)
    try:
        run = json.loads(Path(args.job_file).read_text(encoding="utf-8"))
        spec = run["spec"]
        if spec["execution_mode"] != run["execution_mode"]:
            raise ValueError("Plan changed the authorized execution mode")
        if spec["max_trials"] > run["budget"]["max_trials"]:
            raise ValueError("Plan exceeded the authorized trial budget")
        if run["execution_mode"] == "demo":
            result = demo.simulate(spec, progress=lambda message: print(message, flush=True), delay=0.12)
        else:
            result = lumerical.simulate(spec, Path(args.work_dir) / "source.fsp", Path(args.work_dir))
        payload = {"result": attach_evidence(spec, result)}
    except Exception as exc:
        payload = {"error": f"{type(exc).__name__}: {exc}"[:1500]}
        # Full diagnostics stay on the isolated worker, not in public provider traces.
        traceback.print_exc()
    temporary = destination.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload, allow_nan=False), encoding="utf-8")
    temporary.replace(destination)
    return 1 if "error" in payload else 0


if __name__ == "__main__":
    raise SystemExit(main())
