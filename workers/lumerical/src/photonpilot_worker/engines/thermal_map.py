"""Pure-Python MATLAB Level 5 .mat writer/reader for HEAT -> MODE FDE temperature maps.

Zero SciPy dependency; emits standard uncompressed MATLAB v5 miMATRIX elements
readable by MATLAB, Lumerical matlabload(), scipy.io.loadmat(), and read_thermal_mat().
"""
from __future__ import annotations

import hashlib
import json
import math
import struct
from pathlib import Path
from typing import Any

_MI_INT8 = 1
_MI_INT32 = 5
_MI_UINT32 = 6
_MI_DOUBLE = 9
_MI_UTF8 = 16
_MI_MATRIX = 14
_MX_CHAR_CLASS = 4
_MX_DOUBLE_CLASS = 6

REQUIRED_COORDINATE_SYSTEM = "2D_XY_cross_section"
REQUIRED_METADATA_KEYS = (
    "coordinate_system",
    "orientation",
    "length_unit",
    "temperature_unit",
    "fixed_drive_mw",
    "candidate_id",
    "corner_id",
    "provenance",
)


def _pad8(data: bytes) -> bytes:
    rem = len(data) % 8
    return data if rem == 0 else data + b"\x00" * (8 - rem)


def _element(dtype: int, payload: bytes) -> bytes:
    return struct.pack("<II", dtype, len(payload)) + _pad8(payload)


def _pack_double_matrix(name: str, rows: list[list[float]]) -> bytes:
    nrows = len(rows)
    ncols = len(rows[0]) if nrows else 0
    # MATLAB stores 2D arrays in column-major (Fortran) order.
    flat = [float(rows[r][c]) for c in range(ncols) for r in range(nrows)]
    for val in flat:
        if not math.isfinite(val):
            raise ValueError(f"Non-finite value in .mat variable '{name}'")
    flags = _element(_MI_UINT32, struct.pack("<II", _MX_DOUBLE_CLASS, 0))
    dims = _element(_MI_INT32, struct.pack("<ii", nrows, ncols))
    name_el = _element(_MI_INT8, name.encode("ascii"))
    data_el = _element(_MI_DOUBLE, struct.pack(f"<{len(flat)}d", *flat))
    body = flags + dims + name_el + data_el
    return struct.pack("<II", _MI_MATRIX, len(body)) + body


def _pack_char_matrix(name: str, text: str) -> bytes:
    encoded = text.encode("utf-8")
    flags = _element(_MI_UINT32, struct.pack("<II", _MX_CHAR_CLASS, 0))
    dims = _element(_MI_INT32, struct.pack("<ii", 1, len(encoded)))
    name_el = _element(_MI_INT8, name.encode("ascii"))
    data_el = _element(_MI_UTF8, encoded)
    body = flags + dims + name_el + data_el
    return struct.pack("<II", _MI_MATRIX, len(body)) + body


def _validate_2d(name: str, arr: list[list[float]]) -> tuple[int, int]:
    if not isinstance(arr, list) or not arr or not isinstance(arr[0], list) or not arr[0]:
        raise ValueError(f"{name} must be a non-empty 2D numeric array")
    ncols = len(arr[0])
    if any(len(row) != ncols for row in arr):
        raise ValueError(f"{name} must be rectangular")
    return len(arr), ncols


def write_thermal_mat(
    path: str | Path,
    *,
    x_m: list[float],
    y_m: list[float],
    t_k: list[list[float]],
    domain_mask: list[list[float]],
    core_mask: list[list[float]],
    metadata: dict[str, Any],
) -> dict[str, Any]:
    """Write a validated MATLAB Level 5 .mat temperature map atomically."""
    ny, nx = _validate_2d("T_K", t_k)
    if len(x_m) != nx or len(y_m) != ny:
        raise ValueError("x_m/y_m dimensions do not match T_K shape")
    if _validate_2d("domain_mask", domain_mask) != (ny, nx):
        raise ValueError("domain_mask shape does not match T_K")
    if _validate_2d("core_mask", core_mask) != (ny, nx):
        raise ValueError("core_mask shape does not match T_K")
    if any(a >= b for a, b in zip(x_m, x_m[1:])) or any(a >= b for a, b in zip(y_m, y_m[1:])):
        raise ValueError("x_m and y_m coordinate axes must be strictly ascending")

    meta = dict(metadata)
    for key in REQUIRED_METADATA_KEYS:
        if key not in meta or meta[key] in (None, ""):
            raise ValueError(f"Missing required thermal .mat metadata '{key}'")
    if float(meta["fixed_drive_mw"]) <= 0.0:
        raise ValueError("fixed_drive_mw must be positive")

    min_k = min(float(v) for row in t_k for v in row)
    max_k = max(float(v) for row in t_k for v in row)
    if not (math.isfinite(min_k) and math.isfinite(max_k) and min_k > 0.0 and max_k >= min_k):
        raise ValueError("T_K must contain finite positive Kelvin temperatures")

    banner = b"MATLAB 5.0 MAT-file, Platform: PhotonPilot-HEAT-v2"
    header = banner.ljust(116, b" ") + b"\x00" * 8 + struct.pack("<H", 0x0100) + b"IM"
    assert len(header) == 128

    parts = [
        header,
        _pack_double_matrix("x_m", [x_m]),
        _pack_double_matrix("y_m", [[v] for v in y_m]),
        _pack_double_matrix("T_K", t_k),
        _pack_double_matrix("domain_mask", domain_mask),
        _pack_double_matrix("core_mask", core_mask),
        _pack_char_matrix("metadata_json", json.dumps(meta, sort_keys=True, allow_nan=False)),
    ]
    raw = b"".join(parts)

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".tmp")
    tmp.write_bytes(raw)
    tmp.replace(target)
    return {
        "path": str(target),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "min_k": min_k,
        "max_k": max_k,
        "shape": [ny, nx],
    }


