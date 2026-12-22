# -*- coding: utf-8 -*-
"""买车与选车情报雷达契约模型。"""
from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import Field

from lifehub.api.common import CamelModel

# ================================================================ 买车
class AxisOut(CamelModel):
    key: str
    name: str
    weight: float
    rubric: str


class ScoreOut(CamelModel):
    key: str
    name: str
    weight: float
    score: float
    weighted: float                     # score × weight


class CarFinanceOut(CamelModel):
    months: int
    fee_rate: float                     # 年费率；0 表示 0 息
    down_payment_yuan: int
    loan_principal_yuan: int
    purchase_tax_yuan: int
    insurance_yuan: int
    registration_yuan: int
    upfront_cash_yuan: int              # 签约当天要拿出的现金（补贴到账前）
    subsidy_yuan: int                   # 国补；方案 B 为 0
    first_payment_yuan: int             # 补贴到账后的首期（可为负，表示补贴结余）
    net_first_payment_yuan: int = 0     # 净自掏首期 = max(0, 垫付 - 国补)
    subsidy_surplus_yuan: int = 0       # 国补覆盖垫付后的现金结余 = max(0, 国补 - 垫付)
    total_interest_yuan: float
    monthly_payment_yuan: float
    monthly_total_yuan: float           # 月供 + 养车
    income_ratio: float                 # 月总支出 / 月到手
    payment_over_limit: bool
    total_over_limit: bool
    option_id: str = "standard"
    option_label: str = "常规低息"
    below_min_down: bool = False
    min_down_payment_yuan: int | None = None
    down_payment_ratio: float = 0.0
    policy_down_applied: bool = False


class CarFinanceOptionOut(CamelModel):
    id: str
    label: str
    kind: Literal["full_cash", "zero_interest", "promo_low_rate", "standard"]
    recommended: bool
    expired: bool = False
    below_min_down: bool = False
    min_down_payment_yuan: int | None = None
    down_payment_yuan: int = 0
    down_payment_ratio: float = 0.0
    policy_down_applied: bool = False
    saving_vs_standard_yuan: int = 0
    note: str = ""
    monthly_payment_yuan: float
    monthly_total_yuan: float
    total_interest_yuan: float


class CarAffordabilityCheckOut(CamelModel):
    monthly_buffer_yuan: float              # 买车后每月净结余（可为负）
    upfront_gap_yuan: float                 # 签约垫付现金与当前存款的缺口（>=0）
    first_payment_gap_yuan: float           # 补贴后首期与当前存款的缺口（>=0）
    months_to_save_upfront: int | None      # 按当前月结余攒够签约垫付还需几个月
    level: Literal["comfortable", "tight", "over_budget"]


class CarAffordabilityOut(CamelModel):
    basis: Literal["ledger", "plan"]
    basis_label: str
    cash_savings_yuan: float
    cash_savings_confirmed: bool
    cash_savings_source: Literal["ledger", "plan"] = "plan"
    cash_savings_source_label: str = "个人画像存款"
    cash_savings_as_of: str | None = None
    emergency_months: int
    emergency_reserve_yuan: float
    available_down_cash_yuan: float
    ledger_connected: bool
    ledger_sample_months: list[str]
    ledger_avg_income_yuan: float | None
    ledger_avg_expense_yuan: float | None
    ledger_avg_net_yuan: float | None
    plan_income_yuan: float
    plan_expense_yuan: float
    plan_net_yuan: float
    effective_monthly_net_yuan: float
    avg_upkeep_yuan: float
    reserve_savings_ratio: float
    comfortable_monthly_total_yuan: float
    comfortable_monthly_payment_yuan: float
    max_monthly_total_yuan: float
    max_monthly_payment_yuan: float
    red_line_payment_yuan: float
    red_line_total_yuan: float
    explanation: str


class FinancePolicyOut(CamelModel):
    summary: str = ""
    zero_interest_months: int = 0
    zero_interest_cap_yuan: float | None = None
    promo_fee_rate: float | None = None
    min_down_payment_yuan: float | None = None
    cash_discount_yuan: float = 0
    trade_in_bonus_yuan: float = 0
    adas_voucher_yuan: float = 0
    valid_until: date | None = None
    is_expired: bool = False
    days_left: int | None = None
    note: str = ""
    inherited_from_brand: bool = False


class WarrantyOut(CamelModel):
    powertrain_lifetime: bool = False
    free_maintenance_years: int = 0
    summary: str = ""
    inherited_from_brand: bool = False


