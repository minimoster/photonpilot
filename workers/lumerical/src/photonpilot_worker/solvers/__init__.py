"""Native and offline solver selection for v1 and universal v2; never silently downgrade a tier."""
from __future__ import annotations

from typing import Any

from .l0_compact import CompactAdapter
from .l1_fast import FastAdapter
from .l2_lumerical import LumericalAdapter


def select_v2(spec: dict[str, Any]):
    """Route Spec.version == '2.0' engines (FDE/EME/varFDTD/FDTD/HEAT/INTERCONNECT) through unified v2 adapters."""
    from ..device_packs import get_pack, resolve_builder
    from ..engines import ALL_V2_ENGINES, register_v2_adapters
    from ..engines.runner import select_adapter
    from ..physics_gates_v2 import effective_tier

    register_v2_adapters()
    engine = spec.get("engine")
    if engine not in ALL_V2_ENGINES:
        raise ValueError(f"No approved v2 adapter for engine '{engine}'")
    mode = spec.get("execution_mode")
    if mode not in ("demo", "lumerical"):
        raise ValueError(f"Unsupported execution_mode '{mode}'")
    tier = effective_tier(spec)
    if mode == "demo" and tier not in ("L0_analytic", "L1_fast_physics"):
        raise ValueError(f"Demo mode does not permit fidelity_tier '{tier}'")
    if mode == "lumerical" and tier != "L2_high_fidelity_lumerical":
        raise ValueError(f"Native lumerical mode requires L2_high_fidelity_lumerical, got '{tier}'")

    pack = get_pack(spec.get("device_pack", ""))
    if engine not in pack.supported_engines:
        raise ValueError(f"Engine '{engine}' is not supported for device_pack '{pack.pack_id}'")

    src = spec.get("project_source") or {}
    src_mode = src.get("mode")
    if src_mode == "parameterized_builder":
        if "asset_id" in src or spec.get("source_asset_id"):
            raise ValueError("Parameterized builder must not supply an uploaded asset")
        resolve_builder(pack.pack_id, src.get("builder_id"))
        if mode == "lumerical":
            # Verify fixed adapter registry coverage before launching native session.
            select_adapter(spec)
    elif src_mode == "uploaded_asset":
        if not src.get("asset_id") or src.get("asset_id") != spec.get("source_asset_id") or "builder_id" in src:
            raise ValueError("Invalid uploaded_asset project_source")
    else:
        raise ValueError(f"Invalid project_source mode '{src_mode}'")

    return ALL_V2_ENGINES[engine](spec)


def select(spec: dict[str, Any]):
    if spec.get("version") == "2.0":
        return select_v2(spec)
    tier = spec.get("fidelity_tier") or ("L0_analytic" if spec["execution_mode"] == "demo" else "L2_high_fidelity_lumerical")
    return {"L0_analytic": CompactAdapter, "L1_fast_physics": FastAdapter, "L2_high_fidelity_lumerical": LumericalAdapter}[tier]()
