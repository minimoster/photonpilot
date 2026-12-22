"""Native and offline solver selection; never silently downgrade a tier."""
from .l0_compact import CompactAdapter
from .l1_fast import FastAdapter
from .l2_lumerical import LumericalAdapter

def select(spec):
    tier=spec.get("fidelity_tier") or ("L0_analytic" if spec["execution_mode"]=="demo" else "L2_high_fidelity_lumerical")
    return {"L0_analytic":CompactAdapter,"L1_fast_physics":FastAdapter,"L2_high_fidelity_lumerical":LumericalAdapter}[tier]()

