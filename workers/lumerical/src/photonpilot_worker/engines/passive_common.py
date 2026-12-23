"""Shared helpers for v2 passive optical engine adapters (FDE, EME, varFDTD, FDTD)."""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
from typing import Any

from ..device_packs import (
    SOLVER_REGIONS,
    approved_mappings_for,
    build_passive_project,
    diagnose_metrics,
    get_pack,
    ports_for_pack,
)
from ..physics_gates_v2 import effective_tier, expected_provenance_status, tier_cost
from .runner import number
from .session import ENGINES, session
from .sparam import write_sparam

_POWER_FLOOR = 1e-12


def wavelength_grid(spec: dict[str, Any]) -> list[float]:
    wl = spec.get("wavelength_nm")
    if not isinstance(wl, dict):
        raise ValueError("Optical passive engine requires wavelength_nm")
    start = float(number(wl["start"]))
    stop = float(number(wl["stop"]))
    points = wl["points"]
    if type(points) is not int or not 1 <= points <= 10001:
        raise ValueError("Invalid wavelength points")
    if start <= 0 or stop < start or (points == 1) != (start == stop):
        raise ValueError("Invalid wavelength grid")
    if points == 1:
        return [start]
    return [start + (stop - start) * i / (points - 1) for i in range(points)]


def resolve_trial_tuples(spec: dict[str, Any]) -> tuple[list[tuple[str, str, dict[str, float]]], dict[str, dict[str, float]]]:
    """Validate v2 parameter/candidate/corner tuples and return resolved values per trial."""
    if spec.get("version") != "2.0" or spec.get("template") != "universal-lumerical-v2":
        raise ValueError("Invalid v2 plan")
    params = spec["parameters"]
    candidates = spec["candidates"]
    corners = spec["corners"]
    for rows, field, limit in ((params, "name", 16), (candidates, "id", 64), (corners, "id", 9)):
        ids = {r[field] for r in rows}
        if not 1 <= len(ids) == len(rows) <= limit or not all(isinstance(i, str) and i.strip() for i in ids):
            raise ValueError("Invalid or duplicate trial identifiers")
    if "nominal" not in {c["id"] for c in corners} or spec.get("max_trials") != len(candidates) * len(corners):
        raise ValueError("Invalid trial count or missing nominal corner")

    param_names = {p["name"] for p in params}
    tuples: list[tuple[str, str, dict[str, float]]] = []
    nominals: dict[str, dict[str, float]] = {}
    for cand in candidates:
        vals = cand["values"]
        if set(vals) != param_names:
            raise ValueError("Invalid parameter tuple")
        for corner in corners:
            offsets = corner["offsets"]
            if set(offsets) - param_names:
                raise ValueError("Unknown corner offset parameter")
            resolved: dict[str, float] = {}
            for p in params:
                name = p["name"]
                delta = float(number(offsets.get(name, 0.0)))
                if delta != 0.0 and corner["id"] == "nominal":
                    raise ValueError("Invalid nominal offset")
                val = float(number(number(vals[name]) + delta))
                if "bounds" in p and p["bounds"] is not None:
                    lo, hi = p["bounds"]
                    if not float(number(lo)) <= val <= float(number(hi)):
                        raise ValueError(f"Parameter {name} outside bounds")
                resolved[name] = val
            tuples.append((cand["id"], corner["id"], resolved))
            if corner["id"] == "nominal":
                nominals[cand["id"]] = resolved
    return tuples, nominals


def resolve_approved_mapping(spec: dict[str, Any], approved: dict[str, tuple[str, str, str]] | None = None) -> dict[str, tuple[str, str, str]]:
    """Return operator-approved (target_object, property, unit) map for native runs."""
    if approved is not None:
        return dict(approved)
    src = spec["project_source"]
    if src["mode"] == "parameterized_builder":
        return approved_mappings_for(spec["device_pack"])
    # Uploaded asset requires an explicit reviewed mapping file.
    mapping_path = os.environ.get("LUMERICAL_MAPPING_FILE")
    if not mapping_path:
        raise ValueError("Native uploaded_asset runs require LUMERICAL_MAPPING_FILE or explicit approved mapping")
    data = json.loads(Path(mapping_path).read_text(encoding="utf-8"))
    raw = data.get("approved_parameters")
    if not isinstance(raw, dict) or not raw:
        raise ValueError("LUMERICAL_MAPPING_FILE must define non-empty approved_parameters")
    out: dict[str, tuple[str, str, str]] = {}
    for name, entry in raw.items():
        if isinstance(entry, (list, tuple)) and len(entry) == 3 and all(isinstance(x, str) and x.strip() for x in entry):
            out[name] = (entry[0], entry[1], entry[2])
        elif isinstance(entry, dict) and all(isinstance(entry.get(k), str) and entry[k].strip() for k in ("target_object", "property", "unit")):
            out[name] = (entry["target_object"], entry["property"], entry["unit"])
        else:
            raise ValueError(f"Malformed approved parameter mapping for {name}")
    return out


