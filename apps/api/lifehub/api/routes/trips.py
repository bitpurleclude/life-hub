# -*- coding: utf-8 -*-
"""旅行 / 专项账本 API 路由。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Response

from lifehub.api import deps
from lifehub.api.common import ApiError, not_found, q
from lifehub.api.schemas.trips import (
    TripCandidateQuery,
    TripCandidatesOut,
    TripCreate,
    TripDetailOut,
    TripItemsAdd,
    TripItemsAddOut,
    TripListOut,
    TripPatch,
)
from lifehub.ledger import Ledger
from lifehub.ledger_trips import (
    add_trip_items,
    create_trip,
    delete_trip,
    get_trip_detail,
    list_trips,
    patch_trip,
    remove_trip_item,
    trip_candidates,
)

router = APIRouter(prefix="/ledger/trips", tags=["ledger"])


@router.get("", response_model=TripListOut, summary="旅行账本汇总列表与总览 KPI")
def trips_list(kind: str = "trip", led: Ledger = Depends(deps.ledger)):
    return TripListOut(**list_trips(led, kind=kind))


@router.post("", response_model=TripDetailOut, status_code=201, summary="新建行程")
def trips_create(body: TripCreate, led: Ledger = Depends(deps.ledger)):
    try:
        data = create_trip(
            led,
            name=body.name,
            destination=body.destination,
            start_date=body.start_date,
            end_date=body.end_date,
            budget_yuan=body.budget_yuan,
            companions=body.companions,
            status=body.status,
            note=body.note,
            kind=body.kind,
        )
    except ValueError as exc:
        raise ApiError(422, "validation_failed", str(exc)) from exc
    return TripDetailOut(**data)


@router.get("/{trip_id}", response_model=TripDetailOut, summary="行程详情：成本结构与明细")
def trips_detail(trip_id: int, led: Ledger = Depends(deps.ledger)):
    data = get_trip_detail(led, trip_id)
    if data is None:
        raise not_found(f"行程 #{trip_id}")
    return TripDetailOut(**data)


@router.patch("/{trip_id}", response_model=TripDetailOut, summary="编辑行程信息")
def trips_patch(trip_id: int, body: TripPatch, led: Ledger = Depends(deps.ledger)):
    try:
        data = patch_trip(led, trip_id, body.model_dump(exclude_unset=True))
    except ValueError as exc:
        raise ApiError(422, "validation_failed", str(exc)) from exc
    if data is None:
        raise not_found(f"行程 #{trip_id}")
    return TripDetailOut(**data)


@router.delete("/{trip_id}", status_code=204, summary="删除行程（仅解除关联，不删除原始交易）")
def trips_delete(trip_id: int, led: Ledger = Depends(deps.ledger)):
    if not delete_trip(led, trip_id):
        raise not_found(f"行程 #{trip_id}")
    return Response(status_code=204)


@router.get("/{trip_id}/candidates", response_model=TripCandidatesOut, summary="行程候选流水智能推荐")
def trips_candidates(trip_id: int, query: q(TripCandidateQuery), led: Ledger = Depends(deps.ledger)):
    data = trip_candidates(
        led,
        trip_id,
        days_before=query.days_before,
        days_after=query.days_after,
        query=query.q,
    )
    if data is None:
        raise not_found(f"行程 #{trip_id}")
    return TripCandidatesOut(**data)


@router.post("/{trip_id}/items", response_model=TripItemsAddOut, summary="批量将交易归入行程")
def trips_add_items(trip_id: int, body: TripItemsAdd, led: Ledger = Depends(deps.ledger)):
    try:
        res = add_trip_items(
            led,
            trip_id,
            body.tx_ids,
            role=body.role,
            bucket=body.bucket,
            source=body.source,
            note=body.note,
            reassign=body.reassign,
        )
    except KeyError as exc:
        raise not_found(str(exc)) from exc
    return TripItemsAddOut(**res)


@router.delete("/{trip_id}/items/{tx_id}", response_model=TripDetailOut, summary="将某笔交易移出行程")
def trips_remove_item(trip_id: int, tx_id: int, led: Ledger = Depends(deps.ledger)):
    data = remove_trip_item(led, trip_id, tx_id)
    if data is None:
        raise not_found(f"行程 #{trip_id}")
    return TripDetailOut(**data)
