"""Unit & live Go-Python HTTP integration tests for M3:
HEAT (.ldev), INTERCONNECT (.icp), cross-engine .mat/.sparam DAG, and Device Packs D & E.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from photonpilot_worker.device_packs import (
    ACTIVE_AND_CIRCUIT_PACK_IDS,
    DEVICE_PACKS,
    build_heat_project,
    build_interconnect_project,
    diagnose_metrics,
    ports_for_pack,
)
from photonpilot_worker.engines import (
    FDTDSolverAdapter,
    HeatSolverAdapter,
    InterconnectSolverAdapter,
    ModeFDESolverAdapter,
    parse_sparam,
    read_thermal_mat,
    write_sparam,
    write_thermal_mat,
)
from photonpilot_worker.engines.heat_solver import check_heat_physics_gates
from photonpilot_worker.physics_gates_v2 import attach_evidence_v2, peak_power, validate_result_v2
from photonpilot_worker.solvers import select
from photonpilot_worker.solvers.l1_fdms import DependencyMissing
from photonpilot_worker.worker import Client, Worker


class MockActiveHost:
    """In-memory mock lumapi host for DEVICE (HEAT .ldev), INTERCONNECT (.icp), and MODE FDE."""

    heat_result_override: dict[str, object] = {}
    heat_status_override: dict[str, object] = {}
    icp_ona_override: dict[str, object] = {}

    def __init__(self, hide: bool = True):
        assert hide is True
        self.layout = False
        self.closed = False
        self.current_object = ""
        self.objects: dict[str, dict[str, object]] = {}
        self.values: dict[tuple[str, str], object] = {}
        self.connections: list[tuple[str, str, str, str]] = []
        self.imported_datasets: list[str] = []
        self.calls: list[str] = []

    def _add(self, kind: str):
        self.calls.append(f"add:{kind}")
        self.current_object = f"_tmp_{kind}_{len(self.objects)}"
        self.objects[self.current_object] = {"type": kind}

    def addrect(self): self._add("rect")
    def addring(self): self._add("ring")
    def addstructuregroup(self): self._add("group")
    def addfde(self): self._add("FDE")
    def addheatsolver(self): self._add("HEAT")
    def addtemperaturebc(self): self._add("temperaturebc")
    def adduniformheat(self): self._add("uniformheat")
    def addtemperaturemonitor(self): self._add("temperaturemonitor")
    def addtemperature(self): self._add("temperature_import")
    def addelement(self, element_type: str): self._add(f"element:{element_type}")

    def connect(self, a: str, pa: str, b: str, pb: str):
        self.connections.append((a, pa, b, pb))
        self.calls.append(f"connect:{a}:{pa}->{b}:{pb}")

    def importdataset(self, filename: str):
        self.imported_datasets.append(filename)
        self.calls.append("importdataset")

    def set(self, prop: str, value: object):
        if prop == "name":
            old = self.objects.pop(self.current_object, {})
            self.current_object = str(value)
            self.objects[self.current_object] = old
        else:
            self.objects.setdefault(self.current_object, {})[prop] = value
            self.values[(self.current_object, prop)] = value

    def setnamed(self, name: str, prop: str, value: object):
        self.values[(name, prop)] = value
        self.objects.setdefault(name, {})[prop] = value

    def getnamed(self, name: str, prop: str | None = None):
        if prop is None:
            return "\n".join(self.objects.get(name, {}).keys())
        return self.values.get((name, prop), 0.0)

    def save(self, filename: str):
        Path(filename).write_bytes(b"mock-active-project")
        self.calls.append("save")

    def load(self, filename: str):
        self.calls.append("load")

    def switchtolayout(self):
        self.layout = True
        self.calls.append("switchtolayout")

    def close(self):
        self.closed = True
        self.calls.append("close")

    def run(self):
        self.calls.append("run")

    def findmodes(self):
        self.calls.append("findmodes")
        return 1

    def getdata(self, obj: str, prop: str):
        if obj.endswith("mode1"):
            return {
                "neff": 2.445 + 1e-5j,
                "overlap": 0.99,
                "ng": 4.2,
                "loss": 100.0,
                "TE polarization fraction": 0.97,
                "effective area": 0.21e-12,
                "boundary_tail_fraction": 1e-5,
                "eigen_residual": 1e-7,
            }.get(prop)
        return None

    def getresult(self, obj: str, dataset: str):
        if obj == "HEAT" and dataset == "thermal":
            base = {
                "x": [-12e-6, -5e-6, 0.0, 5e-6, 12e-6],
                "z": [-4e-6, -2e-6, 0.0, 1e-6, 2e-6],
                "T": [
                    [300.0, 300.0, 300.0, 300.0, 300.0],
                    [300.0, 300.2, 300.4, 310.0, 300.2],
                    [300.0, 300.3, 300.5, 326.0, 300.3],
                    [300.0, 300.2, 300.4, 342.0, 300.2],
                    [300.0, 300.1, 300.2, 336.0, 300.1],
                ],
                "delta_t_core_k": 26.0,
                "delta_t_adjacent_k": 0.3,
                "tau_us": 11.5,
            }
            base.update(self.heat_result_override)
            return base
        if obj == "HEAT" and dataset == "status":
            base = {"heat_residual": 2e-7, "diverged": False, "log": "heat_residual: 2e-7"}
            base.update(self.heat_status_override)
            return base
        if obj == "ONA_1":
            if dataset in self.icp_ona_override:
                return self.icp_ona_override[dataset]
            if dataset == "input 1/mode 1/transmission":
                return {"transmission": [0.91 + 0.05j, 0.12 - 0.08j, 0.90 - 0.04j]}
            if dataset == "input 1/mode 1/free spectral range":
                return {"free spectral range": 6.1e-9}
            if dataset == "input 1/mode 1/quality factor":
                return {"quality factor": 6200.0}
            if dataset == "input 1/mode 1/3dB bandwidth":
                return {"3dB bandwidth": 0.25e-9}
            if dataset == "input 1/mode 1/group delay":
                return {"group delay": 4.2e-12}
            if dataset == "status":
                return {"residual": 1e-7, "diverged": False}
        return None


def _heat_spec(
    *,
    builder_id: str = "air_trench_shifter",
    execution_mode: str = "demo",
    pitch_um: float = 10.0,
    trench_width_um: float = 2.5,
    heater_power_mw: float | None = None,
    heater_length_um: float = 200.0,
    fidelity_tier: str | None = None,
) -> dict:
    params = [
        {"name": "pitch_um", "target_object": "wg_adjacent", "property": "x", "unit": "um", "bounds": [4.0, 50.0]},
        {"name": "trench_width_um", "target_object": "air_trench_left", "property": "x span", "unit": "um", "bounds": [0.0, 12.0]},
        {"name": "heater_length_um", "target_object": "heater", "property": "y span", "unit": "um", "bounds": [20.0, 2000.0]},
    ]
    vals = {"pitch_um": pitch_um, "trench_width_um": trench_width_um, "heater_length_um": heater_length_um}
    if heater_power_mw is not None:
        params.append({
            "name": "heater_power_mw",
            "target_object": "HEAT::boundary_conditions::heater_power",
            "property": "total power",
            "unit": "mW",
            "bounds": [0.5, 200.0],
        })
        vals["heater_power_mw"] = heater_power_mw
    spec = {
        "version": "2.0",
        "template": "universal-lumerical-v2",
        "execution_mode": execution_mode,
        "engine": "heat",
        "device_pack": "thermal_phase_shifter",
        "project_source": {"mode": "parameterized_builder", "builder_id": builder_id, "stack_id": "soi_220nm"},
        "parameters": params,
        "candidates": [{"id": "c0", "values": vals}],
        "corners": [{"id": "nominal", "offsets": {}}],
        "max_trials": 1,
        "goals_v2": [
            {"id": "low_ppi", "metric": "p_pi_mw", "comparator": "lte", "threshold": 23.0},
            {"id": "low_xtalk", "metric": "crosstalk_ratio", "comparator": "lte", "threshold": 0.036},
            {"id": "temp_cap", "metric": "max_t_heater_k", "comparator": "lte", "threshold": 750.0},
        ],
    }
    if fidelity_tier is not None:
        spec["fidelity_tier"] = fidelity_tier
        spec["max_cost_units"] = {"L0_analytic": 1, "L1_fast_physics": 10, "L2_high_fidelity_lumerical": 100}[fidelity_tier]
    return spec


def _ring_spec(
    *,
    builder_id: str = "add_drop_ring",
    execution_mode: str = "demo",
    wl_start: float = 1540.0,
    wl_stop: float = 1560.0,
    wl_points: int = 21,
    upstream_artifacts: list[dict] | None = None,
) -> dict:
    spec = {
        "version": "2.0",
        "template": "universal-lumerical-v2",
        "execution_mode": execution_mode,
        "engine": "interconnect",
        "device_pack": "microring_resonator",
        "project_source": {"mode": "parameterized_builder", "builder_id": builder_id, "stack_id": "soi_220nm"},
        "wavelength_nm": {"start": wl_start, "stop": wl_stop, "points": wl_points},
        "parameters": [
            {"name": "radius_um", "target_object": "ring_wg", "property": "radius", "unit": "um", "bounds": [3.0, 200.0]},
            {"name": "kappa", "target_object": "coupler_1", "property": "coupling coefficient 1", "unit": "1", "bounds": [0.01, 0.95]},
        ],
        "candidates": [{"id": "r0", "values": {"radius_um": 15.0, "kappa": 0.22}}],
        "corners": [{"id": "nominal", "offsets": {}}],
        "max_trials": 1,
        "goals_v2": [
            {"id": "fsr", "metric": "fsr_nm", "comparator": "gte", "threshold": 2.0},
            {"id": "q", "metric": "q_factor", "comparator": "gte", "threshold": 500.0},
            {"id": "er", "metric": "extinction_ratio_db", "comparator": "gte", "threshold": 10.0},
            {"id": "il", "metric": "insertion_loss_db", "comparator": "lte", "threshold": 5.0},
        ],
    }
    if upstream_artifacts:
        spec["upstream_artifacts"] = upstream_artifacts
    return spec


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class ActiveCircuitEnginesTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def _mock_api(self, host_cls=MockActiveHost):
        return SimpleNamespace(MODE=host_cls, FDTD=host_cls, DEVICE=host_cls, INTERCONNECT=host_cls)

    def test_pack_d_e_registry_and_high_q_fdtd_warning_playbook(self):
        for pack_id in ACTIVE_AND_CIRCUIT_PACK_IDS:
            self.assertIn(pack_id, DEVICE_PACKS)
        self.assertEqual(ports_for_pack("microring_resonator", "all_pass_ring"), ("p1", "p2"))
        self.assertEqual(ports_for_pack("microring_resonator", "add_drop_ring"), ("p1", "p2", "p3", "p4"))
        # Playbook must explicitly warn against brute-force 3D FDTD on high-Q rings!
        ring_notes = diagnose_metrics("microring_resonator", {"q_factor": 12000.0})
        self.assertTrue(any("3D FDTD" in n and "INTERCONNECT" in n for n in ring_notes))

    def test_air_trench_shifter_solves_b6_low_ppi_and_low_crosstalk_simultaneously(self):
        # Baseline 8 um pitch without air trench (v0.3.2 B6 infeasible regime: crosstalk > 3.6%)
        base_spec = _heat_spec(builder_id="tin_top_heater", pitch_um=8.0, trench_width_um=0.0)
        base_res = attach_evidence_v2(base_spec, select(base_spec).run(base_spec, work_dir=self.root / "heat_base"))
        base_m = base_res["candidate_results"][0]["metrics_map"]
        self.assertGreater(base_m["crosstalk_ratio"], 0.036)
        self.assertFalse(base_res["candidate_results"][0]["numeric_passes"])

        # Air-trench low-power phase shifter (variable pitch + k_air=0.026 W/m/K trench): passes BOTH goals!
        trench_spec = _heat_spec(builder_id="air_trench_shifter", pitch_um=10.0, trench_width_um=2.5)
        trench_res = attach_evidence_v2(trench_spec, select(trench_spec).run(trench_spec, work_dir=self.root / "heat_trench"))
        trench_m = trench_res["candidate_results"][0]["metrics_map"]
        self.assertEqual(trench_res["provenance"], "analytic-demo")
        self.assertEqual(trench_res["validation_status"], "demo_only")
        self.assertLessEqual(trench_m["p_pi_mw"], 23.0)
        self.assertLessEqual(trench_m["crosstalk_ratio"], 0.036)
        self.assertLess(trench_m["p_pi_mw"], base_m["p_pi_mw"])
        self.assertLess(trench_m["crosstalk_ratio"], base_m["crosstalk_ratio"])
        self.assertLessEqual(trench_m["max_t_heater_k"], 750.0)
        self.assertGreater(trench_m["r_th_k_per_mw"], 0.0)
        self.assertGreater(trench_m["tau_us"], 0.0)
        self.assertTrue(trench_res["candidate_results"][0]["numeric_passes"])
        self.assertTrue(trench_res["thermal_summary"]["domain_ok"])
        self.assertEqual(trench_res["candidate_results"][0]["failed_gates"], [])

        # Doped-Si heater achieves faster response time tau_us than TiN top heater.
        doped_spec = _heat_spec(builder_id="doped_si_heater", pitch_um=10.0, trench_width_um=0.0)
        doped_m = select(doped_spec).run(doped_spec, work_dir=self.root / "heat_doped")["candidate_results"][0]["metrics_map"]
        self.assertLess(doped_m["tau_us"], trench_m["tau_us"])

        # Pure-Python SOR fallback (when both SciPy and NumPy are unavailable) produces matching low P_pi & crosstalk.
        import builtins
        real_import = builtins.__import__

        def block_numpy(name, *args, **kwargs):
            if name == "numpy":
                raise ImportError("simulated missing numpy")
            return real_import(name, *args, **kwargs)

        with patch("builtins.__import__", side_effect=block_numpy):
            py_res = select(trench_spec).run(trench_spec, work_dir=self.root / "heat_pure_py")
        py_m = py_res["candidate_results"][0]["metrics_map"]
        self.assertLessEqual(py_m["p_pi_mw"], 23.0)
        self.assertLessEqual(py_m["crosstalk_ratio"], 0.036)
        self.assertAlmostEqual(py_m["p_pi_mw"], trench_m["p_pi_mw"], delta=0.1)

        # Verify exported MATLAB v5 .mat temperature map round-trips cleanly.
        mat_path = self.root / "heat_trench" / "artifacts" / "thermal_phase_shifter.mat"
        self.assertTrue(mat_path.is_file())
        parsed_mat = read_thermal_mat(mat_path)
        self.assertEqual(parsed_mat["metadata"]["coordinate_system"], "2D_XY_cross_section")
        self.assertEqual(parsed_mat["metadata"]["length_unit"], "m")
        self.assertEqual(parsed_mat["metadata"]["temperature_unit"], "K")
        self.assertGreater(parsed_mat["max_k"], parsed_mat["min_k"])

        # Refuses mismatched coordinate system on .mat import!
        with self.assertRaisesRegex(ValueError, "Coordinate system mismatch"):
            read_thermal_mat(mat_path, expected_coordinate_system="3D_XYZ_mismatch")

    def test_heat_physics_gates_temp_cap_boundary_flux_and_positive_rth(self):
        # Extreme heater power on short air-trench heater -> exceeds 750 K melting/reliability cap!
        hot_spec = _heat_spec(builder_id="air_trench_shifter", pitch_um=10.0, trench_width_um=2.5, heater_length_um=25.0, heater_power_mw=150.0)
        hot_res = attach_evidence_v2(hot_spec, select(hot_spec).run(hot_spec, work_dir=self.root / "heat_hot"))
        self.assertGreater(hot_res["candidate_results"][0]["metrics_map"]["max_t_heater_k"], 750.0)
        self.assertFalse(hot_res["thermal_summary"]["domain_ok"])
        self.assertEqual(hot_res["physics_status"], "physically_invalid")
        self.assertEqual(hot_res["evidence_bundle"]["verdict"], "rejected")
        self.assertIn("thermal_safety_and_domain", hot_res["candidate_results"][0]["failed_gates"])
        self.assertTrue(any("750 K" in d for d in hot_res.get("diagnosis", [])))

        # Direct unit checks for boundary-flux sensitivity and positive thermal resistance gates.
        ok_b, issues_b = check_heat_physics_gates({
            "max_t_heater_k": 360.0, "min_t_k": 300.0, "r_th_k_per_mw": 2.0,
            "delta_t_core_k": 20.0, "p_pi_mw": 12.0, "boundary_flux_ratio": 0.12,
        })
        self.assertFalse(ok_b)
        self.assertTrue(any("boundary_flux_sensitivity" in i for i in issues_b))

        ok_r, issues_r = check_heat_physics_gates({
            "max_t_heater_k": 360.0, "min_t_k": 300.0, "r_th_k_per_mw": -0.5,
            "delta_t_core_k": -5.0, "p_pi_mw": -10.0, "boundary_flux_ratio": 0.01,
        })
        self.assertFalse(ok_r)
        self.assertTrue(any("positive_thermal_resistance" in i for i in issues_r))

    def test_heat_l1_never_silently_downgrades_to_l0(self):
        l1_spec = _heat_spec(fidelity_tier="L1_fast_physics")
        adapter = select(l1_spec)
        self.assertEqual(adapter.fidelity_tier, "L1_fast_physics")
        self.assertEqual(adapter.estimated_unit_cost, 10)
        try:
            res = attach_evidence_v2(l1_spec, adapter.run(l1_spec, work_dir=self.root / "heat_l1"))
            self.assertEqual(res["provenance"], "open-numerical")
            self.assertEqual(res["validation_status"], "needs_review")
            self.assertEqual(res["solver_adapter"], "l1-fdms-tmm")
        except DependencyMissing:
            # Explicit failure when SciPy is absent; never fabricate analytic-demo!
            pass

    def test_heat_to_mode_fde_temperature_map_handoff_and_metal_absorption(self):
        heat_dir = self.root / "dag_heat"
        h_spec = _heat_spec(builder_id="air_trench_shifter", pitch_um=10.0, trench_width_um=2.5, heater_power_mw=10.0)
        select(h_spec).run(h_spec, work_dir=heat_dir)
        mat_path = heat_dir / "artifacts" / "thermal_phase_shifter.mat"
        mat_sha = hashlib.sha256(mat_path.read_bytes()).hexdigest()

        fde_spec = {
            "version": "2.0",
            "template": "universal-lumerical-v2",
            "execution_mode": "demo",
            "engine": "mode_fde",
            "device_pack": "thermal_phase_shifter",
            "project_source": {"mode": "parameterized_builder", "builder_id": "air_trench_shifter", "stack_id": "soi_220nm"},
            "wavelength_nm": {"start": 1540.0, "stop": 1560.0, "points": 3},
            "parameters": [
                {"name": "waveguide_width_um", "target_object": "wg_core", "property": "x span", "unit": "um", "bounds": [0.2, 4.0]},
                {"name": "cladding_thickness_um", "target_object": "heater", "property": "z", "unit": "um", "bounds": [0.3, 3.0]},
            ],
            "candidates": [
                {"id": "thin_clad", "values": {"waveguide_width_um": 0.5, "cladding_thickness_um": 0.45}},
                {"id": "thick_clad", "values": {"waveguide_width_um": 0.5, "cladding_thickness_um": 1.20}},
            ],
            "corners": [{"id": "nominal", "offsets": {}}],
            "max_trials": 2,
            "upstream_artifacts": [{"role": "temperature_map", "asset_id": "asset_heat_1", "sha256": mat_sha}],
            "goals_v2": [
                {"id": "dneff", "metric": "delta_neff", "comparator": "gte", "threshold": 0.001},
                {"id": "ppi", "metric": "optical_p_pi_mw", "comparator": "lte", "threshold": 30.0},
            ],
        }
        res = attach_evidence_v2(
            fde_spec,
            ModeFDESolverAdapter(fde_spec).run(
                fde_spec, work_dir=self.root / "dag_fde", upstream_files={"asset_heat_1": mat_path}
            ),
        )
        thin_m = next(r for r in res["candidate_results"] if r["candidate_id"] == "thin_clad")["metrics_map"]
        thick_m = next(r for r in res["candidate_results"] if r["candidate_id"] == "thick_clad")["metrics_map"]
        self.assertGreater(thin_m["delta_neff"], 0.001)
        self.assertGreater(thin_m["optical_p_pi_mw"], 0.0)
        # Metal heater closer to waveguide core must incur much higher proximity optical absorption loss!
        self.assertGreater(thin_m["metal_absorption_loss_db_cm"], 1.0)
        self.assertLess(thick_m["metal_absorption_loss_db_cm"], 0.1)
        self.assertIn("thermal_summary", res)

        # Tampered SHA-256 must be refused!
        bad_spec = copy.deepcopy(fde_spec)
        bad_spec["upstream_artifacts"][0]["sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
            ModeFDESolverAdapter(bad_spec).run(bad_spec, upstream_files={"asset_heat_1": mat_path})

    def test_interconnect_microring_wdm_mzi_and_no_extrapolation_gate(self):
        # 1) Generate passive directional_coupler .sparam over [1530, 1570] nm
        dc_spec = {
            "version": "2.0",
            "template": "universal-lumerical-v2",
            "execution_mode": "demo",
            "engine": "fdtd",
            "device_pack": "directional_coupler",
            "project_source": {"mode": "parameterized_builder", "builder_id": "dc", "stack_id": "soi_220nm"},
            "wavelength_nm": {"start": 1530.0, "stop": 1570.0, "points": 9},
            "parameters": [{"name": "gap", "target_object": "coupler_region", "property": "gap", "unit": "nm", "bounds": [80.0, 800.0]}],
            "candidates": [{"id": "dc0", "values": {"gap": 220.0}}],
            "corners": [{"id": "nominal", "offsets": {}}],
            "max_trials": 1,
            "goals_v2": [{"id": "il", "metric": "IL_max_db", "comparator": "lte", "threshold": 20.0}],
        }
        dc_dir = self.root / "dc_run"
        FDTDSolverAdapter(dc_spec).run(dc_spec, work_dir=dc_dir)
        sparam_path = dc_dir / "artifacts" / "directional_coupler.sparam"
        sparam_sha = hashlib.sha256(sparam_path.read_bytes()).hexdigest()

        # 2) Synthesize add-drop microring in INTERCONNECT strictly inside [1530, 1570] nm
        ring_spec = _ring_spec(
            builder_id="add_drop_ring",
            wl_start=1535.0,
            wl_stop=1565.0,
            wl_points=21,
            upstream_artifacts=[{"role": "sparam_compact_model", "asset_id": "asset_dc_1", "sha256": sparam_sha}],
        )
        ring_res = attach_evidence_v2(
            ring_spec,
            InterconnectSolverAdapter(ring_spec).run(
                ring_spec, work_dir=self.root / "ring_run", upstream_files={"asset_dc_1": sparam_path}
            ),
        )
        self.assertEqual(ring_res["provenance"], "analytic-demo")
        self.assertEqual(ring_res["validation_status"], "demo_only")
        self.assertLessEqual(peak_power(ring_res["s_matrix"]), 1.002)
        cm = ring_res["circuit_summary"]["metrics_map"]
        for key in ("fsr_nm", "q_factor", "extinction_ratio_db", "insertion_loss_db", "bandwidth_3db_nm", "group_delay_ps"):
            self.assertIn(key, cm)
            self.assertGreater(cm[key], 0.0)

        # 3) No-wavelength-extrapolation gate: requesting [1500, 1600] nm outside [1530, 1570] nm MUST fail!
        extrap_spec = _ring_spec(
            wl_start=1500.0,
            wl_stop=1600.0,
            wl_points=11,
            upstream_artifacts=[{"role": "sparam_compact_model", "asset_id": "asset_dc_1", "sha256": sparam_sha}],
        )
        with self.assertRaisesRegex(ValueError, "No-wavelength-extrapolation"):
            InterconnectSolverAdapter(extrap_spec).run(extrap_spec, upstream_files={"asset_dc_1": sparam_path})

        # 4) Pack E: thermo_optic_mzi_switch & wdm_ring_bank
        mzi_sw = {
            "version": "2.0",
            "template": "universal-lumerical-v2",
            "execution_mode": "demo",
            "engine": "interconnect",
            "device_pack": "interconnect_circuit",
            "project_source": {"mode": "parameterized_builder", "builder_id": "thermo_optic_mzi_switch", "stack_id": "soi_220nm"},
            "wavelength_nm": {"start": 1540.0, "stop": 1560.0, "points": 9},
            "parameters": [
                {"name": "heater_power_mw", "target_object": "phase_shifter_1", "property": "power", "unit": "mW", "bounds": [0.0, 100.0]},
                {"name": "p_pi_mw", "target_object": "phase_shifter_1", "property": "p_pi", "unit": "mW", "bounds": [1.0, 100.0]},
            ],
            "candidates": [
                {"id": "off", "values": {"heater_power_mw": 0.0, "p_pi_mw": 15.0}},
                {"id": "pi", "values": {"heater_power_mw": 15.0, "p_pi_mw": 15.0}},
            ],
            "corners": [{"id": "nominal", "offsets": {}}, {"id": "shift", "offsets": {"p_pi_mw": 1.0}}],
            "max_trials": 4,
            "goals_v2": [
                {"id": "er", "metric": "extinction_ratio_db", "comparator": "gte", "threshold": 5.0},
                {"id": "il", "metric": "insertion_loss_db", "comparator": "lte", "threshold": 5.0},
            ],
        }
        mzi_res = attach_evidence_v2(mzi_sw, select(mzi_sw).run(mzi_sw, work_dir=self.root / "mzi_sw"))
        self.assertLessEqual(peak_power(mzi_res["s_matrix"]), 1.002)
        # Verify switching between off (0 mW) and pi (15 mW) flips dominant output port (p3 vs p4)!
        s_off = next(s for s in mzi_res["s_matrix"] if s["candidate_id"] == "off" and s["corner_id"] == "nominal")
        s_pi = next(s for s in mzi_res["s_matrix"] if s["candidate_id"] == "pi" and s["corner_id"] == "nominal")
        p3_off = s_off["outputs"]["p3"][0] ** 2 + s_off["outputs"]["p3"][1] ** 2
        p4_off = s_off["outputs"]["p4"][0] ** 2 + s_off["outputs"]["p4"][1] ** 2
        p3_pi = s_pi["outputs"]["p3"][0] ** 2 + s_pi["outputs"]["p3"][1] ** 2
        p4_pi = s_pi["outputs"]["p4"][0] ** 2 + s_pi["outputs"]["p4"][1] ** 2
        self.assertNotEqual(p3_off > p4_off, p3_pi > p4_pi)

        wdm = {
            "version": "2.0",
            "template": "universal-lumerical-v2",
            "execution_mode": "demo",
            "engine": "interconnect",
            "device_pack": "interconnect_circuit",
            "project_source": {"mode": "parameterized_builder", "builder_id": "wdm_ring_bank", "stack_id": "soi_220nm"},
            "wavelength_nm": {"start": 1545.0, "stop": 1555.0, "points": 21},
            "parameters": [
                {"name": "num_channels", "target_object": "wdm_bank", "property": "channels", "unit": "1", "bounds": [1.0, 16.0]},
                {"name": "channel_spacing_nm", "target_object": "wdm_bank", "property": "channel spacing", "unit": "nm", "bounds": [0.2, 20.0]},
            ],
            "candidates": [{"id": "wdm4", "values": {"num_channels": 4.0, "channel_spacing_nm": 1.6}}],
            "corners": [{"id": "nominal", "offsets": {}}],
            "max_trials": 1,
            "goals_v2": [
                {"id": "q", "metric": "q_factor", "comparator": "gte", "threshold": 500.0},
                {"id": "xt", "metric": "crosstalk_max_db", "comparator": "lte", "threshold": -10.0},
            ],
        }
        wdm_res = attach_evidence_v2(wdm, select(wdm).run(wdm, work_dir=self.root / "wdm"))
        self.assertLessEqual(peak_power(wdm_res["s_matrix"]), 1.002)
        self.assertTrue(wdm_res["candidate_results"][0]["numeric_passes"])

    def test_mock_lumapi_native_device_heat_and_interconnect_runs(self):
        api = self._mock_api()

        # 1) Native DEVICE HEAT (.ldev)
        h_spec = _heat_spec(builder_id="air_trench_shifter", execution_mode="lumerical", pitch_um=10.0, trench_width_um=2.5)
        h_dir = self.root / "native_heat"
        h_res = attach_evidence_v2(h_spec, HeatSolverAdapter(h_spec, api=api).run(h_spec, work_dir=h_dir))
        self.assertEqual(h_res["provenance"], "lumerical")
        self.assertEqual(h_res["validation_status"], "needs_review")
        self.assertEqual(h_res["estimated_unit_cost"], 100)
        self.assertTrue((h_dir / "artifacts" / "thermal_phase_shifter.mat").is_file())
        self.assertEqual(h_res["candidate_results"][0]["metrics_map"]["tau_us"], 11.5)
        self.assertTrue(h_res["thermal_summary"]["domain_ok"])

        # 2) Native INTERCONNECT (.icp) with upstream .sparam
        sp_path = self.root / "coupler.sparam"
        write_sparam(
            sp_path,
            [
                {"candidate_id": "c", "corner_id": "nominal", "wavelength_nm": 1530.0, "port_in": "p1", "outputs": {"p1": [0.01, 0.0], "p2": [0.9, 0.0], "p3": [0.0, -0.4]}},
                {"candidate_id": "c", "corner_id": "nominal", "wavelength_nm": 1570.0, "port_in": "p1", "outputs": {"p1": [0.01, 0.0], "p2": [0.9, 0.0], "p3": [0.0, -0.4]}},
            ],
            ports=["p1", "p2", "p3"],
        )
        sp_sha = hashlib.sha256(sp_path.read_bytes()).hexdigest()
        icp_spec = _ring_spec(
            builder_id="add_drop_ring",
            execution_mode="lumerical",
            wl_start=1540.0,
            wl_stop=1560.0,
            wl_points=3,
            upstream_artifacts=[{"role": "sparam_compact_model", "asset_id": "asset_sp", "sha256": sp_sha}],
        )
        icp_dir = self.root / "native_icp"
        icp_res = attach_evidence_v2(
            icp_spec,
            InterconnectSolverAdapter(icp_spec, api=api).run(
                icp_spec, work_dir=icp_dir, upstream_files={"asset_sp": sp_path}
            ),
        )
        self.assertEqual(icp_res["provenance"], "lumerical")
        self.assertEqual(icp_res["validation_status"], "needs_review")
        self.assertEqual(icp_res["estimated_unit_cost"], 100)
        self.assertEqual(icp_res["circuit_summary"]["metrics_map"]["q_factor"], 6200.0)
        self.assertTrue(any("3D FDTD" in d for d in icp_res.get("diagnosis", [])))
        self.assertTrue((icp_dir / "artifacts" / "microring_resonator.sparam").is_file())

        # Native custom_project uploaded .ldev/.icp must refuse without LUMERICAL_MAPPING_FILE.
        ldev_up = self.root / "user_heat.ldev"
        ldev_up.write_bytes(b"user-ldev")
        custom_heat = {
            "version": "2.0",
            "template": "universal-lumerical-v2",
            "execution_mode": "lumerical",
            "engine": "heat",
            "device_pack": "custom_project",
            "source_asset_id": "asset_ldev_1",
            "project_source": {"mode": "uploaded_asset", "asset_id": "asset_ldev_1"},
            "parameters": [{"name": "heater_power_mw", "target_object": "heater_bc", "property": "total power", "unit": "mW"}],
            "candidates": [{"id": "c0", "values": {"heater_power_mw": 15.0}}],
            "corners": [{"id": "nominal", "offsets": {}}],
            "max_trials": 1,
            "goals_v2": [{"id": "ppi", "metric": "p_pi_mw", "comparator": "lte", "threshold": 50.0}],
        }
        with patch.dict(os.environ, {"LUMERICAL_MAPPING_FILE": ""}):
            with self.assertRaises(ValueError):
                HeatSolverAdapter(custom_heat, api=api).run(custom_heat, source=ldev_up, work_dir=self.root / "custom_h_fail")
        map_file = self.root / "heat_mapping.json"
        map_file.write_text(json.dumps({"approved_parameters": {"heater_power_mw": ["heater_bc", "total power", "mW"]}}), encoding="utf-8")
        with patch.dict(os.environ, {"LUMERICAL_MAPPING_FILE": str(map_file)}):
            ch_res = HeatSolverAdapter(custom_heat, api=api).run(custom_heat, source=ldev_up, work_dir=self.root / "custom_h_ok")
        self.assertEqual(ch_res["provenance"], "lumerical")

        # Verify builder creates expected .ldev and .icp objects cleanly
        host_h = MockActiveHost(hide=True)
        ldev = build_heat_project(host_h, h_spec, self.root / "b_heat")
        self.assertEqual(ldev.suffix, ".ldev")
        self.assertIn("HEAT", host_h.objects)
        self.assertIn("air_trench_left", host_h.objects)

        host_i = MockActiveHost(hide=True)
        icp = build_interconnect_project(host_i, icp_spec, self.root / "b_icp", sparam_path=sp_path)
        self.assertEqual(icp.suffix, ".icp")
        self.assertIn("ONA_1", host_i.objects)
        self.assertEqual(host_i.objects["coupler_1"]["s parameters filename"], str(sp_path))


@unittest.skipUnless(shutil.which("go"), "go toolchain required for live cross-engine DAG HTTP test")
class CrossEngineDAGHTTPTest(unittest.TestCase):
    """End-to-end Go control-plane + Python Worker HTTP integration tests for M3 cross-engine DAGs:
    1) FDTD directional_coupler -> .sparam asset -> lease-fenced INTERCONNECT add_drop_ring (+ 403 unauthorized check)
    2) HEAT air_trench_shifter -> .mat asset -> lease-fenced MODE FDE thermo-optic run
    """

    def test_cross_engine_sparam_and_thermal_mat_dag_with_lease_fencing(self):
        repo_root = Path(__file__).resolve().parents[3]
        go_dir = repo_root / "services" / "control-plane"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            binary = root / ("control-plane.exe" if os.name == "nt" else "control-plane")
            build = subprocess.run(
                ["go", "build", "-buildvcs=false", "-o", str(binary), "./cmd/server"],
                cwd=str(go_dir), capture_output=True, text=True, timeout=60,
            )
            self.assertEqual(build.returncode, 0, msg=build.stderr)

            planned_specs: list[dict] = []

            class MockHarness(BaseHTTPRequestHandler):
                def do_POST(self):
                    length = int(self.headers.get("Content-Length", "0"))
                    _ = self.rfile.read(length)
                    spec = planned_specs.pop(0)
                    body = json.dumps({"spec": spec, "summary": "M3 DAG fixture", "runtime": "demo"}).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(body)

                def log_message(self, *_):
                    pass

            harness_port = _free_port()
            harness = ThreadingHTTPServer(("127.0.0.1", harness_port), MockHarness)
            h_thread = threading.Thread(target=harness.serve_forever, daemon=True)
            h_thread.start()

            api_port = _free_port()
            api_token = "user-token-for-m3-dag-test-123456"
            worker_token = "worker-token-for-m3-dag-test-789012"
            harness_token = "harness-token-for-m3-dag-test-345678"
            api_base = f"http://127.0.0.1:{api_port}"

            env = dict(os.environ)
            env.update({
                "PHOTONPILOT_ADDR": f"127.0.0.1:{api_port}",
                "DATA_DIR": str(root / "data"),
                "HARNESS_URL": f"http://127.0.0.1:{harness_port}",
                "HARNESS_TOKEN": harness_token,
                "API_TOKEN": api_token,
                "WORKER_TOKEN": worker_token,
                "WEB_ORIGIN": "http://127.0.0.1:5173",
            })
            server_proc = subprocess.Popen([str(binary)], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            try:
                deadline = time.monotonic() + 15.0
                while time.monotonic() < deadline:
                    try:
                        with urllib.request.urlopen(f"{api_base}/api/health", timeout=1) as resp:
                            if resp.status == 200:
                                break
                    except Exception:
                        time.sleep(0.1)
                else:
                    self.fail("Go control-plane failed to start")

                def api_req(method: str, path: str, body: dict | None = None, token: str = api_token) -> dict:
                    data = json.dumps(body).encode("utf-8") if body is not None else None
                    req = urllib.request.Request(
                        f"{api_base}/api{path}",
                        data=data,
                        method=method,
                        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                    )
                    with urllib.request.urlopen(req, timeout=10) as resp:
                        return json.loads(resp.read().decode("utf-8"))

                def upload_user_asset(project_id: str, filename: str, content: bytes) -> dict:
                    boundary = "m3dagboundary12345"
                    payload = (
                        f"--{boundary}\r\n"
                        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
                        f"Content-Type: application/octet-stream\r\n\r\n"
                    ).encode() + content + f"\r\n--{boundary}--\r\n".encode()
                    req = urllib.request.Request(
                        f"{api_base}/api/projects/{project_id}/assets",
                        data=payload,
                        method="POST",
                        headers={
                            "Authorization": f"Bearer {api_token}",
                            "Content-Type": f"multipart/form-data; boundary={boundary}",
                        },
                    )
                    with urllib.request.urlopen(req, timeout=10) as resp:
                        return json.loads(resp.read().decode("utf-8"))

                def create_and_approve(project_id: str, title: str, spec: dict, parent_run_id: str = "") -> dict:
                    planned_specs.append(spec)
                    body = {
                        "title": title,
                        "request": title,
                        "workflow": "design",
                        "runtime": "demo",
                        "execution_mode": "demo",
                        "spec_version": "2.0",
                        "require_review": True,
                        "budget": {"max_trials": 4, "timeout_seconds": 60},
                    }
                    if parent_run_id:
                        body["parent_run_id"] = parent_run_id
                    run = api_req("POST", f"/projects/{project_id}/runs", body)
                    for _ in range(50):
                        cur = api_req("GET", f"/runs/{run['id']}")
                        if cur["status"] == "awaiting_review":
                            break
                        time.sleep(0.05)
                    self.assertEqual(cur["status"], "awaiting_review", msg=cur.get("error"))
                    api_req("POST", f"/runs/{run['id']}/approve", {})
                    return cur

                proj = api_req("POST", "/projects", {"name": "M3 DAG", "description": "Cross-engine artifact handoff"})
                # Upload an unrelated same-project asset that downstream runs must NOT be allowed to read!
                unauth_asset = upload_user_asset(proj["id"], "unrelated.sparam", b"forbidden-to-worker")
                worker = Worker(Client(api_base, worker_token), "m3-dag-worker", "demo", root / "work")

                # --- DAG 1: FDTD directional_coupler -> .sparam -> INTERCONNECT add_drop_ring ---
                dc_spec = {
                    "version": "2.0",
                    "template": "universal-lumerical-v2",
                    "execution_mode": "demo",
                    "engine": "fdtd",
                    "device_pack": "directional_coupler",
                    "project_source": {"mode": "parameterized_builder", "builder_id": "dc", "stack_id": "soi_220nm"},
                    "wavelength_nm": {"start": 1530.0, "stop": 1570.0, "points": 9},
                    "parameters": [{"name": "gap", "target_object": "coupler_region", "property": "gap", "unit": "nm", "bounds": [80.0, 800.0]}],
                    "candidates": [{"id": "dc0", "values": {"gap": 210.0}}],
                    "corners": [{"id": "nominal", "offsets": {}}],
                    "max_trials": 1,
                    "goals_v2": [{"id": "il", "metric": "IL_max_db", "comparator": "lte", "threshold": 20.0}],
                }
                run1 = create_and_approve(proj["id"], "FDTD Coupler", dc_spec)
                worker.serve(once=True)
                done1 = api_req("GET", f"/runs/{run1['id']}")
                self.assertEqual(done1["status"], "completed", msg=done1.get("error"))
                sp_ref = done1["result"]["produced_artifacts"][0]
                self.assertEqual(sp_ref["role"], "sparam_compact_model")

                # Derived INTERCONNECT run consuming Run 1's .sparam
                ring_spec = _ring_spec(
                    builder_id="add_drop_ring",
                    wl_start=1535.0,
                    wl_stop=1565.0,
                    wl_points=15,
                    upstream_artifacts=[{"role": "sparam_compact_model", "asset_id": sp_ref["asset_id"], "sha256": sp_ref["sha256"]}],
                )
                run2 = create_and_approve(proj["id"], "INTERCONNECT Ring from FDTD .sparam", ring_spec, parent_run_id=run1["id"])

                # Claim run2 manually first to verify 403 on unauthorized asset IDs and 200 on authorized ID!
                claim2 = api_req(
                    "POST",
                    "/worker/claim",
                    {"worker_id": "m3-dag-worker", "mode": "demo", "engines": ["interconnect"]},
                    token=worker_token,
                )
                self.assertEqual(claim2["run"]["id"], run2["id"])
                lease2 = claim2["lease_token"]

                # Unauthorized same-project asset -> MUST return 403!
                bad_req = urllib.request.Request(
                    f"{api_base}/api/worker/runs/{run2['id']}/upstream/{unauth_asset['id']}",
                    headers={"Authorization": f"Bearer {worker_token}", "X-Worker-Id": "m3-dag-worker", "X-Lease-Token": lease2},
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(bad_req, timeout=10)
                self.assertEqual(ctx.exception.code, 403)
                ctx.exception.close()

                # Worker token calling user /assets/{id}/content -> MUST return 403!
                broad_req = urllib.request.Request(
                    f"{api_base}/api/assets/{sp_ref['asset_id']}/content",
                    headers={"Authorization": f"Bearer {worker_token}"},
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx2:
                    urllib.request.urlopen(broad_req, timeout=10)
                self.assertEqual(ctx2.exception.code, 403)
                ctx2.exception.close()

                # Now execute claimed run2 through real Worker.run_job (downloads .sparam via /upstream, verifies SHA-256, runs INTERCONNECT!)
                worker.run_job(claim2["run"], lease2)
                done2 = api_req("GET", f"/runs/{run2['id']}")
                self.assertEqual(done2["status"], "completed", msg=done2.get("error"))
                self.assertEqual(done2["parent_run_id"], run1["id"])
                self.assertEqual(done2["result"]["provenance"], "analytic-demo")
                self.assertIn("q_factor", done2["result"]["circuit_summary"]["metrics_map"])
                self.assertLessEqual(peak_power(done2["result"]["s_matrix"]), 1.002)

                # --- DAG 2: HEAT air_trench_shifter -> .mat -> MODE FDE thermo-optic run ---
                heat_spec = _heat_spec(builder_id="air_trench_shifter", pitch_um=10.0, trench_width_um=2.5, heater_power_mw=10.0)
                run3 = create_and_approve(proj["id"], "HEAT Air-Trench Shifter", heat_spec)
                worker.serve(once=True)
                done3 = api_req("GET", f"/runs/{run3['id']}")
                self.assertEqual(done3["status"], "completed", msg=done3.get("error"))
                mat_ref = done3["result"]["produced_artifacts"][0]
                self.assertEqual(mat_ref["role"], "temperature_map")

                fde_spec = {
                    "version": "2.0",
                    "template": "universal-lumerical-v2",
                    "execution_mode": "demo",
                    "engine": "mode_fde",
                    "device_pack": "thermal_phase_shifter",
                    "project_source": {"mode": "parameterized_builder", "builder_id": "air_trench_shifter", "stack_id": "soi_220nm"},
                    "wavelength_nm": {"start": 1540.0, "stop": 1560.0, "points": 3},
                    "parameters": [
                        {"name": "waveguide_width_um", "target_object": "wg_core", "property": "x span", "unit": "um", "bounds": [0.2, 4.0]},
                        {"name": "cladding_thickness_um", "target_object": "heater", "property": "z", "unit": "um", "bounds": [0.3, 3.0]},
                    ],
                    "candidates": [{"id": "c0", "values": {"waveguide_width_um": 0.5, "cladding_thickness_um": 1.0}}],
                    "corners": [{"id": "nominal", "offsets": {}}],
                    "max_trials": 1,
                    "upstream_artifacts": [{"role": "temperature_map", "asset_id": mat_ref["asset_id"], "sha256": mat_ref["sha256"]}],
                    "goals_v2": [
                        {"id": "dneff", "metric": "delta_neff", "comparator": "gte", "threshold": 0.001},
                        {"id": "ppi", "metric": "optical_p_pi_mw", "comparator": "lte", "threshold": 30.0},
                    ],
                }
                run4 = create_and_approve(proj["id"], "MODE FDE from HEAT .mat", fde_spec, parent_run_id=run3["id"])
                worker.serve(once=True)
                done4 = api_req("GET", f"/runs/{run4['id']}")
                self.assertEqual(done4["status"], "completed", msg=done4.get("error"))
                m4 = done4["result"]["candidate_results"][0]["metrics_map"]
                self.assertGreater(m4["delta_neff"], 0.001)
                self.assertGreater(m4["optical_p_pi_mw"], 0.0)
                self.assertIn("metal_absorption_loss_db_cm", m4)
                self.assertTrue(done4["result"]["candidate_results"][0]["numeric_passes"])
            finally:
                server_proc.terminate()
                try:
                    server_proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    server_proc.kill()
                    server_proc.wait(timeout=5)
                if server_proc.stdout:
                    server_proc.stdout.close()
                if server_proc.stderr:
                    server_proc.stderr.close()
                harness.shutdown()
                harness.server_close()


if __name__ == "__main__":
    unittest.main()
