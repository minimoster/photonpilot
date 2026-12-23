"""Standard Lumerical/INTERCONNECT optical .sparam writer and passivity checker."""
from __future__ import annotations

import hashlib
import math
import re
from pathlib import Path
from typing import Any

C_M_S = 299792458.0
PASSIVITY_LIMIT = 1.002

_BLOCK_HEADER_RE = re.compile(
    r'^\("([^"]+)",\s*"([^"]+)",\s*(\d+),\s*"([^"]+)",\s*(\d+),\s*"([^"]+)"\)$'
)
_SHAPE_RE = re.compile(r"^\((\d+),\s*3\)$")


def _check_finite(val: float, label: str) -> float:
    if type(val) not in (int, float) or not math.isfinite(val):
        raise ValueError(f"{label} must be finite")
    return float(val)


def format_sparam(
    s_matrix: list[dict[str, Any]],
    *,
    ports: list[str] | tuple[str, ...],
    mode_indices: dict[str, int] | None = None,
    mode_labels: dict[str, str] | None = None,
    reference_planes_um: dict[str, float] | None = None,
    metadata: dict[str, Any] | None = None,
    candidate_id: str | None = None,
    corner_id: str | None = None,
) -> tuple[str, float, int]:
    """Serialize passive optical S-parameters into Lumerical/INTERCONNECT .sparam format.

    Returns (text, max_column_power, num_frequencies).
    """
    if not s_matrix:
        raise ValueError("Cannot write .sparam without S-matrix samples")
    if not ports:
        raise ValueError("Ordered port list is required for .sparam export")

    # Select target trial (prefer explicit candidate/corner, otherwise first nominal trial).
    if candidate_id is None or corner_id is None:
        nominal = next((row for row in s_matrix if row.get("corner_id") == "nominal"), s_matrix[0])
        candidate_id = candidate_id or nominal["candidate_id"]
        corner_id = corner_id or nominal["corner_id"]

    rows = [
        row for row in s_matrix
        if row["candidate_id"] == candidate_id and row["corner_id"] == corner_id
    ]
    if not rows:
        raise ValueError(f"No S-matrix samples found for ({candidate_id}, {corner_id})")

    # Group by (port_in, wavelength_nm) and enforce passivity on every column.
    by_in_wl: dict[tuple[str, float], dict[str, tuple[float, float]]] = {}
    wavelengths_set: set[float] = set()
    max_col_power = 0.0
    for row in rows:
        wl = _check_finite(row["wavelength_nm"], "wavelength_nm")
        if wl <= 0:
            raise ValueError("wavelength_nm must be positive")
        p_in = str(row["port_in"])
        key = (p_in, wl)
        if key in by_in_wl:
            raise ValueError(f"Duplicate S-matrix column for {key}")
        outputs = row["outputs"]
        parsed_out: dict[str, tuple[float, float]] = {}
        col_power = 0.0
        for p_out in sorted(outputs):
            re_v = _check_finite(outputs[p_out][0], "S_real")
            im_v = _check_finite(outputs[p_out][1], "S_imag")
            parsed_out[str(p_out)] = (re_v, im_v)
            col_power += re_v * re_v + im_v * im_v
        if col_power > PASSIVITY_LIMIT:
            raise ValueError(f"Non-passive S-matrix column {key}: power={col_power:.6f} > {PASSIVITY_LIMIT}")
        max_col_power = max(max_col_power, col_power)
        by_in_wl[key] = parsed_out
        wavelengths_set.add(wl)

    # INTERCONNECT requires ascending frequency axis (descending wavelength).
    wavelengths_desc = sorted(wavelengths_set, reverse=True)
    freqs_hz = [C_M_S / (wl * 1e-9) for wl in wavelengths_desc]
    if any(a >= b for a, b in zip(freqs_hz, freqs_hz[1:])):
        raise ValueError("Frequencies must be strictly ascending")

    port_order = list(ports)
    m_idx = {p: (mode_indices or {}).get(p, 1) for p in port_order}
    m_lbl = {p: (mode_labels or {}).get(p, "TE0") for p in port_order}
    ref_planes = {p: float((reference_planes_um or {}).get(p, 0.0)) for p in port_order}

    meta = dict(metadata or {})
    lines = [
        "# PhotonPilot Lumerical/INTERCONNECT Optical N-Port S-Parameter File",
        "# format: interconnect_optical_sparam_v1",
        f"# provenance: {meta.get('provenance', 'analytic-demo')}",
        f"# validation_status: {meta.get('validation_status', 'demo_only')}",
        f"# engine: {meta.get('engine', 'unknown')}",
        f"# device_pack: {meta.get('device_pack', 'unknown')}",
        f"# candidate_id: {candidate_id}",
        f"# corner_id: {corner_id}",
        f"# ports: {','.join(port_order)}",
        f"# mode_indices: {','.join(f'{p}:{m_idx[p]}' for p in port_order)}",
        f"# reference_planes_um: {','.join(f'{p}:{ref_planes[p]:.6g}' for p in port_order)}",
        "# wave_normalization: power_normalized",
        "# complex_convention: mag_phase_rad_exp(-iwt)",
        "# frequency_axis: Hz_ascending",
        f"# max_column_power: {max_col_power:.9f}",
    ]

    # Emit blocks for all available (port_in, port_out) pairs in canonical port order.
    present_inputs = [p for p in port_order if any(k[0] == p for k in by_in_wl)]
    for p_in in present_inputs:
        for p_out in port_order:
            series: list[tuple[float, float, float]] = []
            for wl, freq in zip(wavelengths_desc, freqs_hz):
                out_map = by_in_wl.get((p_in, wl))
                if out_map is None or p_out not in out_map:
                    continue
                re_v, im_v = out_map[p_out]
                mag = math.hypot(re_v, im_v)
                phase = math.atan2(im_v, re_v)
                series.append((freq, mag, phase))
            if not series:
                continue
            lines.append(f'("{p_out}","{m_lbl[p_out]}",{m_idx[p_out]},"{p_in}",{m_idx[p_in]},"transmission")')
            lines.append(f"({len(series)}, 3)")
            for freq, mag, phase in series:
                lines.append(f"{freq:.12e} {mag:.12e} {phase:.12e}")

    return "\n".join(lines) + "\n", max_col_power, len(freqs_hz)


