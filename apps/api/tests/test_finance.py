# -*- coding: utf-8 -*-
"""金融计算的锚点。期望值全部手算，不借助页面脚本，用来独立验证内核。"""
from datetime import date
import math

import pytest

from lifehub.core.finance import (
    MonthlyFlowSample, amortized_payment, build_car_finance_options, car_affordability, car_finance,
    evaluate_car_affordability, loan_summary, resolve_cash_savings, round_to_0p1w, round_yuan,
    select_car_finance_option,
)
from lifehub.sources import FinancePolicy, load_world
from lifehub.settings import DEMO_ROOT


@pytest.fixture(scope="module")
def policy():
    return load_world(DEMO_ROOT, demo=True).auto_policy


def _fin(policy, price, **kw):
    base = dict(price_yuan=price, policy=policy, income_monthly_yuan=9000)
    base.update(kw)
    return car_finance(**base)


def test_t7_first_payment_and_monthly(policy):
    """13.28 万的车，三成首付、方案 A。"""
    f = _fin(policy, 132800, upkeep_monthly_yuan=720)
    assert f.down_payment_yuan == 39840
    assert f.purchase_tax_yuan == 5876          # 132800 / 1.13 × 5%
    assert f.insurance_yuan == 5578             # 132800 × 4.2% = 5577.6
    assert f.upfront_cash_yuan == 51794         # 39840 + 5876 + 5578 + 500
    assert f.subsidy_yuan == 15936              # 车价 12%，没到 2 万上限
    assert f.first_payment_yuan == 35858
    assert f.loan_principal_yuan == 92960
    assert f.total_interest_yuan == pytest.approx(9249.52)     # 92960 × 1.99% × 5
    assert f.monthly_payment_yuan == pytest.approx(1703.492)
    assert f.monthly_total_yuan == pytest.approx(2423.492)
    assert f.income_ratio == pytest.approx(0.269277, abs=1e-5)
    assert round_to_0p1w(f.first_payment_yuan) == 36000        # 页面显示 3.6 万
    assert round_to_0p1w(f.upfront_cash_yuan) == 52000         # 页面显示垫付 5.2 万
    assert round_yuan(f.monthly_total_yuan) == 2423


def test_subsidy_is_capped_and_plan_b_has_none(policy):
    """19.79 万的车：国补封顶 2 万；方案 B 没有国补。"""
    a = _fin(policy, 197900)
    b = _fin(policy, 197900, plan="B")
    assert a.subsidy_yuan == 20000
    assert a.upfront_cash_yuan == 76939
    assert a.first_payment_yuan == 56939
    assert b.subsidy_yuan == 0
    assert b.first_payment_yuan == 76939
    assert b.monthly_payment_yuan == pytest.approx(2538.56225)     # 138530 × 1.0995 / 60


def test_interest_free_car_has_no_interest(policy):
    f = _fin(policy, 199900, interest_free=True)
    assert f.fee_rate == 0
    assert f.total_interest_yuan == 0
    assert f.monthly_payment_yuan == pytest.approx(199900 * 0.7 / 60)


def test_down_payment_and_months_are_configurable(policy):
    f = _fin(policy, 100000, down_payment=0.5, months=36)
    assert f.down_payment_yuan == 50000
    assert f.monthly_payment_yuan == pytest.approx(50000 * (1 + 0.0199 * 3) / 36)


def test_rounding_is_half_up():
    assert round_yuan(2.5) == 3
    assert round_yuan(2.4) == 2
    assert round_yuan(-0.5) == 0
    assert round_to_0p1w(35858) == 36000
    assert round_to_0p1w(34499) == 34000


def test_amortized_payment_matches_closed_form():
    """公积金 40 万、30 年、2.6%：月供 1601.36，页面写的是 1601。"""
    pay = amortized_payment(400000, 0.026, 360)
    r = 0.026 / 12
    assert pay == pytest.approx(400000 * r / (1 - (1 + r) ** -360))
    assert round(pay) == 1601
    assert round(amortized_payment(425000, 0.03, 360)) == 1792      # 商贷 42.5 万
    assert round(amortized_payment(440000, 0.026, 240)) == 2353     # 二手公积金 20 年
    assert amortized_payment(100000, 0, 120) == pytest.approx(100000 / 120)