class CarBrandOut(CamelModel):
    id: str
    name: str
    parent_group: str = ""
    huawei_relation: Literal["hima", "hi_plus", "qiankun", "none"] = "none"
    huawei_relation_label: str = ""
    monthly_sales: int | None = None
    sales_month: str = ""
    sales_trend: str = ""
    has_local_store: bool = False
    dealer_note: str = ""
    finance_policy: FinancePolicyOut | None = None
    warranty: WarrantyOut | None = None
    as_of: date


class CarSpecsOut(CamelModel):
    dimensions_mm: str = ""
    wheelbase_mm: int | None = None
    battery_kwh: str = ""
    cltc_km: int | None = None
    voltage_platform: str = ""
    charge_rate: str = ""
    zero_to_hundred_s: float | None = None
    cockpit: str = ""
    chassis: str = ""
    comfort: str = ""
    trunk_l: str = ""


class CarTagOut(CamelModel):
    key: str
    label: str
    category: Literal["positive", "warning", "danger", "info"]
    source: Literal["finance", "brand", "model", "policy", "market", "manual"]
    reason: str


class TagRulesOut(CamelModel):
    preferred_powertrain: Literal["bev", "phev", "reev"]
    preferred_seats: int
    prefer_huawei_adas: bool
    require_city_nca: bool
    latest_huawei_gen: str
    low_price_threshold_yuan: float
    brand_sales_warn: int
    model_sales_danger: int
    model_sales_safe: int
    promo_expiring_days: int


class CarOut(CamelModel):
    id: str
    brand_id: str | None = None
    brand_name: str = ""
    name: str
    status: str
    status_label: str
    market_stage: Literal["on_sale", "upcoming", "facelift_expected", "discontinued"] = "on_sale"
    market_stage_label: str = "在售"
    launch_window: str = ""
    facelift_note: str = ""
    body_type: str
    seats: int = 5
    powertrain_kind: Literal["bev", "phev", "reev"] = "bev"
    powertrain: str
    adas_vendor: Literal["huawei", "byd", "momenta", "self", "other"] = "other"
    adas_gen: str = ""
    adas_level: Literal["ultra", "max", "pro", "se", "non_huawei", "tbd"] = "non_huawei"
    adas_tier: str
    adas_desc: str
    city_nca: bool = False
    lidar: str = ""
    guide_price_yuan: float | None = None
    price_yuan: float
    price_as_of: date | None
    interest_free: bool
    upkeep_monthly_yuan: float
    model_monthly_sales: int | None = None
    sales_month: str = ""
    sales_status: Literal["verified", "pending_new_model", "unverified"] = "verified"
    scores: list[ScoreOut]
    weighted: float
    finance: CarFinanceOut
    finance_options: list[CarFinanceOptionOut] = Field(default_factory=list)
    active_finance_option_id: str = "standard"
    recommended_finance_option_id: str = "standard"
    affordability: CarAffordabilityCheckOut | None = None
    effective_finance_policy: FinancePolicyOut | None = None
    effective_warranty: WarrantyOut | None = None
    promo_interest_saving_yuan: int = 0
    specs: CarSpecsOut | None = None
    auto_tags: list[CarTagOut] = Field(default_factory=list)
    highlights: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    note: str
    as_of: date


class ScenarioOut(CamelModel):
    down_payment: float
    plan: str
    plan_label: str
    months: int
    fee_rate: float
    income_monthly_yuan: float


class StatusDefOut(CamelModel):
    key: str
    label: str
    order: int


class PlanOptionOut(CamelModel):
    id: str
    label: str
    description: str                 # 这个方案的前提，跟着按钮显示


class CarsOut(CamelModel):
    as_of: date
    scenario: ScenarioOut
    finance_mode: Literal["best", "standard"] = "best"
    affordability: CarAffordabilityOut
    axes: list[AxisOut]
    down_payment_options: list[float]
    plan_options: list[PlanOptionOut]
    status_definitions: list[StatusDefOut]
    body_types: dict[str, str]
    default_compare_ids: list[str] = Field(default_factory=list)
    brands: list[CarBrandOut] = Field(default_factory=list)
    cars: list[CarOut]


class CarQuery(CamelModel):
    down_payment: float = Field(0.3, ge=0, le=1)
    plan: str = "A"
    cashflow_basis: Literal["ledger", "plan"] = "ledger"
    finance_mode: Literal["best", "standard"] = "best"
    finance_overrides_json: str | None = None


