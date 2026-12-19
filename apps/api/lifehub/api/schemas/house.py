# -*- coding: utf-8 -*-
"""买房与车房联动契约模型。"""
from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import Field

from lifehub.api.common import CamelModel
from lifehub.api.schemas.car import CarFinanceOptionOut, CarFinanceOut, PlanOptionOut, ScenarioOut
from lifehub.sources import CostAutoRule, Repayment

# ================================================================ 买房
class CostItemOut(CamelModel):
    key: str
    label: str
    amount_yuan: float
    derived: bool = False
    enabled: bool = True
    auto_rule: CostAutoRule = "none"


class CostItemIn(CamelModel):
    key: str = Field(min_length=1, max_length=40)
    label: str = Field(min_length=1, max_length=60)
    amount_yuan: float = Field(ge=0)
    enabled: bool = True
    auto_rule: CostAutoRule = "none"


class HouseBaselineOut(CamelModel):
    basis: Literal["ledger", "plan"]
    basis_label: str
    ledger_connected: bool
    cash_source_label: str
    cash_as_of: str | None
    cash_yuan: float
    monthly_save_source_label: str
    monthly_save_yuan: float
    ledger_sample_months: list[str]
    ledger_avg_income_yuan: float | None
    ledger_avg_expense_yuan: float | None
    ledger_avg_net_yuan: float | None
    plan_cash_yuan: float
    plan_monthly_save_yuan: float
    fund_balance_yuan: float
    fund_monthly_yuan: float
    fund_balance_as_of: date
    fund_balance_confirmed: bool
    fund_balance_note: str
    start_date: date


class HousePolicyMetaOut(CamelModel):
    min_down_ratio: float
    deed_tax_rate: float
    fund_annual_rate: float
    commercial_annual_rate: float
    max_years_new: int
    max_years_second_hand: int
    direct_down_payment_new_home: bool
    as_of: date


class LoanOut(CamelModel):
    kind: str
    kind_label: str
    principal_yuan: float
    annual_rate: float
    years: int
    method: Repayment
    first_payment_yuan: float
    last_month_payment_yuan: float
    total_interest_yuan: float


class TimelinePointOut(CamelModel):
    month_offset: int
    month: str
    cash_yuan: int
    fund_balance_yuan: int
    need_yuan: int                      # 当月买得起需要的现金
    gap_yuan: int                       # 还差多少
    is_milestone: bool                  # 就是买得起的那个月


class HouseInputsOut(CamelModel):
    scenario_id: str | None
    scenario_name: str | None
    price_yuan: float
    down_yuan: float
    fund_direct: bool
    cost_items: list[CostItemOut]
    cash_yuan: float
    monthly_save_yuan: float
    fund_balance_yuan: float
    fund_monthly_yuan: float
    start_date: date


class HouseResultOut(CamelModel):
    inputs: HouseInputsOut
    baseline: HouseBaselineOut
    policy: HousePolicyMetaOut
    auto_cost_items: bool = True
    months_to_ready: int | None         # None 表示 600 个月内都买不起
    ready_month: str | None             # YYYY-MM
    affordable_now: bool
    total_need_yuan: int                # 首付 + 首付以外的全部费用，攒钱的目标线
    other_costs_yuan: float             # 首付以外的费用合计（inputs.costItems 中已启用项之和）
    cash_needed_yuan: int               # 达标当月要拿出的现金
    down_cash_yuan: int                 # 首付里需要现金的部分
    fund_balance_at_ready_yuan: int
    loans: list[LoanOut]
    monthly_payment_yuan: float         # 首月还款合计
    last_month_payment_yuan: float
    monthly_payment_after_fund_yuan: float   # 公积金按月冲还贷后，现金实际要掏的月供
    total_interest_yuan: float
    timeline: list[TimelinePointOut]


class HouseScenarioOut(CamelModel):
    id: str
    name: str
    recommended: bool
    custom: bool = False
    updated_at: str | None = None
    auto_cost_items: bool = True
    price_yuan: float
    down_yuan: float
    fund_direct: bool
    cost_items: list[CostItemOut]
    loans: list[LoanOut]
    note: str
    result: HouseResultOut | None       # 按当前基准口径算出的默认结果


class HouseScenarioUpsertIn(CamelModel):
    name: str = Field(min_length=1, max_length=60)
    note: str = Field(default="", max_length=300)
    price_yuan: float = Field(gt=0)
    down_yuan: float = Field(ge=0)
    fund_direct: bool = True
    loan_yuan: float = Field(ge=0)
    fund_loan_cap_yuan: float = Field(ge=0)
    fund_rate: float = Field(ge=0, le=1)
    commercial_rate: float = Field(ge=0, le=1)
    years: int = Field(gt=0, le=40)
    repayment: Repayment = "equal_installment"
    auto_cost_items: bool = True
    cost_items: list[CostItemIn] = Field(default_factory=list, max_length=30)


