"""Unit tests for M2 passive engines (FDE/EME/varFDTD/FDTD), .sparam export, and Device Packs A/B/C."""
from __future__ import annotations

import json
import math
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from photonpilot_worker.device_packs import (
    DEVICE_PACKS,
    PASSIVE_PACK_IDS,
    build_passive_project,
    diagnose_metrics,
    list_packs,
    ports_for_pack,
)
from photonpilot_worker.engines import (
    FDTDSolverAdapter,
    ModeEMESolverAdapter,
    ModeFDESolverAdapter,
    ModeVarFDTDSolverAdapter,
    parse_sparam,
    write_sparam,
)
from photonpilot_worker.engines.runner import ADAPTERS, select_adapter
from photonpilot_worker.physics_gates_v2 import attach_evidence_v2, peak_power, validate_result_v2
from photonpilot_worker.solvers import select
from photonpilot_worker.solvers.l1_fdms import DependencyMissing


class MockLumericalHost:
    """In-memory mock lumapi host for MODE and FDTD native adapter unit testing."""

    mode_data_override: dict[str, dict[str, object]] = {}
    eme_s_override: list | None = None
    fdtd_status_override: dict[str, object] = {}
    fdtd_port_s_override: dict[str, list[complex]] = {}
    fdtd_mode_powers: list[float] | None = None
    calls: list[str] = []

    def __init__(self, hide: bool = True):
        assert hide is True
        self.layout = False
        self.closed = False
        self.current_object = ""
        self.objects: dict[str, dict[str, object]] = {}
        self.values: dict[tuple[str, str], object] = {}
        self.saved_path: str | None = None
        self.loaded_path: str | None = None
        self.eme_analysis: dict[str, object] = {}
        self.calls = []

    def _add(self, kind: str):
        self.calls.append(f"add:{kind}")
        self.current_object = f"_tmp_{kind}_{len(self.objects)}"
        self.objects[self.current_object] = {"type": kind}

    def addrect(self): self._add("rect")
    def addpoly(self): self._add("poly")
    def addring(self): self._add("ring")
    def addstructuregroup(self): self._add("group")
    def addfde(self): self._add("FDE")
    def addeme(self): self._add("EME")
    def addvarfdtd(self): self._add("varFDTD")
    def addfdtd(self): self._add("FDTD")
    def addport(self): self._add("port")
    def addemeport(self): self._add("emeport")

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
        self.saved_path = filename
        Path(filename).write_bytes(b"mock-lumerical-project")
        self.calls.append("save")

    def load(self, filename: str):
        self.loaded_path = filename
        self.calls.append("load")

    def switchtolayout(self):
        self.layout = True
        self.calls.append("switchtolayout")

    def close(self):
        self.closed = True
        self.calls.append("close")

    def findmodes(self):
        self.calls.append("findmodes")
        return 2

    def frequencysweep(self):
        self.calls.append("frequencysweep")

    def run(self):
        self.calls.append("run")

    def setemeanalysis(self, key: str, value: object):
        self.eme_analysis[key] = value
        self.calls.append(f"setemeanalysis:{key}")

    def emepropagate(self):
        self.calls.append("emepropagate")

    def getdata(self, obj: str, prop: str):
        if obj in self.mode_data_override and prop in self.mode_data_override[obj]:
            return self.mode_data_override[obj][prop]
        if obj == "frequencysweep" and prop == "ng":
            return 4.18
        if obj.endswith("mode1"):
            return {
                "neff": 2.445 + 1.2e-5j,
                "overlap": 0.992,
                "ng": 4.21,
                "loss": 120.0,  # dB/m -> 1.2 dB/cm
                "TE polarization fraction": 0.97,
                "effective area": 0.21e-12,
                "boundary_tail_fraction": 2e-5,
                "eigen_residual": 1e-7,
                "bend_loss_db": 0.03,
            }.get(prop)
        if obj.endswith("mode2"):
            return {"neff": 1.72 + 2e-5j, "overlap": 0.04}.get(prop)
        return None

    def getresult(self, obj: str, dataset: str):
        if dataset == "user s matrix":
            if self.eme_s_override is not None:
                return {"S": self.eme_s_override}
            return {"S": [[0.02 + 0j, 0.95 + 0j], [0.95 + 0.05j, 0.02 + 0j]]}
        if dataset == "status":
            base = {"auto_shutoff_level": 4e-6, "elapsed_simulation_time_fs": 350.0, "diverged": False, "log": ""}
            base.update(self.fdtd_status_override)
            return base
        if dataset == "S":
            port = obj.split("::")[-1]
            if port in self.fdtd_port_s_override:
                return {"S": self.fdtd_port_s_override[port]}
            if port == "p1":
                return {"S": [0.03 + 0.01j, 0.02 + 0.01j, 0.03 + 0.0j]}
            if port == "p2":
                return {"S": [0.68 + 0.05j, 0.69 + 0.04j, 0.67 + 0.05j]}
            if port == "p3":
                return {"S": [0.67 - 0.05j, 0.68 - 0.04j, 0.66 - 0.05j]}
            return {"S": [0.01 + 0j, 0.01 + 0j, 0.01 + 0j]}
        if dataset == "expansion for port monitor":
            res = {"neff": 2.44, "overlap": 0.988}
            if self.fdtd_mode_powers is not None:
                res["mode_powers"] = self.fdtd_mode_powers
            else:
                res["mode_powers"] = [0.94, 0.015]
            return res
        if dataset == "neff":
            return 2.43
        return None


