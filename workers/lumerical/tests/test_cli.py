import json,subprocess,sys,tempfile,unittest
from pathlib import Path
from photonpilot_worker import demo
from test_science import spec

def call(module,*args,stdin=None):
    return subprocess.run([sys.executable,"-m",module,*map(str,args)],input=stdin,capture_output=True,text=True,check=False,timeout=30)

class CliTest(unittest.TestCase):
    def test_offline_entry_points(self):
        with tempfile.TemporaryDirectory() as path:
            d=Path(path);s=spec()
            (d/"spec.json").write_text(json.dumps(s));(d/"input.json").write_text(json.dumps({"spec":s,"result":demo.simulate(s,delay=0)}))
            (d/"history.json").write_text("[]")
            for args,key,value in ((["preflight","--spec",d/"spec.json"],"launches_solver",False),(["gate","--result",d/"input.json","--output",d/"checked.json"],"physics_status","screened"),(["optimize","--history",d/"history.json","--budget",3],"strategy","latin_hypercube"),(["bench","--suite","mini","--out-dir",d/"bench"],"suite","mini")):
                p=call("photonpilot_worker.cli",*args)
                self.assertEqual(p.returncode,0,p.stderr or p.stdout)
                self.assertEqual(json.loads(p.stdout)[key],value)
            self.assertTrue((d/"checked.json").is_file())
            self.assertEqual(call("photonpilot_worker.cli","gate","--result",d/"input.json","--output",d/"checked.json").returncode,2)


    def test_mapping_path_escape(self):
        with tempfile.TemporaryDirectory() as path:
            d=Path(path);s=spec();(d/"spec.json").write_text(json.dumps(s))
            for invalid in ("../elsewhere.fsp",str((d/"x.fsp").resolve())):
                (d/"mapping.json").write_text(json.dumps({"source":invalid}))
                r=call("photonpilot_worker.cli","preflight","--spec",d/"spec.json","--mapping",d/"mapping.json")
                self.assertEqual(r.returncode,2);self.assertIn("escapes",json.loads(r.stdout)["error"])
