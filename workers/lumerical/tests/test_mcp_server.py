import json,os,subprocess,sys,tempfile,unittest
from photonpilot_worker.mcp_server import SCHEMAS
from test_science import spec

class McpTest(unittest.TestCase):
    def test_real_stdio_protocol_and_rejections(self):
        s=spec();s.update(max_trials=3,widths_um=[1.95],width_error_nm=2,fidelity_tier="L0_analytic",max_cost_units=3)
        native=dict(s,execution_mode="lumerical",fidelity_tier="L2_high_fidelity_lumerical",max_cost_units=300)
        def r(id,method,params=None):
            return dict(jsonrpc="2.0",id=id,method=method,params=params or {})
        def tool(id,name,args):
            return r(id,"tools/call",dict(name=name,arguments=args))
        rows=[
            r(1,"initialize",{"protocolVersion":"2025-06-18","clientInfo":{"name":"fixture","version":"1"},"capabilities":{}}),
            {"jsonrpc":"2.0","method":"notifications/initialized"},r(2,"tools/list"),
            tool(3,"read_simulation_contract",{}),tool(4,"run_compact_eval",{"spec":s}),
            tool(5,"preflight_check",{"spec":native,"source":"../unauthorized.fsp","mapping":{}}),
            tool(6,"suggest_next_candidates",{"history":[],"budget":9999}),tool(7,"shell",{"cmd":"echo harmless"}),
            tool(8,"read_simulation_contract",{"unexpected":"anything"}),tool(9,"read_simulation_contract",None),tool(10,"read_simulation_contract",[]),
        ]
        with tempfile.TemporaryDirectory() as d:
            env=dict(os.environ);env["API_TOKEN"]="secret-fixture-7811"
            p=subprocess.run([sys.executable,"-m","photonpilot_worker.mcp_server","--project-root",d],input="".join(json.dumps(x)+"\n" for x in rows),capture_output=True,text=True,env=env,timeout=20)
        self.assertEqual(p.returncode,0,p.stderr)
        frames={x["id"]:x for x in map(json.loads,p.stdout.splitlines())};out={i:x["result"] for i,x in frames.items() if "result" in x}
        self.assertFalse(out[9]["isError"]);self.assertEqual(frames[10]["error"]["code"],-32602)
        self.assertEqual(out[1]["protocolVersion"],"2025-06-18")
        self.assertEqual({x["name"] for x in out[2]["tools"]},set(SCHEMAS))
        self.assertFalse(out[3]["isError"]);self.assertFalse(out[4]["isError"])
        self.assertIn("compact-physics-l0",out[4]["content"][0]["text"])
        self.assertTrue(all(out[i]["isError"] for i in (5,6,7,8)))
        self.assertNotIn("secret-fixture-7811",p.stdout+p.stderr)


    def test_read_only_preflight(self):
        from pathlib import Path
        from unittest.mock import patch
        from photonpilot_worker.mcp_server import dispatch
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();(root/"x.lms").write_text("fixture")
            s=spec();s.update(fidelity_tier="L1_fast_physics",execution_mode="lumerical",max_cost_units=120)
            m={"product":"FDE","upper_arm":"a","lower_arm":"b","width_property":"width","length_property":"length","solver_object":"fde","monitor":"mode","result":"neff"}
            with patch("os.access",return_value=False):
                out=dispatch("preflight_check",{"spec":s,"source":"x.lms","mapping":m},root)
            self.assertEqual(out["status"],"not_run")