def prepare_native_project(spec: dict[str, Any], source: Path | None, work_dir: Path, api: Any = None) -> tuple[Path, str]:
    """Return (project_path, solver_region_name) for a native Lumerical run."""
    engine = spec["engine"]
    host = ENGINES[engine]
    region = SOLVER_REGIONS[engine]
    src = spec["project_source"]
    if src["mode"] == "parameterized_builder":
        with session(host, api=api, edit=False) as app:
            project_path = build_passive_project(app, spec, work_dir)
        return project_path, region
    if source is None or not Path(source).is_file():
        raise ValueError("Uploaded native project source file is missing")
    return Path(source), region


def load_upstream_artifacts(
    spec: dict[str, Any],
    work_dir: Path | None = None,
    upstream_files: dict[str, Path] | None = None,
) -> list[dict[str, Any]]:
    """Resolve and SHA-256-verify authorized upstream_artifacts declared on Spec v2.0."""
    declared = spec.get("upstream_artifacts") or []
    if not declared:
        return []

    manifest_by_id: dict[str, Path] = {}
    if work_dir is not None:
        manifest_path = Path(work_dir) / "upstream" / "manifest.json"
        if manifest_path.is_file():
            entries = json.loads(manifest_path.read_text(encoding="utf-8"))
            if isinstance(entries, list):
                for entry in entries:
                    if isinstance(entry, dict) and entry.get("asset_id") and entry.get("path"):
                        manifest_by_id[str(entry["asset_id"])] = Path(str(entry["path"]))

    resolved: list[dict[str, Any]] = []
    for ref in declared:
        asset_id = str(ref["asset_id"])
        role = str(ref["role"])
        expected_sha = str(ref.get("sha256") or "").lower()
        local_path: Path | None = None
        if upstream_files:
            if asset_id in upstream_files:
                local_path = Path(upstream_files[asset_id])
            elif role in upstream_files:
                local_path = Path(upstream_files[role])
        if local_path is None:
            local_path = manifest_by_id.get(asset_id)
        if local_path is None and work_dir is not None:
            ext = {"temperature_map": ".mat", "sparam_compact_model": ".sparam", "project_manifest": ".json"}.get(role, "")
            candidate = Path(work_dir) / "upstream" / f"{asset_id}{ext}"
            if candidate.is_file():
                local_path = candidate
        if local_path is None or not local_path.is_file():
            raise ValueError(f"Authorized upstream artifact '{asset_id}' (role='{role}') is missing on worker disk")
        actual_sha = hashlib.sha256(local_path.read_bytes()).hexdigest()
        if expected_sha and actual_sha != expected_sha:
            raise ValueError(f"Upstream artifact '{asset_id}' SHA-256 mismatch: expected {expected_sha}, got {actual_sha}")
        resolved.append({
            "role": role,
            "asset_id": asset_id,
            "sha256": actual_sha,
            "path": local_path,
        })
    return resolved


def _port_power(outputs: dict[str, list[float]], port: str) -> float:
    if port not in outputs:
        return _POWER_FLOOR
    re_v, im_v = outputs[port]
    return max(_POWER_FLOOR, float(re_v) * float(re_v) + float(im_v) * float(im_v))


def _contiguous_bandwidth_nm(wls: list[float], db_vals: list[float], drop_db: float) -> float:
    if len(wls) < 2:
        return 0.0
    peak_idx = max(range(len(db_vals)), key=lambda i: db_vals[i])
    cutoff = db_vals[peak_idx] - drop_db
    lo = peak_idx
    while lo > 0 and db_vals[lo - 1] >= cutoff:
        lo -= 1
    hi = peak_idx
    while hi + 1 < len(db_vals) and db_vals[hi + 1] >= cutoff:
        hi += 1
    return max(0.0, float(wls[hi] - wls[lo]))