def write_sparam(
    path: str | Path,
    s_matrix: list[dict[str, Any]],
    *,
    ports: list[str] | tuple[str, ...],
    mode_indices: dict[str, int] | None = None,
    mode_labels: dict[str, str] | None = None,
    reference_planes_um: dict[str, float] | None = None,
    metadata: dict[str, Any] | None = None,
    candidate_id: str | None = None,
    corner_id: str | None = None,
) -> dict[str, Any]:
    """Write validated .sparam artifact atomically and return its integrity metadata."""
    text, max_power, num_freqs = format_sparam(
        s_matrix,
        ports=ports,
        mode_indices=mode_indices,
        mode_labels=mode_labels,
        reference_planes_um=reference_planes_um,
        metadata=metadata,
        candidate_id=candidate_id,
        corner_id=corner_id,
    )
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    raw = text.encode("utf-8")
    tmp = target.with_suffix(target.suffix + ".tmp")
    tmp.write_bytes(raw)
    tmp.replace(target)
    return {
        "path": str(target),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "max_column_power": max_power,
        "ports": list(ports),
        "num_frequencies": num_freqs,
    }


def parse_sparam(text: str) -> dict[str, Any]:
    """Parse Lumerical/INTERCONNECT .sparam text and check passivity and frequency order."""
    metadata: dict[str, str] = {}
    blocks: list[dict[str, Any]] = []
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    idx = 0
    while idx < len(lines):
        line = lines[idx]
        if line.startswith("#"):
            body = line[1:].strip()
            if ":" in body:
                k, v = body.split(":", 1)
                metadata[k.strip()] = v.strip()
            idx += 1
            continue
        m = _BLOCK_HEADER_RE.match(line)
        if not m:
            raise ValueError(f"Malformed .sparam block header: {line}")
        port_out, mode_label, mode_out, port_in, mode_in, group = m.groups()
        idx += 1
        if idx >= len(lines):
            raise ValueError("Missing shape line in .sparam block")
        sm = _SHAPE_RE.match(lines[idx])
        if not sm:
            raise ValueError(f"Malformed .sparam shape line: {lines[idx]}")
        count = int(sm.group(1))
        idx += 1
        rows: list[tuple[float, float, float]] = []
        for _ in range(count):
            if idx >= len(lines):
                raise ValueError("Truncated .sparam data rows")
            parts = lines[idx].split()
            if len(parts) != 3:
                raise ValueError(f"Expected 3 numeric columns, got: {lines[idx]}")
            freq, mag, phase = (float(p) for p in parts)
            if not (math.isfinite(freq) and freq > 0 and math.isfinite(mag) and mag >= 0 and math.isfinite(phase)):
                raise ValueError("Non-finite or invalid .sparam sample")
            rows.append((freq, mag, phase))
            idx += 1
        if any(a[0] >= b[0] for a, b in zip(rows, rows[1:])):
            raise ValueError("Frequencies in .sparam block are not strictly ascending")
        blocks.append({
            "port_out": port_out,
            "mode_label": mode_label,
            "mode_out": int(mode_out),
            "port_in": port_in,
            "mode_in": int(mode_in),
            "group": group,
            "rows": rows,
        })

    col_powers: dict[tuple[str, int, float], float] = {}
    for blk in blocks:
        for freq, mag, _ in blk["rows"]:
            key = (blk["port_in"], blk["mode_in"], freq)
            col_powers[key] = col_powers.get(key, 0.0) + mag * mag
    max_col_power = max(col_powers.values(), default=0.0)
    return {
        "metadata": metadata,
        "blocks": blocks,
        "max_column_power": max_col_power,
        "passive": max_col_power <= PASSIVITY_LIMIT,
    }
