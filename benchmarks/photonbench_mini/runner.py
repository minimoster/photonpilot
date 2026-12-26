"""Budget-matched comparisons; no uploads, licenses or model keys."""
from __future__ import annotations
import platform,random,subprocess,sys,time
from pathlib import Path
from photonpilot_worker.optimizer import select_promotions,suggest,suggest_vectors
from photonpilot_worker.solvers.l1_fdms import DependencyMissing
from .tasks import TASKS,trial,LABEL

SEED=42
B5_UNGATED="multifidelity_no_gates"
BASELINES=("grid_or_random","optimizer_no_gates","photonpilot_gated_multifidelity","photonpilot_pi_live")
TIERS=("L0_analytic","L1_fast_physics","L2_high_fidelity_lumerical")
COST=(1,10,100)
def _rank(row):return (-row["score"],row["width_um"])
def _accept_b5(row, gated):
    return row["numeric_pass"] and (not gated or row["physics_ok"])

def _summary(rows,gated,budget):
    candidates=[z for z in rows if z["numeric_pass"] and (not gated or z["physics_ok"])]
    return _summarize_candidates(rows,candidates,budget)

def _summarize_candidates(rows,candidates,budget):
    winner=min(candidates,key=_rank) if candidates else None
    qualifying=[z for z in candidates if z["physics_ok"]]
    return {"status":"ok","budget":budget,"cost_used":sum(r["cost"] for r in rows),"attempts":len(rows),
            "picked":None if winner is None else {k:winner[k] for k in ("width_um","arm_length_um","score","physics_ok","failed_gates","proxy_level")},
            "first_qualified_cost":min((z["cumulative_cost"] for z in qualifying),default=None),
            "unsafe_evaluations":sum(not z["physics_ok"] for z in rows),
            "unsafe_accepted":sum(not z["physics_ok"] for z in candidates),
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

def run_task(t,method,seed=SEED,*,progress=None):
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
            z=trial(t,x[0],level,length=x[1])
            rows.append({**z,"cost":COST[level],"cumulative_cost":used+COST[level]})
            if progress is not None:
                progress.update(attempts=len(rows), cost_used=used+COST[level])
            return True
        def history(level,gate):
            return [{"x":[z["width_um"],z["arm_length_um"]],"score":z["score"],"physics_ok":z["physics_ok"] if gate else True} for z in rows if z["proxy_level"]==level]
        if not gated and method != B5_UNGATED:
            for i in range(t.budget//100):
                if method=="grid_or_random":x=[rng.uniform(*t.bounds),rng.uniform(100,260)]
                else:x=suggest_vectors(history(2,False),1,bounds,seed+i)[0]["x"]
                add(x,2)
            return _summary(rows,False,t.budget)
        def allowed(z):
            return not gated or z["physics_ok"]
        def xy(z):return [z["width_um"],z["arm_length_um"]]
        def remaining():return t.budget-(rows[-1]["cumulative_cost"] if rows else 0)
        def ranked(level):
            bad={tuple(xy(z)) for z in rows if not allowed(z)}
            return sorted((z for z in rows if z["proxy_level"]==level and allowed(z) and tuple(xy(z)) not in bad),key=_rank)
        def seen(x,level):return any(xy(z)==x for z in rows if z["proxy_level"]==level)
        def proposal(level,center=None,radius=.08):
            # Include invalid observations from all fidelities in feasibility.
            h={tuple(z["x"]):z for z in history(level,gated)}
            for z in rows:
                x=xy(z)
                if not allowed(z):
                    h[tuple(x)]={"x":x,"score":z["score"],"physics_ok":False}
            h=list(h.values())
            # Finite model window, preserving all invalid observations and the
            # most informative safe points when a long failed search exhausts budget.
            if len(h)>64:
                bad=[z for z in h if not allowed(z)]
                good=sorted((z for z in h if z["physics_ok"]),key=lambda z:-z["score"])
                h=(bad+good)[:64]
            p=suggest_vectors(h,1,bounds,seed+len(rows),local_center=center,local_radius=radius)
            return p[0]["x"] if p else None
        for p in suggest_vectors([],8,bounds,seed):add(p["x"],0)
        for _ in range(8):
            x=proposal(0)
            if x is not None:add(x,0)
        rounds=0
        # Record the L2 decision that stops search. Reporting must not reapply gates.
        accepted=[]
        def evaluate_final(x):
            if add(x,2) and _accept_b5(rows[-1],gated):
                accepted.append(rows[-1])

        while remaining()>=100 and not accepted:
            rounds+=1
            before=len(rows)
            # Select a fresh L0 hotspot, discounting already attempted regions.
            safe=ranked(0)
            threshold=max(.08,.55*safe[0]["score"]) if safe else 1.
            candidates=[z for z in safe if z["score"]>=threshold and not seen(xy(z),1)]
            def novelty(z):
                return min((sum(((a-b)/(v-u))**2 for a,b,(u,v) in zip(xy(z),xy(q),bounds)) for q in rows if q["proxy_level"]==1),default=1.)
            candidates.sort(key=lambda z:-(z["score"]*min(1.,novelty(z)/.0025)))
            if candidates and remaining()>=110:
                add(xy(candidates[0]),1)
            # L1 trust-region optimization uses independently observed scores
            # instead of assuming identical low/high fidelity maxima.
            for j in range(4):
                safe1=ranked(1)
                if not safe1 or safe1[0]["score"]<.12 or remaining()<110:break
                x=proposal(1,xy(safe1[0]),.06 if j<2 else .035)
                if x is None or seen(x,1):break
                add(x,1)
            eligible=[z for z in ranked(1) if z["score"]>=.45 and not seen(xy(z),2)]
            if remaining()>=100 and eligible:
                evaluate_final(xy(eligible[0]))
            # Near misses are refined with high-fidelity observations, not
            # counted as successes or silently accepted.
            if not accepted and remaining()>=100:
                safe2=ranked(2)
                if safe2 and safe2[0]["score"]>=.15:
                    x=proposal(2,xy(safe2[0]),.045)
                    if x is not None and not seen(x,2):
                        evaluate_final(x)
            if accepted:break
            # After exhausted/failed promotions, feed observations back into
            # exploration, reserving the next L2's cost at all times.
            for _ in range(6):
                if remaining()<=100:break
                x=proposal(0)
                if x is None or seen(x,0):break
                add(x,0)
            if len(rows)==before:
                # Last affordable evaluation: only eligible L1 candidates.
                if eligible and remaining()>=100 and not seen(xy(eligible[0]),2):
                    evaluate_final(xy(eligible[0]))
                else:break
        return dict(_summarize_candidates(rows,accepted,t.budget),rounds=rounds)
    # Identical three fixed initial widths, then compare search choices.
    initial=[round(lo+(hi-lo)*x,6) for x in (.18,.48,.80)]
    for i in range(t.budget):
        if i<len(initial):w=initial[i]
        elif method=="grid_or_random":w=round(rng.uniform(lo,hi),6)
        else:
            p=suggest(_score_history(rows,gated),1,seed=SEED+i,bounds=t.bounds)["candidates"]
            if not p:break
            w=p[0]["widths_um"][0]
        try:
            _append(rows,t,w,0,t.budget)
        except DependencyMissing:
            if not t.id.startswith("B6"):
                raise
            return {**_summary(rows,gated,t.budget), "status":"dependency_missing",
                    "reason":"B6 thermal evaluation requires NumPy and SciPy."}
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
            outcomes[method]={"first_qualified_cost":v["first_qualified_cost"],"cost_used":v["cost_used"],"budget_utilization":v["cost_used"]/task.budget,"rounds":v.get("rounds",v["attempts"]),"unsafe_accepted":v["unsafe_accepted"],"best_qualified_score":max((z["score"] for z in v["trace"] if z["proxy_level"]==2 and z["physics_ok"] and z["numeric_pass"]),default=None)}
        seed_rows.append({"seed":seed,"outcomes":outcomes})
    agg={}
    for method in BASELINES[:3]:
        v=[r["outcomes"][method] for r in seed_rows]
        hits=sorted(r["first_qualified_cost"] for r in v if r["first_qualified_cost"] is not None)
        scores=[r["best_qualified_score"] for r in v if r["best_qualified_score"] is not None]
        agg[method]={"success_at_cap":len(hits)/len(v),"mean":mean(hits) if hits else None,"median":median(hits) if hits else None,"p90":hits[ceil(len(hits)*.9)-1] if hits else None,"capped_expected_cost":mean([r["first_qualified_cost"] if r["first_qualified_cost"] is not None else task.budget for r in v]),"best_score_mean":mean(scores) if scores else None,"mean_budget_utilization":mean(r["budget_utilization"] for r in v),"mean_rounds":mean(r["rounds"] for r in v)}
    incomplete=any(r["status"]=="dependency_missing" for t in records for r in t["baselines"].values())
    return {"suite":"mini","schema_version":"1.1","b5_seed_runs":seed_rows,"b5_statistics":agg,"status":"partial" if incomplete else "ok","provenance":LABEL,"disclaimer":"Synthetic optical compact-model benchmark and labelled fidelity cost proxies; B6 uses a simplified numerical steady-state heat solver when dependencies are available. No real Lumerical, chip or paid model data.",
            "environment":{"python":platform.python_version(),"os":platform.system(),"arch":platform.machine(),"git_sha":git_sha},"seed":SEED,
            "elapsed_seconds":round(time.perf_counter()-start,4),"baselines":list(BASELINES),"tasks":records,
            "findings":{"gate_traps":blocked,"b5_first_qualified_cost":{k:b5[k].get("first_qualified_cost") for k in BASELINES[:3]}}}

