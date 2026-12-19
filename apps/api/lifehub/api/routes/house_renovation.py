# -*- coding: utf-8 -*-
"""房产台 · 装修全案接口：风格定位、避坑注意点库、意向家具与主材清单、施工工序预习。"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from lifehub.api import deps
from lifehub.api.common import not_found
from lifehub.infra.workspace_api import seed_now_iso, validate_workspace_payload
from lifehub.api.routes.house import record_to_scenario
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
from lifehub.settings import Settings
from lifehub.sources import HouseScenario, World
from lifehub.state import StateStore

WORKSPACE_KEY = "house.renovation"

router = APIRouter(prefix="/house/renovation", tags=["house"])

_PAYLOAD_MODELS: dict[str, type[BaseModel]] = {
    "pitfall": WorkspacePitfallPayload,
    "wishlist": RenovationWishlistPayload,
    "stage": WorkspaceStagePayload,
    "note": RenovationNotePayload,
}


def _validate_payload(kind: str, raw: dict) -> dict:
    return validate_workspace_payload(kind, raw, _PAYLOAD_MODELS, domain_label="装修")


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
) -> RenovationWorkspaceOut:
    merged_profile = {**default_renovation_profile(), **(profile_rec.get("payload") or {})}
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

    pitfalls: list[WorkspacePitfallOut] = []
    wishlist: list[RenovationWishlistOut] = []
    stages: list[WorkspaceStageOut] = []
    notes: list[RenovationNoteOut] = []

    for rec in entries:
        common = {
            "id": rec["id"],
            "sort_order": rec["sort_order"],
            "updated_at": rec.get("updated_at"),
        }
        payload = rec.get("payload") or {}
        kind = rec.get("kind")
        if kind == "pitfall":
            pitfalls.append(WorkspacePitfallOut.model_validate({**payload, **common}))
        elif kind == "wishlist":
            wishlist.append(RenovationWishlistOut.model_validate({**payload, **common}))
        elif kind == "stage":
            stages.append(WorkspaceStageOut.model_validate({**payload, **common}))
        elif kind == "note":
            notes.append(RenovationNoteOut.model_validate({**payload, **common}))

    return RenovationWorkspaceOut(
        profile=profile_out,
        summary=RenovationSummaryOut.model_validate(summary_raw),
        pitfalls=pitfalls,
        wishlist=wishlist,
        stages=stages,
        notes=notes,
        house_scenarios_ref=house_refs,
    )


def _load_seeded(store: StateStore, settings: Settings) -> tuple[dict, list[dict]]:
    return store.ensure_workspace_seeded(
        WORKSPACE_KEY,
        default_renovation_profile(),
        default_renovation_entries(),
        now_iso=seed_now_iso(settings),
    )


@router.get("", response_model=RenovationWorkspaceOut, summary="获取装修全案工作区（首次访问自动载入默认毛坯规划模板）")
def get_renovation_workspace(
    w: World = Depends(deps.world),
    store: StateStore = Depends(deps.state),
    settings: Settings = Depends(deps.settings),
):
    profile_rec, entries = _load_seeded(store, settings)
    return _build_workspace_out(w, store, profile_rec, entries)


@router.put("/profile", response_model=RenovationWorkspaceOut, summary="更新装修风格定位、面积、档位与规划配置")
def update_renovation_profile(
    body: RenovationProfileIn,
    w: World = Depends(deps.world),
    store: StateStore = Depends(deps.state),
    settings: Settings = Depends(deps.settings),
):
    _load_seeded(store, settings)
    profile_rec = store.save_workspace_profile(WORKSPACE_KEY, body.model_dump(by_alias=False))
    entries = store.list_workspace_entries(WORKSPACE_KEY)
    return _build_workspace_out(w, store, profile_rec, entries)


@router.post("/entries", status_code=201, response_model=RenovationWorkspaceOut, summary="新增装修条目（避坑/意向清单/施工阶段/规划笔记）")
def create_renovation_entry(
    body: RenovationEntryUpsertIn,
    w: World = Depends(deps.world),
    store: StateStore = Depends(deps.state),
    settings: Settings = Depends(deps.settings),
):
    profile_rec, _entries = _load_seeded(store, settings)
    validated = _validate_payload(body.kind, body.payload)
    entry_id = f"{body.kind}-{uuid.uuid4().hex[:8]}"
    store.save_workspace_entry(
        WORKSPACE_KEY,
        entry_id,
        body.kind,
        validated,
        sort_order=body.sort_order,
    )
    entries = store.list_workspace_entries(WORKSPACE_KEY)
    return _build_workspace_out(w, store, profile_rec, entries)


@router.put("/entries/{entry_id}", response_model=RenovationWorkspaceOut, summary="更新指定装修条目（含勾选已掌握或阶段验收项）")
def update_renovation_entry(
    entry_id: str,
    body: RenovationEntryUpsertIn,
    w: World = Depends(deps.world),
    store: StateStore = Depends(deps.state),
    settings: Settings = Depends(deps.settings),
):
    profile_rec, _entries = _load_seeded(store, settings)
    existing = store.get_workspace_entry(WORKSPACE_KEY, entry_id)
    if existing is None:
        raise not_found(f"装修条目 {entry_id}")
    validated = _validate_payload(body.kind, body.payload)
    store.save_workspace_entry(
        WORKSPACE_KEY,
        entry_id,
        body.kind,
        validated,
        sort_order=body.sort_order,
    )
    entries = store.list_workspace_entries(WORKSPACE_KEY)
    return _build_workspace_out(w, store, profile_rec, entries)


@router.delete("/entries/{entry_id}", response_model=RenovationWorkspaceOut, summary="删除指定装修条目")
def delete_renovation_entry(
    entry_id: str,
    w: World = Depends(deps.world),
    store: StateStore = Depends(deps.state),
    settings: Settings = Depends(deps.settings),
):
    profile_rec, _entries = _load_seeded(store, settings)
    if not store.delete_workspace_entry(WORKSPACE_KEY, entry_id):
        raise not_found(f"装修条目 {entry_id}")
    entries = store.list_workspace_entries(WORKSPACE_KEY)
    return _build_workspace_out(w, store, profile_rec, entries)


@router.post("/reset", response_model=RenovationWorkspaceOut, summary="恢复装修全案默认毛坯规划模板")
def reset_renovation_workspace(
    w: World = Depends(deps.world),
    store: StateStore = Depends(deps.state),
    settings: Settings = Depends(deps.settings),
):
    profile_rec, entries = store.reset_workspace(
        WORKSPACE_KEY,
        default_renovation_profile(),
        default_renovation_entries(),
        now_iso=seed_now_iso(settings),
    )
    return _build_workspace_out(w, store, profile_rec, entries)
