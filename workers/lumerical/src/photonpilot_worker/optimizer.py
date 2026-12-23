"""Deterministic width-only suggestions. No solver or model calls."""
from __future__ import annotations
import json, math, random, sys
from .science import finite

def _kernel(x,y,scale):
    return math.exp(-0.5*((x-y)/scale)**2)

def _chol(a):
    l=[[0.]*len(a) for _ in a]
    for i in range(len(a)):
        for j in range(i+1):
            x=a[i][j]-math.fsum(l[i][k]*l[j][k] for k in range(j))
            l[i][j]=math.sqrt(max(x,1e-12)) if i==j else x/l[j][j]
    return l

def _forward(l,y):
    x=[]
    for i,row in enumerate(l):
        x.append((y[i]-math.fsum(a*b for a,b in zip(row,x)))/row[i])
    return x

def suggest(history, budget, *, seed=42, bounds=(0.8,3.0), strategy=None):
    if type(budget) is not int or not 1<=budget<=32 or type(seed) is not int or not 0<=seed<2**32:
        raise ValueError("budget 1–32 and uint32 seed are required")
    if not isinstance(history,list) or len(history)>256: raise ValueError("history must contain at most 256 rows")
    lo,hi=(finite(v,"width bound") for v in bounds)
    if not .3<=lo<hi<=10 or hi-lo<.001: raise ValueError("width bounds outside supported range")
    seen=set(); invalid=[]; observations={}
    for row in history:
        if not isinstance(row,dict) or set(row)-{"width_um","score","physics_status"}: raise ValueError("unexpected history fields")
        x=finite(row["width_um"],"width")
        if not lo<=x<=hi: continue
        seen.add(x)
        if row.get("physics_status")=="physically_invalid":
            invalid.append(x)
        elif row.get("physics_status") in ("screened","needs_review",None):
            if row.get("score") is not None: observations[x]=finite(row["score"],"objective")
        else: raise ValueError("unknown physics status")
    for x in invalid: observations.pop(x,None)
    rng=random.Random(seed); method=strategy or ("gp_ei" if len(observations)>=2 else "latin_hypercube")
    if method not in ("gp_ei","latin_hypercube"): raise ValueError("unknown optimizer strategy")
    if len(observations)<2: method="latin_hypercube"
    span=hi-lo; proposals=[]
    # Independent RBF feasibility classifier, with conservative observed
    # interval protection. A negative point beyond all positive observations
    # sets a monotone half-space boundary until additional evidence supports it.
    labels={x:1. for x in observations}
    labels.update({x:-1. for x in invalid})
    scale=span*.19
    known=sorted(labels)
    clf=_chol([[_kernel(a,b,scale)+(1e-4 if i==j else 0) for j,b in enumerate(known)] for i,a in enumerate(known)]) if known else []
    cy=_forward(clf,[labels[x] for x in known]) if known else []
    def feasibility(x):
        if not invalid:return 1.
        if not observations:return max(.001,min(1.,min(abs(x-z) for z in invalid)/(.19*span)))
        ck=_forward(clf,[_kernel(x,z,scale) for z in known])
        latent=math.fsum(a*b for a,b in zip(cy,ck))
        prob=.5*(1+math.erf(latent/math.sqrt(2*max(.02,1-math.fsum(a*a for a in ck)))))
        nearest_valid=min(abs(x-z) for z in observations)
        nearest_bad=min(abs(x-z) for z in invalid)
        if nearest_bad<=nearest_valid:return 0.
        left=[z for z in invalid if z<min(observations)]
        right=[z for z in invalid if z>max(observations)]
        if left and x<=max(left):return 0.
        if right and x>=min(right):return 0.
        if len(set(invalid))>=3:
            if right and x>max(observations)+.05*(min(right)-max(observations)):return 0.
            if left and x<min(observations)-.05*(min(observations)-max(left)):return 0.
        return prob*min(1.,nearest_bad/(.19*span))

    def available(x,chosen):
        return lo<=x<=hi and all(abs(x-y)>1e-5 for y in seen) and all(abs(x-z)>1e-5 for z in chosen)
    if method=="latin_hypercube" and invalid and observations:
        candidates=[round(lo+span*i/512,6) for i in range(513)]
        ranked=sorted((x for x in candidates if available(x,[]) and feasibility(x)>0),key=lambda x:(-feasibility(x)*min(abs(x-z) for z in seen),x))
        for x in ranked[:budget]:
            proposals.append(dict(widths_um=[x],predicted_mean=None,uncertainty=None,reason="Conservative feasibility cold-start"))
    elif method=="latin_hypercube":
        order=list(range(budget));rng.shuffle(order)
        for j in order:
            for _ in range(24):
                x=round(lo+span*(j+rng.random())/budget,6)
                if available(x,[p["widths_um"][0] for p in proposals]):
                    proposals.append(dict(widths_um=[x],predicted_mean=None,uncertainty=None,reason="Seeded stratified cold-start; no surrogate estimate"));break
    else:
        xy=sorted(observations.items())[:96]
        xs,ys=zip(*xy); prior=math.fsum(ys)/len(ys); spread=max(1e-6, math.sqrt(math.fsum((a-prior)**2 for a in ys)/len(ys)))
        ys=[(y-prior)/spread for y in ys]; best=max(ys); scale=span*.19
        l=_chol([[_kernel(a,b,scale)+(1e-6 if i==j else 0) for j,b in enumerate(xs)] for i,a in enumerate(xs)])
        y=_forward(l,ys); ranked=[]
        for i in range(513):
            x=round(lo+span*i/512,6)
            if not available(x,[]):continue
            k=_forward(l,[_kernel(x,z,scale) for z in xs])
            mean=math.fsum(a*b for a,b in zip(y,k))
            uncertainty=math.sqrt(max(1e-10,1-math.fsum(a*a for a in k)))
            diff=mean-best; z=diff/uncertainty
            ei=diff*(1+math.erf(z/math.sqrt(2)))/2 + uncertainty*math.exp(-z*z/2)/math.sqrt(2*math.pi)
            ei*=feasibility(x)
            if ei<=0:continue
            ranked.append((ei,x,prior+mean*spread,uncertainty*spread))
        chosen=[]
        for _,x,m,u in sorted(ranked,key=lambda a:(-a[0],a[1])):
            if any(abs(x-y)<span*.025 for y in chosen):continue
            chosen.append(x); proposals.append(dict(widths_um=[x],predicted_mean=m,uncertainty=u,reason="Constrained expected improvement: objective GP times independent RBF feasibility"))
            if len(chosen)==budget:break
    return {"strategy":method,"seed":seed,"candidates":proposals,"invalid_excluded":len(set(invalid))}

