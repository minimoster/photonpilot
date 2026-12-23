"""Native host infrastructure and v2 passive optical solver adapters."""
from __future__ import annotations

from ..device_packs import DEVICE_PACKS, PASSIVE_PACK_IDS
from .fdtd_solver import FDTDSolverAdapter
from .mode_eme_solver import ModeEMESolverAdapter
from .mode_fde_solver import ModeFDESolverAdapter
from .mode_varfdtd_solver import ModeVarFDTDSolverAdapter
from .runner import ADAPTERS
from .sparam import parse_sparam, write_sparam

PASSIVE_ENGINES = {
    "mode_fde": ModeFDESolverAdapter,
    "mode_eme": ModeEMESolverAdapter,
    "mode_varfdtd": ModeVarFDTDSolverAdapter,
    "fdtd": FDTDSolverAdapter,
}


def register_passive_adapters() -> int:
    """Populate engines.runner.ADAPTERS for all approved parameterized passive packs (A, B, C).

    Uploaded custom_project assets are intentionally NOT registered without an explicit
    operator-reviewed mapping so unapproved native targets are always refused.
    """
    added = 0
    for pack_id in PASSIVE_PACK_IDS:
        pack = DEVICE_PACKS[pack_id]
        for engine in pack.supported_engines:
            adapter_cls = PASSIVE_ENGINES.get(engine)
            if adapter_cls is None:
                continue
            for builder_id in pack.builder_ids:
                for stack_id in pack.supported_stacks:
                    key = (engine, pack_id, builder_id, stack_id)
                    if key not in ADAPTERS:
                        ADAPTERS[key] = adapter_cls()
                        added += 1
                    # Also allow omitted stack_id (defaults to soi_220nm in builders_passive).
                    key_default = (engine, pack_id, builder_id, None)
                    if key_default not in ADAPTERS:
                        ADAPTERS[key_default] = adapter_cls()
                        added += 1
    return added


register_passive_adapters()

__all__ = [
    "FDTDSolverAdapter",
    "ModeEMESolverAdapter",
    "ModeFDESolverAdapter",
    "ModeVarFDTDSolverAdapter",
    "PASSIVE_ENGINES",
    "parse_sparam",
    "register_passive_adapters",
    "write_sparam",
]
