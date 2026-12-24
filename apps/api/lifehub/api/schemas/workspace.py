# -*- coding: utf-8 -*-
"""专题工作台契约模型：装修全案与用车手账。"""
from __future__ import annotations

from typing import Any

from pydantic import Field

from lifehub.api.common import CamelModel
from lifehub.core.car_expenses import (
    CarExpenseCategory, CarExpenseConfidence, CarExpenseGroup, CarExpenseMatchSource,
    CarExpenseOverrideAction, CarExpenseRange,
)
from lifehub.core.car_garage import (
    AccessoryCategory, AccessoryPriority, AccessoryStatus, GarageEntryKind, GarageMode, GaragePitfallCategory,
    PowerKind, ScheduleCategory, ScheduleStatus,
)
from lifehub.core.renovation import (
    FundingSource, PitfallSeverity, RenovationEntryKind, RenovationMode, RenovationNoteKind, RenovationTier,
    StageStatus, WishlistCategory, WishlistPriority, WishlistRoom, WishlistStatus,
)

# ================================================================ 专题工作台：装修全案 & 用车手账
class WorkspaceChecklistItemSchema(CamelModel):
    id: str = Field(min_length=1, max_length=64)
    text: str = Field(min_length=1, max_length=300)
    critical: bool = False
    checked: bool = False
    note: str = Field(default="", max_length=500)


class WorkspacePitfallPayload(CamelModel):
    category: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=200)
    pitfall: str = Field(default="", max_length=2000)
    strategy: str = Field(default="", max_length=2000)
    severity: PitfallSeverity = "important"
    checked: bool = False
    tags: list[str] = Field(default_factory=list)
    note: str = Field(default="", max_length=1000)


class WorkspaceStagePayload(CamelModel):
    stage_key: str = Field(default="custom", max_length=64)
    title: str = Field(min_length=1, max_length=120)
    est_days: int = Field(default=0, ge=0, le=3650)
    summary: str = Field(default="", max_length=1000)
    status: StageStatus = "pending"
    checklist: list[WorkspaceChecklistItemSchema] = Field(default_factory=list)


class WorkspacePitfallOut(WorkspacePitfallPayload):
    id: str
    sort_order: int = 0
    updated_at: str | None = None


class WorkspaceStageOut(WorkspaceStagePayload):
    id: str
    sort_order: int = 0
    updated_at: str | None = None


# ---- 房产台 · 装修全案 ----
class RenovationProfileIn(CamelModel):
    mode: RenovationMode = "planning"
    active_tier: RenovationTier = "standard"
    gross_area_sqm: float = Field(default=75.0, ge=0, le=2000)
    usable_area_sqm: float = Field(default=60.0, ge=0, le=2000)
    layout_label: str = Field(default="", max_length=120)
    style_tags: list[str] = Field(default_factory=list)
    style_notes: str = Field(default="", max_length=2000)
    living_priorities: list[str] = Field(default_factory=list)
    family_support_yuan: float = Field(default=0.0, ge=0)
    reserve_ratio: float = Field(default=0.10, ge=0, le=0.5)
    ref_house_scenario_id: str = Field(default="", max_length=64)


class RenovationProfileOut(RenovationProfileIn):
    updated_at: str | None = None


class RenovationWishlistPayload(CamelModel):
    name: str = Field(min_length=1, max_length=200)
    category: WishlistCategory = "furniture"
    room: WishlistRoom = "whole"
    priority: WishlistPriority = "standard"
    brand_model: str = Field(default="", max_length=200)
    spec_size: str = Field(default="", max_length=200)
    budget_yuan: float = Field(default=0.0, ge=0)
    actual_yuan: float | None = Field(default=None, ge=0)
    status: WishlistStatus = "planning"
    funding_source: FundingSource = "self"
    buying_tips: str = Field(default="", max_length=2000)
    reference_url: str = Field(default="", max_length=500)


class RenovationWishlistOut(RenovationWishlistPayload):
    id: str
    sort_order: int = 0
    updated_at: str | None = None