def _compute_spectral_metrics(
    pack_id: str,
    ports: list[str],
    s_by_wl: list[tuple[float, dict[str, list[float]]]],
    *,
    nominal_s_by_wl: list[tuple[float, dict[str, list[float]]]] | None = None,
    band_nm: list[float] | None = None,
    port_in: str | None = None,
    port_out: str | None = None,
) -> dict[str, float]:
    if not s_by_wl:
        return {}
    pack = get_pack(pack_id)
    filtered = [
        (wl, out) for wl, out in s_by_wl
        if band_nm is None or (band_nm[0] - 1e-9 <= wl <= band_nm[1] + 1e-9)
    ]
    if not filtered:
        filtered = list(s_by_wl)
    wls = [wl for wl, _ in filtered]
    p_in = port_in or ports[0]

    # Signal, drop, and crosstalk port defaults per pack
    sig_ports = [port_out] if port_out else [p for p in pack.signal_ports if p in filtered[0][1]]
    if not sig_ports:
        sig_ports = [p for p in ports if p != p_in and p in filtered[0][1]][:1] or [p_in]
    drop_ports = [p for p in pack.drop_ports if p in filtered[0][1]]
    xtalk_ports = [p for p in pack.xtalk_ports if p in filtered[0][1]]

    # Primary signal transmission (use first signal port for per-port IL / BW)
    primary_out = sig_ports[0]
    p_sig_list = [_port_power(out, primary_out) for _, out in filtered]
    il_list = [-10.0 * math.log10(p) for p in p_sig_list]
    trans_db_list = [10.0 * math.log10(p) for p in p_sig_list]
    refl_list = [_port_power(out, p_in) for _, out in filtered]
    rl_list = [-10.0 * math.log10(r) for r in refl_list]

    il_max_db = max(il_list)
    rl_min_db = min(rl_list)

    # Imbalance across multi-output splitters/couplers
    if len(sig_ports) >= 2:
        imb_list = [
            abs(10.0 * math.log10(_port_power(out, sig_ports[0]) / _port_power(out, sig_ports[1])))
            for _, out in filtered
        ]
        imbalance_max_db = max(imb_list)
    else:
        imbalance_max_db = 0.0

    # Extinction ratio
    if pack_id == "bragg_grating":
        # Reflection-to-transmission stopband contrast at peak reflection
        er_series = [10.0 * math.log10(_port_power(out, p_in) / _port_power(out, primary_out)) for _, out in filtered]
        er_min_db = max(er_series)  # Peak Bragg rejection depth
        bw_curve = [10.0 * math.log10(_port_power(out, p_in)) for _, out in filtered]
    elif drop_ports:
        er_series = [
            10.0 * math.log10(_port_power(out, primary_out) / _port_power(out, drop_ports[0]))
            for _, out in filtered
        ]
        er_min_db = min(er_series)
        bw_curve = trans_db_list
    else:
        er_series = [10.0 * math.log10(_port_power(out, primary_out) / _port_power(out, p_in)) for _, out in filtered]
        er_min_db = min(er_series)
        bw_curve = trans_db_list

    # Paired-wavelength ER change against nominal corner
    er_change_max_db = 0.0
    if nominal_s_by_wl:
        nom_map = {round(wl, 6): out for wl, out in nominal_s_by_wl}
        for (wl, _), er_val in zip(filtered, er_series):
            nom_out = nom_map.get(round(wl, 6))
            if nom_out is None:
                continue
            if pack_id == "bragg_grating":
                nom_er = 10.0 * math.log10(_port_power(nom_out, p_in) / _port_power(nom_out, primary_out))
            elif drop_ports:
                nom_er = 10.0 * math.log10(_port_power(nom_out, primary_out) / _port_power(nom_out, drop_ports[0]))
            else:
                nom_er = 10.0 * math.log10(_port_power(nom_out, primary_out) / _port_power(nom_out, p_in))
            er_change_max_db = max(er_change_max_db, abs(er_val - nom_er))

    # Crosstalk
    if xtalk_ports:
        crosstalk_max_db = max(10.0 * math.log10(_port_power(out, xp)) for _, out in filtered for xp in xtalk_ports)
    else:
        crosstalk_max_db = max(10.0 * math.log10(r) for r in refl_list)

    bw_1db = _contiguous_bandwidth_nm(wls, bw_curve, 1.0)
    bw_3db = _contiguous_bandwidth_nm(wls, bw_curve, 3.0)
    peak_idx = max(range(len(bw_curve)), key=lambda i: bw_curve[i])
    target_wl = 0.5 * (band_nm[0] + band_nm[1]) if band_nm else 0.5 * (wls[0] + wls[-1])
    center_err = abs(wls[peak_idx] - target_wl)

    return {
        "IL_max_db": round(il_max_db, 6),
        "ER_min_db": round(er_min_db, 6),
        "ER_change_max_db": round(er_change_max_db, 6),
        "imbalance_max_db": round(imbalance_max_db, 6),
        "return_loss_min_db": round(rl_min_db, 6),
        "crosstalk_max_db": round(crosstalk_max_db, 6),
        "bandwidth_1db_nm": round(bw_1db, 6),
        "bandwidth_3db_nm": round(bw_3db, 6),
        "center_wavelength_error_nm": round(center_err, 6),
    }


