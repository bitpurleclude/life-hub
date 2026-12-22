# -*- coding: utf-8 -*-
"""房产台 · 装修全案接口：风格定位、避坑注意点库、意向家具与主材清单、施工工序预习。"""
from __future__ import annotations

from datetime import date

from pydantic import BaseModel

from lifehub.api.schemas import (
    RenovationEntryUpsertIn,
    RenovationHouseScenarioOptionOut,
    RenovationNoteOut,
    RenovationNotePayload,
    RenovationProfileIn,
    RenovationProfileOut,
    RenovationSummaryOut,
    RenovationWishlistOut,
    RenovationWishlistPayload,
    RenovationWorkspaceOut,
    WorkspacePitfallOut,
    WorkspacePitfallPayload,
    WorkspaceStageOut,
    WorkspaceStagePayload,
)
from lifehub.core.renovation import (
    default_renovation_entries,
    default_renovation_profile,
    summarize_renovation,
)
from lifehub.infra.workspace_api import (
    WorkspaceRouterSpec,
    bucket_workspace_entries,
    create_workspace_router,
)
from lifehub.services.house_service import record_to_scenario
from lifehub.sources import HouseScenario, World
from lifehub.state import StateStore

WORKSPACE_KEY = "house.renovation"

_PAYLOAD_MODELS: dict[str, type[BaseModel]] = {
    "pitfall": WorkspacePitfallPayload,
    "wishlist": RenovationWishlistPayload,
    "stage": WorkspaceStagePayload,
    "note": RenovationNotePayload,
}

_BUCKET_MODELS: dict[str, tuple[str, type[BaseModel]]] = {
    "pitfall": ("pitfalls", WorkspacePitfallOut),
    "wishlist": ("wishlist", RenovationWishlistOut),
    "stage": ("stages", WorkspaceStageOut),
    "note": ("notes", RenovationNoteOut),
}


def _extract_house_reserved(s: HouseScenario) -> tuple[float, float]:
    reno = 0.0
    furn = 0.0
    for c in s.cost_items:
        if not c.enabled:
            continue
        if c.key == "renovation":
            reno += float(c.amount_yuan)
        elif c.key == "furniture":
            furn += float(c.amount_yuan)
    return reno, furn


def _house_scenario_refs(w: World, store: StateStore) -> list[RenovationHouseScenarioOptionOut]:
    scenarios: list[HouseScenario] = []
    if w.house is not None:
        scenarios.extend(w.house.scenarios)
    for rec in store.list_house_scenarios():
        sc, _auto_cost, _upd = record_to_scenario(rec)
        scenarios.append(sc)
    options: list[RenovationHouseScenarioOptionOut] = []
    for s in scenarios:
        reno, furn = _extract_house_reserved(s)
        options.append(
            RenovationHouseScenarioOptionOut(
                id=s.id,
                name=s.name,
                recommended=s.recommended,
                reserved_renovation_yuan=round(reno, 2),
                reserved_furniture_yuan=round(furn, 2),
                reserved_total_yuan=round(reno + furn, 2),
            )
        )
    return options


def _pick_house_ref(
    options: list[RenovationHouseScenarioOptionOut],
    preferred_id: str,
    active_tier: str,
) -> RenovationHouseScenarioOptionOut | None:
    if not options:
        return None
    if preferred_id:
        for opt in options:
            if opt.id == preferred_id:
                return opt
    # 未显式指定时：极简入住优先匹配 basic/极简方案，正常简装优先匹配含正常简装或推荐方案
    if active_tier == "minimal":
        for opt in options:
            if "basic" in opt.id or "极简" in opt.name:
                return opt
    else:
        for opt in options:
            if "简装" in opt.name and opt.reserved_total_yuan > 0:
                return opt
    for opt in options:
        if opt.recommended:
            return opt
    return options[0]


def _build_workspace_out(
    w: World,
    store: StateStore,
    profile_rec: dict,
    entries: list[dict],
    _today: date,
) -> RenovationWorkspaceOut:
    merged_profile = {**default_renovation_profile(w.root), **(profile_rec.get("payload") or {})}
    profile_out = RenovationProfileOut.model_validate({
        **merged_profile,
        "updated_at": profile_rec.get("updated_at"),
    })

    house_refs = _house_scenario_refs(w, store)
    picked_ref = _pick_house_ref(house_refs, profile_out.ref_house_scenario_id, profile_out.active_tier)

    summary_raw = summarize_renovation(
        merged_profile,
        entries,
        house_reserved_renovation_yuan=picked_ref.reserved_renovation_yuan if picked_ref else None,
        house_reserved_furniture_yuan=picked_ref.reserved_furniture_yuan if picked_ref else None,
        house_scenario_id=picked_ref.id if picked_ref else None,
        house_scenario_name=picked_ref.name if picked_ref else None,
    )
    buckets = bucket_workspace_entries(entries, _BUCKET_MODELS)

    return RenovationWorkspaceOut(
        profile=profile_out,
        summary=RenovationSummaryOut.model_validate(summary_raw),
        pitfalls=buckets["pitfalls"],
        wishlist=buckets["wishlist"],
        stages=buckets["stages"],
        notes=buckets["notes"],
        house_scenarios_ref=house_refs,
    )


router = create_workspace_router(
    WorkspaceRouterSpec(
        prefix="/house/renovation",
        tags=("house",),
        workspace_key=WORKSPACE_KEY,
        domain_label="装修",
        profile_in_model=RenovationProfileIn,
        entry_upsert_model=RenovationEntryUpsertIn,
        workspace_out_model=RenovationWorkspaceOut,
        payload_models=_PAYLOAD_MODELS,
        default_profile_fn=default_renovation_profile,
        default_entries_fn=default_renovation_entries,
        build_output=_build_workspace_out,
        summaries={
            "get": "获取装修全案工作区（首次访问自动载入默认毛坯规划模板）",
            "update_profile": "更新装修风格定位、面积、档位与规划配置",
            "create_entry": "新增装修条目（避坑/意向清单/施工阶段/规划笔记）",
            "update_entry": "更新指定装修条目（含勾选已掌握或阶段验收项）",
            "delete_entry": "删除指定装修条目",
            "reset": "恢复装修全案默认毛坯规划模板",
        },
        endpoint_slug="renovation",
    )
)
