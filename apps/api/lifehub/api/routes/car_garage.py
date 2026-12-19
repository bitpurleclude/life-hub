# -*- coding: utf-8 -*-
"""汽车台 · 用车手账接口：养车成本沙盘、车辆档案、用车避坑库、提车验车与配件清单、周期维保提醒。"""
from __future__ import annotations

from datetime import date
import uuid

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from lifehub.api import deps
from lifehub.api.common import not_found
from lifehub.infra.workspace_api import seed_now_iso, validate_workspace_payload
from lifehub.api.schemas import (
    CarGarageEntryUpsertIn,
    CarGarageProfileIn,
    CarGarageProfileOut,
    CarGarageSummaryOut,
    CarGarageWorkspaceOut,
    GarageAccessoryOut,
    GarageAccessoryPayload,
    GarageScheduleOut,
    GarageSchedulePayload,
    WorkspacePitfallOut,
    WorkspacePitfallPayload,
    WorkspaceStageOut,
    WorkspaceStagePayload,
)
from lifehub.core.car_garage import (
    default_car_garage_entries,
    default_car_garage_profile,
    summarize_car_garage,
)
from lifehub.settings import Settings
from lifehub.state import StateStore

WORKSPACE_KEY = "car.garage"

router = APIRouter(prefix="/car/garage", tags=["car"])

_PAYLOAD_MODELS: dict[str, type[BaseModel]] = {
    "pitfall": WorkspacePitfallPayload,
    "accessory": GarageAccessoryPayload,
    "checklist": WorkspaceStagePayload,
    "schedule": GarageSchedulePayload,
}


def _validate_payload(kind: str, raw: dict) -> dict:
    return validate_workspace_payload(kind, raw, _PAYLOAD_MODELS, domain_label="用车")


def _build_workspace_out(
    profile_rec: dict,
    entries: list[dict],
    today: date,
) -> CarGarageWorkspaceOut:
    merged_profile = {**default_car_garage_profile(), **(profile_rec.get("payload") or {})}
    profile_out = CarGarageProfileOut.model_validate({
        **merged_profile,
        "updated_at": profile_rec.get("updated_at"),
    })
    summary_raw = summarize_car_garage(merged_profile, entries, today=today)

    pitfalls: list[WorkspacePitfallOut] = []
    accessories: list[GarageAccessoryOut] = []
    checklists: list[WorkspaceStageOut] = []
    schedules: list[GarageScheduleOut] = []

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
        elif kind == "accessory":
            accessories.append(GarageAccessoryOut.model_validate({**payload, **common}))
        elif kind == "checklist":
            checklists.append(WorkspaceStageOut.model_validate({**payload, **common}))
        elif kind == "schedule":
            schedules.append(GarageScheduleOut.model_validate({**payload, **common}))

    return CarGarageWorkspaceOut(
        profile=profile_out,
        summary=CarGarageSummaryOut.model_validate(summary_raw),
        pitfalls=pitfalls,
        accessories=accessories,
        checklists=checklists,
        schedules=schedules,
    )


def _load_seeded(store: StateStore, settings: Settings) -> tuple[dict, list[dict]]:
    return store.ensure_workspace_seeded(
        WORKSPACE_KEY,
        default_car_garage_profile(),
        default_car_garage_entries(),
        now_iso=seed_now_iso(settings),
    )


@router.get("", response_model=CarGarageWorkspaceOut, summary="获取用车手账工作区（首次访问自动载入纯电筹备与用车模板）")
def get_car_garage_workspace(
    store: StateStore = Depends(deps.state),
    today: date = Depends(deps.today),
    settings: Settings = Depends(deps.settings),
):
    profile_rec, entries = _load_seeded(store, settings)
    return _build_workspace_out(profile_rec, entries, today)


@router.put("/profile", response_model=CarGarageWorkspaceOut, summary="更新车辆档案与养车成本沙盘参数")
def update_car_garage_profile(
    body: CarGarageProfileIn,
    store: StateStore = Depends(deps.state),
    today: date = Depends(deps.today),
    settings: Settings = Depends(deps.settings),
):
    _load_seeded(store, settings)
    profile_rec = store.save_workspace_profile(WORKSPACE_KEY, body.model_dump(by_alias=False))
    entries = store.list_workspace_entries(WORKSPACE_KEY)
    return _build_workspace_out(profile_rec, entries, today)


@router.post("/entries", status_code=201, response_model=CarGarageWorkspaceOut, summary="新增用车条目（避坑/随车配件/提车阶段/周期维保）")
def create_car_garage_entry(
    body: CarGarageEntryUpsertIn,
    store: StateStore = Depends(deps.state),
    today: date = Depends(deps.today),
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
    return _build_workspace_out(profile_rec, entries, today)


@router.put("/entries/{entry_id}", response_model=CarGarageWorkspaceOut, summary="更新指定用车条目")
def update_car_garage_entry(
    entry_id: str,
    body: CarGarageEntryUpsertIn,
    store: StateStore = Depends(deps.state),
    today: date = Depends(deps.today),
    settings: Settings = Depends(deps.settings),
):
    profile_rec, _entries = _load_seeded(store, settings)
    existing = store.get_workspace_entry(WORKSPACE_KEY, entry_id)
    if existing is None:
        raise not_found(f"用车条目 {entry_id}")
    validated = _validate_payload(body.kind, body.payload)
    store.save_workspace_entry(
        WORKSPACE_KEY,
        entry_id,
        body.kind,
        validated,
        sort_order=body.sort_order,
    )
    entries = store.list_workspace_entries(WORKSPACE_KEY)
    return _build_workspace_out(profile_rec, entries, today)


@router.delete("/entries/{entry_id}", response_model=CarGarageWorkspaceOut, summary="删除指定用车条目")
def delete_car_garage_entry(
    entry_id: str,
    store: StateStore = Depends(deps.state),
    today: date = Depends(deps.today),
    settings: Settings = Depends(deps.settings),
):
    profile_rec, _entries = _load_seeded(store, settings)
    if not store.delete_workspace_entry(WORKSPACE_KEY, entry_id):
        raise not_found(f"用车条目 {entry_id}")
    entries = store.list_workspace_entries(WORKSPACE_KEY)
    return _build_workspace_out(profile_rec, entries, today)


@router.post("/reset", response_model=CarGarageWorkspaceOut, summary="恢复用车手账默认筹备规划模板")
def reset_car_garage_workspace(
    store: StateStore = Depends(deps.state),
    today: date = Depends(deps.today),
    settings: Settings = Depends(deps.settings),
):
    profile_rec, entries = store.reset_workspace(
        WORKSPACE_KEY,
        default_car_garage_profile(),
        default_car_garage_entries(),
        now_iso=seed_now_iso(settings),
    )
    return _build_workspace_out(profile_rec, entries, today)
