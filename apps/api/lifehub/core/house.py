# -*- coding: utf-8 -*-
"""买房测算：什么时候买得起、月供多少。纯函数，金额单位为元。"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Literal

from lifehub.core.finance import LoanSummary, MonthlyFlowSample, loan_summary, round_fen, round_yuan
from lifehub.sources import CostAutoRule, CostItem, HouseScenario, HousingPolicy, Loan, Repayment


def add_months(start: date, months: int) -> str:
    """start 所在月再过 months 个月，返回 YYYY-MM。"""
    total = start.year * 12 + (start.month - 1) + months
    return f"{total // 12:04d}-{total % 12 + 1:02d}"


@dataclass(frozen=True)
class HouseBaseline:
    """买房测算基准口径：默认优先账本实时银行卡余额 + 近完整月均净结余，亦可切换个人画像计划口径。"""

    basis: Literal["ledger", "plan"]
    basis_label: str
    ledger_connected: bool
    cash_source_label: str
    cash_as_of: str | None
    cash_yuan: float
    monthly_save_source_label: str
    monthly_save_yuan: float
    ledger_sample_months: tuple[str, ...]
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


def resolve_house_baseline(
    *,
    plan_cash_yuan: float,
    plan_cash_as_of: date,
    plan_monthly_save_yuan: float,
    plan_start_date: date,
    fund_balance_yuan: float,
    fund_monthly_yuan: float,
    fund_balance_as_of: date,
    fund_balance_confirmed: bool,
    fund_balance_note: str,
    ledger_balance: tuple[float, str] | None,
    ledger_samples: Sequence[MonthlyFlowSample],
    today: date,
    prefer_basis: str = "ledger",
) -> HouseBaseline:
    """解析买房测算的默认起点与现金/月存基准（纯函数）。"""
    sample_count = len(ledger_samples)
    if sample_count > 0:
        raw_inc = sum(s.income_yuan for s in ledger_samples) / sample_count
        raw_exp = sum(s.expense_yuan for s in ledger_samples) / sample_count
        l_inc: float | None = round_fen(raw_inc)
        l_exp: float | None = round_fen(raw_exp)
        l_net: float | None = round_fen(raw_inc - raw_exp)
        sample_months = tuple(s.month for s in ledger_samples)
    else:
        l_inc = l_exp = l_net = None
        sample_months = ()

    ledger_connected = ledger_balance is not None or sample_count > 0
    if prefer_basis == "ledger" and ledger_connected:
        basis: Literal["ledger", "plan"] = "ledger"
        if ledger_balance is not None:
            cash_yuan = round_fen(ledger_balance[0])
            cash_source_label = "账本银行卡最新余额"
            cash_as_of: str | None = ledger_balance[1]
        else:
            cash_yuan = round_fen(plan_cash_yuan)
            cash_source_label = "个人画像存款"
            cash_as_of = plan_cash_as_of.isoformat()

        if sample_count > 0 and l_net is not None:
            monthly_save_yuan = max(0.0, l_net)
            monthly_save_source_label = f"账本近 {sample_count} 个完整月均净结余"
            basis_label = f"账本实测（近 {sample_count} 个完整月）"
        else:
            monthly_save_yuan = round_fen(plan_monthly_save_yuan)
            monthly_save_source_label = "个人画像月结余"
            basis_label = "账本余额 + 画像月存"

        start_date = date(today.year, today.month, 1)
    else:
        basis = "plan"
        basis_label = "个人画像计划口径"
        cash_yuan = round_fen(plan_cash_yuan)
        cash_source_label = "个人画像存款"
        cash_as_of = plan_cash_as_of.isoformat()
        monthly_save_yuan = round_fen(plan_monthly_save_yuan)
        monthly_save_source_label = "个人画像月结余"
        start_date = plan_start_date

    return HouseBaseline(
        basis=basis,
        basis_label=basis_label,
        ledger_connected=ledger_connected,
        cash_source_label=cash_source_label,
        cash_as_of=cash_as_of,
        cash_yuan=cash_yuan,
        monthly_save_source_label=monthly_save_source_label,
        monthly_save_yuan=monthly_save_yuan,
        ledger_sample_months=sample_months,
        ledger_avg_income_yuan=l_inc,
        ledger_avg_expense_yuan=l_exp,
        ledger_avg_net_yuan=l_net,
        plan_cash_yuan=round_fen(plan_cash_yuan),
        plan_monthly_save_yuan=round_fen(plan_monthly_save_yuan),
        fund_balance_yuan=round_fen(fund_balance_yuan),
        fund_monthly_yuan=round_fen(fund_monthly_yuan),
        fund_balance_as_of=fund_balance_as_of,
        fund_balance_confirmed=fund_balance_confirmed,
        fund_balance_note=fund_balance_note,
        start_date=start_date,
    )


@dataclass(frozen=True)
class HouseInputs:
    price_yuan: float
    down_yuan: float
    fund_direct: bool
    cost_items: list[CostItem]
    loans: list[Loan]
    cash_yuan: float
    monthly_save_yuan: float
    fund_balance_yuan: float
    fund_monthly_yuan: float
    start_date: date
    derived_cost_keys: frozenset[str] = field(default_factory=frozenset)
    auto_cost_items: bool = True
    temp_monthly_deduction_yuan: float = 0.0
    temp_monthly_deduction_months: int = 0

    @property
    def other_costs_yuan(self) -> float:
        return sum(c.amount_yuan for c in self.cost_items if c.enabled)

    @property
    def total_need_yuan(self) -> float:
        """首付加首付以外的全部费用，也就是攒钱的目标线。"""
        return self.down_yuan + self.other_costs_yuan


@dataclass
class TimelinePoint:
    month_offset: int
    month: str
    cash_yuan: float
    fund_balance_yuan: float
    need_yuan: float
    gap_yuan: float
    is_milestone: bool


@dataclass
class HouseResult:
    inputs: HouseInputs
    months_to_ready: int | None
    ready_month: str | None
    affordable_now: bool
    cash_needed_yuan: float
    down_cash_yuan: float
    fund_balance_at_ready_yuan: float
    loans: list[tuple[Loan, LoanSummary]]
    timeline: list[TimelinePoint] = field(default_factory=list)

    @property
    def monthly_payment_yuan(self) -> float:
        """首月还款合计（各笔贷款相加）。"""
        return sum(s.first_payment_yuan for _, s in self.loans)

    @property
    def last_month_payment_yuan(self) -> float:
        return sum(s.last_payment_yuan for _, s in self.loans)

    @property
    def total_interest_yuan(self) -> float:
        return sum(s.total_interest_yuan for _, s in self.loans)

    @property
    def monthly_payment_after_fund_yuan(self) -> float:
        """办了按月冲还贷以后，月供由公积金月缴先扣，这里是从现金里实际要掏的部分。"""
        return max(0.0, self.monthly_payment_yuan - self.inputs.fund_monthly_yuan)


MAX_MONTHS = 600


def house_calc(inp: HouseInputs) -> HouseResult:
    """逐月推演：公积金直付时，首付先用公积金余额抵扣，现金只补差额；其余费用必须用现金。

    第 m 个月买得起的条件：现金 ≥ max(0, 首付 − 公积金余额) + 其余费用（不直付则首付全额用现金）。
    若设置了临时月扣项（如车贷月供），仅在前 temp_monthly_deduction_months 个月内扣除，结清后自动释放。
    """
    loans = [(loan, loan_summary(loan.principal_yuan, loan.annual_rate, loan.years * 12, loan.method)) for loan in inp.loans]

    def cash_at(m: int) -> float:
        deduct = (
            inp.temp_monthly_deduction_yuan * min(m, inp.temp_monthly_deduction_months)
            if inp.temp_monthly_deduction_yuan > 0 and inp.temp_monthly_deduction_months > 0
            else 0.0
        )
        return inp.cash_yuan + inp.monthly_save_yuan * m - deduct

    def need(m: int) -> float:
        balance = inp.fund_balance_yuan + inp.fund_monthly_yuan * m
        down_cash = max(0.0, inp.down_yuan - balance) if inp.fund_direct else inp.down_yuan
        return down_cash + inp.other_costs_yuan

    ready = None
    for m in range(MAX_MONTHS + 1):
        if cash_at(m) >= need(m):
            ready = m
            break
    if ready is None:
        horizon = 12
    else:
        horizon = min(max(ready + 6, 18), 60)
    timeline = []
    for m in range(horizon + 1):
        cash = cash_at(m)
        n = need(m)
        timeline.append(TimelinePoint(
            month_offset=m,
            month=add_months(inp.start_date, m),
            cash_yuan=round_yuan(cash),
            fund_balance_yuan=round_yuan(inp.fund_balance_yuan + inp.fund_monthly_yuan * m),
            need_yuan=round_yuan(n),
            gap_yuan=round_yuan(max(0.0, n - cash)),
            is_milestone=(m == ready),
        ))
    end = MAX_MONTHS if ready is None else ready
    return HouseResult(
        inputs=inp,
        months_to_ready=ready,
        ready_month=None if ready is None else add_months(inp.start_date, ready),
        affordable_now=ready == 0,
        cash_needed_yuan=need(end),
        down_cash_yuan=round_yuan(need(end) - inp.other_costs_yuan),
        fund_balance_at_ready_yuan=round_yuan(inp.fund_balance_yuan + inp.fund_monthly_yuan * end),
        loans=loans,
        timeline=timeline,
    )


def scenario_inputs(s: HouseScenario, start_date: date, cash_yuan: float, monthly_save_yuan: float,
                    fund_balance_yuan: float, fund_monthly_yuan: float) -> HouseInputs:
    return HouseInputs(
        price_yuan=s.price_yuan,
        down_yuan=s.down_yuan,
        fund_direct=s.fund_direct,
        cost_items=list(s.cost_items),
        loans=list(s.loans),
        cash_yuan=cash_yuan,
        monthly_save_yuan=monthly_save_yuan,
        fund_balance_yuan=fund_balance_yuan,
        fund_monthly_yuan=fund_monthly_yuan,
        start_date=start_date,
    )


def effective_auto_rule(item: CostItem) -> CostAutoRule:
    """解析费用项的生效联动规则：显式 auto_rule 优先，否则按经典 key 兼容推导。"""
    if item.auto_rule is not None:
        return item.auto_rule
    if item.key == "deed_tax":
        return "deed_tax"
    if item.key == "emergency":
        return "emergency"
    return "none"


def build_custom_scenario_loans(
    loan_yuan: float,
    fund_loan_cap_yuan: float,
    fund_rate: float,
    commercial_rate: float,
    years: int,
    repayment: Repayment,
) -> list[Loan]:
    """将贷款总额按公积金上限拆分为公积金贷款与商业贷款（纯函数）。"""
    total = max(0.0, float(loan_yuan))
    cap = max(0.0, float(fund_loan_cap_yuan))
    fund_part = min(total, cap)
    comm_part = max(0.0, total - fund_part)
    loans: list[Loan] = []
    if fund_part > 0:
        loans.append(
            Loan(kind="fund", principal_yuan=fund_part, annual_rate=fund_rate, years=years, method=repayment)
        )
    if comm_part > 0:
        loans.append(
            Loan(kind="commercial", principal_yuan=comm_part, annual_rate=commercial_rate, years=years, method=repayment)
        )
    return loans


def resolve_house_inputs(
    scenario: HouseScenario,
    base: HouseInputs,
    policy: HousingPolicy,
    *,
    down_yuan: float | None = None,
    loan_yuan: float | None = None,
    fund_loan_cap_yuan: float | None = None,
    fund_rate: float | None = None,
    commercial_rate: float | None = None,
    years: int | None = None,
    repayment: Repayment | None = None,
    other_costs_yuan: float | None = None,
    auto_cost_items: bool = True,
    custom_cost_items: list[CostItem] | None = None,
    fund_direct: bool | None = None,
    cash_yuan: float | None = None,
    monthly_save_yuan: float | None = None,
    fund_balance_yuan: float | None = None,
    fund_monthly_yuan: float | None = None,
    start_date: date | None = None,
) -> HouseInputs:
    """根据用户覆写参数拆分公积金/商贷并联动派生税费/应急金，生成最终 HouseInputs（纯函数）。"""
    def pick(override, default):
        return default if override is None else override

    loans = list(scenario.loans)
    if loan_yuan is not None or fund_loan_cap_yuan is not None:
        total = pick(loan_yuan, sum(l.principal_yuan for l in loans))
        cap = pick(fund_loan_cap_yuan, sum(l.principal_yuan for l in loans if l.kind == "fund"))
        f_rate = pick(fund_rate, next((l.annual_rate for l in loans if l.kind == "fund"), policy.housing_fund_loan.annual_rate))
        c_rate = pick(commercial_rate, next((l.annual_rate for l in loans if l.kind == "commercial"), policy.commercial_loan.annual_rate))
        yrs = pick(years, max((l.years for l in loans), default=policy.housing_fund_loan.max_years_new))
        method: Repayment = repayment or (loans[0].method if loans else "equal_installment")
        loans = build_custom_scenario_loans(total, cap, f_rate, c_rate, yrs, method)
    elif fund_rate is not None or commercial_rate is not None or years is not None or repayment is not None:
        loans = [
            l.model_copy(update={
                "annual_rate": pick(fund_rate if l.kind == "fund" else commercial_rate, l.annual_rate),
                "years": pick(years, l.years),
                "method": repayment or l.method,
            })
            for l in loans
        ]

    eff_down = pick(down_yuan, scenario.down_yuan)
    eff_price = (
        eff_down + sum(l.principal_yuan for l in loans)
        if down_yuan is not None or loan_yuan is not None
        else scenario.price_yuan
    )

    derived_keys: set[str] = set()
    if other_costs_yuan is not None:
        cost_items = [
            CostItem(
                key="other",
                label="首付以外费用（手动覆写）",
                amount_yuan=other_costs_yuan,
                enabled=True,
                auto_rule="none",
            )
        ]
        eff_auto = False
    else:
        source_items = list(custom_cost_items) if custom_cost_items is not None else list(scenario.cost_items)
        first_monthly_payment = sum(
            loan_summary(l.principal_yuan, l.annual_rate, l.years * 12, l.method).first_payment_yuan
            for l in loans
        )
        cost_items = []
        for item in source_items:
            rule = effective_auto_rule(item)
            if auto_cost_items and rule == "deed_tax":
                amount = float(round_yuan(eff_price * policy.first_home.deed_tax_rate))
                derived_keys.add(item.key)
            elif auto_cost_items and rule == "emergency":
                amount = float(max(item.amount_yuan, round_yuan(first_monthly_payment * 6)))
                derived_keys.add(item.key)
            else:
                amount = item.amount_yuan
            cost_items.append(
                CostItem(
                    key=item.key,
                    label=item.label,
                    amount_yuan=amount,
                    enabled=item.enabled,
                    auto_rule=rule,
                )
            )
        eff_auto = auto_cost_items

    return HouseInputs(
        price_yuan=eff_price,
        down_yuan=eff_down,
        fund_direct=pick(fund_direct, scenario.fund_direct),
        cost_items=cost_items,
        loans=loans,
        cash_yuan=pick(cash_yuan, base.cash_yuan),
        monthly_save_yuan=pick(monthly_save_yuan, base.monthly_save_yuan),
        fund_balance_yuan=pick(fund_balance_yuan, base.fund_balance_yuan),
        fund_monthly_yuan=pick(fund_monthly_yuan, base.fund_monthly_yuan),
        start_date=pick(start_date, base.start_date),
        derived_cost_keys=frozenset(derived_keys),
        auto_cost_items=eff_auto,
    )
