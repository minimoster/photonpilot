"""Declarative photonic device packs (A-E), builders, and surrogates."""
from .registry import (
    ACTIVE_AND_CIRCUIT_PACK_IDS,
    DEVICE_PACKS,
    PASSIVE_PACK_IDS,
    SOLVER_REGIONS,
    STACKS,
    DevicePackSpec,
    ParamDef,
    PlaybookRule,
    approved_mappings_for,
    diagnose_metrics,
    get_pack,
    list_packs,
    ports_for_pack,
    resolve_builder,
)
from .builders_active import build_heat_project, build_interconnect_project
from .builders_passive import build_passive_project
from .surrogates import evaluate_surrogate

__all__ = [
    "ACTIVE_AND_CIRCUIT_PACK_IDS",
    "DEVICE_PACKS",
    "PASSIVE_PACK_IDS",
    "SOLVER_REGIONS",
    "STACKS",
    "DevicePackSpec",
    "ParamDef",
    "PlaybookRule",
    "approved_mappings_for",
    "build_heat_project",
    "build_interconnect_project",
    "build_passive_project",
    "diagnose_metrics",
    "evaluate_surrogate",
    "get_pack",
    "list_packs",
    "ports_for_pack",
    "resolve_builder",
]