_METRIC_ALIASES = {
    "il_db": "IL_max_db",
    "il_max_db": "IL_max_db",
    "er_db": "ER_min_db",
    "er_min_db": "ER_min_db",
    "er_change_max_db": "ER_change_max_db",
}


def compute_trial_metrics_and_verdicts(
    spec: dict[str, Any],
    trial_data: dict[str, Any],
    nominal_trial_data: dict[str, Any] | None = None,
) -> tuple[dict[str, float], dict[str, bool], bool]:
    """Compute metrics_map, goal_verdicts, and numeric_passes for one (candidate, corner)."""
    pack_id = spec["device_pack"]
    ports = trial_data.get("ports") or list(ports_for_pack(pack_id, spec["project_source"].get("builder_id"), spec.get("port_mappings")))
    metrics_map: dict[str, float] = {}
    metrics_map.update(trial_data.get("fde_metrics") or {})

    s_by_wl = trial_data.get("s_by_wl") or []
    nom_s = (nominal_trial_data or {}).get("s_by_wl")
    if s_by_wl:
        metrics_map.update(_compute_spectral_metrics(pack_id, ports, s_by_wl, nominal_s_by_wl=nom_s))
    else:
        # FDE-only fallback if a goal asks for IL/bend loss from propagation loss
        loss_cm = metrics_map.get("loss_db_cm", 0.0)
        metrics_map.setdefault("IL_max_db", round(loss_cm * 0.002 + metrics_map.get("bend_loss_db", 0.0), 6))

    # Populate goal-specific band/port overrides and lowercase aliases requested in goals_v2
    goal_verdicts: dict[str, bool] = {}
    all_pass = True
    for g in spec["goals_v2"]:
        m_key = g["metric"]
        if (g.get("band_nm") or g.get("port_in") or g.get("port_out")) and s_by_wl:
            scoped = _compute_spectral_metrics(
                pack_id,
                ports,
                s_by_wl,
                nominal_s_by_wl=nom_s,
                band_nm=g.get("band_nm"),
                port_in=g.get("port_in"),
                port_out=g.get("port_out"),
            )
            canonical = _METRIC_ALIASES.get(m_key, m_key)
            if canonical in scoped:
                metrics_map[m_key] = scoped[canonical]
        if m_key not in metrics_map:
            alias = _METRIC_ALIASES.get(m_key)
            if alias and alias in metrics_map:
                metrics_map[m_key] = metrics_map[alias]
            else:
                raise ValueError(f"Metric '{m_key}' required by goal '{g['id']}' was not produced by engine '{spec['engine']}'")
        val = float(metrics_map[m_key])
        thr = float(g["threshold"])
        passed = (val <= thr) if g["comparator"] == "lte" else (val >= thr)
        goal_verdicts[g["id"]] = passed
        all_pass = all_pass and passed

    return metrics_map, goal_verdicts, all_pass


