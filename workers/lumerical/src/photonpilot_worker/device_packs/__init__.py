"""Declarative passive photonic device packs (A, B, C), builders, and surrogates."""
from .registry import (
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
from .builders_passive import build_passive_project
from .surrogates import evaluate_surrogate

__all__ = [
    "DEVICE_PACKS",
    "PASSIVE_PACK_IDS",
    "SOLVER_REGIONS",
    "STACKS",
    "DevicePackSpec",
    "ParamDef",
    "PlaybookRule",
    "approved_mappings_for",
    "build_passive_project",
    "diagnose_metrics",
    "evaluate_surrogate",
    "get_pack",
    "list_packs",
    "ports_for_pack",
    "resolve_builder",
]
