"""Native FDTD bridge with a separate read-only preflight."""
import json,os
from pathlib import Path
from .base import Preflight,check_project
from .. import lumerical
from ..science import validate_spec

class LumericalAdapter:
    fidelity_tier="L2_high_fidelity_lumerical"
    estimated_unit_cost=100
    def preflight(self,spec,source,mapping,output,*,require_writable=True):
        validate_spec(spec)
        check_project(source,mapping,output,engine="FDTD",require_writable=require_writable)
        return Preflight("pass","Reviewed inputs are present; no solve",self.fidelity_tier,self.estimated_unit_cost)
    def run(self,spec,**kw):
        path=os.environ.get("LUMERICAL_MAPPING_FILE")
        if not path:raise RuntimeError("Explicit reviewed LUMERICAL_MAPPING_FILE is required")
        mapper=json.loads(Path(path).read_text(encoding="utf-8"))
        self.preflight(spec,kw.get("source"),mapper,kw["work_dir"])
        return lumerical.simulate(spec,kw["source"],kw["work_dir"])

