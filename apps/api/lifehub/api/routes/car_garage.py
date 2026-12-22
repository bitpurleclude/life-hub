# -*- coding: utf-8 -*-
"""汽车台 · 用车手账接口：养车成本沙盘、车辆档案、用车避坑库、提车验车与配件清单、周期维保提醒。"""
from __future__ import annotations

from datetime import date

from pydantic import BaseModel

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
from lifehub.infra.workspace_api import (
    WorkspaceRouterSpec,
    bucket_workspace_entries,
    create_workspace_router,
)
from lifehub.sources import World
from lifehub.state import StateStore

WORKSPACE_KEY = "car.garage"

_PAYLOAD_MODELS: dict[str, type[BaseModel]] = {
    "pitfall": WorkspacePitfallPayload,
    "accessory": GarageAccessoryPayload,
    "checklist": WorkspaceStagePayload,
    "schedule": GarageSchedulePayload,
}

_BUCKET_MODELS: dict[str, tuple[str, type[BaseModel]]] = {
    "pitfall": ("pitfalls", WorkspacePitfallOut),
    "accessory": ("accessories", GarageAccessoryOut),
    "checklist": ("checklists", WorkspaceStageOut),
    "schedule": ("schedules", GarageScheduleOut),
}


def _build_workspace_out(
    w: World,
    _store: StateStore,
    profile_rec: dict,
    entries: list[dict],
    today: date,
) -> CarGarageWorkspaceOut:
    merged_profile = {**default_car_garage_profile(w.root), **(profile_rec.get("payload") or {})}
    profile_out = CarGarageProfileOut.model_validate({
        **merged_profile,
        "updated_at": profile_rec.get("updated_at"),
    })
    summary_raw = summarize_car_garage(merged_profile, entries, today=today)
    buckets = bucket_workspace_entries(entries, _BUCKET_MODELS)
    return CarGarageWorkspaceOut(
        profile=profile_out,
        summary=CarGarageSummaryOut.model_validate(summary_raw),
        pitfalls=buckets["pitfalls"],
        accessories=buckets["accessories"],
        checklists=buckets["checklists"],
        schedules=buckets["schedules"],
    )


router = create_workspace_router(
    WorkspaceRouterSpec(
        prefix="/car/garage",
        tags=("car",),
        workspace_key=WORKSPACE_KEY,
        domain_label="用车",
        profile_in_model=CarGarageProfileIn,
        entry_upsert_model=CarGarageEntryUpsertIn,
        workspace_out_model=CarGarageWorkspaceOut,
        payload_models=_PAYLOAD_MODELS,
        default_profile_fn=default_car_garage_profile,
        default_entries_fn=default_car_garage_entries,
        build_output=_build_workspace_out,
        summaries={
            "get": "获取用车手账工作区（首次访问自动载入纯电筹备与用车模板）",
            "update_profile": "更新车辆档案与养车成本沙盘参数",
            "create_entry": "新增用车条目（避坑/随车配件/提车阶段/周期维保）",
            "update_entry": "更新指定用车条目",
            "delete_entry": "删除指定用车条目",
            "reset": "恢复用车手账默认筹备规划模板",
        },
        endpoint_slug="car_garage",
    )
)