def test_equal_principal_summary():
    s = loan_summary(120000, 0.03, 12, "equal_principal")
    r = 0.03 / 12
    assert s.first_payment_yuan == pytest.approx(10000 + 120000 * r)
    assert s.last_payment_yuan == pytest.approx(10000 + 10000 * r)
    assert s.total_interest_yuan == pytest.approx(120000 * r * 13 / 2)
    assert loan_summary(0, 0.03, 12).first_payment_yuan == 0


def test_math_sanity_of_flat_fee_apr():
    """费率口径的真实年化高于名义费率：1.99% 费率、5 年，约为 3.7%。"""
    principal, months, fee = 100000, 60, 0.0199
    pay = principal * (1 + fee * 5) / months
    lo, hi = 0.0, 0.5
    for _ in range(200):
        mid = (lo + hi) / 2
        pv = sum(pay / (1 + mid) ** k for k in range(1, months + 1))
        lo, hi = (mid, hi) if pv > principal else (lo, mid)
    apr = (1 + (lo + hi) / 2) ** 12 - 1
    assert 0.035 < apr < 0.039
    assert math.isfinite(apr)


def test_car_affordability_ledger_and_plan(policy):
    samples = [
        MonthlyFlowSample("2026-09", 9000, 4000),
        MonthlyFlowSample("2026-10", 9000, 4000),
        MonthlyFlowSample("2026-11", 9000, 4000),
    ]
    aff = car_affordability(
        cash_savings_yuan=20000,
        cash_savings_confirmed=True,
        plan_income_yuan=9000,
        plan_expense_yuan=3500,
        plan_net_yuan=5300,
        ledger_samples=samples,
        avg_upkeep_yuan=720,
        red_line_payment_yuan=3000,
        red_line_total_yuan=4000,
        prefer_basis="ledger",
    )
    assert aff.basis == "ledger"
    assert aff.effective_monthly_net_yuan == pytest.approx(5000)
    assert aff.emergency_reserve_yuan == pytest.approx(12000)
    assert aff.available_down_cash_yuan == pytest.approx(8000)
    assert aff.comfortable_monthly_total_yuan == pytest.approx(4000)
    assert aff.comfortable_monthly_payment_yuan == pytest.approx(3000)
    fin = _fin(policy, 132800, upkeep_monthly_yuan=720)
    chk = evaluate_car_affordability(fin, aff)
    assert chk.level == "comfortable"
    assert chk.upfront_gap_yuan == pytest.approx(51794 - 20000)
    assert chk.months_to_save_upfront == 7

    tight_aff = car_affordability(
        cash_savings_yuan=20000,
        cash_savings_confirmed=True,
        plan_income_yuan=9000,
        plan_expense_yuan=3500,
        plan_net_yuan=5300,
        ledger_samples=[MonthlyFlowSample("2026-11", 7000, 4000)],
        avg_upkeep_yuan=720,
        red_line_payment_yuan=3000,
        red_line_total_yuan=4000,
        prefer_basis="ledger",
    )
    assert tight_aff.comfortable_monthly_total_yuan == pytest.approx(2400)
    assert tight_aff.comfortable_monthly_payment_yuan == pytest.approx(1680)
    assert tight_aff.max_monthly_payment_yuan == pytest.approx(2280)
    chk_tight = evaluate_car_affordability(fin, tight_aff)
    assert chk_tight.level == "tight"


def test_zero_down_payment_splits_net_first_and_subsidy_surplus(policy):
    """0% 首付且有报废国补时：签约垫付 > 0，first_payment_yuan < 0，净首期为 0，补贴结余为正。"""
    f = _fin(policy, 132800, down_payment=0.0, plan="A", upkeep_monthly_yuan=720)
    assert f.down_payment_yuan == 0
    assert f.loan_principal_yuan == 132800
    assert f.upfront_cash_yuan == 5876 + 5578 + 500
    assert f.subsidy_yuan == 15936
    assert f.first_payment_yuan == f.upfront_cash_yuan - f.subsidy_yuan
    assert f.first_payment_yuan < 0
    assert f.net_first_payment_yuan == 0
    assert f.subsidy_surplus_yuan == -f.first_payment_yuan

    opts, rec_id = build_car_finance_options(
        price_yuan=132800,
        policy=policy,
        income_monthly_yuan=9000,
        upkeep_monthly_yuan=720,
        down_payment=0.0,
        plan="A",
    )
    assert rec_id == "standard"
    assert opts[0].finance.upfront_cash_yuan == f.upfront_cash_yuan
    assert opts[0].finance.first_payment_yuan == f.first_payment_yuan
    assert opts[0].finance.net_first_payment_yuan == 0
    assert opts[0].finance.subsidy_surplus_yuan == -f.first_payment_yuan


