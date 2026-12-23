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

def preflight(spec, mapping=None, source=None, output=None, *, require_writable=True):
    validate_spec(spec)
    adapter=select(spec)
    if spec["execution_mode"]=="demo":
        if mapping is not None or source is not None:raise ValueError("L0 does not take a native project or mapping")
        if spec.get("fidelity_tier")=="L1_fast_physics":
            from .solvers.l1_fdms import deps,DependencyMissing
            try:deps()
            except DependencyMissing:return {"status":"dependency_missing","launches_solver":False,"fidelity_tier":adapter.fidelity_tier}
        return {"status":"pass","fidelity_tier":adapter.fidelity_tier,"estimated_unit_cost":adapter.estimated_unit_cost,"launches_solver":False}
    return {**asdict(adapter.preflight(spec,source,mapping,output,require_writable=require_writable)), "launches_solver":False}

def gate_result(payload):
    if not isinstance(payload,dict) or set(payload)!={"spec","result"}:raise ValueError("gate expects exactly spec and result")
    spec,result=payload["spec"],payload["result"]
    validate_spec(spec)
    if not isinstance(result,dict) or len(result.get("spectra",[]))>96 or len(result.get("heldout_spectra",[]))>64 or len(result.get("metrics",[]))>32:
        raise ValueError("invalid result shape or sample budget")
    expected="lumerical" if spec["execution_mode"]=="lumerical" else "analytic-demo"
    if result.get("provenance")!=expected and not (spec.get("fidelity_tier")=="L0_analytic" and result.get("provenance")=="compact-physics-l0") and not (spec.get("fidelity_tier")=="L1_fast_physics" and spec["execution_mode"]=="demo" and result.get("provenance")=="l1-fdms-tmm"):
        raise ValueError("result provenance/mode mismatch")
    return attach_evidence(spec,result)

def execute_bench(suite,out_dir=None):
    import sys
    checkout=Path(__file__).resolve().parents[4]
    package=checkout/"benchmarks"/"photonbench_mini"
    if not (package/"runner.py").is_file():raise ValueError("Run the packaged benchmark from an editable PhotonPilot checkout")
    sys.path.insert(0,str(checkout))
    try:
        if suite=="v2":
            from benchmarks.photonbench_mini.v2 import run
            report=run()
            if out_dir:
                write_new(Path(out_dir)/"photonbench-v2.json",json.dumps(report,allow_nan=False))
            return report
        from benchmarks.photonbench_mini.runner import build_report
        from benchmarks.photonbench_mini.report import write_reports
        report=build_report()
        write_reports(report,out_dir or package/"results")
        return report
    finally:
        sys.path.pop(0)


def write_new(path,text):
    with Path(path).open("x",encoding="utf-8",newline="\n") as f:f.write(text+"\n")

def main(argv=None):
    parser=argparse.ArgumentParser(prog="photonpilot-cli")
    sub=parser.add_subparsers(dest="command",required=True)
    p=sub.add_parser("preflight");p.add_argument("--spec",required=True);p.add_argument("--mapping");p.add_argument("--source");p.add_argument("--output-dir")
    p=sub.add_parser("gate");p.add_argument("--result",required=True);p.add_argument("--output")
    p=sub.add_parser("optimize");p.add_argument("--history",required=True);p.add_argument("--budget",type=int,required=True);p.add_argument("--seed",type=int,default=42)
    p=sub.add_parser("bench");p.add_argument("--suite",required=True,choices=["mini","v2"]);p.add_argument("--out-dir")
    p = sub.add_parser("introspect")
    p.add_argument("--source", required=True)
    p.add_argument("--output", default="project_manifest.json")
    commands = ("list_device_packs","suggest_v2_candidates","evaluate_v2_gates")
    for command in commands:
        sub.add_parser(command)
    a=parser.parse_args(argv)
    try:
        if a.command in commands:
            import sys
            from .mcp_server import dispatch, MAX_LINE
            raw = b"{}" if a.command=="list_device_packs" else sys.stdin.buffer.read(MAX_LINE+1)
            if len(raw)>MAX_LINE:
                raise ValueError("input exceeds 1 MiB")
            outdata = dispatch(a.command,json.loads(raw,parse_constant=no_constant),None)
        elif a.command == "introspect":
            from .engines.session import isolated
            import subprocess
            try:
                outdata = isolated("introspect", str(Path(a.source).resolve()), 60)
            except subprocess.TimeoutExpired:
                outdata = {"status": "timeout"}
            if outdata["status"] != "ok":
                print(json.dumps(outdata))
                return 2
            write_new(a.output, json.dumps(outdata, allow_nan=False))
        elif a.command=="preflight":
            spec_path=Path(a.spec)
            spec=read_json(spec_path)
            m=read_json(a.mapping) if a.mapping else None
            source=a.source
            if isinstance(m,dict) and "source" in m:
                rel=Path(m["source"])
                root=Path(a.mapping).resolve().parent
                if rel.is_absolute() or rel.drive or not (root/rel).resolve().is_relative_to(root):
                    raise ValueError("mapping source escapes the approved mapping directory")
                if source is None:source=(root/rel).resolve()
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
    except (OSError,TypeError,ValueError,KeyError,OverflowError,AttributeError,RecursionError,RuntimeError) as e:
        print(json.dumps({"status":"error","error":str(e)[:300]},ensure_ascii=True))
        return 2

if __name__=="__main__": raise SystemExit(main())