class CarPrefsOut(CamelModel):
    selected_car_ids: list[str] = Field(default_factory=list)
    down_payment: float | None = None
    plan: str | None = None
    cashflow_basis: Literal["ledger", "plan"] | None = None
    finance_mode: Literal["best", "standard"] | None = None
    finance_overrides: dict[str, str] | None = None
    active_group_filter: str | None = None
    active_body_filter: str | None = None
    active_brand_filter: str | None = None
    active_stage_filter: str | None = None
    updated_at: str | None = None


class CarPrefsUpdate(CamelModel):
    selected_car_ids: list[str] | None = None
    down_payment: float | None = Field(None, ge=0, le=1)
    plan: str | None = None
    cashflow_basis: Literal["ledger", "plan"] | None = None
    finance_mode: Literal["best", "standard"] | None = None
    finance_overrides: dict[str, str] | None = None
    active_group_filter: str | None = None
    active_body_filter: str | None = None
    active_brand_filter: str | None = None
    active_stage_filter: str | None = None


class LadderStepOut(CamelModel):
    max_first_payment_yuan: float | None    # None 是兜底档
    score: float


class RedLinesOut(CamelModel):
    status: str                          # active 正式生效 | provisional 沿用但未正式恢复
    monthly_payment_yuan: float
    monthly_total_yuan: float


class CarRulesOut(CamelModel):
    as_of: date
    axes: list[AxisOut]
    purchase_ladder: list[LadderStepOut]
    ladder_scenario: dict[str, Any]
    red_lines: RedLinesOut
    tag_rules: TagRulesOut
    status_definitions: list[StatusDefOut]
    body_types: dict[str, str]


class CarFinanceQuery(CamelModel):
    """任意价格的自由测算（不依赖候选清单）。"""

    price_yuan: float = Field(gt=0)
    down_payment: float = Field(0.3, ge=0, le=1)
    plan: str = "A"
    months: int | None = Field(None, gt=0, le=120)
    interest_free: bool = False
    upkeep_monthly_yuan: float = Field(0, ge=0)


class CarFinanceCalcOut(CamelModel):
    price_yuan: float
    down_payment: float
    plan: str
    interest_free: bool
    upkeep_monthly_yuan: float
    finance: CarFinanceOut


# ---------------------------------------------------------------- 选车情报雷达
RadarModeLiteral = Literal["routine", "monthly"]
RadarCategoryLiteral = Literal["new_model", "finance", "promo", "policy", "sales", "risk", "revival"]
RadarImpactLiteral = Literal["high", "medium", "low"]
RadarConfidenceLiteral = Literal["high", "medium", "low"]
RadarItemStatusLiteral = Literal["unread", "read", "starred", "adopted", "dismissed"]
RadarSourceTierLiteral = Literal["official", "authority", "media", "community"]


class CarRadarSourceOut(CamelModel):
    title: str
    url: str
    tier: RadarSourceTierLiteral = "media"
    published_at: str | None = None


class CarRadarPatchOut(CamelModel):
    new_price_yuan: int | None = None
    guide_price_yuan: int | None = None
    cash_discount_yuan: int | None = None
    trade_in_bonus_yuan: int | None = None
    adas_voucher_yuan: int | None = None
    zero_interest_months: int | None = None
    zero_interest_cap_yuan: int | None = None
    promo_fee_rate: float | None = None
    min_down_payment_yuan: int | None = None
    valid_until: str | None = None
    model_monthly_sales: int | None = None
    brand_monthly_sales: int | None = None
    sales_month: str | None = None
    suggested_status: str | None = None
    powertrain_kind: str | None = None
    adas_desc: str | None = None
    launch_window: str | None = None


class CarRadarImpactOut(CamelModel):
    simulated_price_yuan: int | None = None
    simulated_interest_free: bool | None = None
    before_first_payment_yuan: int | None = None
    after_first_payment_yuan: int | None = None
    delta_first_payment_yuan: int | None = None
    before_monthly_payment_yuan: float | None = None
    after_monthly_payment_yuan: float | None = None
    delta_monthly_payment_yuan: float | None = None
    before_monthly_total_yuan: float | None = None
    after_monthly_total_yuan: float | None = None
    delta_monthly_total_yuan: float | None = None
    red_line_change: str | None = None
    summary: str = ""


class CarRadarItemOut(CamelModel):
    id: str
    run_id: str | None = None
    mode: RadarModeLiteral = "routine"
    category: RadarCategoryLiteral
    category_label: str
    impact: RadarImpactLiteral
    confidence: RadarConfidenceLiteral
    car_id: str | None = None
    car_name: str | None = None
    brand_id: str | None = None
    brand_name: str | None = None
    entity_name: str = ""
    title: str
    summary: str
    action_hint: str = ""
    patch: CarRadarPatchOut = Field(default_factory=CarRadarPatchOut)
    sources: list[CarRadarSourceOut] = Field(default_factory=list)
    published_at: str | None = None
    discovered_at: str
    status: RadarItemStatusLiteral
    user_note: str = ""
    updated_at: str
    impact_estimate: CarRadarImpactOut | None = None
    adopt_prompt: str = ""


