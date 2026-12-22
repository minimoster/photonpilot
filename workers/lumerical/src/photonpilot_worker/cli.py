"""Deterministic offline PhotonPilot entry points."""
from __future__ import annotations
import argparse
from dataclasses import asdict
import json
from pathlib import Path
from .optimizer import suggest
from .physics_gates import attach_evidence
from .science import validate_spec
from .solvers import select
from .solvers.l0_compact import evaluate_compact

MAX_FILE=32<<20

def no_constant(name):
    raise ValueError("invalid nonfinite JSON number")

def read_json(path):
    with Path(path).open("rb") as fp:
        data=fp.read(MAX_FILE+1)
    if len(data)>MAX_FILE:raise ValueError("JSON input exceeds 32 MiB")
    return json.loads(data.decode("utf-8-sig"),parse_constant=no_constant)

def preflight(spec, mapping=None, source=None, output=None):
    validate_spec(spec)
    adapter=select(spec)
    if spec["execution_mode"]=="demo":
        if mapping is not None or source is not None:raise ValueError("L0 does not take a native project or mapping")
        return {"status":"pass","fidelity_tier":adapter.fidelity_tier,"estimated_unit_cost":adapter.estimated_unit_cost,"launches_solver":False}
    return {**asdict(adapter.preflight(spec,source,mapping,output)), "launches_solver":False}

def gate_result(payload):
    if not isinstance(payload,dict) or set(payload)!={"spec","result"}:raise ValueError("gate expects exactly spec and result")
    spec,result=payload["spec"],payload["result"]
    validate_spec(spec)
    if not isinstance(result,dict) or len(result.get("spectra",[]))>96 or len(result.get("heldout_spectra",[]))>64 or len(result.get("metrics",[]))>32:
        raise ValueError("invalid result shape or sample budget")
    expected="lumerical" if spec["execution_mode"]=="lumerical" else "analytic-demo"
    if result.get("provenance")!=expected and not (spec.get("fidelity_tier")=="L0_analytic" and result.get("provenance")=="compact-physics-l0"):
        raise ValueError("result provenance/mode mismatch")
    return attach_evidence(spec,result)

def execute_bench(suite,out_dir=None):
    # M5 supplies the suite runner; M4's isolated command has a labeled preview.
    spec=dict(version="1.0",template="mzi-width-sweep",wavelength_nm={"start":1500,"stop":1600,"points":11},widths_um=[1.95],arm_length_um=200,width_error_nm=2,input_mode="TE0",metric="output_contrast",drive_policy="fixed_nominal",goals={"nominal_er_db":30,"max_delta_er_db":5,"max_il_db":1},max_trials=3,execution_mode="demo",fidelity_tier="L0_analytic",max_cost_units=3)
    checked=attach_evidence(spec,evaluate_compact(spec))
    return {"suite":suite,"status":"scaffold_only","provenance":checked["provenance"],"smoke_passed":checked["evidence_bundle"]["verdict"]=="supported"}

def write_new(path,text):
    with Path(path).open("x",encoding="utf-8",newline="\n") as f:f.write(text+"\n")

def main(argv=None):
    parser=argparse.ArgumentParser(prog="photonpilot-cli")
    sub=parser.add_subparsers(dest="command",required=True)
    p=sub.add_parser("preflight");p.add_argument("--spec",required=True);p.add_argument("--mapping");p.add_argument("--source");p.add_argument("--output-dir")
    p=sub.add_parser("gate");p.add_argument("--result",required=True);p.add_argument("--output")
    p=sub.add_parser("optimize");p.add_argument("--history",required=True);p.add_argument("--budget",type=int,required=True);p.add_argument("--seed",type=int,default=42)
    p=sub.add_parser("bench");p.add_argument("--suite",required=True,choices=["mini"]);p.add_argument("--out-dir")
    a=parser.parse_args(argv)
    try:
        if a.command=="preflight":
            spec_path=Path(a.spec)
            spec=read_json(spec_path)
            m=read_json(a.mapping) if a.mapping else None
            source=a.source
            if source is None and isinstance(m,dict) and "source" in m:source=Path(a.mapping).parent/m["source"]
            out=a.output_dir or spec_path.parent
            outdata=preflight(spec,m,source,out)
        elif a.command=="gate":outdata=gate_result(read_json(a.result))
        elif a.command=="optimize":
            history=read_json(a.history)
            outdata=suggest(history,a.budget,seed=a.seed)
        else:outdata=execute_bench(a.suite,a.out_dir)
        blob=json.dumps(outdata,allow_nan=False,ensure_ascii=True,separators=(",",":"))
        if a.command=="gate" and a.output:write_new(a.output,blob)
        print(blob)
        return 0
    except (OSError,TypeError,ValueError,KeyError,OverflowError,AttributeError) as e:
        print(json.dumps({"status":"error","error":str(e)[:300]},ensure_ascii=True))
        return 2

if __name__=="__main__": raise SystemExit(main())

