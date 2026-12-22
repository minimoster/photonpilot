"""MZI gate rubric. Optional evidence never becomes a fabricated pass."""
from __future__ import annotations
import bisect
import hashlib
import json
import math
from .science import finite, power_point, summarize

IDS = ("energy_conservation", "higher_order_mode_leakage", "solver_convergence",
       "spectral_contract_integrity", "heldout_corner_check")
RUBRIC = "mzi-gates-v1"

def gate(gate_id, status, measured, threshold, message):
    return dict(gate_id=gate_id, status=status, measured=measured, threshold=threshold, message=message)

def read_power(p):
    a, b = finite(p["p3"], "P3"), finite(p["p4"], "P4")
    if min(a, b) < 0:
        raise ValueError("negative power")
    return a + b

def check_native(spec, spectra, native):
    if not isinstance(native, list) or len(native) != len(spectra):
        raise ValueError("native coverage incomplete")
    expected = {(s["width_um"], s["corner_nm"]):s["points"] for s in spectra}
    seen = set()
    for trial in native:
        key = (trial["width_um"], trial["corner_nm"])
        if key in seen or key not in expected:
            raise ValueError("native trial identity mismatch")
        seen.add(key)
        for port in ("p3", "p4"):
            xs, ys = trial[port+"_wavelength_nm"], trial[port]
            if len(xs) < 2 or len(xs) != len(ys) or len(xs)>20001:
                raise ValueError("native wavelength/power pair incomplete")
            xs = [finite(v,"native wavelength") for v in xs]
            if any(a >= b for a,b in zip(xs,xs[1:])) or xs[0] > spec["wavelength_nm"]["start"]+1e-6 or xs[-1] < spec["wavelength_nm"]["stop"]-1e-6:
                raise ValueError("non-increasing grid or extrapolation")
            if any(not 0 <= finite(v,"native power") <= 1e6 for v in ys):
                raise ValueError("invalid native power")
            for row in expected[key]:
                w=row["wavelength_nm"]
                j=bisect.bisect_left(xs,w)
                y=ys[0] if j==0 else ys[-1] if j==len(xs) else ys[j-1]+(ys[j]-ys[j-1])*(w-xs[j-1])/(xs[j]-xs[j-1])
                if abs(y-row[port])>1e-8:
                    raise ValueError("contract power disagrees with native interpolation")

def heldout_delta(spec, result):
    entries = result.get("heldout_spectra")
    if not entries:
        return None
    e = spec["width_error_nm"]/2
    nominal = {x["width_um"]:x["points"] for x in result["spectra"] if x["corner_nm"] == 0}
    required = {(w,s) for w in spec["widths_um"] for s in (-1,1)}
    seen, worst = set(), 0.0
    for corner in entries:
        w = corner["width_um"]
        a,b = finite(corner["upper_offset_nm"],"upper"),finite(corner["lower_offset_nm"],"lower")
        key = w, -1 if a<0 else 1
        if key not in required or key in seen or not math.isclose(abs(a),e,abs_tol=1e-8) or not math.isclose(a,-b,abs_tol=1e-8):
            raise ValueError("invalid held-out corner identity")
        seen.add(key)
        pts=corner["points"]
        if len(pts)!=len(nominal[w]):
            raise ValueError("incomplete held-out spectrum")
        for p,q in zip(pts,nominal[w]):
            if abs(finite(p["wavelength_nm"],"wavelength")-q["wavelength_nm"])>1e-8:
                raise ValueError("unpaired held-out wavelength")
            worst=max(worst,abs(power_point(p["wavelength_nm"],p["p3"],p["p4"])["er_db"]-q["er_db"]))
    if seen!=required:
        raise ValueError("missing held-out corner")
    return worst

