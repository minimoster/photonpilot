"""Universal v2 physics gate evaluator with exact parity to Go reviewPhysicsV2."""
from __future__ import annotations

import hashlib
import json
import math
import re
from typing import Any

RUBRIC_V2 = "universal-gates-v2"
GATE_IDS_V2 = (
    "solver_convergence",
    "passive_energy_passivity",
    "mode_or_boundary_integrity",
    "thermal_safety_and_domain",
    "goal_verdict_consistency",
)
ARTIFACT_KINDS = {
    "temperature_map": "mat",
    "sparam_compact_model": "sparam",
    "project_manifest": "json",
}
_DIGEST_RE = re.compile(r"^[0-9a-f]{64}$")
_V1_FORBIDDEN_FIELDS = (
    "metrics",
    "spectra",
    "mode_data",
    "thermal_estimates",
    "native_spectra",
    "heldout_spectra",
    "te1_leakage",
)


def is_finite(value: Any) -> bool:
    return type(value) in (int, float) and math.isfinite(value)


def within(value: Any, lo: float, hi: float) -> bool:
    return is_finite(value) and lo <= value <= hi


def valid_text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip()) and len(value) <= 160


def valid_metrics(mapping: Any) -> bool:
    if mapping is None:
        return True
    if not isinstance(mapping, dict) or len(mapping) > 128:
        return False
    return all(valid_text(k) and is_finite(v) for k, v in mapping.items())


def effective_tier(spec: dict[str, Any]) -> str:
    tier = spec.get("fidelity_tier")
    if tier:
        return tier
    return "L0_analytic" if spec.get("execution_mode") == "demo" else "L2_high_fidelity_lumerical"


def tier_cost(tier: str) -> int:
    return {"L0_analytic": 1, "L1_fast_physics": 10, "L2_high_fidelity_lumerical": 100}.get(tier, 0)


def expected_provenance_status(spec: dict[str, Any]) -> tuple[str, str]:
    mode = spec.get("execution_mode")
    tier = effective_tier(spec)
    if mode == "lumerical":
        return "lumerical", "needs_review"
    if tier == "L1_fast_physics":
        return "open-numerical", "needs_review"
    return "analytic-demo", "demo_only"


def peak_power(s_matrix: list[dict[str, Any]] | None) -> float:
    """Stable port-sorted summation matching Go physics_v2.go peakPower."""
    peak = 0.0
    for sample in s_matrix or ():
        power = 0.0
        outputs = sample["outputs"]
        for port in sorted(outputs):
            re_val, im_val = outputs[port]
            power += float(re_val) * float(re_val) + float(im_val) * float(im_val)
        if power > peak:
            peak = power
    return peak


def _gate(gate_id: str, status: str, measured: float | None, threshold: float | None, message: str) -> dict[str, Any]:
    return {
        "gate_id": gate_id,
        "status": status,
        "measured": measured,
        "threshold": threshold,
        "message": message,
    }