def suggest_vectors(history,budget,bounds,seed=42,*,local_center=None,local_radius=.08):
    """Normalized GP-EI with RBF feasibility and deterministic multiscale refinement.

    Local radius is a fraction of each original parameter range.
    The optional trust region focuses the acquisition, not the observations.
    """
    if len(bounds) not in (1,2) or type(budget) is not int or not 1<=budget<=32 or len(history)>256:raise ValueError("invalid vector search request")
    dims=len(bounds);span=[b-a for a,b in bounds]
    if any(not math.isfinite(a+b) or b<=a for a,b in bounds):raise ValueError("invalid bounds")
    norm=lambda a:tuple((x-lo)/d for x,(lo,_),d in zip(a,bounds,span))
    denorm=lambda a:[round(lo+d*x,6) for x,(lo,_),d in zip(a,bounds,span)]
    points={}
    for row in history:
        x=row["x"]
        if len(x)!=dims or any(not lo<=finite(v,"parameter")<=hi for v,(lo,hi) in zip(x,bounds)):raise ValueError("invalid history vector")
        points[norm(x)]=(finite(row["score"],"score"),row["physics_ok"] is True)
    rng=random.Random(seed)
    dist=lambda x,y:sum((a-b)**2 for a,b in zip(x,y))
    if local_center is not None:
        if len(local_center)!=dims or any(not lo<=finite(v,"local center")<=hi for v,(lo,hi) in zip(local_center,bounds)) or not 0<local_radius<=1:
            raise ValueError("invalid local trust region")
        center=norm(local_center)
    else:center=None
    scale=max(.035,local_radius) if center is not None else .24
    kernel=lambda x,y:math.exp(-dist(x,y)/(scale**2*2))
    if not points and center is None:
        strata=[rng.sample(range(budget),budget) for _ in range(dims)]
        return [dict(x=denorm([(strata[j][i]+rng.random())/budget for j in range(dims)]),predicted_mean=None,uncertainty=None) for i in range(budget)]
    valid=[(x,s) for x,(s,ok) in points.items() if ok]
    all_x=list(points);labels=[1. if points[x][1] else -1. for x in all_x]
    def fit(xs,ys):
        l=_chol([[kernel(x,y)+(1e-6 if i==j else 0) for j,y in enumerate(xs)] for i,x in enumerate(xs)])
        return l,_forward(l,ys)
    cf,cl=fit(all_x,labels) if all_x else ([],[])
    mu=sum(y for _,y in valid)/len(valid) if valid else 0.
    sig=max(.00001,math.sqrt(sum((y-mu)**2 for _,y in valid)/len(valid))) if valid else 1.
    vx=[x for x,_ in valid]; vy=[(y-mu)/sig for _,y in valid]
    l,v=fit(vx,vy) if vx else ([],[])
    from itertools import product
    pools=list(product([i/20 for i in range(21)],repeat=dims))+[tuple(rng.random() for _ in range(dims)) for _ in range(100)]
    anchors=[center] if center is not None else [x for x,_ in sorted(valid,key=lambda z:-z[1])[:2]]
    # Multi-scale offsets include continuous seeded points and fine local mesh.
    for anchor in anchors:
        radius=local_radius if center is not None else .05
        for scale_factor in (1.,.5,.25):
            rad=radius*scale_factor
            pools.extend(tuple(a+rad*d for a,d in zip(anchor,delta))
                         for delta in product((-1.,-.5,0.,.5,1.),repeat=dims))
        pools.extend(tuple(a+radius*rng.uniform(-1,1) for a in anchor) for _ in range(48))
    pools=sorted(set(x for x in pools if all(0<=v<=1 for v in x) and
                     (center is None or all(abs(a-b)<=local_radius+1e-12 for a,b in zip(x,center)))))
    best=max(vy,default=0.)
    ranked=[]
    for x in pools:
        if min((dist(x,y) for y in all_x),default=1.)<1e-8:continue
        ck=_forward(cf,[kernel(x,y) for y in all_x])
        z=sum(a*b for a,b in zip(ck,cl));cs=math.sqrt(max(.02,1-sum(k*k for k in ck)))
        prob=(1+math.erf(z/(cs*math.sqrt(2))))/2
        if vx and any(not ok for _,ok in points.values()):
            if min(dist(x,y) for y in all_x if not points[y][1])<=min(dist(x,y) for y in vx):
                continue
        if vx:
            k=_forward(l,[kernel(x,y) for y in vx]);m=sum(a*b for a,b in zip(k,v))
            u=math.sqrt(max(1e-8,1-sum(a*a for a in k)));delta=m-best;q=delta/u
            ei=delta*(1+math.erf(q/math.sqrt(2)))/2+u*math.exp(-q*q/2)/math.sqrt(2*math.pi)
        else:m=0.;u=1.;ei=min((dist(x,y) for y in all_x),default=1.)
        ranked.append((ei*prob,x,mu+m*sig,u*sig))
    chosen=[]
    for _,x,m,u in sorted(ranked,key=lambda z:(-z[0],z[1])):
        # Batch diversity prevents near-duplicates around a single GP maximum.
        if any(dist(x,y)<(.012 if center is None else local_radius/8)**2 for y in chosen):continue
        chosen.append(x)
        if len(chosen)==budget:break
    by_x={x:(m,u) for _,x,m,u in ranked}
    return [dict(x=denorm(x),predicted_mean=by_x[x][0],uncertainty=by_x[x][1]) for x in chosen]