def make_pack_spec(
    pack_id: str,
    *,
    engine: str | None = None,
    execution_mode: str = "demo",
    stack_id: str = "soi_220nm",
    builder_id: str | None = None,
    fidelity_tier: str | None = None,
    wl_points: int = 5,
    extra_corners: bool = False,
) -> dict:
    pack = DEVICE_PACKS[pack_id]
    eng = engine or pack.supported_engines[0]
    p0 = pack.parameters[0]
    params = [{
        "name": p0.name,
        "target_object": p0.target_object,
        "property": p0.property,
        "unit": p0.unit,
        "bounds": list(p0.bounds),
    }]
    corners = [{"id": "nominal", "offsets": {}}]
    if extra_corners:
        step = max(1e-3, (p0.bounds[1] - p0.bounds[0]) * 0.01)
        corners.append({"id": "plus", "offsets": {p0.name: step}})
    metric = "neff" if eng == "mode_fde" else "IL_max_db"
    comp = "gte" if eng == "mode_fde" else "lte"
    thr = 1.4 if eng == "mode_fde" else 15.0
    spec = {
        "version": "2.0",
        "template": "universal-lumerical-v2",
        "execution_mode": execution_mode,
        "engine": eng,
        "device_pack": pack_id,
        "project_source": {
            "mode": "parameterized_builder",
            "builder_id": builder_id or pack.builder_ids[0],
            "stack_id": stack_id,
        },
        "wavelength_nm": {"start": 1520.0, "stop": 1580.0, "points": wl_points},
        "parameters": params,
        "candidates": [{"id": "c0", "values": {p0.name: p0.default}}],
        "corners": corners,
        "max_trials": len(corners),
        "goals_v2": [{"id": "primary", "metric": metric, "comparator": comp, "threshold": thr}],
    }
    if fidelity_tier is not None:
        spec["fidelity_tier"] = fidelity_tier
        spec["max_cost_units"] = len(corners) * {"L0_analytic": 1, "L1_fast_physics": 10, "L2_high_fidelity_lumerical": 100}[fidelity_tier]
    return spec


class PassiveEnginesTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def _mock_api(self, host_cls=MockLumericalHost):
        return SimpleNamespace(MODE=host_cls, FDTD=host_cls, DEVICE=host_cls, INTERCONNECT=host_cls)

    def test_registry_covers_all_passive_packs_a_b_c_and_custom(self):
        expected = {
            "strip_waveguide", "rib_waveguide", "waveguide_bend", "waveguide_crossing", "layer_transition",
            "y_branch", "mmi_splitter", "directional_coupler", "adiabatic_coupler", "edge_coupler_ssc",
            "grating_coupler", "bragg_grating", "mzi_interferometer",
            "thermal_phase_shifter", "microring_resonator", "interconnect_circuit", "custom_project",
        }
        self.assertEqual(set(DEVICE_PACKS), expected)
        self.assertEqual(len(PASSIVE_PACK_IDS), 13)
        self.assertEqual(len(list_packs()), 17)
        self.assertEqual(ports_for_pack("mmi_splitter", "mmi_1x2"), ("p1", "p2", "p3"))
        self.assertEqual(ports_for_pack("mmi_splitter", "mmi_2x2"), ("p1", "p2", "p3", "p4"))
        # Approved parameterized builders are registered in runner.ADAPTERS; unmapped custom_project is NOT.
        self.assertIn(("fdtd", "mmi_splitter", "mmi_1x2", "soi_220nm"), ADAPTERS)
        self.assertIn(("heat", "thermal_phase_shifter", "air_trench_shifter", "soi_220nm"), ADAPTERS)
        self.assertIn(("interconnect", "microring_resonator", "add_drop_ring", "soi_220nm"), ADAPTERS)
        self.assertNotIn(("fdtd", "custom_project", None, None), ADAPTERS)

    def test_all_passive_packs_demo_mode_both_stacks_and_passivity(self):
        for pack_id in PASSIVE_PACK_IDS:
            for stack_id in ("soi_220nm", "sin_400nm"):
                with self.subTest(pack=pack_id, stack=stack_id):
                    spec = make_pack_spec(pack_id, execution_mode="demo", stack_id=stack_id, wl_points=7, extra_corners=True)
                    adapter = select(spec)
                    res = adapter.run(spec, work_dir=self.root / f"{pack_id}_{stack_id}")
                    attached = attach_evidence_v2(spec, res)
                    self.assertEqual(attached["provenance"], "analytic-demo")
                    self.assertEqual(attached["validation_status"], "demo_only")
                    self.assertEqual(attached["fidelity_tier"], "L0_analytic")
                    self.assertEqual(attached["estimated_unit_cost"], 1)
                    self.assertEqual(len(attached["candidate_results"]), 2)
                    self.assertEqual(attached["physics_status"], "needs_review")
                    self.assertEqual(attached["evidence_bundle"]["verdict"], "inconclusive")
                    self.assertEqual(attached["candidate_results"][0]["failed_gates"], [])
                    if attached.get("s_matrix"):
                        self.assertLessEqual(peak_power(attached["s_matrix"]), 1.002)
                        sparam_file = self.root / f"{pack_id}_{stack_id}" / "artifacts" / f"{pack_id}.sparam"
                        self.assertTrue(sparam_file.is_file())
                        parsed = parse_sparam(sparam_file.read_text(encoding="utf-8"))
                        self.assertTrue(parsed["passive"])

    def test_all_passive_builders_soi_and_sin(self):
        for pack_id in PASSIVE_PACK_IDS:
            pack = DEVICE_PACKS[pack_id]
            for stack_id in ("soi_220nm", "sin_400nm"):
                spec = make_pack_spec(pack_id, execution_mode="lumerical", stack_id=stack_id)
                host = MockLumericalHost(hide=True)
                path = build_passive_project(host, spec, self.root / f"build_{pack_id}_{stack_id}")
                self.assertTrue(path.is_file())
                expected_ext = ".fsp" if spec["engine"] == "fdtd" else ".lms"
                self.assertEqual(path.suffix, expected_ext)
                self.assertIn("substrate_clad", host.objects)
                # Verify first declared parameter object was constructed cleanly.
                self.assertIn(pack.parameters[0].target_object, host.objects)

    def test_mode_fde_native_and_demo_metrics_hybridization_and_tail(self):
        spec = make_pack_spec("strip_waveguide", engine="mode_fde", execution_mode="lumerical", wl_points=3)
        spec["goals_v2"] = [
            {"id": "g_neff", "metric": "neff", "comparator": "gte", "threshold": 2.0},
            {"id": "g_ng", "metric": "ng", "comparator": "gte", "threshold": 3.0},
            {"id": "g_te", "metric": "te_fraction", "comparator": "gte", "threshold": 0.5},
            {"id": "g_loss", "metric": "loss_db_cm", "comparator": "lte", "threshold": 5.0},
            {"id": "g_area", "metric": "mode_area_um2", "comparator": "lte", "threshold": 2.0},
        ]
        # Force hybridization + boundary tail warning on mock host
        HybHost = type("HybHost", (MockLumericalHost,), {
            "mode_data_override": {
                "FDE::data::mode1": {
                    "TE polarization fraction": 0.52,
                    "boundary_tail_fraction": 0.004,
                }
            }
        })
        adapter = ModeFDESolverAdapter(spec, api=self._mock_api(HybHost))
        res = adapter.run(spec, work_dir=self.root / "fde_native")
        attached = attach_evidence_v2(spec, res)
        self.assertEqual(attached["provenance"], "lumerical")
        self.assertEqual(attached["validation_status"], "needs_review")
        self.assertEqual(attached["estimated_unit_cost"], 100)
        m = attached["candidate_results"][0]["metrics_map"]
        self.assertAlmostEqual(m["neff_real"], 2.445, places=3)
        self.assertGreater(m["neff_imag"], 0.0)
        self.assertAlmostEqual(m["ng"], 4.18, places=2)
        self.assertGreater(m["hybridization_index"], 0.9)
        self.assertGreater(m["boundary_tail_fraction"], 1e-3)
        self.assertTrue(any("hybridization" in d.lower() for d in attached.get("diagnosis", [])))
        self.assertTrue(any("boundary" in d.lower() for d in attached.get("diagnosis", [])))

    def test_mode_eme_native_uses_emepropagate_and_emits_sparam(self):
        seen_hosts: list[MockLumericalHost] = []

        class RecordingHost(MockLumericalHost):
            def __init__(self, hide=True):
                super().__init__(hide=hide)
                seen_hosts.append(self)

        spec = make_pack_spec("layer_transition", engine="mode_eme", execution_mode="lumerical", wl_points=3)
        spec["solver_settings"] = {"num_modes": 16}
        adapter = ModeEMESolverAdapter(spec, api=self._mock_api(RecordingHost))
        res = adapter.run(spec, work_dir=self.root / "eme_native")
        attached = attach_evidence_v2(spec, res)
        self.assertEqual(attached["provenance"], "lumerical")
        self.assertEqual(attached["validation_status"], "needs_review")
        self.assertEqual(len(attached["s_matrix"]), 3)
        self.assertTrue(any("emepropagate" in h.calls for h in seen_hosts))
        self.assertIn("eme_energy_deficit", attached["candidate_results"][0]["loss_breakdown"])
        self.assertTrue((self.root / "eme_native" / "artifacts" / "layer_transition.sparam").is_file())

    def test_mode_varfdtd_native_slab_tags_and_shutoff_truncation(self):
        TruncHost = type("TruncHost", (MockLumericalHost,), {
            "fdtd_status_override": {
                "auto_shutoff_level": 2e-2,
                "elapsed_simulation_time_fs": 1000.0,
                "log": "Auto Shutoff: 2e-2\n100%",
            }
        })
        spec = make_pack_spec("y_branch", engine="mode_varfdtd", execution_mode="lumerical", wl_points=3)
        spec["solver_settings"] = {"simulation_time_fs": 1000.0, "auto_shutoff_min": 1e-5}
        adapter = ModeVarFDTDSolverAdapter(spec, api=self._mock_api(TruncHost))
        res = adapter.run(spec, work_dir=self.root / "varfdtd_native")
        attached = attach_evidence_v2(spec, res)
        self.assertTrue(any("slab" in a.lower() for a in attached["model_assumptions"]))
        # High shutoff residual (2e-2 > 1e-3) must fail solver_convergence gate!
        self.assertEqual(attached["physics_status"], "physically_invalid")
        self.assertEqual(attached["evidence_bundle"]["verdict"], "rejected")
        self.assertEqual(attached["candidate_results"][0]["failed_gates"], ["solver_convergence"])
        self.assertTrue(any("auto shutoff truncated" in d.lower() for d in attached.get("diagnosis", [])))

    def test_fdtd_native_loss_budget_and_sparam_export(self):
        spec = make_pack_spec("mmi_splitter", engine="fdtd", execution_mode="lumerical", builder_id="mmi_1x2", wl_points=3)
        spec["goals_v2"] = [
            {"id": "il", "metric": "IL_max_db", "comparator": "lte", "threshold": 4.0},
            {"id": "imb", "metric": "imbalance_max_db", "comparator": "lte", "threshold": 1.0},
            {"id": "rl", "metric": "return_loss_min_db", "comparator": "gte", "threshold": 20.0},
            {"id": "bw1", "metric": "bandwidth_1db_nm", "comparator": "gte", "threshold": 10.0},
        ]
        adapter = FDTDSolverAdapter(spec, api=self._mock_api())
        res = adapter.run(spec, work_dir=self.root / "fdtd_native")
        attached = attach_evidence_v2(spec, res)
        self.assertEqual(attached["provenance"], "lumerical")
        self.assertEqual(attached["validation_status"], "needs_review")
        lb = attached["candidate_results"][0]["loss_breakdown"]
        for key in ("transmission_te0", "higher_order_leakage", "reflection", "radiation_loss"):
            self.assertIn(key, lb)
            self.assertGreaterEqual(lb[key], 0.0)
        self.assertAlmostEqual(sum(lb.values()), 1.0, places=3)
        sparam_path = self.root / "fdtd_native" / "artifacts" / "mmi_splitter.sparam"
        self.assertTrue(sparam_path.is_file())
        parsed = parse_sparam(sparam_path.read_text(encoding="utf-8"))
        self.assertTrue(parsed["passive"])
        self.assertEqual(parsed["metadata"]["provenance"], "lumerical")
        self.assertEqual(parsed["metadata"]["ports"], "p1,p2,p3")
        self.assertEqual(len(parsed["blocks"]), 3)

    def test_custom_project_native_passthrough_requires_mapping_and_runs_with_mapping(self):
        source = self.root / "uploaded.fsp"
        source.write_bytes(b"user-uploaded-fdtd")
        spec = {
            "version": "2.0",
            "template": "universal-lumerical-v2",
            "execution_mode": "lumerical",
            "engine": "fdtd",
            "device_pack": "custom_project",
            "source_asset_id": "asset_custom_1",
            "project_source": {"mode": "uploaded_asset", "asset_id": "asset_custom_1"},
            "wavelength_nm": {"start": 1530.0, "stop": 1570.0, "points": 3},
            "parameters": [{"name": "w", "target_object": "user_core", "property": "y span", "unit": "nm"}],
            "candidates": [{"id": "c1", "values": {"w": 500.0}}],
            "corners": [{"id": "nominal", "offsets": {}}],
            "max_trials": 1,
            "port_mappings": [
                {"port_id": "p1", "monitor_object": "FDTD::ports::p1", "result_dataset": "S", "mode_index": 1},
                {"port_id": "p2", "monitor_object": "FDTD::ports::p2", "result_dataset": "S", "mode_index": 1},
            ],
            "goals_v2": [{"id": "il", "metric": "IL_max_db", "comparator": "lte", "threshold": 5.0}],
        }
        # Without mapping file or approved dict, native custom_project must refuse.
        with patch.dict(os.environ, {"LUMERICAL_MAPPING_FILE": ""}):
            with self.assertRaises(ValueError):
                FDTDSolverAdapter(spec, api=self._mock_api()).run(spec, source=source, work_dir=self.root / "custom_fail")
        # With explicit LUMERICAL_MAPPING_FILE, native passthrough executes cleanly.
        mapping_file = self.root / "mapping.json"
        mapping_file.write_text(json.dumps({"approved_parameters": {"w": ["user_core", "y span", "nm"]}}), encoding="utf-8")
        with patch.dict(os.environ, {"LUMERICAL_MAPPING_FILE": str(mapping_file)}):
            res = FDTDSolverAdapter(spec, api=self._mock_api()).run(spec, source=source, work_dir=self.root / "custom_ok")
        attached = attach_evidence_v2(spec, res)
        self.assertEqual(attached["provenance"], "lumerical")
        self.assertEqual(len(attached["s_matrix"]), 3)

    def test_sparam_rejects_non_passive_and_verifies_ascending_frequency(self):
        bad_s = [{
            "candidate_id": "c0", "corner_id": "nominal", "wavelength_nm": 1550.0,
            "port_in": "p1", "outputs": {"p1": [0.8, 0.0], "p2": [0.8, 0.0]},
        }]
        with self.assertRaisesRegex(ValueError, "Non-passive"):
            write_sparam(self.root / "bad.sparam", bad_s, ports=["p1", "p2"])

        good_s = [
            {"candidate_id": "c0", "corner_id": "nominal", "wavelength_nm": 1500.0, "port_in": "p1", "outputs": {"p1": [0.1, 0.0], "p2": [0.9, 0.1]}},
            {"candidate_id": "c0", "corner_id": "nominal", "wavelength_nm": 1600.0, "port_in": "p1", "outputs": {"p1": [0.1, 0.0], "p2": [0.88, -0.1]}},
        ]
        info = write_sparam(self.root / "good.sparam", good_s, ports=["p1", "p2"])
        parsed = parse_sparam(Path(info["path"]).read_text(encoding="utf-8"))
        self.assertTrue(parsed["passive"])
        freqs = [r[0] for r in parsed["blocks"][0]["rows"]]
        self.assertLess(freqs[0], freqs[1])  # 1600 nm -> lower freq, 1500 nm -> higher freq

    def test_l1_open_numerical_never_silently_downgrades_to_l0(self):
        spec = make_pack_spec("strip_waveguide", engine="mode_fde", execution_mode="demo", fidelity_tier="L1_fast_physics", wl_points=3)
        adapter = select(spec)
        self.assertEqual(adapter.fidelity_tier, "L1_fast_physics")
        self.assertEqual(adapter.estimated_unit_cost, 10)
        try:
            res = adapter.run(spec, work_dir=self.root / "l1_fde")
            attached = attach_evidence_v2(spec, res)
            self.assertEqual(attached["provenance"], "open-numerical")
            self.assertEqual(attached["validation_status"], "needs_review")
        except DependencyMissing:
            # Default Python without SciPy must fail explicitly, never fabricate analytic-demo!
            pass

    def test_unsupported_engine_and_tier_mismatch_refused(self):
        bad_engine = make_pack_spec("strip_waveguide", engine="mode_fde")
        bad_engine["engine"] = "heat"
        with self.assertRaises(ValueError):
            select(bad_engine)
        bad_tier = make_pack_spec("strip_waveguide", engine="mode_fde", execution_mode="demo")
        bad_tier["fidelity_tier"] = "L2_high_fidelity_lumerical"
        with self.assertRaises(ValueError):
            select(bad_tier)
        # runner.select_adapter still accepts approved native builder specs
        native_spec = make_pack_spec("mmi_splitter", engine="fdtd", execution_mode="lumerical", builder_id="mmi_1x2")
        self.assertIsNotNone(select_adapter(native_spec))

    def test_execute_subprocess_end_to_end_v2_demo(self):
        spec = make_pack_spec("bragg_grating", engine="mode_eme", execution_mode="demo", wl_points=11)
        spec["goals_v2"] = [
            {"id": "er", "metric": "ER_min_db", "comparator": "gte", "threshold": 1.0},
            {"id": "bw", "metric": "bandwidth_3db_nm", "comparator": "gte", "threshold": 0.0},
            {"id": "err", "metric": "center_wavelength_error_nm", "comparator": "lte", "threshold": 100.0},
        ]
        job_file = self.root / "job.json"
        res_file = self.root / "result.json"
        work_dir = self.root / "exec_work"
        work_dir.mkdir()
        job_file.write_text(json.dumps({
            "id": "run_v2_sub",
            "execution_mode": "demo",
            "budget": {"max_trials": 4, "timeout_seconds": 60, "max_cost_units": 10},
            "spec": spec,
        }), encoding="utf-8")
        env = dict(os.environ)
        env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1] / "src")
        proc = subprocess.run(
            [sys.executable, "-m", "photonpilot_worker.execute", "--job-file", str(job_file), "--result-file", str(res_file), "--work-dir", str(work_dir)],
            capture_output=True, text=True, env=env, timeout=30,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr + proc.stdout)
        payload = json.loads(res_file.read_text(encoding="utf-8"))
        result = payload["result"]
        validate_result_v2(result, spec)
        self.assertEqual(result["evidence_bundle"]["rubric_version"], "universal-gates-v2")
        self.assertEqual(len(result["evidence_bundle"]["gates"]), 5)
        self.assertTrue((work_dir / "artifacts" / "bragg_grating.sparam").is_file())

    def test_diagnostic_playbooks_trigger_on_bad_metrics(self):
        notes = diagnose_metrics("mmi_splitter", {"IL_max_db": 4.2, "imbalance_max_db": 0.9, "bandwidth_1db_nm": 15.0})
        self.assertEqual(len(notes), 3)
        bend_notes = diagnose_metrics("waveguide_bend", {"bend_loss_db": 0.45})
        self.assertTrue(any("euler_fraction" in n for n in bend_notes))

    def test_all_v2_goal_metrics_and_variants(self):
        # Verify MZI fixed-nominal corner sensitivity, Euler vs Arc bend loss, uniform vs apodized GC, 1x2 vs 2x2 MMI
        mzi = make_pack_spec("mzi_interferometer", engine="fdtd", wl_points=11, extra_corners=True)
        mzi["goals_v2"] = [
            {"id": "il", "metric": "IL_max_db", "comparator": "lte", "threshold": 5.0},
            {"id": "er", "metric": "ER_min_db", "comparator": "gte", "threshold": -50.0},
            {"id": "xt", "metric": "crosstalk_max_db", "comparator": "lte", "threshold": 0.0},
            {"id": "rl", "metric": "return_loss_min_db", "comparator": "gte", "threshold": 10.0},
            {"id": "bw1", "metric": "bandwidth_1db_nm", "comparator": "gte", "threshold": 0.0},
            {"id": "bw3", "metric": "bandwidth_3db_nm", "comparator": "gte", "threshold": 0.0},
            {"id": "cwl", "metric": "center_wavelength_error_nm", "comparator": "lte", "threshold": 100.0},
            {"id": "imb", "metric": "imbalance_max_db", "comparator": "lte", "threshold": 100.0},
        ]
        mzi_res = attach_evidence_v2(mzi, select(mzi).run(mzi))
        nom = next(r for r in mzi_res["candidate_results"] if r["corner_id"] == "nominal")
        plus = next(r for r in mzi_res["candidate_results"] if r["corner_id"] == "plus")
        self.assertAlmostEqual(nom["metrics_map"]["ER_change_max_db"], 0.0, places=9)
        self.assertGreater(plus["metrics_map"]["ER_change_max_db"], 0.0)

        arc = make_pack_spec("waveguide_bend", engine="mode_fde", builder_id="bend_arc", wl_points=3)
        euler = make_pack_spec("waveguide_bend", engine="mode_fde", builder_id="bend_euler", wl_points=3)
        arc["candidates"][0]["values"]["radius"] = 5.0
        euler["candidates"][0]["values"]["radius"] = 5.0
        arc_res = select(arc).run(arc)
        euler_res = select(euler).run(euler)
        self.assertLess(
            euler_res["candidate_results"][0]["metrics_map"]["bend_loss_db"],
            arc_res["candidate_results"][0]["metrics_map"]["bend_loss_db"],
        )

        gc_u = make_pack_spec("grating_coupler", engine="fdtd", builder_id="gc_uniform", wl_points=11)
        gc_a = make_pack_spec("grating_coupler", engine="fdtd", builder_id="gc_apodized", wl_points=11)
        ru = select(gc_u).run(gc_u)["candidate_results"][0]["metrics_map"]
        ra = select(gc_a).run(gc_a)["candidate_results"][0]["metrics_map"]
        self.assertGreater(ra["return_loss_min_db"], ru["return_loss_min_db"])
        self.assertLess(ra["IL_max_db"], ru["IL_max_db"])

        mmi2 = make_pack_spec("mmi_splitter", engine="mode_eme", builder_id="mmi_2x2", wl_points=5)
        r2 = attach_evidence_v2(mmi2, select(mmi2).run(mmi2))
        self.assertEqual(set(r2["s_matrix"][0]["outputs"]), {"p1", "p2", "p3", "p4"})


if __name__ == "__main__":
    unittest.main()