def build_v2_result(
    spec: dict[str, Any],
    *,
    solver_adapter: str,
    trial_outputs: list[tuple[str, str, dict[str, Any]]],
    assumptions: list[str],
    work_dir: Path | None = None,
    emit_sparam: bool = True,
) -> dict[str, Any]:
    """Assemble a schema-compliant v2 Result dictionary and optionally write .sparam."""
    provenance, validation_status = expected_provenance_status(spec)
    tier = effective_tier(spec)
    unit_cost = tier_cost(tier)
    pack_id = spec["device_pack"]

    nominal_map = {cid: data for cid, kid, data in trial_outputs if kid == "nominal"}
    candidate_results: list[dict[str, Any]] = []
    s_matrix: list[dict[str, Any]] = []
    mode_table: list[dict[str, Any]] = []
    diagnosis: list[str] = []
    seen_diag: set[str] = set()

    worst_residual = 0.0
    any_diverged = False
    conv_status = "converged"
    all_ports: list[str] = []

    for cid, kid, data in trial_outputs:
        metrics_map, goal_verdicts, numeric_passes = compute_trial_metrics_and_verdicts(
            spec, data, nominal_map.get(cid)
        )
        candidate_results.append({
            "candidate_id": cid,
            "corner_id": kid,
            "metrics_map": metrics_map,
            "goal_verdicts": goal_verdicts,
            "loss_breakdown": dict(data.get("loss_breakdown") or {}),
            "numeric_passes": numeric_passes,
            "physics_ok": False,
            "failed_gates": [],
        })
        ports = data.get("ports") or []
        if ports and not all_ports:
            all_ports = list(ports)
        p_in = ports[0] if ports else "p1"
        for wl, outputs in data.get("s_by_wl") or ():
            s_matrix.append({
                "candidate_id": cid,
                "corner_id": kid,
                "wavelength_nm": float(wl),
                "port_in": p_in,
                "outputs": outputs,
            })
        if kid == "nominal" and not mode_table and data.get("mode_table"):
            mode_table = list(data["mode_table"])

        tel = data.get("solver_telemetry") or {}
        if tel.get("diverged"):
            any_diverged = True
        if tel.get("status") in ("diverged", "failed"):
            conv_status = tel["status"]
        elif tel.get("status") != "converged" and conv_status == "converged":
            conv_status = tel.get("status") or "not_converged"
        res = tel.get("residual")
        if isinstance(res, (int, float)) and math.isfinite(res):
            worst_residual = max(worst_residual, float(res))

        if kid == "nominal":
            for note in diagnose_metrics(pack_id, metrics_map):
                if note not in seen_diag:
                    seen_diag.add(note)
                    diagnosis.append(note)
            for note in data.get("extra_diagnosis") or ():
                if note not in seen_diag:
                    seen_diag.add(note)
                    diagnosis.append(note)

    passing = sum(1 for row in candidate_results if row["numeric_passes"])
    label = (
        "Synthetic analytic-demo output only; not Lumerical or measured hardware data."
        if provenance == "analytic-demo"
        else "Open-numerical L1 output; requires convergence and native solver review."
        if provenance == "open-numerical"
        else "Native Lumerical output extracted; requires independent physical convergence review."
    )
    summary = f"{spec['engine']} ({pack_id}): {passing}/{len(candidate_results)} trials pass numeric goals. {label}"

    result: dict[str, Any] = {
        "schema_version": "2.0",
        "provenance": provenance,
        "validation_status": validation_status,
        "fidelity_tier": tier,
        "estimated_unit_cost": unit_cost,
        "solver_adapter": solver_adapter,
        "summary": summary,
        "candidate_results": candidate_results,
        "solver_telemetry": {
            "status": conv_status,
            "residual": worst_residual,
            "diverged": any_diverged,
        },
        "model_assumptions": list(assumptions),
    }
    if s_matrix:
        result["s_matrix"] = s_matrix
    if mode_table:
        result["mode_table"] = mode_table
    if diagnosis:
        result["diagnosis"] = diagnosis

    # Emit .sparam compact model artifact into work_dir/artifacts when requested and S-matrix exists.
    if emit_sparam and s_matrix and work_dir is not None:
        sparam_path = Path(work_dir) / "artifacts" / f"{pack_id}.sparam"
        write_sparam(
            sparam_path,
            s_matrix,
            ports=all_ports or list(ports_for_pack(pack_id, spec["project_source"].get("builder_id"), spec.get("port_mappings"))),
            metadata={
                "provenance": provenance,
                "validation_status": validation_status,
                "engine": spec["engine"],
                "device_pack": pack_id,
            },
        )
    return result