class RenovationNotePayload(CamelModel):
    note_kind: RenovationNoteKind = "style"
    title: str = Field(min_length=1, max_length=200)
    tag: str = Field(default="", max_length=64)
    spec_value: str = Field(default="", max_length=200)
    content: str = Field(default="", max_length=4000)
    link_url: str = Field(default="", max_length=500)


class RenovationNoteOut(RenovationNotePayload):
    id: str
    sort_order: int = 0
    updated_at: str | None = None


class RenovationGroupBudgetOut(CamelModel):
    key: str
    label: str
    budget_yuan: float
    count: int


class RenovationHouseRefOut(CamelModel):
    scenario_id: str
    scenario_name: str
    reserved_renovation_yuan: float
    reserved_furniture_yuan: float
    reserved_total_yuan: float
    diff_renovation_yuan: float
    diff_furniture_yuan: float
    diff_total_yuan: float


class RenovationHouseScenarioOptionOut(CamelModel):
    id: str
    name: str
    recommended: bool = False
    reserved_renovation_yuan: float
    reserved_furniture_yuan: float
    reserved_total_yuan: float


class RenovationSummaryOut(CamelModel):
    active_tier: RenovationTier
    gross_area_sqm: float
    minimal_total_yuan: float
    standard_total_yuan: float
    full_total_yuan: float
    active_subtotal_yuan: float
    reserve_yuan: float
    active_total_yuan: float
    active_hard_yuan: float
    active_furniture_yuan: float
    unit_price_yuan_per_sqm: float
    family_support_yuan: float
    self_pay_yuan: float
    house_ref: RenovationHouseRefOut | None = None
    by_category: list[RenovationGroupBudgetOut]
    by_room: list[RenovationGroupBudgetOut]
    pitfall_total: int
    pitfall_redline_count: int
    pitfall_checked_count: int
    stage_total: int
    stage_done_count: int
    checklist_total: int
    checklist_checked_count: int
    total_est_days: int
    wishlist_count: int
    note_count: int


class RenovationWorkspaceOut(CamelModel):
    profile: RenovationProfileOut
    summary: RenovationSummaryOut
    pitfalls: list[WorkspacePitfallOut]
    wishlist: list[RenovationWishlistOut]
    stages: list[WorkspaceStageOut]
    notes: list[RenovationNoteOut]
    house_scenarios_ref: list[RenovationHouseScenarioOptionOut]


class RenovationEntryUpsertIn(CamelModel):
    kind: RenovationEntryKind
    sort_order: int | None = None
    payload: dict[str, Any]


# ---- 汽车台 · 用车手账 ----
class CarGarageProfileIn(CamelModel):
    mode: GarageMode = "planning"
    vehicle_name: str = Field(default="", max_length=120)
    power_kind: PowerKind = "bev"
    purchase_price_yuan: float = Field(default=150000.0, ge=0)
    purchase_date: str = Field(default="", max_length=32)
    plate_region: str = Field(default="", max_length=64)
    odometer_km: int = Field(default=0, ge=0)
    annual_km: int = Field(default=12000, ge=0, le=200000)
    energy_per_100km: float = Field(default=14.5, ge=0, le=100)
    home_charge_ratio: float = Field(default=0.75, ge=0, le=1)
    home_elec_price_yuan: float = Field(default=0.55, ge=0, le=20)
    public_elec_price_yuan: float = Field(default=1.35, ge=0, le=20)
    fuel_price_yuan: float = Field(default=7.8, ge=0, le=50)
    phev_ev_ratio: float = Field(default=0.70, ge=0, le=1)
    phev_fuel_per_100km: float = Field(default=5.0, ge=0, le=50)
    annual_insurance_yuan: float = Field(default=4500.0, ge=0)
    monthly_parking_yuan: float = Field(default=250.0, ge=0)
    annual_maintenance_yuan: float = Field(default=600.0, ge=0)
    annual_toll_wash_yuan: float = Field(default=1200.0, ge=0)
    decision_upkeep_baseline_yuan: float = Field(default=700.0, ge=0)
    warranty_notes: str = Field(default="", max_length=2000)
    usage_notes: str = Field(default="", max_length=2000)


