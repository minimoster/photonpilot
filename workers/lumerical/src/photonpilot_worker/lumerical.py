"""Operator-configured existing-FDTD-project bridge.

This module never compiles an LLM script. It uses explicit, local object/dataset
mappings. Native project scripts may still run inside Lumerical: run the worker
under an isolated OS account with a restricted working directory.
"""

from __future__ import annotations

import bisect
import importlib
import json
import math
import os
import sys
from pathlib import Path
from typing import Any

from .science import finite, power_point, summarize, validate_spec


def load_api():
    try:
        return importlib.import_module("ansys.lumerical.core")
    except ImportError:
        path = os.environ.get("LUMERICAL_PYTHON_PATH")
        if path:
            directory = Path(path).resolve()
            if not (directory / "lumapi.py").is_file():
                raise RuntimeError("LUMERICAL_PYTHON_PATH must point to an installation containing lumapi.py")
            sys.path.insert(0, str(directory))
        try:
            return importlib.import_module("lumapi")
        except ImportError as exc:
            raise RuntimeError("Lumerical API unavailable. Install PyLumerical or configure LUMERICAL_PYTHON_PATH on a licensed workstation.") from exc


def _plain(value):
    return value.tolist() if hasattr(value, "tolist") else value


def _vector(value, mode_index: int | None = None) -> list[float]:
    value = _plain(value)
    while isinstance(value, list) and len(value) == 1 and isinstance(value[0], list):
        value = value[0]
    if not isinstance(value, list):
        value = [value]
    result = []
    for row in value:
        row = _plain(row)
        while isinstance(row, list) and len(row) == 1:
            row = row[0]
        if isinstance(row, list):
            if mode_index is None or mode_index >= len(row):
                raise ValueError("Dataset has multiple columns; configure an explicit TE0 mode_index")
            row = row[mode_index]
            while isinstance(row, list) and len(row) == 1:
                row = row[0]
        result.append(finite(row, "dataset value"))
    return result


def extract_port(sim, config: dict[str, Any]) -> tuple[list[float], list[float]]:
    data = sim.getresult(config["object"], config["result"])
    wavelengths = _vector(data[config["wavelength_field"]])
    powers = _vector(data[config["power_field"]], config["mode_index"])
    if len(wavelengths) != len(powers) or len(wavelengths) < 2:
        raise ValueError("Output wavelengths and normalized powers have incompatible lengths")
    pairs = sorted((w * 1e9, p) for w, p in zip(wavelengths, powers))
    if any(a[0] >= b[0] for a, b in zip(pairs, pairs[1:])):
        raise ValueError("Native wavelength grid must be unique")
    return [x[0] for x in pairs], [x[1] for x in pairs]


def interpolate(xs: list[float], ys: list[float], target: float) -> float:
    if target < xs[0] - 1e-6 or target > xs[-1] + 1e-6:
        raise ValueError("Requested wavelength range exceeds source-project monitor coverage")
    if target <= xs[0]:
        return ys[0]
    if target >= xs[-1]:
        return ys[-1]
    index = bisect.bisect_left(xs, target)
    lo, hi = index - 1, index
    return ys[lo] + (ys[hi] - ys[lo]) * (target - xs[lo]) / (xs[hi] - xs[lo])