def evaluate(spec, result):
    native = result.get("native_spectra")
    real = result.get("provenance") in ("lumerical","l1-fdms-tmm")
    spectra = result.get("spectra", [])
    optional = result.get("heldout_spectra") or []
    try:
        pts=[p for s in [*spectra,*optional] for p in s["points"]]
        if not pts: raise ValueError("no spectra")
        measured=max(read_power(p) for p in pts)
        a=gate(IDS[0],"pass" if measured<=1.001 else "fail",measured,1.001,"Maximum normalized P3 + P4")
    except (TypeError,ValueError,KeyError,OverflowError):
        a=gate(IDS[0],"fail",None,1.001,"Missing, negative or nonfinite power")
    le = result.get("te1_leakage")
    try:
        if le is not None and (not isinstance(le,list) or len(le)!=len(pts)):
            raise ValueError("TE1 evidence count")
        v=[finite(p,"TE1 leakage") for p in le] if le is not None else []
        if any(p<0 or p>1 for p in v): raise ValueError("TE1 leakage must be a normalized fraction")
        peak=max(v) if v else None
        b=gate(IDS[1],"skipped" if peak is None else "pass" if peak<=.01 else "fail",peak,.01,"Normalized TE1 leakage; omitted when not measured")
    except (TypeError,ValueError,KeyError,UnboundLocalError):
        b=gate(IDS[1],"fail",None,.01,"Invalid or incomplete TE1 evidence")
    telemetry=result.get("solver_telemetry")
    try:
        if telemetry is None:
            c=gate(IDS[2],"needs_review" if real else "skipped",None,1e-6,"No convergence telemetry")
        else:
            n=finite(telemetry["residual"],"residual")
            ok=0<=n<=1e-6 and telemetry["diverged"] is False and telemetry["status"]=="converged"
            c=gate(IDS[2],"pass" if ok else "fail",n,1e-6,"Residual and termination status")
    except (TypeError,ValueError,KeyError):
        c=gate(IDS[2],"fail",None,1e-6,"Invalid convergence telemetry")
    try:
        if result.get("extrapolated",False) is not False:
            raise ValueError("extrapolation")
        expected=summarize(spec,spectra,result["provenance"])["metrics"]
        actual=result["metrics"]
        if len(actual)!=len(expected): raise ValueError("wrong metric count")
        for u,v in zip(sorted(actual,key=lambda m:m["width_um"]), sorted(expected,key=lambda m:m["width_um"])):
            if any(abs(finite(u[k],k)-v[k])>1e-5 for k in ("width_um","er_min_db","il_max_db","er_change_max_db")) or (u.get("numeric_passes",u["passes"]) is not v["passes"]):
                raise ValueError("derived metrics do not match")
        if native is not None: check_native(spec,spectra,native)
        d=gate(IDS[3],"needs_review" if real and native is None else "pass",None,None,"Fixed-drive paired arithmetic; native coverage required for solver evidence")
    except (TypeError,ValueError,KeyError):
        d=gate(IDS[3],"fail",None,None,"Invalid spectral grid, arithmetic, coverage, or drive contract")
    limit=spec["goals"]["max_delta_er_db"]
    try:
        value=heldout_delta(spec,result)
        f=gate(IDS[4],"skipped" if value is None else "pass" if value<=limit else "fail",value,limit,"Maximum matched-wavelength ER change on opposite-arm corners")
    except (TypeError,ValueError,KeyError):
        f=gate(IDS[4],"fail",None,limit,"Invalid held-out spectrum")
    return [a,b,c,d,f]

def candidate_failures(spec,result,gates):
    # Per-width gates operate on the original input ordering: all primary
    # points followed by all hidden points. Only global checks invalidate all.
    out={w:[] for w in spec["widths_um"]}
    global_failed={g["gate_id"] for g in gates if g["status"]=="fail" and g["gate_id"] in IDS[2:4]}
    spectra=result.get("spectra",[]); held=result.get("heldout_spectra") or []
    counts={}
    off=0
    for s in [*spectra,*held]:
        n=len(s["points"]);counts.setdefault(s["width_um"],[]).append((off,off+n));off+=n
    leaks=result.get("te1_leakage")
    for w in out:
        local=dict(result)
        local["spectra"]=[s for s in spectra if s["width_um"]==w]
        local["heldout_spectra"]=[s for s in held if s["width_um"]==w]
        local["metrics"]=[m for m in result["metrics"] if m["width_um"]==w]
        if result.get("native_spectra") is not None:
            local["native_spectra"]=[s for s in result["native_spectra"] if s["width_um"]==w]
        if leaks is not None and len(leaks)==off:
            local["te1_leakage"]=[v for a,b in counts.get(w,[]) for v in leaks[a:b]]
        local_spec=dict(spec,widths_um=[w],max_trials=3)
        failed={g["gate_id"] for g in evaluate(local_spec,local) if g["status"]=="fail" and g["gate_id"] not in IDS[2:4]}
        if leaks is not None and len(leaks)!=off:failed.add(IDS[1])
        out[w]=[k for k in IDS if k in global_failed or k in failed]
    return out

def attach_evidence(spec,result):
    gates=evaluate(spec,result)
    invalid=any(g["status"]=="fail" for g in gates)
    verdict="rejected" if invalid else "inconclusive" if result["provenance"] in ("lumerical","l1-fdms-tmm") or any(g["status"]=="needs_review" for g in gates) else "supported"
    result["physics_status"]="physically_invalid" if invalid else "needs_review" if verdict=="inconclusive" else "screened"
    by_width = candidate_failures(spec,result,gates)
    for m in result["metrics"]:
        m["numeric_passes"]=m.get("numeric_passes",m["passes"])
        m["failed_gates"]=by_width[m["width_um"]]
        m["physics_ok"]=not m["failed_gates"]
        m["passes"]=m["numeric_passes"] and m["physics_ok"]
    if invalid:
        result["summary"]="Physically invalid run: only candidates with failed gates are disqualified. "+result["summary"]
    artifact = {k:v for k,v in result.items() if k!="evidence_bundle"}
    payload=json.dumps({"spec":spec,"result":artifact},allow_nan=False,sort_keys=True,separators=(",",":")).encode()
    result["evidence_bundle"]={"rubric_version":RUBRIC,"gates":gates,"claims":[{"metric":"mzi_numeric_screen","gate_ids":list(IDS)}],"artifact_sha256":hashlib.sha256(payload).hexdigest(),"verdict":verdict}
    return result
