"""Deterministic experiment validation and paired-wavelength metrics."""

from __future__ import annotations

import math
from typing import Any


def finite(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{label} must be a finite number")
    return float(value)


def validate_spec(spec: dict[str, Any]) -> None:
    if spec.get("version") != "1.0" or spec.get("template") != "mzi-width-sweep":
        raise ValueError("Unsupported experiment specification")
    if spec.get("input_mode") != "TE0" or spec.get("metric") != "output_contrast":
        raise ValueError("This recipe requires TE0 and fixed-port output contrast")
    if spec.get("drive_policy") != "fixed_nominal":
        raise ValueError("Process corners must retain the nominal drive")
    if spec.get("execution_mode") not in ("demo", "lumerical"):
        raise ValueError("Invalid execution_mode")
    if "fidelity_tier" in spec or "max_cost_units" in spec:
        costs = {"L0_analytic": ("demo",1), "L1_fast_physics": ("lumerical",10), "L2_high_fidelity_lumerical": ("lumerical",100)}
        tier=spec.get("fidelity_tier")
        cap=spec.get("max_cost_units")
        if tier not in costs or (costs[tier][0] != spec["execution_mode"] and not (tier=="L1_fast_physics" and spec["execution_mode"]=="demo")) or type(cap) is not int or not 1<=cap<=1000000 or type(spec.get("max_trials")) is not int or spec["max_trials"]*costs[tier][1]>cap:
            raise ValueError("Fidelity tier or cost budget is invalid")
    band = spec.get("wavelength_nm", {})
    start, stop = finite(band.get("start"), "wavelength start"), finite(band.get("stop"), "wavelength stop")
    points = band.get("points")
    if not 200 <= start or not start + 0.01 <= stop <= 10000:
        raise ValueError("Invalid wavelength range")
    if isinstance(points, bool) or not isinstance(points, int) or not 3 <= points <= 2001:
        raise ValueError("points must be between 3 and 2001")
    widths = spec.get("widths_um")
    if not isinstance(widths, list) or not 1 <= len(widths) <= 32:
        raise ValueError("Supply 1 to 32 widths")
    for width in widths:
        if not 0.1 <= finite(width, "width") <= 20:
            raise ValueError("Width outside supported range")
    if any(abs(a - b) <= 1e-5 for i, a in enumerate(widths) for b in widths[i + 1:]):
        raise ValueError("Widths must be unique")
    if not 1 <= finite(spec.get("arm_length_um"), "arm length") <= 10000:
        raise ValueError("Arm length outside supported range")
    error = finite(spec.get("width_error_nm"), "width error")
    if not 0.01 <= error <= 100 or min(widths) - error / 1000 <= 0:
        raise ValueError("Invalid process-corner width error")
    if isinstance(spec.get("max_trials"), bool) or not isinstance(spec.get("max_trials"), int) or spec.get("max_trials") != 3 * len(widths):
        raise ValueError("Trial count must include all three corners per width")
    if spec["max_trials"] * points > 100000:
        raise ValueError("Result exceeds the supported sample budget")
    for key in ("nominal_er_db", "max_delta_er_db", "max_il_db"):
        if not 0 <= finite(spec.get("goals", {}).get(key), key) <= 100:
            raise ValueError(f"Invalid goal {key}")


def power_point(wavelength_nm: float, p3: float, p4: float) -> dict[str, float]:
    """P3 is the predeclared desired output; no wavelength-dependent port swap."""
    finite(wavelength_nm, "wavelength")
    for label, value in (("P3", p3), ("P4", p4)):
        finite(value, label)
        if not 1e-300 <= value <= 1e6:
            raise ValueError(f"{label} must be positive incident-power-normalized power; zeros need a numerical-floor analysis")
    return {
        "wavelength_nm": wavelength_nm,
        "p3": p3,
        "p4": p4,
        "er_db": 10 * math.log10(p3 / p4),
        "il_db": -10 * math.log10(p3),
    }


def summarize(spec: dict[str, Any], spectra: list[dict[str, Any]], provenance: str) -> dict[str, Any]:
    validate_spec(spec)
    expected_provenance = "analytic-demo" if spec["execution_mode"] == "demo" else "lumerical"
    if provenance != expected_provenance and not (spec["execution_mode"]=="demo" and spec.get("fidelity_tier")=="L0_analytic" and provenance=="compact-physics-l0") and not (spec["execution_mode"]=="demo" and spec.get("fidelity_tier")=="L1_fast_physics" and provenance=="l1-fdms-tmm"):
        raise ValueError("Result provenance does not match the authorized execution mode")
    metrics = []
    expected_count = spec["wavelength_nm"]["points"]
    if len(spectra) != spec["max_trials"]:
        raise ValueError("Missing process-corner spectra")
    for width in spec["widths_um"]:
        group = [x for x in spectra if x["width_um"] == width]
        corners = {x["corner_nm"]: x["points"] for x in group}
        required = {-spec["width_error_nm"], 0, spec["width_error_nm"]}
        if len(group) != 3 or set(corners) != required:
            raise ValueError("Expected nominal and both signed process corners")
        nominal = corners[0]
        if len(nominal) != expected_count:
            raise ValueError("Incomplete wavelength grid")
        delta = 0.0
        for corner, points in corners.items():
            if len(points) != len(nominal):
                raise ValueError("Unmatched wavelength grids")
            for index, (base, point) in enumerate(zip(nominal, points)):
                expected_wavelength = spec["wavelength_nm"]["start"] + (spec["wavelength_nm"]["stop"] - spec["wavelength_nm"]["start"]) * index / (expected_count - 1)
                if abs(finite(point["wavelength_nm"], "wavelength") - expected_wavelength) > 1e-5:
                    raise ValueError("Spectrum does not match the declared wavelength grid")
                if abs(base["wavelength_nm"] - point["wavelength_nm"]) > 1e-8:
                    raise ValueError("Process corners must compare at the same wavelengths")
                verified = power_point(point["wavelength_nm"], point["p3"], point["p4"])
                finite(point["er_db"], "ER")
                finite(point["il_db"], "IL")
                if abs(verified["er_db"] - point["er_db"]) > 1e-8 or abs(verified["il_db"] - point["il_db"]) > 1e-8:
                    raise ValueError("Derived metric does not match raw powers")
                if corner != 0:
                    delta = max(delta, abs(point["er_db"] - base["er_db"]))
        er_min = min(x["er_db"] for x in nominal)
        il_max = max(x["il_db"] for x in nominal)
        goals = spec["goals"]
        metrics.append({
            "width_um": width,
            "er_min_db": er_min,
            "il_max_db": il_max,
            "er_change_max_db": delta,
            "passes": er_min >= goals["nominal_er_db"] and il_max <= goals["max_il_db"] and delta <= goals["max_delta_er_db"],
        })
    demo = provenance in ("analytic-demo","compact-physics-l0")
    if provenance not in ("analytic-demo", "compact-physics-l0", "lumerical","l1-fdms-tmm"):
        raise ValueError("Unknown provenance")
    count = sum(x["passes"] for x in metrics)
    summary = f"{count}/{len(metrics)} candidates meet the configured numeric thresholds. "
    summary += "Synthetic analytic demonstration only; not Lumerical, OCM60, or fabrication evidence." if demo else "Lumerical spectra extracted. Physical convergence and project mapping require independent review."
    return {"provenance": provenance, "validation_status": "demo_only" if demo else "needs_review", "summary": summary, "metrics": metrics, "spectra": spectra}