def simulate(spec: dict[str, Any], source: Path, work_dir: Path) -> dict[str, Any]:
    validate_spec(spec)
    if spec["execution_mode"] != "lumerical":
        raise ValueError("Native Lumerical adapter only accepts lumerical execution mode")
    mapping_file = os.environ.get("LUMERICAL_MAPPING_FILE")
    if not mapping_file:
        raise RuntimeError("Configure LUMERICAL_MAPPING_FILE with reviewed arm objects and TE0 output datasets before a real run.")
    mapping = json.loads(Path(mapping_file).read_text(encoding="utf-8"))
    if mapping.get("product") != "FDTD" or mapping.get("power_normalization") != "incident_TE0" or mapping.get("drive_policy") != "fixed_nominal":
        raise ValueError("Mapping must declare FDTD, incident_TE0 normalization, and fixed_nominal drive")
    for arm in ("upper_arm", "lower_arm"):
        if not isinstance(mapping.get(arm), str) or not mapping[arm]:
            raise ValueError(f"Missing mapped {arm}")
    if mapping["upper_arm"] == mapping["lower_arm"]:
        raise ValueError("Upper and lower arm objects must be distinct")
    width_property = mapping.get("width_property")
    length_property = mapping.get("length_property")
    if not isinstance(width_property, str) or not isinstance(length_property, str):
        raise ValueError("Specify reviewed width_property and length_property")
    for key in ("p3", "p4"):
        output = mapping.get("outputs", {}).get(key, {})
        for field in ("object", "result", "wavelength_field", "power_field"):
            if not isinstance(output.get(field), str) or not output[field]:
                raise ValueError(f"Missing {key}.{field} dataset mapping")
        mode_index = output.get("mode_index")
        if isinstance(mode_index, bool) or not isinstance(mode_index, int) or mode_index < 0:
            raise ValueError("Explicit TE0 dataset mode_index is required")
    if source.suffix.lower() != ".fsp" or not source.is_file():
        raise ValueError("This initial native recipe accepts an uploaded existing .fsp only")
    api = load_api()
    band = spec["wavelength_nm"]
    grid = [band["start"] + (band["stop"] - band["start"]) * i / (band["points"] - 1) for i in range(band["points"])]
    spectra, native = [], []
    for width in spec["widths_um"]:
        for corner in (-spec["width_error_nm"], 0, spec["width_error_nm"]):
            with api.FDTD(project=str(source), hide=True) as sim:
                sim.switchtolayout()
                for arm in (mapping["upper_arm"], mapping["lower_arm"]):
                    actual = float(sim.getnamed(arm, length_property)) * 1e6
                    if not math.isclose(actual, spec["arm_length_um"], rel_tol=1e-6, abs_tol=1e-6):
                        raise ValueError("Mapped arm length does not match frozen experiment specification")
                sim.setnamed(mapping["upper_arm"], width_property, (width + corner / 1000) * 1e-6)
                sim.setnamed(mapping["lower_arm"], width_property, width * 1e-6)
                # Read back actual values: a successful setter alone is not proof.
                for arm, expected in ((mapping["upper_arm"], width + corner / 1000), (mapping["lower_arm"], width)):
                    actual = float(sim.getnamed(arm, width_property)) * 1e6
                    if not math.isclose(actual, expected, rel_tol=1e-6, abs_tol=1e-6):
                        raise ValueError("Geometry update did not take effect")
                trial_path = work_dir / f"w{width:g}_corner{corner:+g}.fsp"
                sim.save(str(trial_path))
                sim.run()
                x3, y3 = extract_port(sim, mapping["outputs"]["p3"])
                x4, y4 = extract_port(sim, mapping["outputs"]["p4"])
                points = [power_point(w, interpolate(x3, y3, w), interpolate(x4, y4, w)) for w in grid]
                spectra.append({"width_um": width, "corner_nm": corner, "points": points})
                native.append({"width_um": width, "corner_nm": corner, "p3_wavelength_nm": x3, "p3": y3, "p4_wavelength_nm": x4, "p4": y4})
                sim.save(str(trial_path))
    (work_dir / "native-spectra.json").write_text(json.dumps(native, allow_nan=False), encoding="utf-8")
    (work_dir / "mapping-snapshot.json").write_text(json.dumps(mapping, ensure_ascii=False, indent=2), encoding="utf-8")
    result = summarize(spec, spectra, "lumerical")
    result["native_spectra"] = native
    result["summary"] += " Powers were linearly sampled onto the contract grid; native spectra and per-corner projects are retained on the worker. TE0/source/material/convergence assumptions require operator review."
    return result