def test_five_year_zero_interest_within_and_exceeding_cap(policy):
    """5 年 0 息（限额 16 万）：未超限额全免息；0% 首付超限额时，超出部分按常规费率计息。"""
    fp = FinancePolicy(
        summary="5年0息（最高16万）",
        zero_interest_months=60,
        zero_interest_cap_yuan=160000,
        promo_fee_rate=0.0,
        valid_until=date(2026, 12, 31),
    )
    # 30% 首付：199900 * 0.7 = 139930 <= 160000 -> 全额免息
    opts_in, rec_in = build_car_finance_options(
        price_yuan=199900,
        policy=policy,
        income_monthly_yuan=10000,
        upkeep_monthly_yuan=800,
        down_payment=0.3,
        plan="A",
        interest_free=True,
        finance_policy=fp,
        today=date(2026, 12, 10),
    )
    assert rec_in == "zero_interest"
    z_in = opts_in[0]
    assert z_in.id == "zero_interest" and z_in.recommended is True
    assert z_in.label == "5年0息"
    assert z_in.note == ""
    assert z_in.finance.total_interest_yuan == 0.0
    assert z_in.saving_vs_standard_yuan == round_yuan(139930 * 0.0199 * 5)

    # 0% 首付（默认 adapt_down_to_policy=True）：自动抬升首付至 3.99 万、贷满 16 万全免息（利息 0）
    opts_auto, rec_auto = build_car_finance_options(
        price_yuan=199900,
        policy=policy,
        income_monthly_yuan=10000,
        upkeep_monthly_yuan=800,
        down_payment=0.0,
        plan="A",
        interest_free=True,
        finance_policy=fp,
        today=date(2026, 12, 10),
    )
    assert rec_auto == "zero_interest"
    z_auto = opts_auto[0]
    assert z_auto.label == "5年0息（贷16万）"
    assert z_auto.finance.down_payment_yuan == 39900
    assert z_auto.finance.loan_principal_yuan == 160000
    assert z_auto.finance.policy_down_applied is True
    assert z_auto.finance.total_interest_yuan == 0.0
    assert z_auto.saving_vs_standard_yuan == round_yuan(160000 * 0.0199 * 5)

    # 0% 首付（显式 adapt_down_to_policy=False）：贷款 199900 > 160000 -> 超出 39900 按 1.99% 计 5 年息
    opts_over, rec_over = build_car_finance_options(
        price_yuan=199900,
        policy=policy,
        income_monthly_yuan=10000,
        upkeep_monthly_yuan=800,
        down_payment=0.0,
        plan="A",
        interest_free=True,
        finance_policy=fp,
        today=date(2026, 12, 10),
        adapt_down_to_policy=False,
    )
    assert rec_over == "zero_interest"
    z_over = opts_over[0]
    expected_excess_interest = (199900 - 160000) * 0.0199 * 5
    assert z_over.label == "5年0息（≤16万）"
    assert "限额16万享0息" in z_over.note
    assert z_over.finance.total_interest_yuan == pytest.approx(expected_excess_interest)
    assert z_over.saving_vs_standard_yuan == round_yuan(160000 * 0.0199 * 5)


def test_partial_zero_interest_vs_promo_low_rate_auto_recommendation(policy):
    """同时有前 N 年 0 息与官方低息时，引擎自动按总利息最低推荐最优方案。"""
    # 场景 1：前 2 年 0 息 + 后 3 年 1.8% vs 全期 1.8% -> 前 2 年 0 息总利息更低
    fp_partial = FinancePolicy(
        summary="前2年0息或低息1.8%",
        zero_interest_months=24,
        promo_fee_rate=0.018,
        valid_until=date(2026, 12, 31),
    )
    opts1, rec1 = build_car_finance_options(
        price_yuan=200000,
        policy=policy,
        income_monthly_yuan=10000,
        down_payment=0.3,
        plan="A",
        finance_policy=fp_partial,
        today=date(2026, 12, 10),
    )
    assert rec1 == "zero_interest"
    assert [o.id for o in opts1] == ["zero_interest", "promo_low_rate", "standard"]
    by_id1 = {o.id: o for o in opts1}
    assert by_id1["zero_interest"].label == "前2年0息"
    assert by_id1["promo_low_rate"].label == "低息1.80%"
    assert by_id1["zero_interest"].finance.total_interest_yuan == pytest.approx(140000 * 0.018 * 3)
    assert by_id1["promo_low_rate"].finance.total_interest_yuan == pytest.approx(140000 * 0.018 * 5)
    assert by_id1["zero_interest"].finance.total_interest_yuan < by_id1["promo_low_rate"].finance.total_interest_yuan

    # 场景 2：小额限额 0 息 vs 全额超低息 1.0% -> 官方低息更省钱，自动推荐 promo_low_rate
    fp_low_wins = FinancePolicy(
        summary="前2年0息（限额4万）或全额低息1.0%",
        zero_interest_months=24,
        zero_interest_cap_yuan=40000,
        promo_fee_rate=0.01,
        valid_until=date(2026, 12, 31),
    )
    opts2, rec2 = build_car_finance_options(
        price_yuan=200000,
        policy=policy,
        income_monthly_yuan=10000,
        down_payment=0.2,
        plan="A",
        finance_policy=fp_low_wins,
        today=date(2026, 12, 10),
    )
    assert rec2 == "promo_low_rate"
    assert opts2[0].id == "promo_low_rate" and opts2[0].recommended is True


