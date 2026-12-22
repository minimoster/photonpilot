"""Transparent SOI 220 nm-inspired surrogate. Not fitted to a PDK or measured chip."""
from __future__ import annotations
import math
from .. import demo
from ..science import power_point,summarize,validate_spec

ASSUMPTIONS=[
    "SOI 220 nm-inspired width dispersion surrogate: dn_eff/dw = 0.008/width² per micrometre at 1550 nm, scaled linearly across wavelength; not PDK-calibrated.",
    "Ideal two-arm interference with small amplitude imbalance, quadratic detuning/loss; TE1 penalty increases quadratically beyond 2.08 µm.",
    "Fixed nominal drive, simplified thermal power/crosstalk, and hidden opposite-width corners with an assumed differential thermal offset; no native solver or measurements.",
]

def sensitivity(width,wavelength=1550):
    return .008*(1+.08*(wavelength-1550)/50)/(width*width)

def evaluate_compact(spec, *, thermal_bias=0.0, synthetic_corner_boost=1.0):
    validate_spec(spec)
    if spec["execution_mode"]!="demo":raise ValueError("compact simulation only supports offline demo")
    if not (math.isfinite(thermal_bias) and -1<=thermal_bias<=1 and math.isfinite(synthetic_corner_boost) and 1<=synthetic_corner_boost<=30):
        raise ValueError("invalid explicit synthetic perturbation")
    b=spec["wavelength_nm"];wl=[b["start"]+(b["stop"]-b["start"])*i/(b["points"]-1) for i in range(b["points"])]
    err=spec["width_error_nm"];spectra=[];hidden=[];leak=[];hleak=[];thermal=[]
    for w in spec["widths_um"]:
        te=min(.25,.092*max(0,w-2.08)**2)
        ppi=18+4.5*(w-1.55)**2
        xt=.013+.016*math.exp(-((w-1.45)/.39)**2)+.012*max(0,w-2)
        thermal.append({"width_um":w,"p_pi_mw":ppi,"relative_thermal_crosstalk":xt})
        def rows(a,b,held):
            points=[]
            for wave in wl:
                off=(wave-1550)/50
                phase=.036+.015*off
                d=sensitivity(w,wave)*(a-b)/1000
                if held:d=d*synthetic_corner_boost+(.000006+abs(thermal_bias)*.00008)*(a-b)/10
                phase+=2*math.pi*spec["arm_length_um"]*d/(wave/1000)
                t=10**(-(.24+.05*off*off+.22*(w-1.93)**2)/10)*(1-te)
                amp=.985-.004*(w-1.7)**2
                p3=t*(1+amp**2+2*amp*math.cos(phase))/4
                p4=t*(1+amp**2-2*amp*math.cos(phase))/4
                points.append(power_point(wave,p3,p4))
            return points
        for a in (-err,0,err):
            spectra.append({"width_um":w,"corner_nm":a,"points":rows(a,0,False)});leak.extend([te]*len(wl))
        for a in (-err/2,err/2):
            hidden.append({"width_um":w,"upper_offset_nm":a,"lower_offset_nm":-a,"points":rows(a,-a,True)});hleak.extend([te]*len(wl))
    r=summarize(spec,spectra,"compact-physics-l0")
    r.update(heldout_spectra=hidden,te1_leakage=leak+hleak,thermal_estimates=thermal,model_assumptions=ASSUMPTIONS,solver_adapter="compact_mzi_v1")
    return r

class CompactAdapter:
    fidelity_tier="L0_analytic"
    estimated_unit_cost=1
    def run(self,spec,**kw):
        if not spec.get("fidelity_tier"):
            return demo.simulate(spec,progress=kw.get("progress",lambda x:None),delay=kw.get("delay",0.12))
        return evaluate_compact(spec)

