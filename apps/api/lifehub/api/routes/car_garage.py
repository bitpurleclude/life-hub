# -*- coding: utf-8 -*-
"""汽车台 · 用车手账接口：养车成本沙盘、现用车账本汇总、车辆档案、用车避坑库、提车验车与配件清单、周期维保提醒。"""
from __future__ import annotations

from datetime import date

from fastapi import Depends
from pydantic import BaseModel

from lifehub.api import deps
from lifehub.api.common import ApiError, not_found, q
from lifehub.api.schemas import (
    CarExpenseCandidateQuery,
    CarExpenseCandidatesOut,
    CarExpenseConfigIn,
    CarExpenseOverrideIn,
    CarExpenseQuery,
    CarExpenseWorkspaceOut,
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
from lifehub.core.car_expenses import (
    VALID_CAR_EXPENSE_CATEGORIES,
    build_expense_candidates,
    default_car_expense_config,
    make_override_id,
    summarize_car_expenses,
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
from lifehub.ledger import Ledger
from lifehub.sources import World
from lifehub.state import StateStore

WORKSPACE_KEY = "car.garage"
EXPENSES_WORKSPACE_KEY = "car.garage.expenses"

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


def _load_expense_config_and_overrides(w: World, store: StateStore) -> tuple[dict, list[dict]]:
    prof_rec = store.get_workspace_profile(EXPENSES_WORKSPACE_KEY)
    merged_cfg = {
        **default_car_expense_config(w.root),
        **((prof_rec or {}).get("payload") or {}),
    }
    if prof_rec is not None:
        merged_cfg["updated_at"] = prof_rec.get("updated_at")
    overrides = store.list_workspace_entries(EXPENSES_WORKSPACE_KEY, kind="tx_override")
    return merged_cfg, overrides


def _build_expense_workspace_out(
    w: World,
    store: StateStore,
    led: Ledger | None,
    today: date,
    *,
    range_key: str = "all",
    year: int | None = None,
    category: str | None = None,
) -> CarExpenseWorkspaceOut:
    cfg, overrides = _load_expense_config_and_overrides(w, store)
    garage_prof = store.get_workspace_profile(WORKSPACE_KEY)
    merged_garage = {
        **default_car_garage_profile(w.root),
        **((garage_prof or {}).get("payload") or {}),
    }
    garage_summary = summarize_car_garage(merged_garage, [], today=today)
    txs = led.expense_rows_for_classification() if led is not None else None
    raw = summarize_car_expenses(
        txs,
        cfg,
        overrides,
        ledger_connected=led is not None,
        today=today,
        range_key=range_key,  # type: ignore[arg-type]
        year=year,
        category_filter=category,
        planned_monthly_yuan=float(garage_summary["monthly_avg_yuan"]),
    )
    return CarExpenseWorkspaceOut.model_validate(raw)


@router.get(
    "/expenses",
    response_model=CarExpenseWorkspaceOut,
    summary="现用车手账：从收支账本自动识别并汇总当前车辆实付开支（12 类覆盖与人工修正）",
)
def get_car_expenses(
    query: q(CarExpenseQuery),
    w: World = Depends(deps.world),
    store: StateStore = Depends(deps.state),
    led: Ledger | None = Depends(deps.ledger_optional),
    today: date = Depends(deps.today),
):
    return _build_expense_workspace_out(
        w,
        store,
        led,
        today,
        range_key=query.range,
        year=query.year,
        category=query.category,
    )


@router.get(
    "/expenses/candidates",
    response_model=CarExpenseCandidatesOut,
    summary="检索收支账本支出流水，供手动关联或排除现用车记录",
)
def get_car_expense_candidates(
    query: q(CarExpenseCandidateQuery),
    w: World = Depends(deps.world),
    store: StateStore = Depends(deps.state),
    led: Ledger | None = Depends(deps.ledger_optional),
):
    if led is None:
        return CarExpenseCandidatesOut(ledger_connected=False, items=[])
    cfg, overrides = _load_expense_config_and_overrides(w, store)
    items = build_expense_candidates(
        led.expense_rows_for_classification(),
        cfg,
        overrides,
        q=query.q,
        month=query.month,
        limit=query.limit,
    )
    return CarExpenseCandidatesOut.model_validate({"ledger_connected": True, "items": items})


@router.put(
    "/expenses/config",
    response_model=CarExpenseWorkspaceOut,
    summary="更新现用车配置（车名、动力类型、起算日期、里程、月预算及自定义识别规则）",
)
def update_car_expense_config(
    body: CarExpenseConfigIn,
    w: World = Depends(deps.world),
    store: StateStore = Depends(deps.state),
    led: Ledger | None = Depends(deps.ledger_optional),
    today: date = Depends(deps.today),
):
    store.save_workspace_profile(EXPENSES_WORKSPACE_KEY, body.model_dump(by_alias=False))
    return _build_expense_workspace_out(w, store, led, today)


@router.put(
    "/expenses/overrides",
    response_model=CarExpenseWorkspaceOut,
    summary="手动调整单笔流水的现用车归类或排除（基于稳定 content_key，重导报表不丢失）",
)
def upsert_car_expense_override(
    body: CarExpenseOverrideIn,
    w: World = Depends(deps.world),
    store: StateStore = Depends(deps.state),
    led: Ledger | None = Depends(deps.ledger_optional),
    today: date = Depends(deps.today),
):
    if body.action == "include":
        if body.category is not None and body.category not in VALID_CAR_EXPENSE_CATEGORIES:
            raise ApiError(422, "validation_failed", f"不支持的用车支出分类：{body.category}")
        eff_cat = body.category or "other"
    else:
        eff_cat = None
    entry_id = make_override_id(body.content_key)
    store.save_workspace_entry(
        EXPENSES_WORKSPACE_KEY,
        entry_id,
        "tx_override",
        {
            "content_key": body.content_key,
            "action": body.action,
            "category": eff_cat,
            "note": body.note.strip(),
        },
    )
    return _build_expense_workspace_out(w, store, led, today)


@router.delete(
    "/expenses/overrides/{override_id}",
    response_model=CarExpenseWorkspaceOut,
    summary="移除指定流水的人工归类/排除覆盖，恢复自动识别",
)
def delete_car_expense_override(
    override_id: str,
    w: World = Depends(deps.world),
    store: StateStore = Depends(deps.state),
    led: Ledger | None = Depends(deps.ledger_optional),
    today: date = Depends(deps.today),
):
    if not store.delete_workspace_entry(EXPENSES_WORKSPACE_KEY, override_id):
        raise not_found(f"用车流水覆盖 {override_id}")
    return _build_expense_workspace_out(w, store, led, today)