def test_min_down_payment_and_expired_fallback_to_standard(policy):
    """低于最低首付门槛或政策已过期时，不推荐优惠方案而自动回退到常规方案。"""
    fp = FinancePolicy(
        summary="前3年0息，首付3万起",
        zero_interest_months=36,
        promo_fee_rate=0.018,
        min_down_payment_yuan=30000,
        valid_until=date(2026, 12, 31),
    )
    # 默认 adapt_down_to_policy=True：10% 首付自动抬升至最低 3 万，使前 3 年 0 息成立且被推荐
    opts_adapt, rec_adapt = build_car_finance_options(
        price_yuan=159800,
        policy=policy,
        income_monthly_yuan=10000,
        down_payment=0.1,
        plan="A",
        finance_policy=fp,
        today=date(2026, 12, 10),
    )
    assert rec_adapt == "zero_interest"
    z_adapt = next(o for o in opts_adapt if o.id == "zero_interest")
    assert z_adapt.finance.down_payment_yuan == 30000
    assert z_adapt.finance.policy_down_applied is True
    assert z_adapt.below_min_down is False
    assert "3.00万" in z_adapt.note

    # 严格固定首付模式（adapt_down_to_policy=False）：10% 首付 = 15980 < 30000 -> below_min_down=True，推荐回退到 standard
    opts_low_dp, rec_low_dp = build_car_finance_options(
        price_yuan=159800,
        policy=policy,
        income_monthly_yuan=10000,
        down_payment=0.1,
        plan="A",
        finance_policy=fp,
        today=date(2026, 12, 10),
        adapt_down_to_policy=False,
    )
    assert rec_low_dp == "standard"
    assert opts_low_dp[0].id == "standard" and opts_low_dp[0].recommended is True
    z_low = next(o for o in opts_low_dp if o.id == "zero_interest")
    assert z_low.below_min_down is True
    assert z_low.min_down_payment_yuan == 30000
    assert z_low.finance.below_min_down is True
    assert "3.00万" in z_low.note

    # 30% 首付但已过期 -> expired=True，推荐回退到 standard
    opts_exp, rec_exp = build_car_finance_options(
        price_yuan=159800,
        policy=policy,
        income_monthly_yuan=10000,
        down_payment=0.3,
        plan="A",
        finance_policy=fp,
        today=date(2027, 1, 5),
    )
    assert rec_exp == "standard"
    z_exp = next(o for o in opts_exp if o.id == "zero_interest")
    assert z_exp.expired is True
    assert "已过期" in z_exp.note

    # select_car_finance_option 支持覆写、best 与 standard
    picked_ov = select_car_finance_option(opts_low_dp, rec_low_dp, finance_mode="best", override_option_id="zero_interest")
    assert picked_ov.id == "zero_interest"
    picked_best = select_car_finance_option(opts_low_dp, rec_low_dp, finance_mode="best")
    assert picked_best.id == "standard"


def test_full_cash_down_payment_returns_single_full_cash_option(policy):
    """100% 首付全款购车时仅返回全款方案，月供与总利息为 0。"""
    opts, rec_id = build_car_finance_options(
        price_yuan=159800,
        policy=policy,
        income_monthly_yuan=10000,
        upkeep_monthly_yuan=720,
        down_payment=1.0,
        plan="A",
        interest_free=True,
    )
    assert rec_id == "full_cash"
    assert len(opts) == 1
    opt = opts[0]
    assert opt.id == "full_cash" and opt.kind == "full_cash" and opt.recommended is True
    assert opt.label == "全款购车"
    assert opt.saving_vs_standard_yuan == 0
    assert opt.finance.loan_principal_yuan == 0
    assert opt.finance.total_interest_yuan == 0.0
    assert opt.finance.monthly_payment_yuan == 0.0
    assert opt.finance.monthly_total_yuan == 720.0
    assert select_car_finance_option(opts, rec_id, finance_mode="standard").id == "full_cash"


