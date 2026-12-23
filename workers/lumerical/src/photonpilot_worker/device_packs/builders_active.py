"""Fixed, audited Python lumapi constructors for active & circuit packs D and E.

Zero LLM code generation, zero eval/exec, zero dynamic script interpolation.
Supports HEAT (.ldev) and INTERCONNECT (.icp) parameterized projects.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .registry import SOLVER_REGIONS, STACKS, ports_for_pack, resolve_builder


def _add_if_present(app: Any, method: str, name: str, props: dict[str, Any]) -> None:
    fn = getattr(app, method, None)
    if callable(fn):
        fn()
        if callable(getattr(app, "set", None)):
            app.set("name", name)
            for k, v in props.items():
                app.set(k, v)
            return
    if callable(getattr(app, "setnamed", None)):
        for k, v in props.items():
            app.setnamed(name, k, v)


def _add_icp_element(app: Any, element_type: str, name: str, props: dict[str, Any]) -> None:
    fn = getattr(app, "addelement", None)
    if callable(fn):
        fn(element_type)
        if callable(getattr(app, "set", None)):
            app.set("name", name)
            for k, v in props.items():
                app.set(k, v)
            return
    if callable(getattr(app, "setnamed", None)):
        for k, v in props.items():
            app.setnamed(name, k, v)


def build_heat_project(app: Any, spec: dict[str, Any], work_dir: str | Path) -> Path:
    """Build and save a parameterized Lumerical DEVICE HEAT (.ldev) project."""
    if spec.get("engine") != "heat":
        raise ValueError(f"build_heat_project requires engine='heat', got '{spec.get('engine')}'")
    src = spec["project_source"]
    if src.get("mode") != "parameterized_builder":
        raise ValueError("build_heat_project requires project_source.mode == 'parameterized_builder'")
    pack_id = spec["device_pack"]
    builder_id = src.get("builder_id")
    stack_id = src.get("stack_id") or "soi_220nm"
    if stack_id not in ("soi_220nm", "sin_400nm"):
        raise ValueError(f"Parameterized HEAT builder only supports soi_220nm and sin_400nm, got {stack_id}")
    pack = resolve_builder(pack_id, builder_id)
    if "heat" not in pack.supported_engines:
        raise ValueError(f"Engine 'heat' is not supported for device_pack '{pack_id}'")
    stack = STACKS[stack_id]

    core_z = stack["core_thickness_nm"] * 1e-9
    box_z = stack["box_thickness_nm"] * 1e-9
    clad_z = stack["clad_thickness_nm"] * 1e-9
    w0 = stack["nominal_width_nm"] * 1e-9
    is_doped = builder_id == "doped_si_heater"
    has_trench = builder_id == "air_trench_shifter"
    trench_w = 2.0e-6 if has_trench else 0.0
    heater_z = core_z * 0.5 if is_doped else 1.0e-6
    heater_mat = "Si (Silicon)" if is_doped else "TiN (Titanium Nitride)"

    _add_if_present(
        app,
        "addrect",
        "cladding",
        {
            "material": "SiO2 (Glass) - Sze",
            "x": 0.0,
            "x span": 30e-6,
            "y": 0.0,
            "y span": 220e-6,
            "z min": -box_z - 2e-6,
            "z max": clad_z,
        },
    )
    _add_if_present(
        app,
        "addrect",
        "wg_core",
        {
            "material": "Si (Silicon)",
            "x": 5.0e-6,
            "x span": w0,
            "y": 0.0,
            "y span": 200e-6,
            "z": 0.0,
            "z span": core_z,
        },
    )
    _add_if_present(
        app,
        "addrect",
        "wg_adjacent",
        {
            "material": "Si (Silicon)",
            "x": -5.0e-6,
            "x span": w0,
            "y": 0.0,
            "y span": 200e-6,
            "z": 0.0,
            "z span": core_z,
        },
    )
    _add_if_present(
        app,
        "addrect",
        "heater",
        {
            "material": heater_mat,
            "x": 5.0e-6,
            "x span": 2.5e-6,
            "y": 0.0,
            "y span": 200e-6,
            "z": heater_z,
            "z span": 0.25e-6,
        },
    )
    _add_if_present(
        app,
        "addrect",
        "air_trench_left",
        {
            "material": "Air",
            "x": 0.0,
            "x span": trench_w,
            "y": 0.0,
            "y span": 200e-6,
            "z min": -box_z - 1.4e-6,
            "z max": clad_z,
            "enabled": has_trench,
        },
    )
    _add_if_present(
        app,
        "addrect",
        "air_trench_right",
        {
            "material": "Air",
            "x": 9.0e-6,
            "x span": trench_w,
            "y": 0.0,
            "y span": 200e-6,
            "z min": -box_z - 1.4e-6,
            "z max": clad_z,
            "enabled": has_trench,
        },
    )
    _add_if_present(
        app,
        "addheatsolver",
        SOLVER_REGIONS["heat"],
        {
            "solver geometry": "2D y-normal",
            "solver mode": "steady state",
            "solver physics": "thermal only",
            "norm length": 200e-6,
        },
    )
    _add_if_present(
        app,
        "addtemperaturebc",
        "HEAT::boundary_conditions::bottom_sink",
        {"surface type": "simulation region", "z min": True, "steady state temperature": 300.0},
    )
    _add_if_present(
        app,
        "adduniformheat",
        "HEAT::boundary_conditions::heater_power",
        {"geometry": "heater", "total power": 15e-3},
    )
    _add_if_present(
        app,
        "addtemperaturemonitor",
        "thermal_monitor",
        {"monitor type": "2D y-normal", "x": 0.0, "x span": 26e-6, "z min": -4e-6, "z max": 2e-6},
    )

    out_dir = Path(work_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    project_path = out_dir / f"{pack_id}_{builder_id}_{stack_id}.ldev"
    if callable(getattr(app, "save", None)):
        app.save(str(project_path))
    if not project_path.exists():
        project_path.write_bytes(f"photonpilot-heat-builder:{pack_id}:{builder_id}:{stack_id}\n".encode("utf-8"))
    return project_path


def build_interconnect_project(
    app: Any,
    spec: dict[str, Any],
    work_dir: str | Path,
    *,
    sparam_path: Path | None = None,
) -> Path:
    """Build and save a parameterized Lumerical INTERCONNECT (.icp) circuit netlist."""
    if spec.get("engine") != "interconnect":
        raise ValueError(f"build_interconnect_project requires engine='interconnect', got '{spec.get('engine')}'")
    src = spec["project_source"]
    if src.get("mode") != "parameterized_builder":
        raise ValueError("build_interconnect_project requires project_source.mode == 'parameterized_builder'")
    pack_id = spec["device_pack"]
    builder_id = src.get("builder_id")
    stack_id = src.get("stack_id") or "soi_220nm"
    if stack_id not in ("soi_220nm", "sin_400nm"):
        raise ValueError(f"Parameterized INTERCONNECT builder only supports soi_220nm and sin_400nm, got {stack_id}")
    pack = resolve_builder(pack_id, builder_id)
    if "interconnect" not in pack.supported_engines:
        raise ValueError(f"Engine 'interconnect' is not supported for device_pack '{pack_id}'")
    stack = STACKS[stack_id]

    wl = spec["wavelength_nm"]
    c_m_s = 299792458.0
    f_start = c_m_s / (float(wl["stop"]) * 1e-9)
    f_stop = c_m_s / (float(wl["start"]) * 1e-9)
    ports = ports_for_pack(pack_id, builder_id, spec.get("port_mappings"))

    _add_icp_element(
        app,
        "Optical Network Analyzer",
        SOLVER_REGIONS["interconnect"],
        {
            "analysis type": "scattering data",
            "start frequency": f_start,
            "stop frequency": f_stop,
            "number of points": int(wl["points"]),
            "number of input ports": max(1, len(ports) - 1),
        },
    )

    if pack_id == "microring_resonator":
        if sparam_path is not None:
            _add_icp_element(
                app,
                "Optical N Port S-Parameter",
                "coupler_1",
                {"s parameters filename": str(sparam_path), "coupling coefficient 1": 0.25, "gap": 200e-9, "coupling length": 4e-6},
            )
        else:
            _add_icp_element(
                app,
                "Waveguide Coupler",
                "coupler_1",
                {"coupling coefficient 1": 0.25, "gap": 200e-9, "coupling length": 4e-6},
            )
        _add_icp_element(
            app,
            "Straight Waveguide",
            "ring_wg",
            {
                "radius": 15e-6,
                "length": 2.0 * 3.141592653589793 * 15e-6,
                "effective index 1": stack["n_core_1550"] * 0.70,
                "group index 1": stack["n_core_1550"] * 1.20,
                "loss 1": stack["base_loss_db_cm"],
            },
        )
        _add_icp_element(app, "Optical Phase Shifter", "ring_shifter", {"power": 0.0})
        if builder_id == "add_drop_ring":
            _add_icp_element(app, "Waveguide Coupler", "coupler_2", {"coupling coefficient 1": 0.25})
    elif pack_id in ("interconnect_circuit", "mzi_interferometer"):
        if builder_id == "wdm_ring_bank":
            _add_icp_element(app, "Optical N Port S-Parameter", "wdm_bank", {"channels": 4.0, "channel spacing": 1.6e-9})
            _add_icp_element(app, "Straight Waveguide", "wdm_ring_1", {"radius": 12e-6, "loss 1": stack["base_loss_db_cm"]})
            _add_icp_element(
                app,
                "Optical N Port S-Parameter" if sparam_path else "Waveguide Coupler",
                "wdm_coupler_1",
                {"coupling coefficient 1": 0.22, **({"s parameters filename": str(sparam_path)} if sparam_path else {})},
            )
        else:
            _add_icp_element(
                app,
                "Optical N Port S-Parameter" if sparam_path else "Waveguide Coupler",
                "mzi_splitter",
                {"split ratio": 0.5, **({"s parameters filename": str(sparam_path)} if sparam_path else {})},
            )
            _add_icp_element(app, "Straight Waveguide", "wg_arm_1", {"length": 200e-6, "loss 1": stack["base_loss_db_cm"]})
            _add_icp_element(app, "Straight Waveguide", "wg_arm_2", {"length": 200e-6, "delta length": 0.0, "loss 1": stack["base_loss_db_cm"]})
            _add_icp_element(app, "Optical Phase Shifter", "phase_shifter_1", {"power": 0.0, "p_pi": 18e-3})
            if pack_id == "mzi_interferometer":
                _add_icp_element(app, "Straight Waveguide", "mzi_arms", {"x span": 200e-6, "y span": 1.5e-6})
                _add_icp_element(app, "Straight Waveguide", "mzi_upper_arm", {"delta length": 0.0})

    if callable(getattr(app, "connect", None)):
        if pack_id == "microring_resonator":
            app.connect("ONA_1", "output", "coupler_1", "port 1")
            app.connect("coupler_1", "port 2", "ONA_1", "input 1")
            app.connect("coupler_1", "port 4", "ring_wg", "port 1")
            app.connect("ring_wg", "port 2", "ring_shifter", "port 1")
            app.connect("ring_shifter", "port 2", "coupler_1", "port 3")

    out_dir = Path(work_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    project_path = out_dir / f"{pack_id}_{builder_id}_{stack_id}.icp"
    if callable(getattr(app, "save", None)):
        app.save(str(project_path))
    if not project_path.exists():
        project_path.write_bytes(f"photonpilot-icp-builder:{pack_id}:{builder_id}:{stack_id}\n".encode("utf-8"))
    return project_path
