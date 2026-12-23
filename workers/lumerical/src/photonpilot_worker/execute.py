"""Isolated per-job process. The parent owns heartbeat, cancellation and timeout."""

from __future__ import annotations

import argparse
import json
import traceback
from pathlib import Path

from .physics_gates import attach_evidence
from .physics_gates_v2 import attach_evidence_v2
from .solvers import select


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--job-file", required=True)
    parser.add_argument("--result-file", required=True)
    parser.add_argument("--work-dir", required=True)
    parser.add_argument("--source-file")
    args = parser.parse_args()
    destination = Path(args.result_file)
    try:
        run = json.loads(Path(args.job_file).read_text(encoding="utf-8"))
        spec = run["spec"]
        if spec["execution_mode"] != run["execution_mode"]:
            raise ValueError("Plan changed the authorized execution mode")
        if spec["max_trials"] > run["budget"]["max_trials"]:
            raise ValueError("Plan exceeded the authorized trial budget")
        v2 = spec.get("version") == "2.0"
        adapter = select(spec)
        if spec.get("max_cost_units", 0) > run["budget"].get("max_cost_units", 0) or (
            run["budget"].get("max_cost_units", 0) > 0
            and spec["max_trials"] * adapter.estimated_unit_cost > run["budget"]["max_cost_units"]
        ):
            raise ValueError("Plan exceeds authorized cost")
        work = Path(args.work_dir)
        source_path = Path(args.source_file) if args.source_file else work / "source.fsp"
        run_kwargs = dict(
            progress=lambda message: print(message, flush=True),
            delay=0.12,
            source=source_path,
            work_dir=work,
        )
        if v2 and spec.get("engine") != "heat" and "emit_sparam" in (spec.get("assumptions") or []):
            run_kwargs["emit_sparam"] = True
        result = adapter.run(spec, **run_kwargs)
        result["fidelity_tier"] = adapter.fidelity_tier
        result["estimated_unit_cost"] = adapter.estimated_unit_cost
        source_sha = ""
        sha_file = work / "source-sha256.txt"
        if sha_file.is_file():
            source_sha = sha_file.read_text(encoding="utf-8").strip()
        if v2:
            payload = {"result": attach_evidence_v2(spec, result, source_sha256=source_sha)}
        else:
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