def select_promotions(rows, target_tier, budget, top_k):
    from .physics_gates import IDS
    from .solvers.base import TIERS
    tiers=list(TIERS)
    if target_tier not in tiers[1:] or type(budget) is not int or budget<0 or type(top_k) is not int or top_k<1:
        raise ValueError("invalid promotion budget or tier")
    lower=tiers[tiers.index(target_tier)-1]
    eligible=[]
    for row in rows:
        if row.get("fidelity_tier")!=lower or row.get("physics_status")!="screened":continue
        g=row.get("gates",[])
        st={x["gate_id"]:x["status"] for x in g}
        if len(g)!=len(IDS) or set(st)!=set(IDS):continue
        if any(st[k]!="pass" and not (lower=="L0_analytic" and k=="solver_convergence" and st[k]=="skipped") for k in IDS):continue
        if not isinstance(row.get("candidate_id"),str) or not row["candidate_id"]:continue
        eligible.append((finite(row["score"],"score"),row["candidate_id"]))
    out=[];seen=set()
    for _,cid in sorted(eligible,key=lambda x:(-x[0],x[1])):
        if cid in seen:continue
        if len(out)>=top_k or budget<TIERS[target_tier]:break
        budget-=TIERS[target_tier];seen.add(cid);out.append(cid)
    return {"promoted":out,"remaining_cost_units":budget,"target_tier":target_tier}