class CarRadarRunOut(CamelModel):
    id: str
    mode: RadarModeLiteral
    trigger: str
    status: Literal["running", "completed", "failed"]
    model: str = ""
    started_at: str
    finished_at: str | None = None
    fetched_count: int = 0
    inserted_count: int = 0
    deduped_count: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    summary: str = ""
    error: str = ""


class CarRadarConfigOut(CamelModel):
    enabled: bool = True
    routine_interval_days: int = 3
    routine_run_time: str = "08:30"
    monthly_enabled: bool = True
    monthly_day: int = 12
    monthly_run_time: str = "09:00"
    custom_focus: str = ""
    webhook_configured: bool = False
    webhook_url_masked: str = ""
    region: str = ""
    price_min_yuan: int = 100000
    price_max_yuan: int = 250000
    target_profile: str = ""
    updated_at: str | None = None


class CarRadarConfigUpdate(CamelModel):
    enabled: bool | None = None
    routine_interval_days: int | None = Field(None, ge=1, le=30)
    routine_run_time: str | None = Field(None, pattern=r"^\d{2}:\d{2}$")
    monthly_enabled: bool | None = None
    monthly_day: int | None = Field(None, ge=1, le=28)
    monthly_run_time: str | None = Field(None, pattern=r"^\d{2}:\d{2}$")
    custom_focus: str | None = Field(None, max_length=600)
    webhook_url: str | None = Field(None, max_length=500)


class CarRadarCountsOut(CamelModel):
    total: int = 0
    unread: int = 0
    unread_high: int = 0
    starred: int = 0
    adopted: int = 0
    by_category: dict[str, int] = Field(default_factory=dict)
    by_car_active: dict[str, int] = Field(default_factory=dict)


class CarRadarStatusOut(CamelModel):
    api_configured: bool
    scheduler_active: bool
    is_running: bool
    active_run_id: str | None = None
    active_mode: RadarModeLiteral | None = None
    model_routine: str = ""
    model_monthly: str = ""
    next_routine_at: str | None = None
    next_monthly_at: str | None = None


class CarRadarQuery(CamelModel):
    category: RadarCategoryLiteral | None = None
    impact: RadarImpactLiteral | None = None
    status: Literal["active", "unread", "read", "starred", "adopted", "dismissed", "all"] = "all"
    car_id: str | None = None
    brand_id: str | None = None
    down_payment: float = Field(0.3, ge=0, le=1)
    plan: str = "A"
    limit: int = Field(100, ge=1, le=200)


class CarRadarOut(CamelModel):
    status: CarRadarStatusOut
    config: CarRadarConfigOut
    counts: CarRadarCountsOut
    runs: list[CarRadarRunOut] = Field(default_factory=list)
    items: list[CarRadarItemOut] = Field(default_factory=list)


class CarRadarRunRequest(CamelModel):
    mode: RadarModeLiteral = "routine"


class CarRadarRunTriggerOut(CamelModel):
    run: CarRadarRunOut
    accepted: bool = True
    message: str = ""


class CarRadarItemPatch(CamelModel):
    status: RadarItemStatusLiteral | None = None
    user_note: str | None = Field(None, max_length=500)


class CarRadarIngestItemIn(CamelModel):
    category: RadarCategoryLiteral = "promo"
    impact: RadarImpactLiteral = "medium"
    confidence: RadarConfidenceLiteral = "medium"
    car_id: str | None = None
    brand_id: str | None = None
    entity_name: str = ""
    title: str = Field(min_length=1, max_length=160)
    summary: str = Field(min_length=1, max_length=1000)
    action_hint: str = Field(default="", max_length=300)
    published_at: str | None = None
    patch: CarRadarPatchOut = Field(default_factory=CarRadarPatchOut)
    sources: list[CarRadarSourceOut] = Field(default_factory=list)


class CarRadarIngestIn(CamelModel):
    mode: RadarModeLiteral = "routine"
    summary: str = Field(default="", max_length=600)
    model: str = Field(default="external-agent", max_length=80)
    items: list[CarRadarIngestItemIn] = Field(default_factory=list)


class CarRadarIngestOut(CamelModel):
    run_id: str
    fetched_count: int
    inserted_count: int
    deduped_count: int
    inserted_ids: list[str] = Field(default_factory=list)


