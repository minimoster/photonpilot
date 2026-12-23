"""Read-only photonics MCP over newline-delimited JSON-RPC stdio."""
from __future__ import annotations
import argparse,json,re,sys
from pathlib import Path
from .cli import gate_result, no_constant, preflight
from .optimizer import suggest
from .solvers.l0_compact import evaluate_compact
from .physics_gates import IDS,attach_evidence
from .science import validate_spec

VERSIONS=("2024-11-05","2025-03-26","2025-06-18")
MAX_LINE=1<<20
FILENAME=re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,100}\.(?:fsp|lms|ldev)\Z",re.I)
OBJ={"type":"object"}
ARR={"type":"array","maxItems":256}
def schema(required, properties):
    return {"type":"object","properties":properties,"required":required,"additionalProperties":False}

SCHEMAS={
 "list_device_packs":schema([],{}),
 "evaluate_v2_gates":schema(["spec","result"],{"spec":OBJ,"result":OBJ}),
 "suggest_v2_candidates":schema(["parameters","history","goals_v2","budget"],{"parameters":ARR,"history":ARR,"goals_v2":ARR,"budget":{"type":"integer","minimum":1,"maximum":64},"seed":{"type":"integer"}}),
 "read_simulation_contract":schema([],{}),
 "preflight_check":schema(["spec"],{"spec":OBJ,"source":{"type":"string","maxLength":110},"mapping":OBJ}),
 "run_physics_gates":schema(["spec","result"],{"spec":OBJ,"result":OBJ}),
 "suggest_next_candidates":schema(["history","budget"],{"history":ARR,"budget":{"type":"integer","minimum":1,"maximum":32},"seed":{"type":"integer","minimum":0,"maximum":4294967295}}),
 "run_compact_eval":schema(["spec"],{"spec":OBJ}),
}
NAMES={
 "list_device_packs":"Read solver compatibility and physics playbooks",
 "evaluate_v2_gates":"Evaluate inline v2 evidence",
 "suggest_v2_candidates":"Rank bounded design candidates offline",
 "read_simulation_contract":"Read the supported synthetic photonics contract",
 "preflight_check":"Read-only validation of a named project in a host-approved directory; no native solve",
 "run_physics_gates":"Evaluate typed spectra supplied inline",
 "suggest_next_candidates":"Suggest bounded width candidates from supplied history",
 "run_compact_eval":"Compute synthetic L0 metrics and evidence, never launch a solver",
}
SPEC_KEYS={"version","template","wavelength_nm","widths_um","arm_length_um","width_error_nm","input_mode","metric","drive_policy","goals","max_trials","execution_mode","fidelity_tier","max_cost_units","source_asset_id","assumptions"}
def strict_spec(spec):
    if not isinstance(spec,dict) or set(spec)-SPEC_KEYS:raise ValueError("unrecognized spec fields")
    validate_spec(spec)
    return spec

def dispatch(name,args,root):
    if name not in SCHEMAS or not isinstance(args,dict):raise ValueError("unknown tool or invalid arguments")
    shape=SCHEMAS[name]
    if set(args)-set(shape["properties"]) or set(shape["required"])-set(args):raise ValueError("missing or unknown tool arguments")
    if name=="list_device_packs":
        from dataclasses import asdict
        from .device_packs import DEVICE_PACKS
        return {k:asdict(v) for k,v in DEVICE_PACKS.items()}
    if name=="suggest_v2_candidates":
        from .optimizer import suggest_v2
        return suggest_v2(**args)
    if name=="evaluate_v2_gates":
        from .physics_gates_v2 import evaluate_v2, validate_result_v2
        validate_result_v2(args["result"],args["spec"])
        return {"gates":evaluate_v2(**args)}
    if name=="read_simulation_contract":
        return {"template":"mzi-width-sweep","drive_policy":"fixed_nominal","desired_port":"P3","input_mode":"TE0","gates":list(IDS),"solver_launch":False}
    if name=="suggest_next_candidates":return suggest(**args)
    spec=strict_spec(args["spec"])
    if name=="preflight_check":
        if spec["execution_mode"]=="demo":return preflight(spec,args.get("mapping"),args.get("source"))
        source=args.get("source")
        if root is None or not isinstance(source,str) or not FILENAME.fullmatch(source):raise ValueError("native preflight requires an allowed project filename")
        file=(root/source).resolve()
        if file.parent!=root:raise ValueError("source is outside the authorized project directory")
        return preflight(spec,args.get("mapping"),file,root,require_writable=False)
    if name=="run_physics_gates":
        r=gate_result(args)
    else:
        if spec["execution_mode"]!="demo" or spec.get("fidelity_tier")!="L0_analytic" or spec["max_trials"]*spec["wavelength_nm"]["points"]>10000:
            raise ValueError("compact eval requires an explicit offline L0 spec with at most 10000 samples")
        r=attach_evidence(spec,evaluate_compact(spec))
    return {k:r[k] for k in ("provenance","physics_status","metrics","evidence_bundle")}