def suggest_v2(parameters, history, goals_v2, budget, seed=42):
    """Seeded maximin exploration around a normalized Pareto frontier."""
    def require(ok):
        if not ok:
            raise ValueError("invalid bounded v2 optimization input")

    require(type(budget) is int and 1 <= budget <= 64 and type(seed) is int and 0 <= seed < 2**32)
    require(isinstance(parameters, list) and 1 <= len(parameters) <= 10)
    require(isinstance(history, list) and len(history) <= 256 and isinstance(goals_v2, list) and 1 <= len(goals_v2) <= 16)
    axes = {}
    for p in parameters:
        name = p["name"]
        require(isinstance(name, str) and 0 < len(name) <= 160 and name not in axes)
        lo, hi = [finite(x, name) for x in p["bounds"]]
        require(lo < hi and math.isfinite(hi-lo))
        choices = p.get("choices", p.get("values"))
        if choices is not None:
            require(isinstance(choices, list) and 1 <= len(choices) <= 256)
            choices = sorted(set(finite(v, name) for v in choices))
            require(lo <= choices[0] <= choices[-1] <= hi)
        elif p.get("type") in ("integer", "discrete"):
            require(int(lo) == lo and int(hi) == hi)
        axes[name] = lo, hi, choices, p.get("type") in ("integer", "discrete")
    for g in goals_v2:
        require(g["comparator"] in ("lte", "gte") and isinstance(g["metric"], str))
        finite(g["threshold"], "threshold")

    def distance(a, b):
        return math.sqrt(sum(((a[k]-b[k])/(hi-lo))**2 for k,(lo,hi,_,_) in axes.items()))

    seen, bad, scores = [], [], []
    for row in history:
        x = row["values"]
        require(isinstance(x, dict) and x.keys() == axes.keys())
        for k,(lo,hi,c,i) in axes.items():
            v = finite(x[k], k)
            require(lo <= v <= hi and (v in c if c else not i or int(v)==v))
        seen.append(x)
        if row.get("failed_gates"):
            bad.append(x)
            continue
        if all(g["metric"] in row.get("metrics", {}) for g in goals_v2):
            scores.append(([(finite(row["metrics"][g["metric"]], "metric")-g["threshold"])
                            * (1 if g["comparator"]=="lte" else -1)/max(abs(g["threshold"]),1e-9)
                            for g in goals_v2], row))

    import re
    if any(re.search("converg|shutoff|ripple|insufficient.*mode|boundary|passiv|truncat|diverg", gate, re.I)
           for row in history for gate in row.get("failed_gates", [])):
        return {"recommended_action":"fix_setup","candidates":[],"pareto":[],"promotions":[]}
    front = [(a,r) for a,r in scores if not any(a!=b and all(y<=x for x,y in zip(a,b)) for b,_ in scores)]
    front.sort(key=lambda pair: sum(max(0,z) for z in pair[0]))
    rng = random.Random(seed)
    out = []
    for n in range(budget):
        pool = []
        for j in range(32):
            base = front[n % len(front)][1]["values"] if front and j%2 else None
            x = {}
            for k,(lo,hi,c,i) in axes.items():
                v = rng.uniform(lo,hi) if base is None else min(hi,max(lo,rng.gauss(base[k],.12*(hi-lo))))
                x[k] = min(c,key=lambda z:abs(v-z)) if c else round(v) if i else v
            if x in seen or any(distance(x,b)<.08 for b in bad):
                continue
            score = min((distance(x,b) for b in seen),default=1)
            if base:
                score = min(score,.18)+.35-distance(x,base)
            pool.append((score,x))
        if not pool:
            break
        x = max(pool,key=lambda item:item[0])[1]
        seen.append(x)
        out.append({"id":f"opt-{n+1}", "values":x})
    return {"candidates":out, "pareto":[r["values"] for _,r in front],
            "promotions":[{"values":r["values"],"targets":["fdtd","interconnect"]}
                          for a,r in front if max(a)<=0 and r.get("engine") in ("mode_eme","mode_fde","mode_varfdtd")][:budget]}


if __name__=="__main__":
    # Adapter for the hosted, bounded tool. Only typed stdin; no input paths.
    buf=sys.stdin.buffer.read((1<<20)+1)
    if len(buf)>1<<20: raise ValueError("optimizer input too large")
    data=json.loads(buf)
    print(json.dumps((suggest_v2 if "parameters" in data else suggest)(**data),allow_nan=False,separators=(",",":")))

