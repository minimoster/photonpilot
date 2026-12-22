"""Explicit simulation tier and capability contract."""
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, Any
TIERS={"L0_analytic":1,"L1_fast_physics":10,"L2_high_fidelity_lumerical":100}

class SolverAdapter(Protocol):
    fidelity_tier:str
    estimated_unit_cost:int
    def run(self,spec:dict[str,Any],**kwargs)->dict[str,Any]: ...

@dataclass(frozen=True)
class Preflight:
    status: str
    message: str
    fidelity_tier: str
    estimated_unit_cost: int

def check_project(source, mapper, output, *, engine, require_writable=True):
    """File/mapping checks only: never load a solver, GUI, script or project."""
    if engine not in ("FDE","HEAT","FDTD"): raise ValueError("unsupported engine")
    valid_suffix={"FDE":".lms","FDTD":".fsp","HEAT":".ldev"}[engine]
    if source is None or not Path(source).is_file() or Path(source).suffix.lower()!=valid_suffix:
        raise ValueError(f"{engine} requires an existing {valid_suffix} project")
    if not isinstance(mapper,dict) or mapper.get("product")!=engine:
        raise ValueError("explicit reviewed engine mapping required")
    for k in ("upper_arm","lower_arm","width_property","length_property"):
        s=mapper.get(k)
        if not isinstance(s,str) or not s.strip() or len(s)>500:
            raise ValueError(f"missing mapping {k}")
    if mapper["upper_arm"]==mapper["lower_arm"]:raise ValueError("arm objects must be distinct")
    if engine=="FDTD":
        if mapper.get("power_normalization")!="incident_TE0" or mapper.get("drive_policy")!="fixed_nominal":
            raise ValueError("normalization and drive policy are required")
        for key in ("p3","p4"):
            row=mapper.get("outputs",{}).get(key,{})
            if not isinstance(row,dict) or any(not isinstance(row.get(k),str) or not row[k].strip() or len(row[k])>500 for k in ("object","result","wavelength_field","power_field")) or type(row.get("mode_index")) is not int or row["mode_index"]<0:
                raise ValueError(f"invalid result mapping for {key}")
    else:
        for key in ("solver_object","monitor","result"):
            if not isinstance(mapper.get(key),str) or not mapper[key].strip() or len(mapper[key])>500:
                raise ValueError(f"missing mapping {key}")
    import os
    out=Path(output)
    if not out.is_dir() or (require_writable and not os.access(out,os.W_OK)):
        raise ValueError("output directory is not writable")