def validate_result_v2(result: dict[str, Any], spec: dict[str, Any]) -> None:
    """Validate universal v2 result envelope with parity to Go ValidateResultV2."""
    if spec.get("version") != "2.0" or result.get("schema_version") != "2.0":
        raise ValueError("invalid universal result envelope")
    candidate_results = result.get("candidate_results")
    summary = result.get("summary")
    if (
        not isinstance(candidate_results, list)
        or len(candidate_results) != spec.get("max_trials")
        or not isinstance(summary, str)
        or not summary.strip()
        or len(summary.encode("utf-8")) > 12000
        or any(result.get(field) is not None for field in _V1_FORBIDDEN_FIELDS)
        or bool(result.get("extrapolated", False))
    ):
        raise ValueError("invalid universal result envelope")

    tier = effective_tier(spec)
    provenance, status = expected_provenance_status(spec)
    rep_tier = result.get("fidelity_tier") or ""
    rep_cost = result.get("estimated_unit_cost") or 0
    if (
        result.get("provenance") != provenance
        or result.get("validation_status") != status
        or (rep_tier != "" and rep_tier != tier)
        or (rep_cost != 0 and rep_cost != tier_cost(tier))
    ):
        raise ValueError("invalid result provenance or cost")

    seen: dict[tuple[str, str], bool] = {
        (c["id"], k["id"]): False
        for c in spec["candidates"]
        for k in spec["corners"]
    }
    goals = spec["goals_v2"]
    for row in candidate_results:
        if not isinstance(row, dict):
            raise ValueError("invalid or duplicate trial")
        key = (row.get("candidate_id"), row.get("corner_id"))
        metrics_map = row.get("metrics_map")
        loss_breakdown = row.get("loss_breakdown")
        goal_verdicts = row.get("goal_verdicts")
        if (
            key not in seen
            or seen[key]
            or not isinstance(metrics_map, dict)
            or not valid_metrics(metrics_map)
            or not valid_metrics(loss_breakdown)
            or not isinstance(goal_verdicts, dict)
            or len(goal_verdicts) != len(goals)
        ):
            raise ValueError("invalid or duplicate trial")
        seen[key] = True
        passes = True
        for g in goals:
            gid = g["id"]
            metric = g["metric"]
            if metric not in metrics_map or gid not in goal_verdicts:
                raise ValueError(f"goal_verdict_consistency: {gid}")
            v = metrics_map[metric]
            got = goal_verdicts[gid]
            comp = g["comparator"]
            thr = g["threshold"]
            want = (comp == "lte" and v <= thr) or (comp == "gte" and v >= thr)
            if not isinstance(got, bool) or got != want:
                raise ValueError(f"goal_verdict_consistency: {gid}")
            passes = passes and want
        if not isinstance(row.get("numeric_passes"), bool) or row["numeric_passes"] != passes:
            raise ValueError("goal_verdict_consistency: numeric_passes mismatch")
    if len(seen) != len(candidate_results):
        raise ValueError("incomplete trial set")

    wl = spec.get("wavelength_nm") or {}
    wl_start = wl.get("start", 0.0)
    wl_stop = wl.get("stop", 0.0)
    s_matrix = result.get("s_matrix") or []
    columns: set[tuple[str, str, float, str]] = set()
    for sample in s_matrix:
        if not isinstance(sample, dict):
            raise ValueError("invalid or split S column")
        trial_key = (sample.get("candidate_id"), sample.get("corner_id"))
        wave = sample.get("wavelength_nm")
        port_in = sample.get("port_in")
        outputs = sample.get("outputs")
        col_key = (trial_key[0], trial_key[1], wave, port_in)
        if (
            col_key in columns
            or trial_key not in seen
            or not within(wave, wl_start, wl_stop)
            or wave <= 0
            or not valid_text(port_in)
            or not isinstance(outputs, dict)
            or len(outputs) == 0
        ):
            raise ValueError("invalid or split S column")
        columns.add(col_key)
        for port, z in outputs.items():
            if (
                not valid_text(port)
                or not isinstance(z, (list, tuple))
                or len(z) != 2
                or not is_finite(z[0])
                or not is_finite(z[1])
            ):
                raise ValueError("invalid complex amplitude")
    if peak_power(s_matrix) > 1.002:
        raise ValueError("passive_energy_passivity: column power exceeds 1.002")

    for artifact in result.get("produced_artifacts") or ():
        if (
            not isinstance(artifact, dict)
            or artifact.get("role") not in ARTIFACT_KINDS
            or not valid_text(artifact.get("asset_id"))
            or not isinstance(artifact.get("sha256"), str)
            or not _DIGEST_RE.match(artifact["sha256"])
        ):
            raise ValueError("invalid produced artifact")

    circuit = result.get("circuit_summary")
    if circuit is not None:
        if not isinstance(circuit, dict) or not isinstance(circuit.get("metrics_map"), dict) or not valid_metrics(circuit["metrics_map"]):
            raise ValueError("invalid circuit summary")


