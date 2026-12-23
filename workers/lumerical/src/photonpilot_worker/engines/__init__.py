"""Native host infrastructure and v2 universal optical, thermal, and circuit solver adapters."""
from __future__ import annotations

from ..device_packs import ACTIVE_AND_CIRCUIT_PACK_IDS, DEVICE_PACKS, PASSIVE_PACK_IDS
from .fdtd_solver import FDTDSolverAdapter
from .heat_solver import HeatSolverAdapter
from .interconnect_solver import InterconnectSolverAdapter
from .mode_eme_solver import ModeEMESolverAdapter
from .mode_fde_solver import ModeFDESolverAdapter
from .mode_varfdtd_solver import ModeVarFDTDSolverAdapter
from .runner import ADAPTERS
from .sparam import parse_sparam, write_sparam
from .thermal_map import read_thermal_mat, write_thermal_mat

PASSIVE_ENGINES = {
    "mode_fde": ModeFDESolverAdapter,
    "mode_eme": ModeEMESolverAdapter,
    "mode_varfdtd": ModeVarFDTDSolverAdapter,
    "fdtd": FDTDSolverAdapter,
}

ALL_V2_ENGINES = {
    **PASSIVE_ENGINES,
    "heat": HeatSolverAdapter,
    "interconnect": InterconnectSolverAdapter,
}


def register_v2_adapters() -> int:
    """Populate engines.runner.ADAPTERS for all approved parameterized device packs (A-E).

    Uploaded custom_project assets are intentionally NOT registered without an explicit
    operator-reviewed mapping so unapproved native targets are always refused.
    """
    added = 0
    for pack_id in (*PASSIVE_PACK_IDS, *ACTIVE_AND_CIRCUIT_PACK_IDS):
        pack = DEVICE_PACKS[pack_id]
        for engine in pack.supported_engines:
            adapter_cls = ALL_V2_ENGINES.get(engine)
            if adapter_cls is None:
                continue
            for builder_id in pack.builder_ids:
                for stack_id in pack.supported_stacks:
                    key = (engine, pack_id, builder_id, stack_id)
                    if key not in ADAPTERS:
                        ADAPTERS[key] = adapter_cls()
                        added += 1
                    key_default = (engine, pack_id, builder_id, None)
                    if key_default not in ADAPTERS:
                        ADAPTERS[key_default] = adapter_cls()
                        added += 1
    return added


register_passive_adapters = register_v2_adapters
register_v2_adapters()

__all__ = [
    "ALL_V2_ENGINES",
    "FDTDSolverAdapter",
    "HeatSolverAdapter",
    "InterconnectSolverAdapter",
    "ModeEMESolverAdapter",
    "ModeFDESolverAdapter",
    "ModeVarFDTDSolverAdapter",
    "PASSIVE_ENGINES",
    "parse_sparam",
    "read_thermal_mat",
    "register_passive_adapters",
    "register_v2_adapters",
    "write_sparam",
    "write_thermal_mat",
]
