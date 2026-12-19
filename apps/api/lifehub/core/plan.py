# -*- coding: utf-8 -*-
"""跨事项联动：买了车以后，买房要推后多久。纯函数。

事项之间不互相引用，联动只写在这里。
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date

from lifehub.core.finance import CarFinance
from lifehub.core.house import HouseInputs, HouseResult, house_calc
from lifehub.sources import AutoPolicy, Car


def with_car(inp: HouseInputs, car: CarFinance | None) -> HouseInputs:
    """把买车的现金影响叠加到购房测算上（简单线性版本，保留向后兼容）。

    首期按补贴到账后的金额从现有存款里扣；月供和养车从每月可存里扣。
    """
    if car is None:
        return inp
    return replace(inp, cash_yuan=inp.cash_yuan - car.first_payment_yuan,
                   monthly_save_yuan=inp.monthly_save_yuan - car.monthly_total_yuan)


def house_calc_with_car(base: HouseInputs, car: CarFinance | None) -> HouseResult:
    """叠加买车影响的购房推演：车贷期内按月扣月供 + 养车，车贷结清（第 car.months 期后）仅续扣养车。"""
    if car is None:
        return house_calc(base)
    upkeep_monthly = max(0.0, car.monthly_total_yuan - car.monthly_payment_yuan)
    moved = replace(
        base,
        cash_yuan=base.cash_yuan - car.first_payment_yuan,
        monthly_save_yuan=base.monthly_save_yuan - upkeep_monthly,
        temp_monthly_deduction_yuan=car.monthly_payment_yuan,
        temp_monthly_deduction_months=max(0, car.months),
    )
    return house_calc(moved)


@dataclass(frozen=True)
class CarHouseRow:
    car: Car
    finance: CarFinance
    result: HouseResult


def car_house_plan(cars: list[tuple[Car, CarFinance]], base: HouseInputs) -> tuple[HouseResult, list[CarHouseRow]]:
    """返回不买车的基准结果，以及每个候选车各自对应的买房时间。"""
    baseline = house_calc(base)
    rows = [CarHouseRow(car, finance, house_calc_with_car(base, finance)) for car, finance in cars]
    return baseline, rows


def delay_months(baseline: HouseResult, row: HouseResult) -> int | None:
    """买车让买房推后了几个月；任一侧算不出来（超过 600 个月）就是 None。"""
    if baseline.months_to_ready is None or row.months_to_ready is None:
        return None
    return row.months_to_ready - baseline.months_to_ready


def car_policy_warnings(policy: AutoPolicy, plan: str, today: date) -> list[str]:
    """根据当前日期与购车方案检查补贴、购置税等政策临期或到期提醒（纯函数）。"""
    warnings: list[str] = []
    if plan == "A" and policy.scrappage_subsidy.deadline is not None:
        days_left = (policy.scrappage_subsidy.deadline - today).days
        if days_left < 0:
            warnings.append(
                f"报废更新国补已于 {policy.scrappage_subsidy.deadline} 到期（方案 A 含国补可能不再适用，请切换方案 B 对比）"
            )
        elif days_left <= 30:
            warnings.append(
                f"报废更新国补将于 {policy.scrappage_subsidy.deadline} 截止（仅剩 {days_left} 天），逾期请按方案 B（无国补）评估"
            )
    if policy.purchase_tax.valid_until is not None:
        tax_days_left = (policy.purchase_tax.valid_until - today).days
        if tax_days_left < 0:
            warnings.append(f"新能源购置税减半政策已于 {policy.purchase_tax.valid_until} 到期，请核对最新税率")
        elif tax_days_left <= 30:
            warnings.append(f"新能源购置税减半政策将于 {policy.purchase_tax.valid_until} 到期（仅剩 {tax_days_left} 天）")
    return warnings


ASSUMPTIONS = [
    "车贷期内每月可存 = 基准月存 − 车贷月供 − 养车；车贷期满结清后自动停止扣月供，仅继续扣除养车费。",
    "买车首期按所选方案（含/不含国补）后的净现金流结算；0% 首付时若国补高于签约垫付，结余自动并入购房现金。",
    "支持按各车型官方金融方案（0 息、贴息低息、常规低息）与限额/最低首付条件分别测算月供与利息。",
    "没有额外预留应急保底金额，和买房测算页的口径一致。",
    "国补垫付期（申领至到账的短期资金占用）未单独按天建模。",
    "房价、利率、政策都按口径日不变。",
]