def evaluate_v2(spec: dict[str, Any], result: dict[str, Any]) -> list[dict[str, Any]]:
    """Compute the 5 fixed-order v2 physics gates matching Go reviewPhysicsV2."""
    validate_result_v2(result, spec)
    gates: list[dict[str, Any]] = []

    # 1. solver_convergence
    convergence = "needs_review"
    residual: float | None = None
    telemetry = result.get("solver_telemetry")
    if isinstance(telemetry, dict):
        residual = telemetry.get("residual")
        diverged = telemetry.get("diverged")
        t_status = telemetry.get("status", "")
        if (
            t_status in ("diverged", "failed")
            or (diverged is True)
            or (residual is not None and not within(residual, 0.0, 1e-3))
        ):
            convergence = "fail"
        elif t_status == "converged" and diverged is False and residual is not None:
            convergence = "pass"
    gates.append(
        _gate(
            GATE_IDS_V2[0],
            convergence,
            float(residual) if is_finite(residual) else None,
            1e-3,
            "Normalized solver residual and divergence flag",
        )
    )

    # 2. passive_energy_passivity
    s_matrix = result.get("s_matrix") or []
    if len(s_matrix) > 0:
        gates.append(
            _gate(
                GATE_IDS_V2[1],
                "pass",
                peak_power(s_matrix),
                1.002,
                "Maximum supplied power-normalized input column",
            )
        )
    else:
        gates.append(_gate(GATE_IDS_V2[1], "skipped", None, None, "No S columns supplied"))

    # 3. mode_or_boundary_integrity
    mode_status = "needs_review"
    mode_table = result.get("mode_table") or []
    if len(mode_table) > 0:
        mode_status = "pass"
        for m in mode_table:
            idx = m.get("mode_index")
            neff = m.get("neff")
            overlap = m.get("overlap")
            if (
                type(idx) is not int
                or idx < 1
                or not is_finite(neff)
                or neff <= 0
                or not within(overlap, 0.0, 1.0)
            ):
                mode_status = "fail"
    gates.append(
        _gate(
            GATE_IDS_V2[2],
            mode_status,
            None,
            None,
            "Positive effective index and normalized overlap",
        )
    )

    # 4. thermal_safety_and_domain
    thermal_status = "needs_review" if spec.get("engine") == "heat" else "skipped"
    thermal = result.get("thermal_summary")
    if isinstance(thermal, dict):
        thermal_status = "needs_review"
        min_k = thermal.get("min_k")
        max_k = thermal.get("max_k")
        domain_ok = thermal.get("domain_ok")
        if (
            domain_ok is not True
            or not is_finite(min_k)
            or not is_finite(max_k)
            or min_k <= 0
            or max_k < min_k
            or max_k > 750.0
        ):
            thermal_status = "fail"
    gates.append(
        _gate(
            GATE_IDS_V2[3],
            thermal_status,
            None,
            None,
            "Kelvin extrema and domain integrity. Material limits require review.",
        )
    )

    # 5. goal_verdict_consistency (recomputation already enforced by validate_result_v2)
    gates.append(_gate(GATE_IDS_V2[4], "pass", None, None, "All trial comparisons recomputed"))
    return gates


def attach_evidence_v2(
    spec: dict[str, Any],
    result: dict[str, Any],
    source_sha256: str = "",
) -> dict[str, Any]:
    """Attach v2 physics_status, trial failed_gates, and universal-gates-v2 evidence bundle."""
    gates = evaluate_v2(spec, result)
    failed = [g["gate_id"] for g in gates if g["status"] == "fail"]
    verdict, status = ("rejected", "physically_invalid") if failed else ("inconclusive", "needs_review")
    result["physics_status"] = status
    for row in result["candidate_results"]:
        row["physics_ok"] = False
        row["failed_gates"] = list(failed)
    artifact = {k: v for k, v in result.items() if k != "evidence_bundle"}
    digest_obj: dict[str, Any] = {"spec": spec, "result": artifact}
    if source_sha256:
        digest_obj["source_sha256"] = source_sha256
    payload = json.dumps(digest_obj, allow_nan=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    result["evidence_bundle"] = {
        "rubric_version": RUBRIC_V2,
        "claims": [{"metric": "universal_numeric_screen", "gate_ids": list(GATE_IDS_V2)}],
        "gates": gates,
        "artifact_sha256": hashlib.sha256(payload).hexdigest(),
        "verdict": verdict,
    }
    return result