class HouseScenariosOut(CamelModel):
    as_of: date
    baseline: HouseBaselineOut
    policy: HousePolicyMetaOut
    scenarios: list[HouseScenarioOut]


class HouseScenariosQuery(CamelModel):
    cashflow_basis: Literal["ledger", "plan"] = "ledger"


class HouseCalcQuery(CamelModel):
    """不给的参数沿用方案默认值；给了就覆盖。"""

    scenario_id: str | None = None
    cashflow_basis: Literal["ledger", "plan"] = "ledger"
    cash_yuan: float | None = Field(None, ge=0)
    monthly_save_yuan: float | None = Field(None, ge=0)
    fund_balance_yuan: float | None = Field(None, ge=0)
    fund_monthly_yuan: float | None = Field(None, ge=0)
    down_yuan: float | None = Field(None, ge=0)
    fund_direct: bool | None = None
    other_costs_yuan: float | None = Field(None, ge=0)        # 首付以外的全部费用合计
    auto_cost_items: bool | None = None
    cost_items_json: str | None = None                        # JSON 数组覆写首付以外费用明细（CostItemIn[]）
    loan_yuan: float | None = Field(None, ge=0)               # 贷款总额
    fund_loan_cap_yuan: float | None = Field(None, ge=0)      # 给了就把贷款拆成 公积金（不超上限）+ 商贷
    fund_rate: float | None = Field(None, ge=0, le=1)
    commercial_rate: float | None = Field(None, ge=0, le=1)
    years: int | None = Field(None, gt=0, le=40)
    repayment: Repayment | None = None
    start_date: date | None = None          # 从哪个月开始攒；不给就用当前基准起点


# ================================================================ 联动
class CarHousePlanQuery(CamelModel):
    scenario_id: str | None = None
    down_payment: float = Field(0.3, ge=0, le=1)
    plan: str = "A"
    cashflow_basis: Literal["ledger", "plan"] = "ledger"
    finance_mode: Literal["best", "standard"] = "best"
    finance_overrides_json: str | None = None
    cash_yuan: float | None = Field(None, ge=0)
    monthly_save_yuan: float | None = Field(None, ge=0)
    fund_balance_yuan: float | None = Field(None, ge=0)
    fund_monthly_yuan: float | None = Field(None, ge=0)
    down_yuan: float | None = Field(None, ge=0)
    fund_direct: bool | None = None
    other_costs_yuan: float | None = Field(None, ge=0)
    auto_cost_items: bool | None = None
    cost_items_json: str | None = None
    loan_yuan: float | None = Field(None, ge=0)
    fund_loan_cap_yuan: float | None = Field(None, ge=0)
    fund_rate: float | None = Field(None, ge=0, le=1)
    commercial_rate: float | None = Field(None, ge=0, le=1)
    years: int | None = Field(None, gt=0, le=40)
    repayment: Repayment | None = None
    start_date: date | None = None


class ReadyOut(CamelModel):
    months_to_ready: int | None
    ready_month: str | None


class CarHouseRowOut(CamelModel):
    car_id: str
    car_name: str
    status: str
    price_yuan: float
    upfront_cash_yuan: int = 0
    first_payment_yuan: int
    net_first_payment_yuan: int = 0
    subsidy_surplus_yuan: int = 0
    monthly_payment_yuan: float = 0
    monthly_total_yuan: float
    total_interest_yuan: float = 0
    below_min_down: bool = False
    min_down_payment_yuan: int | None = None
    down_payment_yuan: int = 0
    down_payment_ratio: float = 0.0
    policy_down_applied: bool = False
    active_finance_option_id: str = "standard"
    recommended_finance_option_id: str = "standard"
    finance_options: list[CarFinanceOptionOut] = Field(default_factory=list)
    months_to_ready: int | None
    ready_month: str | None
    delay_months: int | None            # 比不买车推后几个月


class CarHousePlanOut(CamelModel):
    scenario_id: str
    scenario_name: str
    basis: Literal["ledger", "plan"]
    down_payment: float
    plan: str
    finance_mode: Literal["best", "standard"] = "best"
    down_payment_options: list[float]
    plan_options: list[PlanOptionOut]
    policy_warnings: list[str]
    baseline: ReadyOut                  # 不买车
    rows: list[CarHouseRowOut]
    assumptions: list[str]