def serve(reader,writer,root=None):
    initialized=False
    def send(response):
        writer.write((json.dumps(response,ensure_ascii=True,allow_nan=False,separators=(",",":"))+"\n").encode("utf-8"));writer.flush()
    def error(id,code,msg):send({"jsonrpc":"2.0","id":id,"error":{"code":code,"message":msg}})
    while line:=reader.readline(MAX_LINE+1):
        if len(line)>MAX_LINE:
            if not line.endswith(b"\n"):
                while (part:=reader.readline(MAX_LINE+1)) and not part.endswith(b"\n"):pass
            error(None,-32600,"MCP message exceeds size limit")
            continue
        try: msg=json.loads(line.decode("utf-8"),parse_constant=no_constant)
        except (ValueError,UnicodeError,RecursionError):error(None,-32700,"Parse error");continue
        if not isinstance(msg,dict) or msg.get("jsonrpc")!="2.0" or not isinstance(msg.get("method"),str):
            error(None,-32600,"Invalid Request");continue
        method=msg["method"]; params=msg.get("params",{})
        if "id" not in msg:
            if method=="notifications/initialized":continue
            continue
        id=msg["id"]
        if type(id) not in (int,str):error(None,-32600,"Invalid request ID");continue
        try:
            if not isinstance(params,dict):raise ValueError("parameters must be an object")
            if method=="initialize":
                v=params.get("protocolVersion")
                if not isinstance(v,str):raise ValueError("protocolVersion required")
                initialized=True
                out={"protocolVersion":v if v in VERSIONS else VERSIONS[-1],"capabilities":{"tools":{"listChanged":False}},"serverInfo":{"name":"photonpilot","version":"0.3.2"}}
            elif method=="ping":out={}
            elif not initialized:error(id,-32002,"Not initialized");continue
            elif method=="tools/list":out={"tools":[{"name":k,"description":NAMES[k],"inputSchema":v} for k,v in SCHEMAS.items()]}
            elif method=="tools/call":
                try:
                    if not isinstance(params.get("name"),str) or set(params)-{"name","arguments","_meta"}:raise ValueError("unexpected tool call parameters")
                    args=params.get("arguments")
                    if args is None:args={}
                    if not isinstance(args,dict):error(id,-32602,"Invalid tool arguments");continue
                    result=dispatch(params["name"],args,root)
                    out={"content":[{"type":"text","text":json.dumps(result,ensure_ascii=True,allow_nan=False)}],"isError":False}
                except (OSError,TypeError,ValueError,KeyError,OverflowError,AttributeError,RecursionError):
                    # No private paths, exception payloads, credentials or environment values.
                    out={"content":[{"type":"text","text":"Tool rejected invalid or out-of-scope inputs."}],"isError":True}
            else:error(id,-32601,"Method not found");continue
        except (ValueError,TypeError):error(id,-32602,"Invalid params");continue
        send({"jsonrpc":"2.0","id":id,"result":out})

def main(argv=None):
    p=argparse.ArgumentParser(prog="photonpilot-mcp")
    p.add_argument("--project-root",type=Path)
    a=p.parse_args(argv)
    root=a.project_root.resolve(strict=True) if a.project_root else None
    if root is not None and not root.is_dir():p.error("project-root must be a directory")
    serve(sys.stdin.buffer,sys.stdout.buffer,root)
    return 0

if __name__=="__main__": raise SystemExit(main())

