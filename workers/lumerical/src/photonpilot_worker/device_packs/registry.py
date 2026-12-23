"""Declarative registry of passive device packs (A, B, C + custom_project) and diagnostic playbooks."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

STACKS: dict[str, dict[str, Any]] = {
    "soi_220nm": {
        "stack_id": "soi_220nm",
        "core_material": "Si (Silicon) - Palik",
        "clad_material": "SiO2 (Glass) - Palik",
        "upper_material": "Si3N4 (Silicon Nitride) - Phillip",
        "core_thickness_nm": 220.0,
        "slab_thickness_nm": 90.0,
        "sin_thickness_nm": 400.0,
        "box_thickness_nm": 2000.0,
        "clad_thickness_nm": 2000.0,
        "n_core_1550": 3.476,
        "n_clad_1550": 1.444,
        "dn_dlambda_um": -0.095,
        "base_loss_db_cm": 1.6,
        "nominal_width_nm": 500.0,
    },
    "sin_400nm": {
        "stack_id": "sin_400nm",
        "core_material": "Si3N4 (Silicon Nitride) - Phillip",
        "clad_material": "SiO2 (Glass) - Palik",
        "upper_material": "Si (Silicon) - Palik",
        "core_thickness_nm": 400.0,
        "slab_thickness_nm": 150.0,
        "sin_thickness_nm": 400.0,
        "box_thickness_nm": 3000.0,
        "clad_thickness_nm": 2000.0,
        "n_core_1550": 1.996,
        "n_clad_1550": 1.444,
        "dn_dlambda_um": -0.022,
        "base_loss_db_cm": 0.35,
        "nominal_width_nm": 1000.0,
    },
    "custom": {
        "stack_id": "custom",
        "core_material": "Si (Silicon) - Palik",
        "clad_material": "SiO2 (Glass) - Palik",
        "upper_material": "Si3N4 (Silicon Nitride) - Phillip",
        "core_thickness_nm": 220.0,
        "slab_thickness_nm": 90.0,
        "sin_thickness_nm": 400.0,
        "box_thickness_nm": 2000.0,
        "clad_thickness_nm": 2000.0,
        "n_core_1550": 3.476,
        "n_clad_1550": 1.444,
        "dn_dlambda_um": -0.095,
        "base_loss_db_cm": 1.6,
        "nominal_width_nm": 500.0,
    },
}

SOLVER_REGIONS = {
    "mode_fde": "FDE",
    "mode_eme": "EME",
    "mode_varfdtd": "varFDTD",
    "fdtd": "FDTD",
    "heat": "HEAT",
    "interconnect": "ONA_1",
}


@dataclass(frozen=True)
class ParamDef:
    name: str
    target_object: str
    property: str
    unit: str
    default: float
    bounds: tuple[float, float]


@dataclass(frozen=True)
class PlaybookRule:
    metric: str
    comparator: str  # "gt" or "lt"
    threshold: float
    symptom: str
    knob: str


@dataclass(frozen=True)
class DevicePackSpec:
    pack_id: str
    family: str
    description: str
    builder_ids: tuple[str, ...]
    supported_engines: tuple[str, ...]
    supported_stacks: tuple[str, ...]
    ports: tuple[str, ...]
    parameters: tuple[ParamDef, ...]
    playbooks: tuple[PlaybookRule, ...]
    signal_ports: tuple[str, ...] = ("p2",)
    drop_ports: tuple[str, ...] = ()
    xtalk_ports: tuple[str, ...] = ()
    alt_ports_by_builder: tuple[tuple[str, tuple[str, ...]], ...] = ()


DEVICE_PACKS: dict[str, DevicePackSpec] = {
    # --- Pack A: Waveguides & Routing ---
    "strip_waveguide": DevicePackSpec(
        pack_id="strip_waveguide",
        family="A",
        description="Channel strip waveguide cross-section and propagation.",
        builder_ids=("strip_waveguide", "strip"),
        supported_engines=("mode_fde", "mode_eme", "mode_varfdtd", "fdtd"),
        supported_stacks=("soi_220nm", "sin_400nm"),
        ports=("p1", "p2"),
        parameters=(
            ParamDef("width", "core", "x span", "nm", 500.0, (200.0, 4000.0)),
            ParamDef("height", "core", "z span", "nm", 220.0, (100.0, 1000.0)),
            ParamDef("length", "core", "y span", "um", 20.0, (1.0, 5000.0)),
        ),
        playbooks=(
            PlaybookRule("loss_db_cm", "gt", 3.0, "Elevated propagation loss", "Widen core width or check sidewall scattering / PML tail"),
            PlaybookRule("te_fraction", "lt", 0.85, "Reduced TE polarization purity (TE/TM hybridization)", "Adjust core aspect ratio (width/height) away from crossing"),
            PlaybookRule("boundary_tail_fraction", "gt", 1e-3, "Mode field reaches FDE domain boundary", "Expand FDE solver x/z span before trusting neff"),
        ),
    ),
    "rib_waveguide": DevicePackSpec(
        pack_id="rib_waveguide",
        family="A",
        description="Partially etched rib/ridge waveguide for low-loss routing and active modulation.",
        builder_ids=("rib_waveguide", "rib"),
        supported_engines=("mode_fde", "mode_eme", "mode_varfdtd", "fdtd"),
        supported_stacks=("soi_220nm", "sin_400nm"),
        ports=("p1", "p2"),
        parameters=(
            ParamDef("width", "rib_core", "x span", "nm", 550.0, (250.0, 4000.0)),
            ParamDef("slab_height", "rib_slab", "z span", "nm", 90.0, (20.0, 300.0)),
            ParamDef("height", "rib_core", "z span", "nm", 220.0, (120.0, 1000.0)),
            ParamDef("length", "rib_core", "y span", "um", 20.0, (1.0, 5000.0)),
        ),
        playbooks=(
            PlaybookRule("loss_db_cm", "gt", 2.0, "High rib waveguide loss", "Increase slab_height slightly or widen rib_core"),
            PlaybookRule("te_fraction", "lt", 0.85, "Weak TE confinement in rib geometry", "Reduce slab_height or tune rib width for Soref single-mode condition"),
        ),
    ),
    "waveguide_bend": DevicePackSpec(
        pack_id="waveguide_bend",
        family="A",
        description="90-degree circular Arc or Euler-clothoid waveguide bend.",
        builder_ids=("waveguide_bend", "bend_arc", "bend_euler"),
        supported_engines=("mode_fde", "mode_varfdtd", "fdtd"),
        supported_stacks=("soi_220nm", "sin_400nm"),
        ports=("p1", "p2"),
        parameters=(
            ParamDef("radius", "bend_core", "outer radius", "um", 10.0, (2.0, 200.0)),
            ParamDef("width", "bend_core", "x span", "nm", 500.0, (300.0, 3000.0)),
            ParamDef("euler_fraction", "bend_core", "euler fraction", "1", 0.5, (0.0, 1.0)),
        ),
        playbooks=(
            PlaybookRule("bend_loss_db", "gt", 0.1, "Excessive bend radiation or mode-mismatch loss", "Increase bend radius or raise euler_fraction toward 0.5-0.8"),
            PlaybookRule("IL_max_db", "gt", 0.15, "High total bend insertion loss", "Increase bend radius or verify straight-to-bend offset"),
        ),
    ),
    "waveguide_crossing": DevicePackSpec(
        pack_id="waveguide_crossing",
        family="A",
        description="4-port low-crosstalk MMI-tapered waveguide crossing.",
        builder_ids=("waveguide_crossing", "crossing"),
        supported_engines=("mode_eme", "mode_varfdtd", "fdtd"),
        supported_stacks=("soi_220nm", "sin_400nm"),
        ports=("p1", "p2", "p3", "p4"),
        signal_ports=("p2",),
        xtalk_ports=("p3", "p4"),
        parameters=(
            ParamDef("width", "wg_bus", "y span", "nm", 500.0, (300.0, 2000.0)),
            ParamDef("taper_width", "crossing_taper", "y span", "nm", 1500.0, (700.0, 4000.0)),
            ParamDef("taper_length", "crossing_taper", "x span", "um", 3.5, (1.0, 15.0)),
        ),
        playbooks=(
            PlaybookRule("IL_max_db", "gt", 0.3, "High crossing insertion loss", "Tune taper_width and taper_length to refocus self-image at junction"),
            PlaybookRule("crosstalk_max_db", "gt", -35.0, "High cross-port optical crosstalk", "Widen crossing taper_width to reduce angular diffraction"),
            PlaybookRule("return_loss_min_db", "lt", 30.0, "Elevated crossing reflection", "Extend taper_length for smoother impedance transition"),
        ),
    ),
    "layer_transition": DevicePackSpec(
        pack_id="layer_transition",
        family="A",
        description="Si-to-SiN vertical adiabatic escalator transition.",
        builder_ids=("layer_transition", "si_sin_transition"),
        supported_engines=("mode_fde", "mode_eme", "fdtd"),
        supported_stacks=("soi_220nm", "sin_400nm"),
        ports=("p1", "p2"),
        parameters=(
            ParamDef("si_tip_width", "si_taper", "y span", "nm", 140.0, (60.0, 350.0)),
            ParamDef("sin_width", "sin_taper", "y span", "nm", 900.0, (400.0, 2500.0)),
            ParamDef("taper_length", "si_taper", "x span", "um", 80.0, (10.0, 400.0)),
            ParamDef("vertical_gap", "sin_taper", "z", "nm", 250.0, (50.0, 800.0)),
        ),
        playbooks=(
            PlaybookRule("IL_max_db", "gt", 0.5, "Incomplete Si-SiN mode transfer", "Increase taper_length or narrow si_tip_width within lithography limits"),
            PlaybookRule("return_loss_min_db", "lt", 25.0, "Tip reflection at Si termination", "Reduce si_tip_width or decrease vertical_gap"),
        ),
    ),
    # --- Pack B: Splitters, Couplers & Edge SSC ---
    "y_branch": DevicePackSpec(
        pack_id="y_branch",
        family="B",
        description="1x2 broadband adiabatic/low-loss Y-branch power splitter.",
        builder_ids=("y_branch", "y_splitter"),
        supported_engines=("mode_eme", "mode_varfdtd", "fdtd"),
        supported_stacks=("soi_220nm", "sin_400nm"),
        ports=("p1", "p2", "p3"),
        signal_ports=("p2", "p3"),
        parameters=(
            ParamDef("width", "y_stem", "y span", "nm", 500.0, (300.0, 2000.0)),
            ParamDef("branch_length", "y_junction", "x span", "um", 6.0, (1.5, 30.0)),
            ParamDef("min_gap", "y_junction", "gap", "nm", 180.0, (80.0, 500.0)),
        ),
        playbooks=(
            PlaybookRule("IL_max_db", "gt", 3.5, "Excess Y-branch junction loss (>0.5 dB above 3 dB ideal)", "Increase branch_length or tighten min_gap within foundry DRC"),
            PlaybookRule("imbalance_max_db", "gt", 0.3, "Output arm power imbalance", "Check symmetry of output branch offsets and mesh alignment"),
            PlaybookRule("return_loss_min_db", "lt", 25.0, "Blunt-tip back reflection at Y-split", "Reduce min_gap or taper junction profile"),
        ),
    ),
    "mmi_splitter": DevicePackSpec(
        pack_id="mmi_splitter",
        family="B",
        description="1x2 or 2x2 multimode interference power splitter.",
        builder_ids=("mmi_splitter", "mmi_1x2", "mmi_2x2"),
        supported_engines=("mode_eme", "mode_varfdtd", "fdtd"),
        supported_stacks=("soi_220nm", "sin_400nm"),
        ports=("p1", "p2", "p3"),
        alt_ports_by_builder=(("mmi_2x2", ("p1", "p2", "p3", "p4")),),
        signal_ports=("p2", "p3"),
        parameters=(
            ParamDef("mmi_width", "mmi_body", "y span", "um", 6.0, (2.0, 20.0)),
            ParamDef("mmi_length", "mmi_body", "x span", "um", 32.5, (5.0, 250.0)),
            ParamDef("taper_width", "input_taper", "y span", "um", 1.5, (0.5, 5.0)),
            ParamDef("port_sep", "output_ports", "y span", "um", 3.0, (1.0, 10.0)),
        ),
        playbooks=(
            PlaybookRule("IL_max_db", "gt", 3.6, "MMI self-imaging focal length mismatch", "Sweep mmi_length around beat length L_pi or widen input_taper"),
            PlaybookRule("imbalance_max_db", "gt", 0.4, "MMI splitting imbalance across wavelength band", "Adjust mmi_length and port_sep to balance bar/cross images"),
            PlaybookRule("bandwidth_1db_nm", "lt", 40.0, "Narrow 1-dB MMI optical bandwidth", "Reduce mmi_width to shorten beat length L_pi"),
        ),
    ),
    "directional_coupler": DevicePackSpec(
        pack_id="directional_coupler",
        family="B",
        description="4-port evanescent directional coupler.",
        builder_ids=("directional_coupler", "dc"),
        supported_engines=("mode_fde", "mode_eme", "mode_varfdtd", "fdtd"),
        supported_stacks=("soi_220nm", "sin_400nm"),
        ports=("p1", "p2", "p3", "p4"),
        signal_ports=("p2", "p3"),
        drop_ports=("p3",),
        xtalk_ports=("p4",),
        parameters=(
            ParamDef("width", "arm_upper", "y span", "nm", 500.0, (300.0, 2000.0)),
            ParamDef("gap", "coupler_region", "gap", "nm", 200.0, (80.0, 800.0)),
            ParamDef("coupling_length", "coupler_region", "x span", "um", 12.0, (0.5, 200.0)),
        ),
        playbooks=(
            PlaybookRule("imbalance_max_db", "gt", 1.0, "Coupling ratio deviates from target split", "Adjust coupling_length or gap to retune kappa*L"),
            PlaybookRule("bandwidth_1db_nm", "lt", 25.0, "Strong wavelength dependence of coupling ratio", "Consider shorter coupling_length with tighter gap or switch to adiabatic_coupler"),
        ),
    ),
    "adiabatic_coupler": DevicePackSpec(
        pack_id="adiabatic_coupler",
        family="B",
        description="4-port broadband asymmetric mode-evolution adiabatic 3-dB coupler.",
        builder_ids=("adiabatic_coupler", "adc"),
        supported_engines=("mode_eme", "mode_varfdtd", "fdtd"),
        supported_stacks=("soi_220nm", "sin_400nm"),
        ports=("p1", "p2", "p3", "p4"),
        signal_ports=("p2", "p3"),
        xtalk_ports=("p4",),
        parameters=(
            ParamDef("width_narrow", "arm_narrow", "y span", "nm", 420.0, (250.0, 1500.0)),
            ParamDef("width_wide", "arm_wide", "y span", "nm", 580.0, (350.0, 2000.0)),
            ParamDef("gap", "coupler_region", "gap", "nm", 200.0, (80.0, 600.0)),
            ParamDef("taper_length", "coupler_region", "x span", "um", 60.0, (10.0, 300.0)),
        ),
        playbooks=(
            PlaybookRule("imbalance_max_db", "gt", 0.5, "Non-adiabatic supermode beating causing imbalance", "Increase taper_length or widen asymmetry (width_wide - width_narrow)"),
            PlaybookRule("IL_max_db", "gt", 3.5, "Excess radiation in adiabatic transition", "Extend taper_length and verify gap uniformity"),
        ),
    ),
    "edge_coupler_ssc": DevicePackSpec(
        pack_id="edge_coupler_ssc",
        family="B",
        description="Inverse-taper spot-size converter for fiber-to-chip edge coupling.",
        builder_ids=("edge_coupler_ssc", "ssc"),
        supported_engines=("mode_fde", "mode_eme", "fdtd"),
        supported_stacks=("soi_220nm", "sin_400nm"),
        ports=("p1", "p2"),
        parameters=(
            ParamDef("tip_width", "ssc_taper", "y span", "nm", 160.0, (60.0, 450.0)),
            ParamDef("width", "wg_out", "y span", "nm", 500.0, (300.0, 2000.0)),
            ParamDef("taper_length", "ssc_taper", "x span", "um", 150.0, (20.0, 600.0)),
            ParamDef("mfd", "fiber_mode", "beam radius", "um", 3.2, (1.5, 10.5)),
        ),
        playbooks=(
            PlaybookRule("IL_max_db", "gt", 1.5, "High fiber-to-chip mode overlap or taper loss", "Narrow tip_width to expand mode area toward fiber MFD and lengthen taper_length"),
            PlaybookRule("return_loss_min_db", "lt", 25.0, "Facet reflection at chip edge", "Verify oxide cladding index match or angled facet"),
        ),
    ),
    # --- Pack C: Gratings & Passive Filters ---
    "grating_coupler": DevicePackSpec(
        pack_id="grating_coupler",
        family="C",
        description="Uniform or apodized surface grating coupler for vertical fiber coupling.",
        builder_ids=("grating_coupler", "gc_uniform", "gc_apodized"),
        supported_engines=("mode_varfdtd", "fdtd"),
        supported_stacks=("soi_220nm", "sin_400nm"),
        ports=("p1", "p2"),
        parameters=(
            ParamDef("pitch", "grating", "pitch", "nm", 630.0, (400.0, 1400.0)),
            ParamDef("duty_cycle", "grating", "duty cycle", "1", 0.5, (0.2, 0.8)),
            ParamDef("etch_depth", "grating", "z span", "nm", 70.0, (30.0, 220.0)),
            ParamDef("fiber_angle", "fiber_port", "angle theta", "deg", 10.0, (0.0, 25.0)),
            ParamDef("apodization", "grating", "apodization", "1", 0.5, (0.0, 1.0)),
        ),
        playbooks=(
            PlaybookRule("center_wavelength_error_nm", "gt", 5.0, "Grating passband center wavelength detuned", "Adjust grating pitch (~2.2 nm shift per nm pitch) or fiber_angle"),
            PlaybookRule("IL_max_db", "gt", 3.5, "Poor upward directionality or Gaussian fiber overlap", "Enable apodization (0.4-0.8) and tune etch_depth"),
            PlaybookRule("return_loss_min_db", "lt", 18.0, "Second-order Bragg back-reflection into waveguide", "Increase fiber_angle or apodize leading grating teeth"),
        ),
    ),
    "bragg_grating": DevicePackSpec(
        pack_id="bragg_grating",
        family="C",
        description="Sidewall-corrugated waveguide Bragg grating reflection filter.",
        builder_ids=("bragg_grating", "bragg"),
        supported_engines=("mode_eme", "mode_varfdtd", "fdtd"),
        supported_stacks=("soi_220nm", "sin_400nm"),
        ports=("p1", "p2"),
        signal_ports=("p2",),
        parameters=(
            ParamDef("width", "bragg_core", "y span", "nm", 500.0, (300.0, 2000.0)),
            ParamDef("corrugation_width", "bragg_teeth", "delta width", "nm", 40.0, (5.0, 200.0)),
            ParamDef("pitch", "bragg_teeth", "pitch", "nm", 316.0, (200.0, 700.0)),
            ParamDef("num_periods", "bragg_teeth", "periods", "1", 120.0, (10.0, 1000.0)),
        ),
        playbooks=(
            PlaybookRule("center_wavelength_error_nm", "gt", 2.0, "Bragg wavelength offset from target", "Tune grating pitch (lambda_B = 2 * neff * pitch) or nominal width"),
            PlaybookRule("ER_min_db", "lt", 20.0, "Shallow Bragg stopband rejection", "Increase num_periods or corrugation_width to raise kappa*L"),
            PlaybookRule("bandwidth_3db_nm", "gt", 15.0, "Stopband wider than target channel", "Reduce corrugation_width to lower coupling coefficient kappa"),
        ),
    ),
    "mzi_interferometer": DevicePackSpec(
        pack_id="mzi_interferometer",
        family="C",
        description="V2 multi-parameter passive Mach-Zehnder interferometer with fixed nominal drive.",
        builder_ids=("mzi_interferometer", "mzi"),
        supported_engines=("mode_eme", "mode_varfdtd", "fdtd", "interconnect"),
        supported_stacks=("soi_220nm", "sin_400nm"),
        ports=("p1", "p2", "p3", "p4"),
        signal_ports=("p3",),
        drop_ports=("p4",),
        xtalk_ports=("p4",),
        parameters=(
            ParamDef("width", "mzi_arms", "y span", "nm", 1500.0, (400.0, 4000.0)),
            ParamDef("arm_length", "mzi_arms", "x span", "um", 200.0, (10.0, 5000.0)),
            ParamDef("delta_length", "mzi_upper_arm", "delta length", "um", 0.0, (0.0, 500.0)),
            ParamDef("splitter_ratio", "mzi_splitter", "split ratio", "1", 0.5, (0.3, 0.7)),
        ),
        playbooks=(
            PlaybookRule("ER_min_db", "lt", 25.0, "Low MZI extinction ratio", "Check splitter_ratio symmetry (target 0.50) and nominal phase balance"),
            PlaybookRule("IL_max_db", "gt", 1.5, "Elevated MZI insertion loss", "Check waveguide width loss and taper/splitter excess loss"),
            PlaybookRule("ER_change_max_db", "gt", 5.0, "High process-corner width sensitivity", "Widen arm width to reduce dneff/dw sensitivity"),
        ),
    ),
    # --- Pack D: Active Thermo-Optic ---
    "thermal_phase_shifter": DevicePackSpec(
        pack_id="thermal_phase_shifter",
        family="D",
        description="Thermo-optic waveguide phase shifter (TiN top heater, doped-Si heater, air-trench low-power shifter).",
        builder_ids=("thermal_phase_shifter", "tin_top_heater", "doped_si_heater", "air_trench_shifter"),
        supported_engines=("heat", "mode_fde"),
        supported_stacks=("soi_220nm", "sin_400nm"),
        ports=("p1", "p2"),
        parameters=(
            ParamDef("heater_width_um", "heater", "x span", "um", 2.5, (0.5, 10.0)),
            ParamDef("waveguide_width_um", "wg_core", "x span", "um", 0.5, (0.2, 4.0)),
            ParamDef("pitch_um", "wg_adjacent", "x", "um", 10.0, (4.0, 50.0)),
            ParamDef("trench_width_um", "air_trench_left", "x span", "um", 2.0, (0.0, 12.0)),
            ParamDef("cladding_thickness_um", "heater", "z", "um", 1.0, (0.3, 3.0)),
            ParamDef("heater_length_um", "heater", "y span", "um", 200.0, (20.0, 2000.0)),
            ParamDef("heater_power_mw", "HEAT::boundary_conditions::heater_power", "total power", "mW", 15.0, (0.5, 200.0)),
        ),
        playbooks=(
            PlaybookRule("max_t_heater_k", "gt", 750.0, "Heater peak temperature exceeds 750 K reliability/melting cap", "Lengthen heater_length_um, widen heater_width_um, or lower heater_power_mw"),
            PlaybookRule("p_pi_mw", "gt", 23.0, "High pi-phase-shift power P_pi", "Increase trench_width_um for air-trench thermal isolation, reduce cladding_thickness_um (>=0.8 um), or use doped_si_heater"),
            PlaybookRule("crosstalk_ratio", "gt", 0.036, "Elevated thermal crosstalk to adjacent waveguide", "Increase pitch_um or add deep air-isolation trenches (trench_width_um >= 1.5 um)"),
            PlaybookRule("metal_absorption_loss_db_cm", "gt", 1.0, "High metal heater optical proximity absorption", "Increase cladding_thickness_um above 0.9 um before finalizing heater placement"),
        ),
    ),
    # --- Pack E: Resonators & System Circuits ---
    "microring_resonator": DevicePackSpec(
        pack_id="microring_resonator",
        family="E",
        description="All-pass and add-drop microring resonator synthesized from coupler .sparam and waveguide dispersion.",
        builder_ids=("microring_resonator", "all_pass_ring", "add_drop_ring"),
        supported_engines=("interconnect", "mode_varfdtd", "fdtd"),
        supported_stacks=("soi_220nm", "sin_400nm"),
        ports=("p1", "p2"),
        alt_ports_by_builder=(("add_drop_ring", ("p1", "p2", "p3", "p4")),),
        signal_ports=("p2",),
        drop_ports=("p3",),
        xtalk_ports=("p4",),
        parameters=(
            ParamDef("radius_um", "ring_wg", "radius", "um", 15.0, (3.0, 200.0)),
            ParamDef("coupling_gap_nm", "coupler_1", "gap", "nm", 200.0, (80.0, 600.0)),
            ParamDef("coupling_length_um", "coupler_1", "coupling length", "um", 4.0, (0.0, 50.0)),
            ParamDef("kappa", "coupler_1", "coupling coefficient 1", "1", 0.25, (0.01, 0.95)),
            ParamDef("loss_db_cm", "ring_wg", "loss 1", "1", 2.0, (0.05, 50.0)),
            ParamDef("heater_power_mw", "ring_shifter", "power", "mW", 0.0, (0.0, 100.0)),
        ),
        playbooks=(
            PlaybookRule("q_factor", "gt", 5000.0, "High-Q microring resonator detected (Q>5000): avoid brute-force 3D FDTD on the full ring", "Extract the coupling region .sparam via FDTD/EME + waveguide dispersion via MODE FDE and synthesize the resonator in INTERCONNECT"),
            PlaybookRule("extinction_ratio_db", "lt", 15.0, "Shallow ring resonance extinction ratio (under- or over-coupled)", "Adjust coupling_gap_nm or kappa toward critical coupling (|t| ~= round-trip attenuation a)"),
            PlaybookRule("insertion_loss_db", "gt", 2.0, "Elevated resonator insertion loss", "Lower waveguide propagation loss_db_cm or reduce coupler excess loss"),
            PlaybookRule("fsr_nm", "lt", 1.0, "Narrow Free Spectral Range (FSR)", "Decrease radius_um or coupling_length_um to enlarge FSR"),
        ),
    ),
    "interconnect_circuit": DevicePackSpec(
        pack_id="interconnect_circuit",
        family="E",
        description="Photonic circuit netlists (thermo-optic MZI switch and multi-channel WDM ring filter bank) in INTERCONNECT.",
        builder_ids=("interconnect_circuit", "thermo_optic_mzi_switch", "wdm_ring_bank"),
        supported_engines=("interconnect",),
        supported_stacks=("soi_220nm", "sin_400nm"),
        ports=("p1", "p2", "p3", "p4"),
        signal_ports=("p3",),
        drop_ports=("p4",),
        xtalk_ports=("p4",),
        parameters=(
            ParamDef("heater_power_mw", "phase_shifter_1", "power", "mW", 0.0, (0.0, 100.0)),
            ParamDef("p_pi_mw", "phase_shifter_1", "p_pi", "mW", 18.0, (1.0, 100.0)),
            ParamDef("arm_length_um", "wg_arm_1", "length", "um", 200.0, (10.0, 5000.0)),
            ParamDef("delta_length_um", "wg_arm_2", "delta length", "um", 0.0, (0.0, 500.0)),
            ParamDef("num_channels", "wdm_bank", "channels", "1", 4.0, (1.0, 16.0)),
            ParamDef("channel_spacing_nm", "wdm_bank", "channel spacing", "nm", 1.6, (0.2, 20.0)),
            ParamDef("ring_radius_um", "wdm_ring_1", "radius", "um", 12.0, (3.0, 100.0)),
            ParamDef("kappa", "wdm_coupler_1", "coupling coefficient 1", "1", 0.22, (0.02, 0.9)),
            ParamDef("loss_db_cm", "wg_arm_1", "loss 1", "1", 1.6, (0.05, 50.0)),
        ),
        playbooks=(
            PlaybookRule("extinction_ratio_db", "lt", 20.0, "Low circuit extinction ratio", "Tune heater_power_mw to pi/0 operating point, balance coupler .sparam split ratio, or match ring critical coupling"),
            PlaybookRule("insertion_loss_db", "gt", 3.0, "Elevated circuit insertion loss", "Reduce waveguide loss_db_cm and inspect upstream component .sparam excess loss"),
            PlaybookRule("crosstalk_max_db", "gt", -20.0, "High inter-channel WDM or switch port crosstalk", "Increase channel_spacing_nm, sharpen ring Q, or balance MZI splitter"),
        ),
    ),
    # --- Passthrough ---
    "custom_project": DevicePackSpec(
        pack_id="custom_project",
        family="E",
        description="Uploaded native .fsp/.lms/.ldev/.icp project passthrough with explicit reviewed mappings.",
        builder_ids=(),
        supported_engines=("mode_fde", "mode_eme", "mode_varfdtd", "fdtd", "heat", "interconnect"),
        supported_stacks=("soi_220nm", "sin_400nm", "custom"),
        ports=("p1", "p2"),
        parameters=(),
        playbooks=(
            PlaybookRule("IL_max_db", "gt", 3.0, "High insertion loss in custom project", "Inspect port mode overlap and solver convergence"),
        ),
    ),
}

PASSIVE_PACK_IDS: tuple[str, ...] = tuple(
    k for k, v in DEVICE_PACKS.items() if v.family in ("A", "B", "C")
)
ACTIVE_AND_CIRCUIT_PACK_IDS: tuple[str, ...] = (
    "thermal_phase_shifter",
    "microring_resonator",
    "interconnect_circuit",
)


def get_pack(pack_id: str) -> DevicePackSpec:
    if pack_id not in DEVICE_PACKS:
        raise ValueError(f"Unsupported passive device_pack: {pack_id}")
    return DEVICE_PACKS[pack_id]


def list_packs() -> list[dict[str, Any]]:
    return [
        {
            "pack_id": p.pack_id,
            "family": p.family,
            "description": p.description,
            "builder_ids": list(p.builder_ids),
            "supported_engines": list(p.supported_engines),
            "supported_stacks": list(p.supported_stacks),
            "ports": list(p.ports),
        }
        for p in DEVICE_PACKS.values()
    ]


def resolve_builder(pack_id: str, builder_id: str | None) -> DevicePackSpec:
    pack = get_pack(pack_id)
    if pack_id == "custom_project":
        raise ValueError("custom_project does not support parameterized_builder mode")
    if builder_id not in pack.builder_ids:
        raise ValueError(f"Unsupported builder_id '{builder_id}' for device_pack '{pack_id}'")
    return pack


def ports_for_pack(pack_id: str, builder_id: str | None = None, port_mappings: list[dict[str, Any]] | None = None) -> tuple[str, ...]:
    if port_mappings:
        return tuple(m["port_id"] for m in port_mappings)
    pack = get_pack(pack_id)
    if builder_id:
        for b_id, alt_ports in pack.alt_ports_by_builder:
            if b_id == builder_id:
                return alt_ports
    return pack.ports


def approved_mappings_for(pack_id: str) -> dict[str, tuple[str, str, str]]:
    pack = get_pack(pack_id)
    return {p.name: (p.target_object, p.property, p.unit) for p in pack.parameters}


def diagnose_metrics(pack_id: str, metrics_map: dict[str, float]) -> list[str]:
    """Generate deterministic symptom-to-knob guidance strictly from observed metrics."""
    pack = get_pack(pack_id)
    notes: list[str] = []
    for rule in pack.playbooks:
        val = metrics_map.get(rule.metric)
        if val is None:
            continue
        triggered = (rule.comparator == "gt" and val > rule.threshold) or (
            rule.comparator == "lt" and val < rule.threshold
        )
        if triggered:
            notes.append(f"{rule.symptom} ({rule.metric}={val:.4g}): {rule.knob}")
    return notes
