"""Budget-matched comparisons; no uploads, licenses or model keys."""
from __future__ import annotations
import platform,random,subprocess,sys,time
from pathlib import Path
from photonpilot_worker.optimizer import select_promotions,suggest,suggest_vectors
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
            "picked":None if winner is None else {k:winner[k] for k in ("width_um","arm_length_um","score","physics_ok","failed_gates","proxy_level")},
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

def run_task(t,method,seed=SEED):
    if method=="photonpilot_pi_live":
        return {"status":"not_run","reason":"No authorized live Pi model or real solver is called by this offline suite."}
    gated=method=="photonpilot_gated_multifidelity"
    rows=[];lo,hi=t.bounds
    rng=random.Random(seed)
    if t.id.startswith("B5"):
        bounds=[t.bounds,(100.,260.)]
        def add(x,level):
            used=rows[-1]["cumulative_cost"] if rows else 0
            if used+COST[level]>t.budget:return False
            z=trial(t,x[0],level,length=x[1]);rows.append({**z,"cost":COST[level],"cumulative_cost":used+COST[level]});return True
        def history(level,gate):
            return [{"x":[z["width_um"],z["arm_length_um"]],"score":z["score"],"physics_ok":z["physics_ok"] if gate else True} for z in rows if z["proxy_level"]==level]
        if not gated:
            for i in range(t.budget//100):
                if method=="grid_or_random":x=[rng.uniform(*t.bounds),rng.uniform(100,260)]
                else:x=suggest_vectors(history(2,False),1,bounds,seed+i)[0]["x"]
                add(x,2)
            return _summary(rows,False,t.budget)
        for p in suggest_vectors([],8,bounds,seed):add(p["x"],0)
        for i in range(8):add(suggest_vectors(history(0,True),1,bounds,seed+i+1)[0]["x"],0)
        safe=sorted((z for z in rows if z["physics_ok"]),key=_rank)
        gate_threshold=max(.08,.55*safe[0]["score"]) if safe else 1.
        # Rank eligible L0 points, one L1 at a time; promote immediately when
        # its score clears the L1 threshold. Failed L1 is never sent to L2.
        for q in safe:
            if q["score"]<gate_threshold:break
            if not add([q["width_um"],q["arm_length_um"]],1):break
            z=rows[-1]
            if z["physics_ok"] and z["score"]>=.45:
                if not add([z["width_um"],z["arm_length_um"]],2):break
                if rows[-1]["numeric_pass"] and rows[-1]["physics_ok"]:break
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
    from statistics import mean,median
    from math import ceil
    task=next(t for t in TASKS if t.id.startswith("B5"))
    seed_rows=[]
    for seed in range(20):
        outcomes={}
        for method in BASELINES[:3]:
            v=run_task(task,method,seed)
            outcomes[method]={"first_qualified_cost":v["first_qualified_cost"],"cost_used":v["cost_used"],"best_qualified_score":max((z["score"] for z in v["trace"] if z["proxy_level"]==2 and z["physics_ok"] and z["numeric_pass"]),default=None)}
        seed_rows.append({"seed":seed,"outcomes":outcomes})
    agg={}
    for method in BASELINES[:3]:
        v=[r["outcomes"][method] for r in seed_rows]
        hits=sorted(r["first_qualified_cost"] for r in v if r["first_qualified_cost"] is not None)
        scores=[r["best_qualified_score"] for r in v if r["best_qualified_score"] is not None]
        agg[method]={"success_at_cap":len(hits)/len(v),"mean":mean(hits) if hits else None,"median":median(hits) if hits else None,"p90":hits[ceil(len(hits)*.9)-1] if hits else None,"capped_expected_cost":mean([r["first_qualified_cost"] if r["first_qualified_cost"] is not None else task.budget for r in v]),"best_score_mean":mean(scores) if scores else None}
    return {"suite":"mini","schema_version":"1.1","b5_seed_runs":seed_rows,"b5_statistics":agg,"status":"ok","provenance":LABEL,"disclaimer":"Synthetic optical compact-model benchmark and labelled fidelity cost proxies; B6 uses a simplified numerical steady-state heat solver when dependencies are available. No real Lumerical, chip or paid model data.",
            "environment":{"python":platform.python_version(),"os":platform.system(),"arch":platform.machine(),"git_sha":git_sha},"seed":SEED,
            "elapsed_seconds":round(time.perf_counter()-start,4),"baselines":list(BASELINES),"tasks":records,
            "findings":{"gate_traps":blocked,"b5_first_qualified_cost":{k:b5[k].get("first_qualified_cost") for k in BASELINES[:3]}}}

