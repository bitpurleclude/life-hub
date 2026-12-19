# -*- coding: utf-8 -*-
"""买房测算、评分、联动的锚点。期望值手算。"""
from datetime import date

import pytest

from lifehub.core.house import HouseInputs, add_months, house_calc
from lifehub.core.plan import car_house_plan, delay_months, with_car
from lifehub.core.finance import car_finance
from lifehub.core.scoring import purchase_score, weighted_score
from lifehub.sources import Axis, CostItem, LadderStep, Loan, load_world
from lifehub.settings import DEMO_ROOT

SAMPLE_INCOME_MONTHLY_YUAN = 10000


def inputs(**kw) -> HouseInputs:
    """买房测算页的默认输入：存款 4 万、月结余 5300、公积金余额 1.2 万、月缴 3200、首付 10 万可直付、
    税费 1.19 万 + 装修家具应急 11.25 万 = 12.44 万、贷款 40 万 30 年 2.6%。"""
    base = dict(
        price_yuan=500000, down_yuan=100000, fund_direct=True,
        cost_items=[CostItem(key="tax", label="税费", amount_yuan=11900), CostItem(key="reno", label="装修家具应急", amount_yuan=112500)],
        loans=[Loan(kind="fund", principal_yuan=400000, annual_rate=0.026, years=30)],
        cash_yuan=40000, monthly_save_yuan=5300, fund_balance_yuan=12000, fund_monthly_yuan=3200, start_date=date(2026, 10, 1),
    )
    base.update(kw)
    return HouseInputs(**base)


def test_page_default_lands_in_mid_2028():
    """公积金余额第 28 个月才够 10 万；在那之前需要现金 = 10万 − (1.2万 + 0.32万·m) + 12.44万。
    40000 + 5300m ≥ 212400 − 3200m → 8500m ≥ 172400 → m ≥ 20.28 → 第 21 个月。"""
    r = house_calc(inputs())
    assert r.months_to_ready == 21
    assert r.ready_month == "2028-07"
    assert r.affordable_now is False
    assert round(r.monthly_payment_yuan) == 1601
    assert r.cash_needed_yuan == pytest.approx(212400 - 3200 * 21)
    assert r.down_cash_yuan == 20800 and r.fund_balance_at_ready_yuan == 79200
    assert r.timeline[21].is_milestone and not r.timeline[20].is_milestone
    assert len(r.timeline) == 28                                  # 21 + 6
    assert r.timeline[0].month == "2026-10"


def test_basic_fit_out_is_2028_q1():
    cheap = [CostItem(key="tax", label="税费", amount_yuan=11900), CostItem(key="reno", label="简装", amount_yuan=67500)]
    r = house_calc(inputs(cost_items=cheap))
    assert r.months_to_ready == 15 and r.ready_month == "2028-01"


def test_without_fund_direct_you_wait_for_cash():
    """不能直付：首付 10 万必须全是现金，需要 22.44 万。"""
    r = house_calc(inputs(fund_direct=False))
    assert r.months_to_ready == 35 and r.ready_month == "2029-09"   # (224400 − 40000) / 5300 = 34.8 → 35


def test_affordable_now_and_never():
    r = house_calc(inputs(cash_yuan=300000))
    assert r.affordable_now and r.months_to_ready == 0
    r = house_calc(inputs(monthly_save_yuan=0))
    assert r.months_to_ready is None and r.ready_month is None
    assert r.timeline[-1].month_offset == 12


def test_add_months_wraps_year():
    assert add_months(date(2026, 10, 1), 3) == "2027-01"
    assert add_months(date(2026, 12, 1), 12) == "2027-12"
    assert add_months(date(2026, 1, 1), 0) == "2026-01"


# ---------------------------------------------------------------- 评分
AXES = [Axis(key="a", name="A", weight=0.5), Axis(key="b", name="B", weight=0.5)]


def test_weighted_score_rounds_half_up_regardless_of_float_noise():
    assert weighted_score({"a": 7.5, "b": 7.51}, AXES) == 7.51      # 精确值 7.505
    assert weighted_score({"a": 8.0, "b": 8.05}, AXES) == 8.03      # 精确值 8.025
    assert weighted_score({"a": 8.5, "b": 8.5}, AXES) == 8.5
    assert weighted_score({"b": 9.0}, AXES) == 4.5                  # 缺的维度不计


def test_purchase_ladder_boundaries():
    steps = [LadderStep(max_first_payment_yuan=20000, score=9.5), LadderStep(max_first_payment_yuan=30000, score=9),
             LadderStep(max_first_payment_yuan=None, score=5)]
    assert purchase_score(20000, steps) == 9.5
    assert purchase_score(20001, steps) == 9
    assert purchase_score(999999, steps) == 5


# ---------------------------------------------------------------- 联动
def test_buying_a_car_delays_the_house():
    base = inputs()
    none = house_calc(base)
    fin = car_finance(price_yuan=132800, policy=load_world(DEMO_ROOT, demo=True).auto_policy, income_monthly_yuan=SAMPLE_INCOME_MONTHLY_YUAN,
                      upkeep_monthly_yuan=720, down_payment=0.3, plan="A")
    moved = with_car(base, fin)
    assert moved.cash_yuan == 40000 - fin.first_payment_yuan
    assert moved.monthly_save_yuan == pytest.approx(5300 - fin.monthly_total_yuan)
    with_car(base, None) is base
    baseline, rows = car_house_plan([], base)
    assert baseline.months_to_ready == none.months_to_ready == 21
    assert delay_months(none, house_calc(moved)) == house_calc(moved).months_to_ready - 21
    assert delay_months(none, house_calc(inputs(monthly_save_yuan=-1))) is None
