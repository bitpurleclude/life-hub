# -*- coding: utf-8 -*-
"""旅行 / 专项账本接口契约模型。"""
from __future__ import annotations

from typing import Literal

from pydantic import Field

from lifehub.api.common import CamelModel
from lifehub.api.schemas.ledger import TransactionOut

TripStatusLiteral = Literal["planning", "active", "settled"]
TripBucketLiteral = Literal["transport", "stay", "food", "activity", "shopping", "other"]
TripRoleLiteral = Literal["expense", "refund", "excluded"]


class TripBucketOut(CamelModel):
    bucket: TripBucketLiteral
    label: str
    amount_yuan: float
    count: int
    ratio: float


class TripRollupOut(CamelModel):
    trip_count: int
    total_gross_yuan: float
    total_refund_yuan: float
    total_aa_offset_yuan: float
    total_net_yuan: float
    avg_net_per_trip_yuan: float


class TripSummaryOut(CamelModel):
    id: int
    kind: str = "trip"
    name: str
    destination: str = ""
    start_date: str
    end_date: str
    status: TripStatusLiteral = "planning"
    note: str = ""
    days: int
    companions: int
    tx_count: int
    gross_expense_yuan: float
    refund_yuan: float
    aa_offset_yuan: float
    net_expense_yuan: float
    daily_avg_yuan: float
    per_person_yuan: float
    budget_yuan: float | None = None
    budget_diff_yuan: float | None = None
    budget_ratio: float | None = None
    buckets: list[TripBucketOut] = Field(default_factory=list)
    created_at: str
    updated_at: str


class TripTransactionOut(TransactionOut):
    role: TripRoleLiteral = "expense"
    bucket: TripBucketLiteral = "other"
    bucket_label: str = "其他"
    link_source: str = "manual"
    link_note: str = ""


class TripDetailOut(TripSummaryOut):
    transactions: list[TripTransactionOut] = Field(default_factory=list)


class TripListOut(CamelModel):
    rollup: TripRollupOut
    items: list[TripSummaryOut] = Field(default_factory=list)


class TripCreate(CamelModel):
    name: str = Field(min_length=1, max_length=60)
    destination: str = Field(default="", max_length=60)
    start_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    end_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    budget_yuan: float | None = Field(default=None, ge=0)
    companions: int = Field(default=1, ge=1, le=50)
    status: TripStatusLiteral = "planning"
    note: str = Field(default="", max_length=300)
    kind: str = Field(default="trip", max_length=24)


class TripPatch(CamelModel):
    name: str | None = Field(default=None, min_length=1, max_length=60)
    destination: str | None = Field(default=None, max_length=60)
    start_date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    end_date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    budget_yuan: float | None = Field(default=None, ge=0)
    companions: int | None = Field(default=None, ge=1, le=50)
    status: TripStatusLiteral | None = None
    note: str | None = Field(default=None, max_length=300)


class TripItemsAdd(CamelModel):
    tx_ids: list[int] = Field(min_length=1)
    role: TripRoleLiteral = "expense"
    bucket: str = ""
    source: str = "manual"
    note: str = Field(default="", max_length=200)
    reassign: bool = True


class TripItemsAddOut(CamelModel):
    added_count: int
    trip: TripDetailOut


class TripCandidateQuery(CamelModel):
    days_before: int = Field(default=14, ge=0, le=90)
    days_after: int = Field(default=5, ge=0, le=60)
    q: str = ""


class TripCandidateOut(CamelModel):
    tx: TransactionOut
    score: int
    recommended: bool
    reasons: list[str] = Field(default_factory=list)
    suggested_role: TripRoleLiteral = "expense"
    suggested_bucket: TripBucketLiteral = "other"
    assigned_trip_id: int | None = None


class TripCandidatesOut(CamelModel):
    trip_id: int
    days_before: int
    days_after: int
    items: list[TripCandidateOut] = Field(default_factory=list)