class CarGarageProfileOut(CarGarageProfileIn):
    updated_at: str | None = None


class GarageAccessoryPayload(CamelModel):
    name: str = Field(min_length=1, max_length=200)
    category: AccessoryCategory = "protection"
    priority: AccessoryPriority = "recommended"
    brand_model: str = Field(default="", max_length=200)
    budget_yuan: float = Field(default=0.0, ge=0)
    actual_yuan: float | None = Field(default=None, ge=0)
    status: AccessoryStatus = "planning"
    buying_tips: str = Field(default="", max_length=2000)
    reference_url: str = Field(default="", max_length=500)


class GarageAccessoryOut(GarageAccessoryPayload):
    id: str
    sort_order: int = 0
    updated_at: str | None = None


class GarageSchedulePayload(CamelModel):
    category: ScheduleCategory = "maintenance"
    title: str = Field(min_length=1, max_length=200)
    interval_months: int | None = Field(default=None, ge=0, le=240)
    interval_km: int | None = Field(default=None, ge=0, le=500000)
    last_date: str = Field(default="", max_length=32)
    last_km: int | None = Field(default=None, ge=0)
    next_due_date: str = Field(default="", max_length=32)
    est_yuan: float = Field(default=0.0, ge=0)
    status: ScheduleStatus = "planned"
    note: str = Field(default="", max_length=1000)


class GarageScheduleOut(GarageSchedulePayload):
    id: str
    sort_order: int = 0
    updated_at: str | None = None


class GarageCostBreakdownOut(CamelModel):
    key: str
    label: str
    annual_yuan: float
    monthly_yuan: float
    ratio: float


class CarGarageSummaryOut(CamelModel):
    annual_energy_yuan: float
    annual_insurance_yuan: float
    annual_parking_yuan: float
    annual_maintenance_yuan: float
    annual_toll_wash_yuan: float
    annual_total_yuan: float
    monthly_avg_yuan: float
    cost_per_km_yuan: float
    energy_cost_per_km_yuan: float
    decision_upkeep_baseline_yuan: float
    vs_decision_diff_yuan: float
    cost_breakdown: list[GarageCostBreakdownOut]
    accessories_essential_yuan: float
    accessories_recommended_yuan: float
    accessories_total_yuan: float
    accessories_count: int
    accessories_bought_count: int
    pitfall_total: int
    pitfall_redline_count: int
    pitfall_checked_count: int
    stage_total: int
    stage_done_count: int
    checklist_total: int
    checklist_checked_count: int
    schedule_total: int
    upcoming_schedule_count: int


class CarGarageWorkspaceOut(CamelModel):
    profile: CarGarageProfileOut
    summary: CarGarageSummaryOut
    pitfalls: list[WorkspacePitfallOut]
    accessories: list[GarageAccessoryOut]
    checklists: list[WorkspaceStageOut]
    schedules: list[GarageScheduleOut]


class CarGarageEntryUpsertIn(CamelModel):
    kind: GarageEntryKind
    sort_order: int | None = None
    payload: dict[str, Any]


# ---- 汽车台 · 现用车手账（从收支账本自动汇总） ----
class CarExpenseRuleSchema(CamelModel):
    keyword: str = Field(min_length=1, max_length=64)
    category: CarExpenseCategory


class CarExpenseConfigIn(CamelModel):
    vehicle_name: str = Field(default="当前现用车", max_length=120)
    plate_label: str = Field(default="", max_length=32)
    power_kind: PowerKind = "ice"
    start_date: str = Field(default="", max_length=32)
    odometer_start_km: int | None = Field(default=None, ge=0, le=2000000)
    odometer_current_km: int | None = Field(default=None, ge=0, le=2000000)
    monthly_budget_yuan: float = Field(default=0.0, ge=0)
    include_categories: list[str] = Field(default_factory=list, max_length=30)
    exclude_keywords: list[str] = Field(default_factory=list, max_length=50)
    custom_rules: list[CarExpenseRuleSchema] = Field(default_factory=list, max_length=50)


class CarExpenseConfigOut(CarExpenseConfigIn):
    updated_at: str | None = None


