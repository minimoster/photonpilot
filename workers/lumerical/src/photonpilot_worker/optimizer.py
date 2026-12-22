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

if __name__=="__main__":
    # Adapter for the hosted, bounded tool. Only typed stdin; no input paths.
    buf=sys.stdin.buffer.read((1<<20)+1)
    if len(buf)>1<<20: raise ValueError("optimizer input too large")
    data=json.loads(buf)
    print(json.dumps(suggest(**data),allow_nan=False,separators=(",",":")))

