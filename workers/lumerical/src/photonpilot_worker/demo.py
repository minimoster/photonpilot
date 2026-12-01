"""A transparent analytic Mach-Zehnder toy model, not a calibrated chip model.

The deliberately invented sensitivity law is useful only to exercise jobs,
corner accounting, visualizations and metric validation. No claim is made that
these widths or scores predict an OCM60 device.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable
from typing import Any

from .science import power_point, summarize, validate_spec


def simulate(spec: dict[str, Any], progress: Callable[[str], None] = lambda _: None, delay: float = 0.03) -> dict[str, Any]:
    validate_spec(spec)
    if spec["execution_mode"] != "demo":
        raise ValueError("Analytic demo cannot execute a Lumerical run")
    band = spec["wavelength_nm"]
    wavelengths = [band["start"] + (band["stop"] - band["start"]) * i / (band["points"] - 1) for i in range(band["points"])]
    spectra = []
    for width in spec["widths_um"]:
        # Toy parameters are explicit, reproducible, and intentionally not a PDK.
        imbalance = 0.018 + 0.004 * (width - 1.75) ** 2
        amplitude_a, amplitude_b = 1.0, 1.0 - imbalance
        sensitivity = 0.010 / (width ** 2)
        for corner in (-spec["width_error_nm"], 0, spec["width_error_nm"]):
            rows = []
            for wavelength in wavelengths:
                offset = (wavelength - 1550) / 50
                nominal_phase = 0.020 + 0.015 * offset
                # The same nominal drive is kept for every process corner.
                phase_error = 2 * math.pi * spec["arm_length_um"] * sensitivity * (corner / 1000) / (wavelength / 1000)
                phase = nominal_phase + phase_error
                throughput = 10 ** (-(0.22 + 0.07 * offset ** 2 + 0.03 * (width - 1.65) ** 2) / 10)
                p3 = throughput * (amplitude_a ** 2 + amplitude_b ** 2 + 2 * amplitude_a * amplitude_b * math.cos(phase)) / 4
                p4 = throughput * (amplitude_a ** 2 + amplitude_b ** 2 - 2 * amplitude_a * amplitude_b * math.cos(phase)) / 4
                rows.append(power_point(wavelength, p3, p4))
            spectra.append({"width_um": width, "corner_nm": corner, "points": rows})
            progress(f"Analytic demo: width={width:g} µm, corner={corner:+g} nm")
            if delay:
                time.sleep(delay)
    return summarize(spec, spectra, "analytic-demo")
