# -*- coding: utf-8 -*-
"""品牌+车型条件框架、自动标签判定引擎与促销贴息省息公式测试。"""
from datetime import date

import pytest
from fastapi.testclient import TestClient

from lifehub.api.main import API_PREFIX, create_app
from lifehub.core.finance import car_finance, promo_interest_saving
from lifehub.core.tags import evaluate_car_tags, resolve_finance_policy, resolve_warranty
from lifehub.settings import DEMO_ROOT, REPO_ROOT, Settings
from lifehub.sources import Car, CarBrand, FinancePolicy, WarrantyPolicy, load_world

SAMPLE_MONTHLY_INCOME_YUAN = 10000


def test_promo_interest_saving_handles_cap_and_partial_terms():
    # 5 年 0 息、16 万限额，贷款 15 万 -> 全额免息
    assert promo_interest_saving(loan_principal_yuan=150000, months=60, base_fee_rate=0.0199, zero_interest_months=60, zero_interest_cap_yuan=160000) == 14925
    # 5 年 0 息、16 万限额，贷款 20 万 -> 按 16 万上限计算
    assert promo_interest_saving(loan_principal_yuan=200000, months=60, base_fee_rate=0.0199, zero_interest_months=60, zero_interest_cap_yuan=160000) == 15920
    # 前 2 年 0 息，贷款 167860
    assert promo_interest_saving(loan_principal_yuan=167860, months=60, base_fee_rate=0.0199, zero_interest_months=24) == 6681


def test_brand_to_car_policy_inheritance_and_override():
    brand = CarBrand(
        id="b1",
        name="示例品牌",
        monthly_sales=2500,
        finance_policy=FinancePolicy(summary="品牌5年0息", zero_interest_months=60, zero_interest_cap_yuan=160000, valid_until=date(2026, 12, 31)),
        warranty=WarrantyPolicy(powertrain_lifetime=True, free_maintenance_years=5, summary="品牌三电终身+5年免保"),
        as_of=date(2026, 12, 10),
    )
    car_inherit = Car(
        id="c1", brand_id="b1", name="继承车", status="alt", price_yuan=200000,
        scores={"adas": 8, "purchase": 6, "running_cost": 8, "viability": 7, "space": 8, "brand": 7, "form": 9},
        as_of=date(2026, 12, 10),
    )
    fp, inherited = resolve_finance_policy(car_inherit, brand)
    assert inherited is True and fp is not None and fp.zero_interest_months == 60
    war, w_inh = resolve_warranty(car_inherit, brand)
    assert w_inh is True and war is not None and war.free_maintenance_years == 5

    car_override = car_inherit.model_copy(update={
        "id": "c2",
        "finance_offer": FinancePolicy(summary="车型前2年0息", zero_interest_months=24),
    })
    fp2, inherited2 = resolve_finance_policy(car_override, brand)
    assert inherited2 is False and fp2 is not None and fp2.zero_interest_months == 24
    # 车型未写截止日时保留品牌截止日
    assert fp2.valid_until == date(2026, 12, 31)


def test_auto_tags_dynamically_react_to_down_payment_and_date():
    w = load_world(DEMO_ROOT, demo=True)
    rules = w.car_rules
    policy = w.auto_policy
    assert rules is not None and policy is not None

    brand = CarBrand(
        id="b_low", name="小众品牌", huawei_relation="hi_plus", monthly_sales=2200,
        finance_policy=FinancePolicy(summary="前2年0息", zero_interest_months=24, valid_until=date(2026, 12, 1)),
        warranty=WarrantyPolicy(powertrain_lifetime=True, summary="三电终身"),
        as_of=date(2026, 12, 10),
    )
    car = Car(
        id="r_test", brand_id="b_low", name="高价纯电SUV", status="alt", body_type="suv", seats=5,
        powertrain_kind="bev", adas_vendor="huawei", adas_gen="5", adas_level="max", city_nca=True,
        price_yuan=239800, upkeep_monthly_yuan=720,
        scores={a.key: 8.0 for a in rules.axes},
        as_of=date(2026, 12, 10),
    )

    # 30% 首付 -> 月供超 3000 红线；日期 12-10 -> 12-01 权益已过窗；品牌月销 < 3000 触发预警
    fin30 = car_finance(price_yuan=car.price_yuan, policy=policy, income_monthly_yuan=SAMPLE_MONTHLY_INCOME_YUAN, upkeep_monthly_yuan=720, down_payment=0.3, plan="A")
    tags30 = {t.key: t for t in evaluate_car_tags(car=car, brand=brand, rules=rules, fin=fin30, today=date(2026, 12, 10))}
    assert "payment_over_redline" in tags30
    assert "promo_expired" in tags30
    assert "brand_sales_low" in tags30
    assert "zero_interest_partial" in tags30

    # 切到 40% 首付 & 日期 11-25 -> 月供超红线与权益过窗自动消失！
    fin40 = car_finance(price_yuan=car.price_yuan, policy=policy, income_monthly_yuan=SAMPLE_MONTHLY_INCOME_YUAN, upkeep_monthly_yuan=720, down_payment=0.4, plan="A")
    tags40 = {t.key: t for t in evaluate_car_tags(car=car, brand=brand, rules=rules, fin=fin40, today=date(2026, 11, 25))}
    assert "payment_over_redline" not in tags40
    assert "promo_expired" not in tags40
    assert "promo_expiring_soon" in tags40


def test_demo_api_redline_tag_changes_with_down_payment_and_finance_mode():
    """演示数据验证：高价车在常规低息下随首付抬高消除超红线标签，且推荐最优 0 息方案也能显著降息。"""
    c = TestClient(
        create_app(Settings(data_root=DEMO_ROOT, demo=True, state_db=None, web_dist=None, fixed_today=date(2026, 12, 17)))
    )
    r15_std = c.get(f"{API_PREFIX}/car/cars?downPayment=0.15&plan=A&financeMode=standard").json()
    r40_std = c.get(f"{API_PREFIX}/car/cars?downPayment=0.4&plan=A&financeMode=standard").json()
    r15_best = c.get(f"{API_PREFIX}/car/cars?downPayment=0.15&plan=A&financeMode=best").json()
    assert len(r15_std["brands"]) >= 4
    brand_ids = {b["id"] for b in r15_std["brands"]}
    assert {"qingyun", "beichen", "xingye", "wangchuan"} <= brand_ids

    gt_15_std = next(x for x in r15_std["cars"] if x["id"] == "wangchuan-gt")
    gt_40_std = next(x for x in r40_std["cars"] if x["id"] == "wangchuan-gt")
    gt_15_best = next(x for x in r15_best["cars"] if x["id"] == "wangchuan-gt")
    keys15_std = {t["key"] for t in gt_15_std["autoTags"]}
    keys40_std = {t["key"] for t in gt_40_std["autoTags"]}
    assert "payment_over_redline" in keys15_std
    assert "payment_over_redline" not in keys40_std
    # 推荐最优方案（前3年0息）相对常规低息有效节省利息
    assert gt_15_best["activeFinanceOptionId"] == "zero_interest"
    assert gt_15_best["effectiveFinancePolicy"]["zeroInterestMonths"] == 36
    assert gt_15_best["promoInterestSavingYuan"] > 0