class CarExpenseOverrideIn(CamelModel):
    content_key: str = Field(min_length=1, max_length=500)
    action: CarExpenseOverrideAction = "include"
    category: CarExpenseCategory | None = None
    note: str = Field(default="", max_length=500)


class CarExpenseCategoryBreakdownOut(CamelModel):
    key: CarExpenseCategory
    label: str
    group: CarExpenseGroup
    hint: str
    suggested_extra: bool = False
    amount_yuan: float
    monthly_yuan: float
    ratio: float
    count: int
    last_date: str | None = None
    last_amount_yuan: float | None = None
    has_data: bool = False


class CarExpenseMonthlyPointOut(CamelModel):
    month: str
    total_yuan: float
    tx_count: int
    by_category: dict[str, float] = Field(default_factory=dict)


class CarExpenseItemOut(CamelModel):
    tx_id: int
    content_key: str
    date: str
    time: str = ""
    platform: str
    platform_label: str
    counterparty: str = ""
    item: str = ""
    summary: str = ""
    ledger_category: str = ""
    note: str = ""
    gross_amount_yuan: float
    aa_offset_yuan: float = 0.0
    amount_yuan: float
    expense_category: CarExpenseCategory
    expense_category_label: str
    match_source: CarExpenseMatchSource
    confidence: CarExpenseConfidence
    match_reason: str = ""
    override_id: str | None = None
    override_note: str = ""


class CarExpenseExcludedItemOut(CamelModel):
    tx_id: int
    content_key: str
    date: str
    time: str = ""
    platform: str
    platform_label: str
    counterparty: str = ""
    item: str = ""
    summary: str = ""
    ledger_category: str = ""
    note: str = ""
    gross_amount_yuan: float
    aa_offset_yuan: float = 0.0
    amount_yuan: float
    override_id: str | None = None
    override_note: str = ""
    match_reason: str = ""


class CarExpenseQuery(CamelModel):
    range: CarExpenseRange = "all"
    year: int | None = Field(default=None, ge=2000, le=2100)
    category: CarExpenseCategory | None = None


class CarExpenseCandidateQuery(CamelModel):
    q: str = Field(default="", max_length=100)
    month: str = Field(default="", max_length=16)
    limit: int = Field(default=30, ge=1, le=100)


class CarExpenseCandidateOut(CamelModel):
    tx_id: int
    content_key: str
    date: str
    time: str = ""
    platform: str
    platform_label: str
    counterparty: str = ""
    item: str = ""
    summary: str = ""
    ledger_category: str = ""
    note: str = ""
    amount_yuan: float
    status: str
    expense_category: CarExpenseCategory | None = None
    expense_category_label: str | None = None
    match_reason: str = ""
    override_id: str | None = None


class CarExpenseCandidatesOut(CamelModel):
    ledger_connected: bool
    items: list[CarExpenseCandidateOut] = Field(default_factory=list)


class CarExpenseWorkspaceOut(CamelModel):
    ledger_connected: bool
    config: CarExpenseConfigOut
    available_years: list[int] = Field(default_factory=list)
    active_range: CarExpenseRange
    active_year: int | None = None
    window_from: str | None = None
    window_to: str | None = None
    ledger_from: str | None = None
    ledger_to: str | None = None
    span_months: float
    is_partial_year: bool = False
    total_yuan: float
    monthly_avg_yuan: float
    annualized_yuan: float
    tx_count: int
    review_count: int
    covered_category_count: int
    total_category_count: int
    included_override_count: int
    excluded_override_count: int
    fuel_and_charging_yuan: float
    driven_km: int | None = None
    cost_per_km_yuan: float | None = None
    energy_cost_per_km_yuan: float | None = None
    planned_monthly_yuan: float
    compare_baseline_yuan: float
    compare_baseline_label: str
    vs_compare_diff_yuan: float
    by_category: list[CarExpenseCategoryBreakdownOut]
    monthly: list[CarExpenseMonthlyPointOut]
    items: list[CarExpenseItemOut]
    excluded_items: list[CarExpenseExcludedItemOut]
