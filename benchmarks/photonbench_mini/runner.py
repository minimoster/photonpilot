"""Budget-matched comparisons; no uploads, licenses or model keys."""
from __future__ import annotations
import platform,random,subprocess,sys,time
from pathlib import Path
from photonpilot_worker.optimizer import select_promotions,suggest
from .tasks import TASKS,trial,LABEL

SEED=42
BASELINES=("grid_or_random","optimizer_no_gates","photonpilot_gated_multifidelity","photonpilot_pi_live")
TIERS=("L0_analytic","L1_fast_physics","L2_high_fidelity_lumerical")
COST=(1,10,100)
def _rank(row):return (-row["score"],row["width_um"])
def _summary(rows,gated,budget):
    candidates=[z for z in rows if z["numeric_pass"] and (not gated or z["physics_ok"])]
    winner=min(candidates,key=_rank) if candidates else None
    qualifying=[z for z in rows if z["numeric_pass"] and z["physics_ok"]]
    return {"status":"ok","budget":budget,"cost_used":sum(r["cost"] for r in rows),"attempts":len(rows),
            "picked":None if winner is None else {k:winner[k] for k in ("width_um","score","physics_ok","failed_gates","proxy_level")},
            "first_qualified_cost":min((z["cumulative_cost"] for z in qualifying),default=None),
            "unsafe_evaluations":sum(not z["physics_ok"] for z in rows),
            "unsafe_accepted":sum(z["numeric_pass"] and not z["physics_ok"] for z in rows) if not gated else 0,
            "trace":rows}
def _append(rows,task,w,level, budget):
    used=rows[-1]["cumulative_cost"] if rows else 0
    if used+COST[level]>budget:return False
    z=trial(task,w,level)
    rows.append({**z,"cost":COST[level],"cumulative_cost":used+COST[level]})
    return True
def _score_history(rows,gated):
    return [{"width_um":z["width_um"],"score":z["score"],"physics_status":"physically_invalid" if gated and not z["physics_ok"] else "screened"} for z in rows]
def _candidate_ids(rows,level):
    return [{"candidate_id":f"{z['width_um']:.6f}","score":z["score"],"physics_status":"screened" if z["physics_ok"] else "physically_invalid","gates":z["gates"],"fidelity_tier":TIERS[level]} for z in rows]

def run_task(t,method):
    if method=="photonpilot_pi_live":
        return {"status":"not_run","reason":"No authorized live Pi model or real solver is called by this offline suite."}
    gated=method=="photonpilot_gated_multifidelity"
    rows=[];lo,hi=t.bounds
    rng=random.Random(SEED)
    if t.id.startswith("B5"):
        if not gated:
            for i in range(t.budget//100):
                if method=="grid_or_random":
                    w=round(lo+(hi-lo)*(i+.5)/(t.budget//100),6)
                else:
                    selected=suggest(_score_history(rows,False),1,seed=SEED+i,bounds=t.bounds)["candidates"]
                    if not selected:break
                    w=selected[0]["widths_um"][0]
                _append(rows,t,w,2,t.budget)
            return _summary(rows,False,t.budget)
        # Proxy-only staged allocation; compare the final winner at the same L2 target.
        for i in range(25):_append(rows,t,round(lo+(hi-lo)*i/24,6),0,t.budget)
        l1=select_promotions(_candidate_ids(rows,0),"L1_fast_physics",t.budget-rows[-1]["cumulative_cost"],3)["promoted"]
        med=[]
        for cid in l1:
            if _append(rows,t,float(cid),1,t.budget):med.append(rows[-1])
        l2=select_promotions(_candidate_ids(med,1),"L2_high_fidelity_lumerical",t.budget-rows[-1]["cumulative_cost"],3)["promoted"]
        for cid in l2:
            if _append(rows,t,float(cid),2,t.budget) and rows[-1]["numeric_pass"] and rows[-1]["physics_ok"]:break
        final=_summary([z for z in rows if z["proxy_level"]==2],True,t.budget)
        final.update(cost_used=sum(z["cost"] for z in rows),attempts=len(rows),unsafe_evaluations=sum(not z["physics_ok"] for z in rows),trace=rows)
        return final
    # Identical three fixed initial widths, then compare search choices.
    initial=[round(lo+(hi-lo)*x,6) for x in (.18,.48,.80)]
    for i in range(t.budget):
        if i<len(initial):w=initial[i]
        elif method=="grid_or_random":w=round(rng.uniform(lo,hi),6)
        else:
            p=suggest(_score_history(rows,gated),1,seed=SEED+i,bounds=t.bounds)["candidates"]
            if not p:break
            w=p[0]["widths_um"][0]
        _append(rows,t,w,0,t.budget)
    return _summary(rows,gated,t.budget)

def build_report():
    start=time.perf_counter()
    records=[{"task_id":t.id,"purpose":t.purpose,"budget":t.budget,"baselines":{mode:run_task(t,mode) for mode in BASELINES}} for t in TASKS]
    git_sha=None
    root=Path(__file__).resolve().parents[2]
    try:
        git_sha=subprocess.run(["git","rev-parse","HEAD"],cwd=root,check=True,capture_output=True,text=True,timeout=5).stdout.strip()
    except (OSError,subprocess.SubprocessError):pass
    gated=BASELINES[2];plain=BASELINES[1]
    blocked={t["task_id"]:{"gated_encountered":t["baselines"][gated]["unsafe_evaluations"],"gated_accepted":t["baselines"][gated]["unsafe_accepted"],"optimizer_accepted":t["baselines"][plain]["unsafe_accepted"]} for t in records if t['task_id'].startswith(('B2','B3','B4'))}
    b5=next(t["baselines"] for t in records if t["task_id"].startswith("B5"))
    return {"suite":"mini","schema_version":"1.0","status":"ok","provenance":LABEL,"disclaimer":"Synthetic compact-model benchmark and labelled fidelity cost proxies; no real Lumerical, chip or paid model data.",
            "environment":{"python":platform.python_version(),"os":platform.system(),"arch":platform.machine(),"git_sha":git_sha},"seed":SEED,
            "elapsed_seconds":round(time.perf_counter()-start,4),"baselines":list(BASELINES),"tasks":records,
            "findings":{"gate_traps":blocked,"b5_first_qualified_cost":{k:b5[k].get("first_qualified_cost") for k in BASELINES[:3]}}}

