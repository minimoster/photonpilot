"""Parse observed values only. Power vectors are linear, mode 1 first."""
import math
import re


def telemetry(log="", **data):
    out = {}
    for key in ("auto_shutoff_level", "eigen_residual", "heat_residual", "boundary_tail_fraction"):
        label = key.replace("_", r"[ _-]*")
        hits = re.findall(label + r"\s*[:=]\s*([0-9.eE+-]+)", log, re.I)
        if key in data or hits:
            out[key] = float(data[key] if key in data else hits[-1])
    # Native progress rows may use "Auto Shutoff: ..." without "level".
    if "auto_shutoff_level" not in out:
        hits = re.findall(r"auto[ _-]*shutoff\s*[:=]\s*([0-9.eE+-]+)", log, re.I)
        if hits:
            out["auto_shutoff_level"] = float(hits[-1])
    if "auto_shutoff_level" in out and "auto_shutoff_min" in data:
        above = out["auto_shutoff_level"] > data["auto_shutoff_min"]
        reached = data.get("time_limit_reached")
        if "elapsed_simulation_time" in data and "simulation_time" in data:
            reached = data["elapsed_simulation_time"] >= data["simulation_time"]
        if re.search(r"simulation time (?:limit )?reached|(?<![\d.])100(?:\.0+)?\s*%", log, re.I):
            reached = True
        if reached is not None or not above:
            out["truncated"] = bool(above and reached)
    for key in ("T_total", "T_forward", "T_backward"):
        if key in data:
            values = data[key]
            out[key] = values.tolist() if hasattr(values, "tolist") else values
    if "passive_power" in data:
        power = data["passive_power"]
        out["ripple_db"] = 10 * math.log10(max(power) / min(power))
    if "mode_powers" in data:
        modes = data["mode_powers"]
        if min(modes) >= 0 and sum(modes):
            out["higher_order_fraction"] = sum(modes[1:]) / sum(modes)
    if "eme_column_powers" in data:
        out["energy_deficit_by_mode_count"] = {
            str(n): 1 - sum(column) for n, column in data["eme_column_powers"].items()
        }
    if "temperature_K" in data:
        out["peak_temperature_K"] = max(data["temperature_K"])
    return out
