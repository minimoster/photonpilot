"""Read named metadata only. Never save or run a project."""
import hashlib
import json
import math
import re
import sys
from pathlib import Path

from .session import HOSTS, session

SETTINGS = {"mesh accuracy", "simulation time", "auto shutoff min", "number of trial modes",
            "cells", "number of cell groups", "modes", "number of modes", "solver type",
            "solver mode", "solver physics", "analysis type",
            "start frequency", "stop frequency", "center frequency", "frequency range",
            "number of points", "enabled", "wavelength start", "wavelength stop", "material"}


def safe(value):
    return (isinstance(value, str) and re.fullmatch(r"[\w .()+%\-]{1,100}", value)
            and not re.search(r"secret|password|token|key|credential|script|bearer|[\w-]{32}", value, re.I))


def read(fn, *args):
    try:
        return fn(*args)
    except Exception:
        return None


def names(data):
    if isinstance(data, str):
        data = data.splitlines()
    return [s for s in (data or []) if safe(s)][:48]


def scalar(value, depth=0):
    if depth > 2:
        return None
    if hasattr(value, "tolist"):
        value = value.tolist()
    if isinstance(value, list):
        return [scalar(v, depth + 1) for v in value[:32] if isinstance(v, (int, float, list))]
    if isinstance(value, (float, int)) and math.isfinite(value):
        return value
    return None


def inspect_object(app, path, kind):
    available = read(app.getnamed, path)
    if isinstance(available, str):
        available = available.splitlines()
    keys = [k for k in (available or []) if safe(k)]
    props = sorted(keys, key=lambda k: k not in SETTINGS)[:64]
    settings = {}
    for key in props:
        if key not in SETTINGS and kind.lower() not in ("unknown", "model") and "group" not in kind.lower():
            continue
        raw = read(app.getnamed, path, key)
        value = raw if key in SETTINGS and safe(raw) else scalar(raw)
        if value is not None:
            settings[key] = value
    return {"name": path, "type": kind if safe(kind) else "unknown", "properties": props,
            "settings": settings, "results": names(read(app.getresult, path))}


def introspect(project, api=None):
    path = Path(project)
    host = HOSTS.get(path.suffix.lower())
    if not host:
        raise ValueError("Unsupported project extension")
    try:
        with session(host, path, api, edit=False) as app:
            with path.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            manifest = {"status": "ok", "host": host, "source_sha256": digest,
                        "objects": [], "truncated": False}
            version = read(getattr(app, "version", None))
            if safe(version):
                manifest["version"] = version
            if host == "INTERCONNECT":
                manifest["objects"].append(inspect_object(app, "::Root Element", "model"))
            else:
                manifest["objects"].append(inspect_object(app, "::model", "model"))
            app.selectall()
            count = int(app.getnumber())
            for index in range(1, min(count, 128) + 1):
                name = app.get("name", index)
                if safe(name):
                    kind = read(app.get, "type", index) or read(app.get, "element type", index)
                    if not kind:
                        kind = read(app.getnamed, name, "type")
                    obj = inspect_object(app, name, kind or "unknown")
                    manifest["objects"].append(obj)
                    if len(json.dumps(manifest)) > 240000:
                        manifest["objects"].pop()
                        manifest["truncated"] = True
                        break
            manifest["truncated"] |= count > 128
            for obj in manifest["objects"]:
                hint = (obj["name"] + " " + obj["type"]).lower()
                obj["role"] = next((r for r in ("source", "port", "monitor", "group", "ona")
                                    if r in hint), "object")
                if host == "INTERCONNECT" and obj["type"].lower() == "optical network analyzer":
                    obj["role"] = "ona"
                    if obj["settings"].get("enabled", 1):
                        obj["engine_hint"] = "interconnect"
                    continue
                for engine, token in (("mode_varfdtd", "varfdtd"), ("mode_fde", "fde"),
                                      ("mode_eme", "eme"), ("fdtd", "fdtd"),
                                      ("heat", "heat"), ("interconnect", "ona")):
                    if re.search(r"\b" + token + r"\b", hint) and obj["settings"].get("enabled", 1):
                        obj["role"] = "solver" if token != "ona" else "ona"
                        obj["engine_hint"] = engine
                        break
            manifest["materials"] = sorted({o["settings"]["material"] for o in manifest["objects"]
                                            if isinstance(o["settings"].get("material"), str)})
            return manifest
    except (ImportError, AttributeError):
        return {"status": "lumerical_unavailable"}
    except Exception:
        return {"status": "inspection_failed"}


if __name__ == "__main__":
    print(json.dumps(introspect(sys.argv[1]), allow_nan=False))
