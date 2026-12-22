# -*- coding: utf-8 -*-
"""金融计算：全系统唯一写公式的地方。纯函数，不读文件。金额单位一律为元。"""
from __future__ import annotations

import math
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Literal

from lifehub.sources import AutoPolicy, FinancePolicy, RedLines

FinanceMode = Literal["best", "standard"]
FinanceOptionKind = Literal["full_cash", "zero_interest", "promo_low_rate", "standard"]


def round_yuan(x: float) -> int:
    """四舍五入到元（不用逢 .5 取偶的银行家规则）。"""
    return math.floor(x + 0.5)


def round_fen(x: float) -> float:
    """金额四舍五入到分（两位小数），用于接口边界最终输出。"""
    return float(Decimal(str(x)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def round_to_0p1w(x: float) -> int:
    """首期展示口径：四舍五入到 0.1 万元，返回元。"""
    return math.floor(x / 10000 * 10 + 0.5) * 1000


def mom_ratio(current: float | None, previous: float | None) -> float | None:
    """环比变化率：(当期 - 上期) / 上期；上期为空或 0 时返回 None。"""
    if current is None or previous is None or previous == 0:
        return None
    return round((current - previous) / previous, 4)


def savings_rate(income_yuan: float, expense_yuan: float) -> float | None:
    """储蓄率：(收入 - 支出) / 收入；无收入（<= 0）时返回 None。"""
    if income_yuan <= 0:
        return None
    return round((income_yuan - expense_yuan) / income_yuan, 4)


def check_red_lines(fin: "CarFinance", red_lines: RedLines | None) -> tuple[bool, bool]:
    """统一红线判断：返回 (月供超红线, 月总支出超红线)。"""
    if red_lines is None:
        return False, False
    return (
        fin.monthly_payment_yuan > red_lines.monthly_payment_yuan,
        fin.monthly_total_yuan > red_lines.monthly_total_yuan,
    )


def _shift_month(ym: str, steps: int) -> str:
    y, mo = int(ym[:4]), int(ym[5:7])
    total = y * 12 + (mo - 1) - steps
    return f"{total // 12:04d}-{total % 12 + 1:02d}"


def align_monthly_flow(
    monthly_rows: list[dict[str, Any]],
    salary_rows: list[dict[str, Any]],
    *,
    limit: int | None = 6,
    min_complete_day: int = 25,
    drop_incomplete_tail: bool = True,
    trim_before_first_salary: bool = True,
) -> list[dict[str, Any]]:
    """按发薪周期对齐迟发工资/社保补贴归属月（纯函数，不改动原始明细日期）。"""
    if not monthly_rows:
        return []

    by_month: dict[str, dict[str, Any]] = {
        r["k"]: {
            "k": r["k"],
            "income": float(r["income"] or 0.0),
            "expense": float(r["expense"] or 0.0),
            "max_day": int(r.get("max_day") or 0),
            "n": int(r.get("n") or 0),
        }
        for r in monthly_rows
    }
    month_keys = sorted(by_month)

    pure_salary_days = sorted(int(r["d"]) for r in salary_rows if r["cat"] == "工资收入")
    first_salary_month = next((r["m"] for r in salary_rows if r["cat"] == "工资收入"), None)

    if pure_salary_days:
        mid = len(pure_salary_days) // 2
        median_day = (
            float(pure_salary_days[mid])
            if len(pure_salary_days) % 2 == 1
            else (pure_salary_days[mid - 1] + pure_salary_days[mid]) / 2.0
        )
    else:
        median_day = 0.0

    if median_day >= 20:
        received: dict[str, set[tuple[str, int]]] = {m: set() for m in month_keys}
        delayed_items: list[tuple[str, str, float]] = []
        for r in salary_rows:
            m, d, cat, amt = r["m"], int(r["d"]), r["cat"], float(r["amount"] or 0.0)
            if d <= 15:
                delayed_items.append((m, cat, amt))
            else:
                received.setdefault(m, set()).add((cat, round_yuan(amt)))

        for m, cat, amt in delayed_items:
            sig = (cat, round_yuan(amt))
            candidates = [_shift_month(m, 1), _shift_month(m, 2)]
            valid = [
                cm
                for cm in candidates
                if cm in by_month and (first_salary_month is None or cm >= first_salary_month)
            ]
            target = next((cm for cm in valid if sig not in received.get(cm, set())), None)
            if target is None and _shift_month(m, 1) in by_month:
                target = _shift_month(m, 1)
            if target is not None and m in by_month:
                by_month[m]["income"] = max(0.0, by_month[m]["income"] - amt)
                by_month[target]["income"] = by_month[target]["income"] + amt
                received.setdefault(target, set()).add(sig)

    ordered = [
        by_month[m]
        for m in month_keys
        if (not trim_before_first_salary) or first_salary_month is None or m >= first_salary_month
    ]
    if drop_incomplete_tail and len(ordered) > 1 and ordered[-1]["max_day"] < min_complete_day:
        ordered = ordered[:-1]

    sliced = ordered[-limit:] if limit else ordered
    return [
        {
            "k": r["k"],
            "income": round_fen(r["income"]),
            "expense": round_fen(r["expense"]),
            "n": r["n"],
        }
        for r in sliced
    ]


# ---------------------------------------------------------------- 购车
@dataclass(frozen=True)
class CarFinance:
    months: int
    fee_rate: float                 # 年费率（费率口径）；0 表示 0 息
    down_payment_yuan: int
    loan_principal_yuan: int
    purchase_tax_yuan: int
    insurance_yuan: int
    registration_yuan: int
    upfront_cash_yuan: int          # 签约当天要拿出的现金（补贴到账前）
    subsidy_yuan: int               # 国补；方案 B 为 0
    first_payment_yuan: int         # 补贴到账后的首期 = 垫付 − 国补（保留有符号净现金流）
    total_interest_yuan: float
    monthly_payment_yuan: float
    monthly_total_yuan: float       # 月供 + 养车
    income_ratio: float             # 月总支出 / 月到手
    net_first_payment_yuan: int = 0
    subsidy_surplus_yuan: int = 0
    option_id: str = "standard"
    option_label: str = "常规低息"
    below_min_down: bool = False
    min_down_payment_yuan: int | None = None
    down_payment_ratio: float = 0.0
    policy_down_applied: bool = False


@dataclass(frozen=True)
class CarFinanceOption:
    id: str
    label: str
    kind: FinanceOptionKind
    recommended: bool
    expired: bool
    below_min_down: bool
    min_down_payment_yuan: int | None
    saving_vs_standard_yuan: int
    note: str
    finance: CarFinance


def car_finance(
    *,
    price_yuan: float,
    policy: AutoPolicy,
    income_monthly_yuan: float,
    upkeep_monthly_yuan: float = 0,
    down_payment: float = 0.3,
    plan: str = "A",
    interest_free: bool = False,
    months: int | None = None,
) -> CarFinance:
    """首付、国补、月供。plan="A" 报废国补到账后；plan="B" 不计国补。"""
    months = months or policy.auto_loan.months_default
    down = round_yuan(price_yuan * down_payment)
    tax = round_yuan(price_yuan / (1 + policy.purchase_tax.vat_rate) * policy.purchase_tax.rate)
    insurance = round_yuan(price_yuan * policy.insurance_first_year.rate_of_price)
    registration = round_yuan(policy.registration_fee_yuan)
    principal = max(0, round_yuan(price_yuan) - down)
    sub = policy.scrappage_subsidy
    subsidy = min(round_yuan(sub.cap_yuan), round_yuan(price_yuan * sub.rate)) if plan == "A" else 0
    upfront = down + tax + insurance + registration
    first_payment = upfront - subsidy
    net_first = max(0, first_payment)
    surplus = max(0, -first_payment)
    fee = 0.0 if (interest_free or principal == 0) else policy.auto_loan.fee_rate
    interest = principal * fee * months / 12
    monthly = (principal + interest) / months if (principal > 0 and months) else 0.0
    total = monthly + upkeep_monthly_yuan
    if principal == 0:
        opt_id, opt_label = "full_cash", "全款购车"
    elif interest_free:
        yrs_txt = f"{months // 12}年" if months % 12 == 0 else f"{months}期"
        opt_id, opt_label = "zero_interest", f"{yrs_txt}0息"
    else:
        opt_id, opt_label = "standard", f"常规{fee * 100:.2f}%"
    return CarFinance(
        months=months,
        fee_rate=fee,
        down_payment_yuan=down,
        loan_principal_yuan=principal,
        purchase_tax_yuan=tax,
        insurance_yuan=insurance,
        registration_yuan=registration,
        upfront_cash_yuan=upfront,
        subsidy_yuan=subsidy,
        first_payment_yuan=first_payment,
        total_interest_yuan=interest,
        monthly_payment_yuan=monthly,
        monthly_total_yuan=total,
        income_ratio=total / income_monthly_yuan if income_monthly_yuan else 0.0,
        net_first_payment_yuan=net_first,
        subsidy_surplus_yuan=surplus,
        option_id=opt_id,
        option_label=opt_label,
        below_min_down=False,
        min_down_payment_yuan=None,
        down_payment_ratio=round(down / price_yuan, 4) if price_yuan else 0.0,
        policy_down_applied=False,
    )


def build_car_finance_options(
    *,
    price_yuan: float,
    policy: AutoPolicy,
    income_monthly_yuan: float,
    upkeep_monthly_yuan: float = 0,
    down_payment: float = 0.3,
    plan: str = "A",
    interest_free: bool = False,
    months: int | None = None,
    finance_policy: FinancePolicy | None = None,
    today: date | None = None,
    adapt_down_to_policy: bool = True,
) -> tuple[list[CarFinanceOption], str]:
    """根据车型/品牌金融政策与当前首付比例，生成全部可选金融方案并自动推荐最优方案（纯函数）。

    当 adapt_down_to_policy=True 时，若厂家免息/低息政策自带最低首付（min_down_payment_yuan）
    或免息限额（zero_interest_cap_yuan），该贴息方案会自动采用使其成立且吃满免息额度的政策首付，
    不受全局参考首付滑块限制；常规基准方案（standard）始终严格使用全局参考首付比例。
    """
    months = months or policy.auto_loan.months_default
    price_int = round_yuan(price_yuan)
    down = round_yuan(price_yuan * down_payment)
    tax = round_yuan(price_yuan / (1 + policy.purchase_tax.vat_rate) * policy.purchase_tax.rate)
    insurance = round_yuan(price_yuan * policy.insurance_first_year.rate_of_price)
    registration = round_yuan(policy.registration_fee_yuan)
    principal = max(0, price_int - down)
    sub = policy.scrappage_subsidy
    subsidy = min(round_yuan(sub.cap_yuan), round_yuan(price_yuan * sub.rate)) if plan == "A" else 0
    base_fee_rate = policy.auto_loan.fee_rate

    def _make_finance(
        fee_rate_effective: float,
        total_interest: float,
        option_id: str,
        option_label: str,
        *,
        eff_down: int = down,
        below_min_down: bool = False,
        min_down_yuan: int | None = None,
        policy_down_applied: bool = False,
    ) -> CarFinance:
        eff_principal = max(0, price_int - eff_down)
        eff_upfront = eff_down + tax + insurance + registration
        eff_first = eff_upfront - subsidy
        eff_net_first = max(0, eff_first)
        eff_surplus = max(0, -eff_first)
        monthly = (eff_principal + total_interest) / months if (eff_principal > 0 and months > 0) else 0.0
        total = monthly + upkeep_monthly_yuan
        return CarFinance(
            months=months,
            fee_rate=fee_rate_effective,
            down_payment_yuan=eff_down,
            loan_principal_yuan=eff_principal,
            purchase_tax_yuan=tax,
            insurance_yuan=insurance,
            registration_yuan=registration,
            upfront_cash_yuan=eff_upfront,
            subsidy_yuan=subsidy,
            first_payment_yuan=eff_first,
            total_interest_yuan=total_interest,
            monthly_payment_yuan=monthly,
            monthly_total_yuan=total,
            income_ratio=total / income_monthly_yuan if income_monthly_yuan else 0.0,
            net_first_payment_yuan=eff_net_first,
            subsidy_surplus_yuan=eff_surplus,
            option_id=option_id,
            option_label=option_label,
            below_min_down=below_min_down,
            min_down_payment_yuan=min_down_yuan,
            down_payment_ratio=round(eff_down / price_yuan, 4) if price_yuan else 0.0,
            policy_down_applied=policy_down_applied,
        )

    if principal == 0:
        fin = _make_finance(0.0, 0.0, "full_cash", "全款购车")
        opt = CarFinanceOption(
            id="full_cash",
            label="全款购车",
            kind="full_cash",
            recommended=True,
            expired=False,
            below_min_down=False,
            min_down_payment_yuan=None,
            saving_vs_standard_yuan=0,
            note="",
            finance=fin,
        )
        return [opt], "full_cash"

    interest_std = principal * base_fee_rate * months / 12
    std_label = f"常规{base_fee_rate * 100:.2f}%"
    std_fin = _make_finance(base_fee_rate, interest_std, "standard", std_label)
    raw_options: list[CarFinanceOption] = [
        CarFinanceOption(
            id="standard",
            label=std_label,
            kind="standard",
            recommended=False,
            expired=False,
            below_min_down=False,
            min_down_payment_yuan=None,
            saving_vs_standard_yuan=0,
            note="",
            finance=std_fin,
        )
    ]

    expired = bool(
        finance_policy is not None
        and finance_policy.valid_until is not None
        and today is not None
        and today > finance_policy.valid_until
    )
    min_down = (
        round_yuan(finance_policy.min_down_payment_yuan)
        if (finance_policy is not None and finance_policy.min_down_payment_yuan is not None)
        else None
    )

    # 1. 免息方案（全期 0 息或前 N 期 0 息；政策含最低首付或免息限额时自动适配成立首付）
    if interest_free or (finance_policy is not None and finance_policy.zero_interest_months > 0):
        free_m = min(
            months,
            finance_policy.zero_interest_months
            if (finance_policy is not None and finance_policy.zero_interest_months > 0)
            else months,
        )
        cap = finance_policy.zero_interest_cap_yuan if finance_policy is not None else None
        # 仅在全期免息（如 5 年 0 息限额 16 万）时，把首付抬升至 price - cap 以吃满 0 息额度；
        # 并且政策只做下限抬升（max(down, ...)），绝不把用户主动提高的首付往下拉低。
        cap_down = max(0, price_int - round_yuan(cap)) if (cap is not None and free_m >= months) else None
        policy_floor = max(min_down or 0, cap_down or 0)

        if adapt_down_to_policy and not expired and policy_floor > down:
            z_down = min(price_int, policy_floor)
            z_policy_applied = True
            z_below_min = False
        else:
            z_down = down
            z_policy_applied = False
            z_below_min = bool(min_down is not None and z_down < min_down)

        z_principal = max(0, price_int - z_down)
        eligible = z_principal if cap is None else min(z_principal, max(0.0, cap))
        excess = max(0.0, z_principal - eligible)
        post_rate = (
            finance_policy.promo_fee_rate
            if (finance_policy is not None and finance_policy.promo_fee_rate is not None and finance_policy.promo_fee_rate > 0)
            else base_fee_rate
        )
        interest_zero = eligible * post_rate * max(0, months - free_m) / 12 + excess * base_fee_rate * months / 12
        eff_rate = (interest_zero / (z_principal * months / 12)) if (z_principal > 0 and months > 0) else 0.0
        same_principal_std_interest = z_principal * base_fee_rate * months / 12
        saving = max(0, round_yuan(same_principal_std_interest - interest_zero))

        if free_m >= months:
            yrs_txt = f"{months // 12}年" if months % 12 == 0 else f"{months}期"
            if cap is not None and (z_policy_applied or cap < z_principal):
                cap_txt = f"（贷{int(round(eligible / 10000))}万）" if z_policy_applied else f"（≤{int(cap // 10000)}万）"
            else:
                cap_txt = ""
            z_label = f"{yrs_txt}0息{cap_txt}"
        else:
            free_txt = f"前{free_m // 12}年" if free_m % 12 == 0 else f"前{free_m}期"
            z_label = f"{free_txt}0息"

        z_pct = round(z_down / price_yuan * 100) if price_yuan else 0
        if expired:
            z_note = "政策已过期，签约前需复核"
        elif z_below_min and min_down is not None:
            z_note = f"该方案要求首付≥{min_down / 10000:.2f}万"
        elif z_policy_applied:
            if cap is not None and cap_down is not None and cap_down >= (min_down or 0) and z_down > 0:
                z_note = f"按政策首付{z_down / 10000:.2f}万({z_pct}%) · 贷满{cap / 10000:g}万0息"
            else:
                z_note = f"按政策最低首付{z_down / 10000:.2f}万({z_pct}%)"
        elif cap is not None and z_principal > cap:
            z_note = f"限额{cap / 10000:g}万享0息，超出部分按常规计息"
        else:
            z_note = ""

        if z_principal > 0 and (interest_zero < same_principal_std_interest - 0.5 or interest_free):
            z_fin = _make_finance(
                eff_rate,
                interest_zero,
                "zero_interest",
                z_label,
                eff_down=z_down,
                below_min_down=z_below_min,
                min_down_yuan=min_down,
                policy_down_applied=z_policy_applied,
            )
            raw_options.append(
                CarFinanceOption(
                    id="zero_interest",
                    label=z_label,
                    kind="zero_interest",
                    recommended=False,
                    expired=expired,
                    below_min_down=z_below_min,
                    min_down_payment_yuan=min_down,
                    saving_vs_standard_yuan=saving,
                    note=z_note,
                    finance=z_fin,
                )
            )

    # 2. 官方贴息低息方案
    if (
        finance_policy is not None
        and finance_policy.promo_fee_rate is not None
        and 0 < finance_policy.promo_fee_rate < base_fee_rate - 1e-6
    ):
        if adapt_down_to_policy and not expired and min_down is not None and min_down > down:
            low_down = min(price_int, min_down)
            low_policy_applied = True
            low_below_min = False
        else:
            low_down = down
            low_policy_applied = False
            low_below_min = bool(min_down is not None and low_down < min_down)

        low_principal = max(0, price_int - low_down)
        interest_low = low_principal * finance_policy.promo_fee_rate * months / 12
        same_principal_std = low_principal * base_fee_rate * months / 12
        saving_low = max(0, round_yuan(same_principal_std - interest_low))
        low_label = f"低息{finance_policy.promo_fee_rate * 100:.2f}%"
        low_pct = round(low_down / price_yuan * 100) if price_yuan else 0
        if expired:
            low_note = "政策已过期，签约前需复核"
        elif low_below_min and min_down is not None:
            low_note = f"该方案要求首付≥{min_down / 10000:.2f}万"
        elif low_policy_applied:
            low_note = "政策0首付起步" if low_down == 0 else f"政策最低首付{low_down / 10000:.2f}万({low_pct}%)"
        else:
            low_note = ""
        if low_principal > 0:
            low_fin = _make_finance(
                finance_policy.promo_fee_rate,
                interest_low,
                "promo_low_rate",
                low_label,
                eff_down=low_down,
                below_min_down=low_below_min,
                min_down_yuan=min_down,
                policy_down_applied=low_policy_applied,
            )
            raw_options.append(
                CarFinanceOption(
                    id="promo_low_rate",
                    label=low_label,
                    kind="promo_low_rate",
                    recommended=False,
                    expired=expired,
                    below_min_down=low_below_min,
                    min_down_payment_yuan=min_down,
                    saving_vs_standard_yuan=saving_low,
                    note=low_note,
                    finance=low_fin,
                )
            )

    eligible_opts = [o for o in raw_options if not o.expired and not o.below_min_down]
    if not eligible_opts:
        recommended_id = "standard"
    else:
        best = min(
            eligible_opts,
            key=lambda o: (round(o.finance.total_interest_yuan, 2), 0 if o.kind != "standard" else 1),
        )
        recommended_id = best.id

    options = [replace(o, recommended=(o.id == recommended_id)) for o in raw_options]
    options.sort(
        key=lambda o: (
            0 if o.recommended else (1 if o.kind != "standard" else 2),
            -o.saving_vs_standard_yuan,
            o.id,
        )
    )
    return options, recommended_id


def select_car_finance_option(
    options: list[CarFinanceOption],
    recommended_id: str,
    *,
    finance_mode: FinanceMode = "best",
    override_option_id: str | None = None,
) -> CarFinanceOption:
    """按单车覆写 > 全局模式（best 推荐最优 / standard 常规低息）从候选方案中选择生效方案。"""
    if override_option_id:
        for opt in options:
            if opt.id == override_option_id:
                return opt
    if finance_mode == "best":
        for opt in options:
            if opt.id == recommended_id:
                return opt
        return options[0]
    for opt in options:
        if opt.id == "standard":
            return opt
    return options[0]


# ---------------------------------------------------------------- 贷款（摊还口径：房贷）
@dataclass(frozen=True)
class LoanSummary:
    first_payment_yuan: float
    last_payment_yuan: float
    total_interest_yuan: float


def amortized_payment(principal_yuan: float, annual_rate: float, months: int) -> float:
    """等额本息月供。"""
    r = annual_rate / 12
    if months <= 0:
        return 0.0
    if r == 0:
        return principal_yuan / months
    return principal_yuan * r / (1 - (1 + r) ** -months)


def loan_summary(principal_yuan: float, annual_rate: float, months: int, method: str = "equal_installment") -> LoanSummary:
    """等额本息或等额本金的首月、末月还款与总利息。"""
    r = annual_rate / 12
    if principal_yuan <= 0 or months <= 0:
        return LoanSummary(0.0, 0.0, 0.0)
    if method == "equal_principal":
        part = principal_yuan / months
        return LoanSummary(part + principal_yuan * r, part + part * r, principal_yuan * r * (months + 1) / 2)
    pay = amortized_payment(principal_yuan, annual_rate, months)
    return LoanSummary(pay, pay, pay * months - principal_yuan)


def months_to_reach(start_yuan: float, monthly_yuan: float, target_yuan: float, max_months: int = 600) -> int | None:
    """每月存 monthly，几个月后从 start 攒到 target；超过 max_months 返回 None。"""
    if start_yuan >= target_yuan:
        return 0
    if monthly_yuan <= 0:
        return None
    for m in range(1, max_months + 1):
        if start_yuan + monthly_yuan * m >= target_yuan:
            return m
    return None


# ---------------------------------------------------------------- 购车可负担能力（联动存款 + 流水）
@dataclass(frozen=True)
class MonthlyFlowSample:
    month: str
    income_yuan: float
    expense_yuan: float


@dataclass(frozen=True)
class ResolvedCashSavings:
    """解析后的当前可用现金存款（统一账本银行卡最新余额与个人画像口径）。"""

    yuan: float
    source: Literal["ledger", "plan"]
    source_label: str
    as_of: str | None
    confirmed: bool


def resolve_cash_savings(
    *,
    plan_cash_yuan: float,
    plan_cash_as_of: date | str | None,
    plan_cash_confirmed: bool,
    ledger_balance: tuple[float, str] | None,
    prefer_ledger: bool = True,
) -> ResolvedCashSavings:
    """优先采用账本银行卡最新余额；未接账本或切到计划口径时回退个人画像存款。"""
    if prefer_ledger and ledger_balance is not None:
        return ResolvedCashSavings(
            yuan=round_fen(ledger_balance[0]),
            source="ledger",
            source_label="账本银行卡最新余额",
            as_of=str(ledger_balance[1]),
            confirmed=True,
        )
    as_of_str = (
        plan_cash_as_of.isoformat()
        if isinstance(plan_cash_as_of, date)
        else (str(plan_cash_as_of) if plan_cash_as_of else None)
    )
    return ResolvedCashSavings(
        yuan=round_fen(plan_cash_yuan),
        source="plan",
        source_label="个人画像存款",
        as_of=as_of_str,
        confirmed=bool(plan_cash_confirmed),
    )


@dataclass(frozen=True)
class CarAffordability:
    basis: str                              # "ledger" | "plan"
    basis_label: str
    cash_savings_yuan: float
    cash_savings_confirmed: bool
    emergency_months: int
    emergency_reserve_yuan: float
    available_down_cash_yuan: float
    ledger_connected: bool
    ledger_sample_months: tuple[str, ...]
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
    cash_savings_source: Literal["ledger", "plan"] = "plan"
    cash_savings_source_label: str = "个人画像存款"
    cash_savings_as_of: str | None = None


@dataclass(frozen=True)
class CarAffordabilityCheck:
    monthly_buffer_yuan: float
    upfront_gap_yuan: float
    first_payment_gap_yuan: float
    months_to_save_upfront: int | None
    level: str                              # "comfortable" | "tight" | "over_budget"


def car_affordability(
    *,
    cash_savings_yuan: float,
    cash_savings_confirmed: bool,
    plan_income_yuan: float,
    plan_expense_yuan: float,
    plan_net_yuan: float,
    ledger_samples: list[MonthlyFlowSample] | tuple[MonthlyFlowSample, ...],
    avg_upkeep_yuan: float,
    red_line_payment_yuan: float,
    red_line_total_yuan: float,
    prefer_basis: str = "ledger",
    emergency_months: int = 3,
    reserve_savings_ratio: float = 0.20,
    plan_cash_as_of: date | str | None = None,
    ledger_balance: tuple[float, str] | None = None,
) -> CarAffordability:
    """结合现有现金存款（账本模式下优先账本银行卡最新余额）与近月完整流水，计算稳健/极限可负担月供。"""
    has_samples = len(ledger_samples) > 0
    ledger_connected = has_samples or ledger_balance is not None
    if has_samples:
        n = len(ledger_samples)
        l_inc = sum(s.income_yuan for s in ledger_samples) / n
        l_exp = sum(s.expense_yuan for s in ledger_samples) / n
        l_net = l_inc - l_exp
        sample_months = tuple(s.month for s in ledger_samples)
    else:
        l_inc = l_exp = l_net = None
        sample_months = ()

    use_ledger_samples = prefer_basis == "ledger" and has_samples and l_exp is not None and l_net is not None
    use_ledger_basis = prefer_basis == "ledger" and ledger_connected
    cash_resolved = resolve_cash_savings(
        plan_cash_yuan=cash_savings_yuan,
        plan_cash_as_of=plan_cash_as_of,
        plan_cash_confirmed=cash_savings_confirmed,
        ledger_balance=ledger_balance,
        prefer_ledger=use_ledger_basis,
    )

    if use_ledger_samples and l_exp is not None and l_net is not None:
        basis = "ledger"
        basis_label = f"账本近 {len(sample_months)} 个完整月实测"
        ref_expense = l_exp
        eff_net = max(0.0, l_net)
    elif use_ledger_basis:
        basis = "ledger"
        basis_label = "账本余额 + 画像月存"
        ref_expense = plan_expense_yuan
        eff_net = max(0.0, plan_net_yuan)
    else:
        basis = "plan"
        basis_label = "个人画像计划口径"
        ref_expense = plan_expense_yuan
        eff_net = max(0.0, plan_net_yuan)

    emergency = ref_expense * emergency_months
    available_down = max(0.0, cash_resolved.yuan - emergency)

    comfortable_total = min(eff_net * (1.0 - reserve_savings_ratio), red_line_total_yuan)
    comfortable_payment = max(0.0, min(comfortable_total - avg_upkeep_yuan, red_line_payment_yuan))

    max_total = min(eff_net, red_line_total_yuan)
    max_payment = max(0.0, min(max_total - avg_upkeep_yuan, red_line_payment_yuan))

    if use_ledger_samples:
        explanation = (
            f"按 {sample_months[0]}—{sample_months[-1]} 实测月均净结余 ¥{eff_net:,.0f}，"
            f"预留 {int(reserve_savings_ratio * 100)}% 储蓄缓冲并扣除参考养车 ¥{avg_upkeep_yuan:,.0f}/月，"
            f"受月供红线 ¥{red_line_payment_yuan:,.0f} 约束。"
        )
    else:
        explanation = (
            f"按个人画像保守月结余 ¥{eff_net:,.0f}，"
            f"预留 {int(reserve_savings_ratio * 100)}% 储蓄缓冲并扣除参考养车 ¥{avg_upkeep_yuan:,.0f}/月，"
            f"受月供红线 ¥{red_line_payment_yuan:,.0f} 约束。"
        )

    return CarAffordability(
        basis=basis,
        basis_label=basis_label,
        cash_savings_yuan=cash_resolved.yuan,
        cash_savings_confirmed=cash_resolved.confirmed,
        cash_savings_source=cash_resolved.source,
        cash_savings_source_label=cash_resolved.source_label,
        cash_savings_as_of=cash_resolved.as_of,
        emergency_months=emergency_months,
        emergency_reserve_yuan=emergency,
        available_down_cash_yuan=available_down,
        ledger_connected=ledger_connected,
        ledger_sample_months=sample_months,
        ledger_avg_income_yuan=l_inc,
        ledger_avg_expense_yuan=l_exp,
        ledger_avg_net_yuan=l_net,
        plan_income_yuan=plan_income_yuan,
        plan_expense_yuan=plan_expense_yuan,
        plan_net_yuan=plan_net_yuan,
        effective_monthly_net_yuan=eff_net,
        avg_upkeep_yuan=avg_upkeep_yuan,
        reserve_savings_ratio=reserve_savings_ratio,
        comfortable_monthly_total_yuan=comfortable_total,
        comfortable_monthly_payment_yuan=comfortable_payment,
        max_monthly_total_yuan=max_total,
        max_monthly_payment_yuan=max_payment,
        red_line_payment_yuan=red_line_payment_yuan,
        red_line_total_yuan=red_line_total_yuan,
        explanation=explanation,
    )


def evaluate_car_affordability(fin: CarFinance, aff: CarAffordability) -> CarAffordabilityCheck:
    """结合当前存款与月结余，评估单台车的月供轻松度与签约垫付资金缺口。"""
    buffer_yuan = aff.effective_monthly_net_yuan - fin.monthly_total_yuan
    upfront_gap = max(0.0, fin.upfront_cash_yuan - aff.cash_savings_yuan)
    first_gap = max(0.0, fin.first_payment_yuan - aff.cash_savings_yuan)
    months_save = months_to_reach(aff.cash_savings_yuan, aff.effective_monthly_net_yuan, fin.upfront_cash_yuan)

    over_red = fin.monthly_payment_yuan > aff.red_line_payment_yuan or fin.monthly_total_yuan > aff.red_line_total_yuan
    if over_red or fin.monthly_total_yuan > aff.max_monthly_total_yuan or fin.monthly_payment_yuan > aff.max_monthly_payment_yuan:
        level = "over_budget"
    elif fin.monthly_total_yuan <= aff.comfortable_monthly_total_yuan and fin.monthly_payment_yuan <= aff.comfortable_monthly_payment_yuan:
        level = "comfortable"
    else:
        level = "tight"

    return CarAffordabilityCheck(
        monthly_buffer_yuan=buffer_yuan,
        upfront_gap_yuan=upfront_gap,
        first_payment_gap_yuan=first_gap,
        months_to_save_upfront=months_save,
        level=level,
    )


def promo_interest_saving(
    *,
    loan_principal_yuan: float,
    months: int,
    base_fee_rate: float,
    zero_interest_months: int = 0,
    zero_interest_cap_yuan: float | None = None,
) -> int:
    """估算品牌/车型贴息（如前2年0息、5年0息限额16万）相对基准费率贷可省下的利息（元）。"""
    if loan_principal_yuan <= 0 or months <= 0 or base_fee_rate <= 0 or zero_interest_months <= 0:
        return 0
    eligible = loan_principal_yuan if zero_interest_cap_yuan is None else min(loan_principal_yuan, max(0.0, zero_interest_cap_yuan))
    free_m = min(months, zero_interest_months)
    return round_yuan(eligible * base_fee_rate * (free_m / 12.0))
