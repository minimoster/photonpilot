import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from photonpilot_worker.engines.introspect import introspect
from photonpilot_worker.engines.runner import run_trials, select_adapter
from photonpilot_worker.engines.session import HOSTS, probe_capabilities
from photonpilot_worker.engines.telemetry import telemetry
from photonpilot_worker.worker import Client


class Host:
    broken = False

    def __init__(self, hide):
        assert hide
        self.layout = self.closed = False
        self.values = {}

    def load(self, filename):
        self.filename = filename

    def close(self):
        self.closed = True

    def switchtolayout(self):
        self.layout = True

    def selectall(self):
        pass

    def getnumber(self):
        return 1

    def get(self, prop, index):
        return {"name": "region", "type": "FDTD"}[prop]

    def getresult(self, name):
        return "T_forward\nC:/private"

    def getnamed(self, name, prop=None):
        if not prop:
            return "mesh accuracy\npassword"
        return 0 if self.broken else self.values.get((name, prop), 3)

    def setnamed(self, name, prop, value):
        assert self.layout
        self.values[name, prop] = value


class Engines(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.api = SimpleNamespace(**dict.fromkeys(HOSTS.values(), Host))
        self.path = self.root / "test.fsp"
        self.path.write_bytes(b"native")
        self.spec = dict(version="2.0", engine="fdtd", template="universal-lumerical-v2",
                         project_source={"mode": "uploaded_asset", "asset_id": "a"}, source_asset_id="a", execution_mode="lumerical",
                         device_pack="custom_project", max_trials=2,
                         parameters=[dict(name="w", target_object="core", property="x span", unit="nm")],
                         candidates=[dict(id="../a", values={"w": 500})],
                         corners=[dict(id="nominal", offsets={}), dict(id="wide", offsets={"w": 2})],
                         solver_settings={"simulation_time_fs": 100})
        self.kw = dict(api=self.api, approved={"w": ("core", "x span", "nm")}, region="region")

    def batch(self, solve, **kw):
        return run_trials(self.spec, self.path, self.root, solve=solve, **self.kw, **kw)

    def test_probe_manifest(self):
        self.assertEqual(len(probe_capabilities(self.api)["engines"]), 6)
        for suffix in HOSTS:
            path = self.root / ("native" + suffix)
            path.touch()
            obj = introspect(path, self.api)["objects"][-1]
            self.assertEqual(obj["results"], ["T_forward"])
            self.assertEqual(obj["settings"], {"mesh accuracy": 3})
            self.assertNotIn("password", str(obj))

    def test_v261_metadata(self):
        class NativeHost(Host):
            def get(self, prop, index):
                if self.filename.endswith(".icp"):
                    return {"name": "ONA_1", "type": "Optical Network Analyzer"}[prop]
                return {"name": "HEAT", "type": "Solver"}[prop]

            def getnamed(self, name, prop=None):
                values = {"HEAT": {"solver mode": "steady state", "solver physics": "thermal only"},
                          "ONA_1": {"analysis type": "scattering data"}}.get(name, {})
                return "\n".join(values) if prop is None else values[prop]

        api = SimpleNamespace(DEVICE=NativeHost, INTERCONNECT=NativeHost)
        for suffix, engine, key in [(".ldev", "heat", "solver mode"),
                                    (".icp", "interconnect", "analysis type")]:
            path = self.root / ("native" + suffix)
            path.touch()
            obj = introspect(path, api)["objects"][-1]
            self.assertEqual(obj["engine_hint"], engine)
            self.assertIn(key, obj["settings"])
            if engine == "heat":
                self.assertEqual(obj["settings"]["solver physics"], "thermal only")

    def test_resume(self):
        solve = Mock(side_effect=[1, RuntimeError(), 2])
        with self.assertRaises(RuntimeError):
            self.batch(solve)
        self.assertTrue(solve.call_args.args[0].closed)
        self.assertEqual(len(list(self.root.glob("checkpoints/*.json"))), 1)
        self.assertEqual(self.batch(solve), [1, 2])
        app = solve.call_args.args[0]
        self.assertAlmostEqual(app.values["core", "x span"] * 1e9, 502)
        self.assertAlmostEqual(app.values["region", "simulation time"] * 1e15, 100)
        self.spec["candidates"][0]["values"]["w"] = 510
        self.assertEqual(self.batch(lambda *_: 3), [3, 3])

    def test_refusal(self):
        with self.assertRaises(ValueError):
            select_adapter(self.spec)
        with self.assertRaises(InterruptedError):
            self.batch(None, cancelled=lambda: True)
        self.api.FDTD = type("Broken", (Host,), {"broken": True})
        with self.assertRaisesRegex(ValueError, "readback"):
            self.batch(None)

    def test_telemetry(self):
        result = telemetry("auto shutoff level: 1e-2\n100%", auto_shutoff_min=1e-5,
                           passive_power=[0.5, 1], mode_powers=[9, 1])
        self.assertTrue(result["truncated"])
        self.assertAlmostEqual(result["ripple_db"], 3.0103, places=4)
        self.assertEqual(result["higher_order_fraction"], .1)
        self.assertFalse(telemetry("auto_shutoff_level=1e-7", auto_shutoff_min=1e-5)["truncated"])
        self.assertEqual(telemetry(), {})

    def test_upload(self):
        client = Client("http://localhost", "test")
        path = self.root / "out.mat"
        path.write_bytes(b"map")
        asset = dict(id="a", run_id="r", sha256=hashlib.sha256(b"map").hexdigest())
        client.opener.open = Mock(return_value=io.BytesIO(json.dumps(asset).encode()))
        ref = client.upload_artifact("r", "w", "lease", path)
        self.assertEqual(ref["role"], "temperature_map")
        req = client.opener.open.call_args.args[0]
        self.assertEqual(req.get_header("X-lease-token"), "lease")
        self.assertIn(b'name="file"', req.data)
