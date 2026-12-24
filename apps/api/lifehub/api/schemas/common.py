# -*- coding: utf-8 -*-
"""通用契约模型：系统、鉴权、总控台、待办与事项内容。"""
from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import Field

from lifehub.api.common import CamelModel
from lifehub.sources import MatterType, TaskKind, TaskStatus

DataMode = Literal["demo", "real"]
MatterStatus = Literal["on_track", "attention", "urgent"]
Urgency = Literal["high", "medium", "low"]
TxStatus = Literal["confirmed", "pending", "duplicate"]
Direction = Literal["expense", "income", "transfer", "net0", "excluded"]


# ================================================================ 系统
class MetaOut(CamelModel):
    version: str
    data_mode: DataMode
    snapshot_date: date | None          # 各事项里最新的口径日
    ledger_connected: bool              # false 表示记账接口只有演示数据
    generated_at: datetime


class FindingOut(CamelModel):
    level: str                          # error | warn | info
    code: str
    message: str
    matter: str | None = None


class ChecksOut(CamelModel):
    errors: int
    warnings: int
    findings: list[FindingOut]


class AuthStatusOut(CamelModel):
    auth_required: bool
    authenticated: bool
    username: str | None = None


class AuthLoginIn(CamelModel):
    username: str = Field(default="admin", max_length=64)
    password: str = Field(min_length=1, max_length=256)


class AuthLogoutOut(CamelModel):
    ok: bool = True


# ================================================================ 总控台
class MetricOut(CamelModel):
    label: str
    kind: Literal["money", "count", "percent", "text", "date", "month"]
    value: float | int | str


class MatterCardOut(CamelModel):
    key: str
    name: str
    type: MatterType
    route: str
    stage: str
    status: MatterStatus
    headline: str
    next_action: str
    metrics: list[MetricOut]
    as_of: date


class DecisionOut(CamelModel):
    id: str
    matter: str
    matter_name: str
    title: str
    detail: str
    proposal: str
    deadline: date | None
    days_left: int | None
    urgency: Urgency
    route: str
    status: TaskStatus


class DeadlineOut(CamelModel):
    id: str
    matter: str
    matter_name: str
    title: str
    deadline: date
    days_left: int                     # 负数表示已逾期
    note: str
    route: str


class FreshnessOut(CamelModel):
    key: str
    label: str
    matter: str | None
    as_of: date | None
    age_days: int | None
    threshold_days: int
    level: Literal["fresh", "stale"]
    hint: str


class CashflowPointOut(CamelModel):
    month: str                         # YYYY-MM
    income_yuan: float
    expense_yuan: float
    net_yuan: float
    tx_count: int


class CashflowOut(CamelModel):
    """现金流概览。plan 段是画像口径的计划数；ledger 段是账本实测数，账本没并入时为空。"""

    as_of: date | None
    income_monthly_yuan: float | None
    living_full_monthly_yuan: float | None       # 全口径月支出
    living_narrow_monthly_yuan: float | None     # 窄口径生活费
    free_monthly_yuan: float | None              # 现金月结余（全口径）
    savings_yuan: float | None
    savings_confirmed: bool | None
    savings_source: Literal["ledger", "plan"] | None = None
    savings_source_label: str | None = None
    savings_as_of: str | None = None
    car_committed_monthly_yuan: float | None     # 第一台主推车的月总支出
    after_car_monthly_yuan: float | None         # 现金月结余 − 主推车月总支出
    current_month: str | None
    month_income_yuan: float | None
    month_expense_yuan: float | None
    month_net_yuan: float | None
    expense_mom_ratio: float | None
    avg_monthly_savings_yuan: float | None       # 近 6 个月月均净结余
    in_progress_month: str | None = None         # 满月口径之外、尚在进行中的最新收支月（YYYY-MM）
    in_progress_expense_yuan: float | None = None
    in_progress_last_date: str | None = None     # 进行中月份的最新收支交易日期（YYYY-MM-DD）
    recent_months: list[CashflowPointOut]


class OverviewOut(CamelModel):
    as_of: date | None
    pending_confirm_count: int
    matters: list[MatterCardOut]
    decisions: list[DecisionOut]
    deadlines: list[DeadlineOut]
    freshness: list[FreshnessOut]
    cashflow: CashflowOut
    check_errors: int
    check_warnings: int


# ================================================================ 待办、内容
class TaskOut(CamelModel):
    id: str
    matter: str
    kind: TaskKind
    title: str
    detail: str
    proposal: str
    deadline: date | None
    days_left: int | None
    status: TaskStatus
    resolution: str
    updated_at: date | None
    as_of: date | None


class TaskListOut(CamelModel):
    items: list[TaskOut]


class TaskQuery(CamelModel):
    matter: str | None = None
    kind: TaskKind | None = None
    status: Literal["open", "done", "dismissed", "all"] = "open"


class TaskPatch(CamelModel):
    status: TaskStatus | None = None
    resolution: str | None = None       # 拍板结论；空字符串表示不改


class LogEntryOut(CamelModel):
    date: date
    version: str
    title: str
    text: str                           # Markdown


class NoteOut(CamelModel):
    key: str
    title: str
    markdown: str


class MatterContentOut(CamelModel):
    matter: str
    as_of: date
    conclusion_as_of: date | None
    conclusion_markdown: str | None
    notes: list[NoteOut]
    changelog: list[LogEntryOut]


