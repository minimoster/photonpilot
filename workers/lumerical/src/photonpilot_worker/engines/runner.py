"""Trusted adapters supply the source, approved mapping and extraction callback."""
import hashlib
import json
import math
import tempfile
from itertools import product
from pathlib import Path

from .session import ENGINES, session

ADAPTERS = {}  # Fixed (engine, device_pack, builder_id, stack_id) keys populated by native adapters.
SCALE = {"nm": 1e-9, "um": 1e-6, "µm": 1e-6, "m": 1, "K": 1, "V": 1, "W": 1,
         "mW": 1e-3, "deg": 1, "1": 1, "unitless": 1}
SETTINGS = {"mesh_accuracy": ("mesh accuracy", 1, 8),
            "simulation_time_fs": ("simulation time", 1e-15, math.inf),
            "auto_shutoff_min": ("auto shutoff min", 1, 1),
            "num_modes": ("number of trial modes", 1, 128),
            "boundary_condition": ("x min bc", 1, None)}


def select_adapter(spec):
    src = spec["project_source"]
    key = (spec["engine"], spec["device_pack"], src.get("builder_id"), src.get("stack_id"))
    if src["mode"] == "uploaded_asset":
        if not src.get("asset_id") or src["asset_id"] != spec.get("source_asset_id") or "builder_id" in src:
            raise ValueError("Invalid project source")
    elif src["mode"] != "parameterized_builder" or not src.get("builder_id") or "asset_id" in src:
        raise ValueError("Invalid builder")
    if spec["execution_mode"] != "lumerical" or key not in ADAPTERS:
        raise ValueError("No approved v2 adapter for this engine, device, builder and stack")
    return ADAPTERS[key]


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, allow_nan=False).encode()).hexdigest()


def number(value):
    if type(value) not in (float, int) or not math.isfinite(value):
        raise ValueError("Expected finite number")
    return value


def trials(spec, approved, region):
    if spec["version"] != "2.0" or spec["template"] != "universal-lumerical-v2":
        raise ValueError("Invalid v2 plan")
    params, candidates, corners = spec["parameters"], spec["candidates"], spec["corners"]
    for rows, field, limit in [(params, "name", 16), (candidates, "id", 64), (corners, "id", 9)]:
        ids = {row[field] for row in rows}
        if not 1 <= len(ids) == len(rows) <= limit or not all(isinstance(i, str) and i.strip() for i in ids):
            raise ValueError("Invalid or duplicate trial identifiers")
    if "nominal" not in ids or spec["max_trials"] != len(candidates) * len(corners):
        raise ValueError("Invalid trial count or missing nominal")
    settings = {}
    for key, value in spec.get("solver_settings", {}).items():
        prop, scale, limit = SETTINGS[key]
        if limit is None:
            if value not in ("PML", "Metal", "Periodic", "Symmetric", "Anti-Symmetric"):
                raise ValueError("Unsupported boundary")
            for axis in ("x", "y", "z"):
                for side in ("min", "max"):
                    settings[region, f"{axis} {side} bc"] = value
        else:
            if not 0 < number(value) <= limit or (limit in (8, 128) and type(value) != int):
                raise ValueError("Invalid solver setting")
            settings[region, prop] = value * scale
    for candidate, corner in product(candidates, corners):
        values, offsets = candidate["values"], corner["offsets"]
        if set(values) != {p["name"] for p in params} or offsets.keys() - values.keys():
            raise ValueError("Invalid parameter tuple")
        edits = settings.copy()
        for p in params:
            name = p["name"]
            target = (p["target_object"], p["property"])
            if approved.get(name) != (*target, p["unit"]) or target in edits:
                raise ValueError("Unapproved or duplicate target")
            delta = number(offsets.get(name, 0))
            if delta and corner["id"] == "nominal":
                raise ValueError("Invalid nominal offset")
            value = number(number(values[name]) + delta)
            if "bounds" in p:
                low, high = p["bounds"]
                if not number(low) <= value <= number(high):
                    raise ValueError("Corner outside bounds")
            edits[target] = value * SCALE[p["unit"]]
        yield candidate["id"], corner["id"], edits


def apply_edits(app, edits):
    for target, value in edits.items():
        app.setnamed(*target, value)
    for target, value in edits.items():
        actual = app.getnamed(*target)
        if not (actual == value if isinstance(value, str) else math.isclose(float(actual), value, rel_tol=1e-9)):
            raise ValueError("Parameter readback mismatch")


def run_trials(spec, project, work_dir, *, approved, region, solve, api=None, cancelled=lambda: False):
    host = ENGINES[spec["engine"]]
    batch = list(trials(spec, approved, region))
    with Path(project).open("rb") as stream:
        source = hashlib.file_digest(stream, "sha256").hexdigest()
    signature = digest([spec, source, region])
    root = Path(work_dir) / "checkpoints"
    root.mkdir(exist_ok=True, parents=True)
    results = []
    for cid, kid, edits in batch:
        if cancelled():
            raise InterruptedError("Cancelled")
        identity = {"candidate_id": cid, "corner_id": kid, "spec_digest": signature}
        path = root / (digest([cid, kid]) + ".json")
        if path.exists():
            record = json.loads(path.read_text(encoding="utf8"))
            checksum = record.pop("checksum")
            if digest(record) != checksum:
                raise ValueError("Corrupt checkpoint")
            if record.get("identity") == identity:
                results.append(record["result"])
                continue
        with session(host, project, api) as app:
            apply_edits(app, edits)
            if cancelled():
                raise InterruptedError("Cancelled")
            result = solve(app, cid, kid)
        record = {"identity": identity, "result": result}
        record["checksum"] = digest(record)
        with tempfile.NamedTemporaryFile("w", dir=root, delete=False) as tmp:
            json.dump(record, tmp, allow_nan=False)
        Path(tmp.name).replace(path)
        results.append(result)
    return results
