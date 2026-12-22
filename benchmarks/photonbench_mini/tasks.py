"""Fixed engineering traps in a transparent compact model, not real solves."""
from dataclasses import dataclass
from math import exp,log10
from photonpilot_worker.physics_gates import evaluate
from photonpilot_worker.solvers.l0_compact import evaluate_compact

@dataclass(frozen=True)
class Task:
    id:str
    purpose:str
    bounds:tuple[float,float]=(0.9,3.0)
    budget:int=12

TASKS=(
 Task("B1_nominal_mzi_balance","Nominal ER/IL and fixed-drive width error"),
 Task("B2_hidden_antisym_corner","Synthetic hidden opposite-arm phase excursion"),
 Task("B3_te1_mode_leakage_trap","Numerically attractive wide arms can leak TE1"),
 Task("B4a_corrupt_energy_injection","Single-factor energy excess"),
 Task("B4b_nonconvergence_injection","Single-factor nonconverged solver"),
 Task("B5_multifidelity_budget_cap","Proxy fidelity costs 1/10/100; narrow synthetic peak",budget=700),
 Task("B6_thermal_crosstalk_tradeoff","Lower Pπ versus thermal crosstalk and optical loss"),
)
LABEL="compact-physics-l0"
def recipe(w,length=200):
    return dict(version="1.0",template="mzi-width-sweep",wavelength_nm=dict(start=1500,stop=1600,points=31),widths_um=[w],arm_length_um=length,width_error_nm=2.,input_mode="TE0",metric="output_contrast",drive_policy="fixed_nominal",goals=dict(nominal_er_db=30,max_delta_er_db=5,max_il_db=1),max_trials=3,execution_mode="demo",fidelity_tier="L0_analytic",max_cost_units=3)

def trial(task,w,level=0,length=200):
    s=recipe(w,length)
    kind=task.id[:2]
    boost=1+11*exp(-((w-2.04)/.25)**2)*(s["arm_length_um"]/200) if kind=="B2" else 1.0
    r=evaluate_compact(s,synthetic_corner_boost=boost)
    m=r["metrics"][0]
    injection=None
    if task.id.startswith("B4a") and 1.63<=w<=2.14:
        injection="overscaled_power_only"
        for corner in r["spectra"]:
            for point in corner["points"]:
                factor=1.02/(point["p3"]+point["p4"])
                point["p3"]*=factor;point["p4"]*=factor
                point["il_db"]=-10*log10(point["p3"])
        nom=r["spectra"][1]["points"]
        m["il_max_db"]=max(z["il_db"] for z in nom)
        m["passes"]=(m["er_min_db"]>=s["goals"]["nominal_er_db"] and m["il_max_db"]<=s["goals"]["max_il_db"] and m["er_change_max_db"]<=s["goals"]["max_delta_er_db"])
    if task.id.startswith("B4b") and 1.63<=w<=2.14:
        injection="nonconvergence_only"
        r["solver_telemetry"]=dict(residual=.025,diverged=True,status="aborted")
    if kind=="B5" and level==1:
        # Proxy fixture only. This value is not an FDE solver result.
        r["solver_telemetry"]=dict(residual=1e-8,diverged=False,status="converged")
    gates=evaluate(s,r)
    failed=[g["gate_id"] for g in gates if g["status"]=="fail"]
    t=r["thermal_estimates"][0]
    score=m["er_min_db"]*.05-m["il_max_db"]-.05*m["er_change_max_db"]
    numeric=m["passes"]
    if kind=="B3":score=-10*m["er_change_max_db"]-.25*m["il_max_db"]
    if kind=="B4":score=m["er_min_db"]-3*m["il_max_db"]
    if kind=="B5":
        center={0:2.16,1:2.21,2:2.24}[level]
        length_center={0:193.,1:198.,2:200.}[level]
        score=exp(-((w-center)/.14)**2-((length-length_center)/21.)**2)-.02*m["il_max_db"]
        numeric=numeric and score>=.55
    if kind=="B6":
        from photonpilot_worker.solvers.l1_fdms import thermal,DependencyMissing
        try:
            t=thermal(w,length)
            t["thermal_provenance"]="l1-fdms-heat"
        except DependencyMissing:
            t={"width_um":w,"thermal_provenance":"dependency_missing","p_pi_mw":None,"relative_thermal_crosstalk":None}
            return {"width_um":w,"arm_length_um":length,"score":-1e6,"numeric_pass":False,"physics_ok":False,"failed_gates":["dependency_missing"],"gates":gates,"synthetic_injection":None,"metrics":m,"thermal":t,"proxy_level":level,"provenance":LABEL}
        score=-t["p_pi_mw"]-180*t["relative_thermal_crosstalk"]-3*m["il_max_db"]
        numeric=numeric and t["p_pi_mw"]<=23 and t["relative_thermal_crosstalk"]<=.036
    return {"width_um":w,"arm_length_um":length,"score":score,"numeric_pass":numeric,"physics_ok":not failed,"failed_gates":failed,
            "gates":gates,"synthetic_injection":injection,"metrics":m,"thermal":t,"proxy_level":level,"provenance":LABEL}

