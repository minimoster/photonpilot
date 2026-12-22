"""Optional geometry and project validation. FDE/HEAT live integrations are not run."""
from importlib.util import find_spec
from .base import Preflight,check_project
from ..science import finite,validate_spec

def geometry_preflight(g, dependency="gdsfactory"):
    if dependency not in ("gdsfactory","meep"): raise ValueError("unsupported geometry dependency")
    if find_spec(dependency) is None:
        return {"status":"dependency_missing","dependency":dependency}
    if dependency=="meep":return {"status":"not_run","dependency":dependency,"message":"No Meep solver integration is implemented"}
    if not isinstance(g,dict) or set(g)!={"gap_um","radius_um","taper_length_um","port_offset_um","width_um"}:
        raise ValueError("expected only typed geometry parameters")
    a={k:finite(v,k) for k,v in g.items()}
    checks={"min_gap":a["gap_um"]>=.20,"bend_radius":a["radius_um"]>=5,"taper_continuity":a["taper_length_um"]>=5 and .3<=a["width_um"]<=10,"port_alignment":abs(a["port_offset_um"])<=.001}
    if not all(checks.values()): return {"status":"fail","checks":checks}
    if dependency=="gdsfactory":
        import gdsfactory as gf
        # Generate an in-memory taper, verify realized endpoint widths. Never save it.
        c=gf.components.taper(length=a["taper_length_um"],width1=.50,width2=a["width_um"])
        widths=sorted(port.width for port in c.ports)
        expect=sorted([.50,a["width_um"]])
        checks["pcell_widths"]=len(widths)==2 and all(abs(x-y)<=.001 for x,y in zip(widths,expect))
    return {"status":"pass" if all(checks.values()) else "fail","checks":checks}

class FastAdapter:
    fidelity_tier="L1_fast_physics"
    estimated_unit_cost=10
    def preflight(self,spec,source,mapping,output,*,require_writable=True):
        validate_spec(spec)
        engine=mapping.get("product") if isinstance(mapping,dict) else None
        if engine not in ("FDE","HEAT"):raise ValueError("L1 requires a reviewed FDE or HEAT mapping")
        check_project(source,mapping,output,engine=engine,require_writable=require_writable)
        return Preflight("not_run","FDE/HEAT preflight only; live solver is not qualified",self.fidelity_tier,self.estimated_unit_cost)
    def run(self,spec,**kw):
        if spec["execution_mode"]=="demo":
            from .l1_fdms import simulate
            return simulate(spec)
        raise RuntimeError("Commercial L1 FDE/HEAT live adapter not_run; use explicit offline demo L1 for open EIM/FDMS")