def test_resolve_cash_savings_and_car_affordability_ledger_balance(policy):
    """现金存款解析优先账本银行卡最新余额，切到计划口径或无账本时回退个人画像。"""
    c_ledger = resolve_cash_savings(
        plan_cash_yuan=30000.0,
        plan_cash_as_of=date(2026, 12, 1),
        plan_cash_confirmed=False,
        ledger_balance=(45678.916, "2026-12-20"),
        prefer_ledger=True,
    )
    assert c_ledger.yuan == 45678.92
    assert c_ledger.source == "ledger"
    assert c_ledger.source_label == "账本银行卡最新余额"
    assert c_ledger.as_of == "2026-12-20"
    assert c_ledger.confirmed is True

    c_plan = resolve_cash_savings(
        plan_cash_yuan=30000.0,
        plan_cash_as_of=date(2026, 12, 1),
        plan_cash_confirmed=False,
        ledger_balance=(45678.916, "2026-12-20"),
        prefer_ledger=False,
    )
    assert c_plan.yuan == 30000.0
    assert c_plan.source == "plan"
    assert c_plan.source_label == "个人画像存款"
    assert c_plan.as_of == "2026-12-01"
    assert c_plan.confirmed is False

    samples = [MonthlyFlowSample("2026-11", 10000, 4000)]
    aff_ledger = car_affordability(
        cash_savings_yuan=30000,
        cash_savings_confirmed=False,
        plan_cash_as_of=date(2026, 12, 1),
        ledger_balance=(46000.0, "2026-12-20"),
        plan_income_yuan=9000,
        plan_expense_yuan=3500,
        plan_net_yuan=5300,
        ledger_samples=samples,
        avg_upkeep_yuan=700,
        red_line_payment_yuan=3000,
        red_line_total_yuan=4000,
        prefer_basis="ledger",
    )
    assert aff_ledger.basis == "ledger"
    assert aff_ledger.cash_savings_yuan == 46000.0
    assert aff_ledger.cash_savings_confirmed is True
    assert aff_ledger.cash_savings_source == "ledger"
    assert aff_ledger.cash_savings_as_of == "2026-12-20"
    assert aff_ledger.available_down_cash_yuan == pytest.approx(46000.0 - 4000.0 * 3)

    aff_plan = car_affordability(
        cash_savings_yuan=30000,
        cash_savings_confirmed=False,
        plan_cash_as_of=date(2026, 12, 1),
        ledger_balance=(46000.0, "2026-12-20"),
        plan_income_yuan=9000,
        plan_expense_yuan=3500,
        plan_net_yuan=5300,
        ledger_samples=samples,
        avg_upkeep_yuan=700,
        red_line_payment_yuan=3000,
        red_line_total_yuan=4000,
        prefer_basis="plan",
    )
    assert aff_plan.basis == "plan"
    assert aff_plan.cash_savings_yuan == 30000.0
    assert aff_plan.cash_savings_confirmed is False
    assert aff_plan.cash_savings_source == "plan"
    assert aff_plan.cash_savings_as_of == "2026-12-01"

    # 仅有账本余额、暂无完整月流水样本时，依然采用账本余额 + 画像月存
    aff_balance_only = car_affordability(
        cash_savings_yuan=30000,
        cash_savings_confirmed=False,
        plan_cash_as_of=date(2026, 12, 1),
        ledger_balance=(46000.0, "2026-12-20"),
        plan_income_yuan=9000,
        plan_expense_yuan=3500,
        plan_net_yuan=5300,
        ledger_samples=[],
        avg_upkeep_yuan=700,
        red_line_payment_yuan=3000,
        red_line_total_yuan=4000,
        prefer_basis="ledger",
    )
    assert aff_balance_only.basis == "ledger"
    assert aff_balance_only.basis_label == "账本余额 + 画像月存"
    assert aff_balance_only.ledger_connected is True
    assert aff_balance_only.cash_savings_yuan == 46000.0
    assert aff_balance_only.effective_monthly_net_yuan == 5300.0