def _read_element(buf: bytes, offset: int) -> tuple[int, bytes, int]:
    if offset + 8 > len(buf):
        raise ValueError("Truncated .mat element header")
    raw_type, raw_len = struct.unpack_from("<II", buf, offset)
    # Handle MATLAB v5 Small Data Element (upper 16 bits of raw_type carry byte length).
    small_len = (raw_type >> 16) & 0xFFFF
    if small_len > 0:
        dtype = raw_type & 0xFFFF
        payload = buf[offset + 4 : offset + 4 + small_len]
        return dtype, payload, offset + 8
    dtype = raw_type
    end = offset + 8 + raw_len
    if end > len(buf):
        raise ValueError("Truncated .mat element payload")
    payload = buf[offset + 8 : end]
    padded = end + ((8 - (raw_len % 8)) % 8)
    return dtype, payload, padded


def read_thermal_mat(path: str | Path, *, expected_coordinate_system: str = REQUIRED_COORDINATE_SYSTEM) -> dict[str, Any]:
    """Read and validate a PhotonPilot HEAT MATLAB Level 5 .mat temperature map."""
    raw = Path(path).read_bytes()
    if len(raw) < 128 or not raw[:10].startswith(b"MATLAB 5.0") or raw[126:128] != b"IM":
        raise ValueError("Invalid or unsupported MATLAB v5 .mat temperature map header")

    variables: dict[str, Any] = {}
    offset = 128
    while offset < len(raw):
        dtype, body, offset = _read_element(raw, offset)
        if dtype != _MI_MATRIX:
            raise ValueError(f"Unexpected .mat top-level data type {dtype}")
        pos = 0
        _, flag_bytes, pos = _read_element(body, pos)
        mx_class = struct.unpack_from("<I", flag_bytes, 0)[0] & 0xFF
        _, dim_bytes, pos = _read_element(body, pos)
        nrows, ncols = struct.unpack_from("<ii", dim_bytes, 0)
        _, name_bytes, pos = _read_element(body, pos)
        var_name = name_bytes.decode("ascii").rstrip("\x00")
        data_type, data_bytes, pos = _read_element(body, pos)

        if mx_class == _MX_CHAR_CLASS:
            if data_type == _MI_UTF8 or data_type == _MI_INT8:
                variables[var_name] = data_bytes.decode("utf-8")
            else:
                variables[var_name] = data_bytes.decode("utf-16-le")
        elif mx_class == _MX_DOUBLE_CLASS:
            count = nrows * ncols
            vals = struct.unpack_from(f"<{count}d", data_bytes, 0)
            if any(not math.isfinite(v) for v in vals):
                raise ValueError(f"Non-finite value in .mat variable '{var_name}'")
            # Unpack column-major MATLAB storage back into row-major Python lists.
            matrix = [[vals[c * nrows + r] for c in range(ncols)] for r in range(nrows)]
            variables[var_name] = matrix
        else:
            raise ValueError(f"Unsupported .mat array class {mx_class}")

    for req in ("x_m", "y_m", "T_K", "domain_mask", "core_mask", "metadata_json"):
        if req not in variables:
            raise ValueError(f"Thermal .mat artifact is missing required variable '{req}'")

    meta = json.loads(variables["metadata_json"])
    if not isinstance(meta, dict):
        raise ValueError("Thermal .mat metadata_json must be a JSON object")
    for key in REQUIRED_METADATA_KEYS:
        if key not in meta or meta[key] in (None, ""):
            raise ValueError(f"Thermal .mat artifact missing required metadata '{key}'")
    if expected_coordinate_system and meta.get("coordinate_system") != expected_coordinate_system:
        raise ValueError(
            f"Coordinate system mismatch in temperature_map: expected '{expected_coordinate_system}', got '{meta.get('coordinate_system')}'"
        )
    if meta.get("length_unit") != "m" or meta.get("temperature_unit") != "K":
        raise ValueError("Thermal .mat artifact must declare SI units (length_unit='m', temperature_unit='K')")

    x_m = [float(v) for v in variables["x_m"][0]]
    y_m = [float(row[0]) for row in variables["y_m"]]
    t_k = variables["T_K"]
    domain_mask = variables["domain_mask"]
    core_mask = variables["core_mask"]
    ny, nx = _validate_2d("T_K", t_k)
    if len(x_m) != nx or len(y_m) != ny:
        raise ValueError("Thermal .mat coordinate axes do not match T_K shape")
    if _validate_2d("domain_mask", domain_mask) != (ny, nx) or _validate_2d("core_mask", core_mask) != (ny, nx):
        raise ValueError("Thermal .mat mask dimensions do not match T_K shape")
    min_k = min(float(v) for row in t_k for v in row)
    max_k = max(float(v) for row in t_k for v in row)
    if min_k <= 0.0 or max_k < min_k:
        raise ValueError("Thermal .mat contains invalid Kelvin extrema")

    return {
        "x_m": x_m,
        "y_m": y_m,
        "T_K": t_k,
        "domain_mask": domain_mask,
        "core_mask": core_mask,
        "metadata": meta,
        "min_k": min_k,
        "max_k": max_k,
        "sha256": hashlib.sha256(raw).hexdigest(),
    }
