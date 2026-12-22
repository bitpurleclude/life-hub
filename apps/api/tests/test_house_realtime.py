# -*- coding: utf-8 -*-
"""买房实时测算与车房联动回归测试：账本余额/结余基线、跨年起点、费用联动派生、车贷结清恢复与接口透传。"""
from __future__ import annotations

from datetime import date
import json
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from lifehub.api.main import API_PREFIX, create_app
from lifehub.core.finance import CarFinance, MonthlyFlowSample, car_finance
from lifehub.core.house import HouseInputs, house_calc, resolve_house_baseline, resolve_house_inputs, scenario_inputs
from lifehub.core.plan import car_house_plan, car_policy_warnings, house_calc_with_car
from lifehub.ledger import connect
from lifehub.settings import DEMO_ROOT, REPO_ROOT, Settings
from lifehub.sources import CostItem, Loan, clear_world_cache, get_world, load_world


def test_latest_bank_balance_ordering_and_empty():
    led = connect()
    assert led.latest_bank_balance() is None

    # 非 bank 平台或 balance 为空的银行流水必须被忽略
    led.conn.execute(
        "INSERT INTO transactions(platform, dedup_key, tx_time, amount, balance, direction) VALUES(?,?,?,?,?,?)",
        ("alipay", "a1", "2026-12-20 12:00:00", -50.0, 99999.0, "expense"),
    )
    led.conn.execute(
        "INSERT INTO transactions(platform, dedup_key, tx_time, amount, balance, direction) VALUES(?,?,?,?,?,?)",
        ("bank", "b0", "2026-12-19 10:00:00", -20.0, None, "expense"),
    )
    led.conn.commit()
    assert led.latest_bank_balance() is None

    # 同时间戳按 id DESC 取最新一笔
    led.conn.execute(
        "INSERT INTO transactions(platform, dedup_key, tx_time, amount, balance, direction) VALUES(?,?,?,?,?,?)",
        ("bank", "b1", "2026-12-15 09:00:00", 5000.0, 21000.123, "income"),
    )
    led.conn.execute(
        "INSERT INTO transactions(platform, dedup_key, tx_time, amount, balance, direction) VALUES(?,?,?,?,?,?)",
        ("bank", "b2", "2026-12-17 18:00:00", -100.0, 20900.456, "expense"),
    )
    led.conn.execute(
        "INSERT INTO transactions(platform, dedup_key, tx_time, amount, balance, direction) VALUES(?,?,?,?,?,?)",
        ("bank", "b3", "2026-12-17 18:00:00", -50.0, 20850.555, "expense"),
    )
    led.conn.commit()

    got = led.latest_bank_balance()
    assert got == (20850.56, "2026-12-17")


def test_resolve_house_baseline_ledger_plan_rollover_and_fallback():
    samples = [
        MonthlyFlowSample(month="2026-10", income_yuan=9000.0, expense_yuan=3200.0),
        MonthlyFlowSample(month="2026-11", income_yuan=9200.0, expense_yuan=3600.0),
    ]
    common = dict(
        plan_cash_yuan=20324.07,
        plan_cash_as_of=date(2026, 12, 1),
        plan_monthly_save_yuan=5300.0,
        plan_start_date=date(2026, 12, 1),
        fund_balance_yuan=16730.0,
        fund_monthly_yuan=3346.0,
        fund_balance_as_of=date(2026, 12, 17),
        fund_balance_confirmed=True,
        fund_balance_note="实查余额",
    )

    # 1. ledger 模式 + 跨年自动滚月（2027-01-05 -> 2027-01-01）
    b_ledger = resolve_house_baseline(
        **common,
        ledger_balance=(25600.5, "2027-01-04"),
        ledger_samples=samples,
        today=date(2027, 1, 5),
        prefer_basis="ledger",
    )
    assert b_ledger.basis == "ledger"
    assert b_ledger.ledger_connected is True
    assert b_ledger.cash_yuan == 25600.5
    assert b_ledger.cash_as_of == "2027-01-04"
    assert b_ledger.cash_source_label == "账本银行卡最新余额"
    assert b_ledger.monthly_save_yuan == 5700.0
    assert b_ledger.monthly_save_source_label == "账本近 2 个完整月均净结余"
    assert b_ledger.basis_label == "账本实测（近 2 个完整月）"
    assert b_ledger.ledger_sample_months == ("2026-10", "2026-11")
    assert b_ledger.start_date == date(2027, 1, 1)

    # 2. 强制切换 plan 模式：保留账本参考均值但实际采用画像值与 plan_start_date
    b_plan = resolve_house_baseline(
        **common,
        ledger_balance=(25600.5, "2027-01-04"),
        ledger_samples=samples,
        today=date(2027, 1, 5),
        prefer_basis="plan",
    )
    assert b_plan.basis == "plan"
    assert b_plan.ledger_connected is True
    assert b_plan.cash_yuan == 20324.07
    assert b_plan.cash_as_of == "2026-12-01"
    assert b_plan.monthly_save_yuan == 5300.0
    assert b_plan.start_date == date(2026, 12, 1)

    # 3. 账本缺失时自动降级到 plan 模式
    b_fallback = resolve_house_baseline(
        **common,
        ledger_balance=None,
        ledger_samples=[],
        today=date(2027, 1, 5),
        prefer_basis="ledger",
    )
    assert b_fallback.basis == "plan"
    assert b_fallback.ledger_connected is False
    assert b_fallback.cash_yuan == 20324.07
    assert b_fallback.monthly_save_yuan == 5300.0
    assert b_fallback.start_date == date(2026, 12, 1)

    # 4. 仅有账本余额、暂无完整月流水样本
    b_partial = resolve_house_baseline(
        **common,
        ledger_balance=(31000.0, "2027-01-03"),
        ledger_samples=[],
        today=date(2027, 1, 5),
        prefer_basis="ledger",
    )
    assert b_partial.basis == "ledger"
    assert b_partial.basis_label == "账本余额 + 画像月存"
    assert b_partial.cash_yuan == 31000.0
    assert b_partial.monthly_save_yuan == 5300.0
    assert b_partial.start_date == date(2027, 1, 1)


def test_resolve_house_inputs_auto_cost_items_and_manual_override():
    w = load_world(DEMO_ROOT, demo=True)
    s = w.scenario("demo-new-home-basic")
    p = w.profile
    base = scenario_inputs(
        s,
        w.house.start_date or w.house.as_of,
        p.savings.cash_yuan.value,
        p.living.cash_save_monthly_yuan.value,
        p.housing_fund.balance_yuan.value,
        p.housing_fund.monthly_deposit_yuan.value,
    )

    # 默认参数下：deed_tax / emergency 保持与方案一致且标记 derived
    default_inp = resolve_house_inputs(s, base, w.housing_policy, auto_cost_items=True)
    default_by_key = {c.key: c.amount_yuan for c in default_inp.cost_items}
    assert default_by_key["deed_tax"] == 6000.0
    assert default_by_key["emergency"] == 15000.0
    assert default_inp.derived_cost_keys == frozenset({"deed_tax", "emergency"})
    assert default_inp.auto_cost_items is True

    # 拉高贷款至 80 万（总价 = 12 万 + 80 万 = 92 万）：契税联动涨到 9200，应急金按 6 个月月供抬升
    scaled = resolve_house_inputs(s, base, w.housing_policy, loan_yuan=800000, auto_cost_items=True)
    scaled_by_key = {c.key: c.amount_yuan for c in scaled.cost_items}
    assert scaled.price_yuan == 920000.0
    assert scaled_by_key["deed_tax"] == 9200.0
    assert scaled_by_key["emergency"] > 15000.0
    assert scaled.derived_cost_keys == frozenset({"deed_tax", "emergency"})

    # 关闭 auto_cost_items：保持原始方案费用项，不标记 derived
    static = resolve_house_inputs(s, base, w.housing_policy, loan_yuan=800000, auto_cost_items=False)
    static_by_key = {c.key: c.amount_yuan for c in static.cost_items}
    assert static_by_key["deed_tax"] == 6000.0
    assert static_by_key["emergency"] == 15000.0
    assert static.derived_cost_keys == frozenset()
    assert static.auto_cost_items is False

    # 手动覆写 other_costs_yuan：单项覆盖，关闭 derived
    manual = resolve_house_inputs(s, base, w.housing_policy, other_costs_yuan=88888.0, auto_cost_items=True)
    assert len(manual.cost_items) == 1
    assert manual.cost_items[0].key == "other"
    assert manual.cost_items[0].label == "首付以外费用（手动覆写）"
    assert manual.cost_items[0].amount_yuan == 88888.0
    assert manual.derived_cost_keys == frozenset()
    assert manual.auto_cost_items is False


def test_house_calc_with_car_recovers_after_loan_payoff():
    base = HouseInputs(
        price_yuan=500000,
        down_yuan=100000,
        fund_direct=True,
        cost_items=[CostItem(key="all", label="费用", amount_yuan=100000)],
        loans=[Loan(kind="fund", principal_yuan=400000, annual_rate=0.026, years=30)],
        cash_yuan=50000,
        monthly_save_yuan=2500,
        fund_balance_yuan=10000,
        fund_monthly_yuan=2000,
        start_date=date(2026, 12, 1),
    )
    # 车贷 24 期、月供 2200 + 养车 600 = 2800（> 基准月存 2500），但 24 期结清后月存恢复至 1900
    car = CarFinance(
        months=24,
        fee_rate=0.0,
        down_payment_yuan=30000,
        loan_principal_yuan=52800,
        purchase_tax_yuan=0,
        insurance_yuan=0,
        registration_yuan=0,
        upfront_cash_yuan=30000,
        subsidy_yuan=0,
        first_payment_yuan=30000,
        total_interest_yuan=0.0,
        monthly_payment_yuan=2200.0,
        monthly_total_yuan=2800.0,
        income_ratio=0.3,
    )
    res = house_calc_with_car(base, car)
    assert res.months_to_ready is not None
    assert res.months_to_ready > 24
    # 验证第 24 期现金 = 20000 + 24 * (2500 - 2800) = 12800；第 25 期起每月回升 1900 -> 14700
    pt24 = next(p for p in res.timeline if p.month_offset == 24)
    pt25 = next(p for p in res.timeline if p.month_offset == 25)
    assert pt24.cash_yuan == 12800
    assert pt25.cash_yuan == 14700

    # 校验政策到期/临期提醒
    w = load_world(DEMO_ROOT, demo=True)
    assert car_policy_warnings(w.auto_policy, "A", date(2026, 12, 10)) == []
    soon = car_policy_warnings(w.auto_policy, "A", date(2027, 12, 15))
    assert any("截止" in msg for msg in soon)
    expired_a = car_policy_warnings(w.auto_policy, "A", date(2028, 1, 5))
    assert any("报废更新国补" in msg and "到期" in msg for msg in expired_a)
    expired_b = car_policy_warnings(w.auto_policy, "B", date(2028, 1, 5))
    assert all("报废更新国补" not in msg for msg in expired_b)
    assert any("购置税" in msg for msg in expired_b)


def test_plan_car_house_forwards_house_overrides_and_matches_calc(client):
    params = (
        "scenarioId=demo-new-home-full"
        "&cashflowBasis=plan"
        "&cashYuan=45000"
        "&monthlySaveYuan=7200"
        "&fundBalanceYuan=25000"
        "&fundMonthlyYuan=3500"
        "&downYuan=140000"
        "&loanYuan=520000"
        "&fundLoanCapYuan=400000"
        "&years=25"
        "&autoCostItems=true"
    )
    calc_res = client.get(f"{API_PREFIX}/house/calc?{params}").json()
    plan_res = client.get(f"{API_PREFIX}/plan/car-house?{params}&downPayment=0.4&plan=B").json()

    assert plan_res["scenarioId"] == "demo-new-home-full"
    assert plan_res["basis"] == "plan"
    assert plan_res["downPayment"] == 0.4
    assert plan_res["plan"] == "B"
    assert plan_res["downPaymentOptions"] == [0.3, 0.4, 0.5]
    assert [p["id"] for p in plan_res["planOptions"]] == ["A", "B"]
    assert plan_res["baseline"]["monthsToReady"] == calc_res["monthsToReady"]
    assert plan_res["baseline"]["readyMonth"] == calc_res["readyMonth"]


def test_house_endpoints_and_overview_share_ledger_baseline():
    app = create_app(
        Settings(data_root=DEMO_ROOT, demo=True, state_db=None, web_dist=None, fixed_today=date(2027, 1, 8))
    )
    c = TestClient(app)

    sc_ledger = c.get(f"{API_PREFIX}/house/scenarios").json()
    sc_plan = c.get(f"{API_PREFIX}/house/scenarios?cashflowBasis=plan").json()
    overview = c.get(f"{API_PREFIX}/overview").json()

    assert sc_ledger["baseline"]["basis"] == "ledger"
    assert sc_ledger["baseline"]["startDate"] == "2027-01-01"
    assert sc_ledger["policy"]["deedTaxRate"] == 0.01
    assert sc_plan["baseline"]["basis"] == "plan"
    assert sc_plan["baseline"]["startDate"] == "2026-12-01"

    rec = next(s for s in sc_ledger["scenarios"] if s["recommended"])
    house_card = next(m for m in overview["matters"] if m["key"] == "house")
    earliest_metric = next(x for x in house_card["metrics"] if x["label"] == "最早落地")
    assert earliest_metric["value"] == rec["result"]["readyMonth"]


def test_world_cache_ttl_guard_and_clear():
    clear_world_cache()
    w1 = get_world(DEMO_ROOT, demo=True)
    w2 = get_world(DEMO_ROOT, demo=True)
    assert w1 is w2
    clear_world_cache()
    w3 = get_world(DEMO_ROOT, demo=True)
    assert w3 is not w1


def test_custom_house_scenario_crud_and_builtin_readonly(tmp_path):
    db_path = tmp_path / "house_state.db"
    app = create_app(
        Settings(data_root=DEMO_ROOT, demo=True, state_db=db_path, web_dist=None, fixed_today=date(2027, 1, 8))
    )
    c = TestClient(app)

    # 1. 初始列表全为内置方案（custom=False）
    initial = c.get(f"{API_PREFIX}/house/scenarios").json()
    builtin_count = len(initial["scenarios"])
    assert builtin_count >= 2
    assert all(s["custom"] is False and s["updatedAt"] is None for s in initial["scenarios"])
    builtin_id = initial["scenarios"][0]["id"]

    # 2. 创建自定义方案（含组合贷拆单与启用/停用费用项）
    create_payload = {
        "name": "示例 · 我的定制买房方案",
        "note": "含组合贷与可勾选费用项",
        "priceYuan": 700000,
        "downYuan": 150000,
        "fundDirect": True,
        "loanYuan": 550000,
        "fundLoanCapYuan": 400000,
        "fundRate": 0.026,
        "commercialRate": 0.03,
        "years": 30,
        "repayment": "equal_installment",
        "autoCostItems": True,
        "costItems": [
            {"key": "deed_tax", "label": "契税", "amountYuan": 5000, "enabled": True, "autoRule": "deed_tax"},
            {"key": "reno", "label": "装修预算", "amountYuan": 60000, "enabled": True, "autoRule": "none"},
            {"key": "parking", "label": "车位预算", "amountYuan": 80000, "enabled": False, "autoRule": "none"},
            {"key": "emergency", "label": "应急金", "amountYuan": 12000, "enabled": True, "autoRule": "emergency"},
        ],
    }
    created_resp = c.post(f"{API_PREFIX}/house/scenarios", json=create_payload)
    assert created_resp.status_code == 201, created_resp.text
    created = created_resp.json()
    cid = created["id"]
    assert cid.startswith("custom-")
    assert created["custom"] is True
    assert created["recommended"] is False
    assert created["updatedAt"] is not None
    assert created["autoCostItems"] is True
    assert [(l["kind"], l["principalYuan"]) for l in created["loans"]] == [("fund", 400000.0), ("commercial", 150000.0)]
    # 结果里契税联动 700000 * 1% = 7000，且停用的车位 80000 不计入 otherCostsYuan 但仍保留在 costItems
    res_items = {x["key"]: x for x in created["result"]["inputs"]["costItems"]}
    assert set(res_items) == {"deed_tax", "reno", "parking", "emergency"}
    assert res_items["deed_tax"]["amountYuan"] == 7000.0 and res_items["deed_tax"]["derived"] is True
    assert res_items["parking"]["enabled"] is False and res_items["parking"]["amountYuan"] == 80000.0
    assert res_items["emergency"]["derived"] is True
    expected_other = sum(x["amountYuan"] for x in created["result"]["inputs"]["costItems"] if x["enabled"])
    assert created["result"]["otherCostsYuan"] == expected_other

    # 3. 列表应把自定义方案追加在内置方案之后
    listed = c.get(f"{API_PREFIX}/house/scenarios").json()
    assert len(listed["scenarios"]) == builtin_count + 1
    assert listed["scenarios"][-1]["id"] == cid
    assert listed["scenarios"][-1]["custom"] is True

    # 4. 自定义方案支持 /house/calc 与 /plan/car-house
    calc_custom = c.get(f"{API_PREFIX}/house/calc?scenarioId={cid}&cashflowBasis=plan").json()
    plan_custom = c.get(f"{API_PREFIX}/plan/car-house?scenarioId={cid}&cashflowBasis=plan&downPayment=0.3&plan=A").json()
    assert calc_custom["inputs"]["scenarioId"] == cid
    assert plan_custom["scenarioId"] == cid
    assert plan_custom["scenarioName"] == "示例 · 我的定制买房方案"
    assert plan_custom["baseline"]["monthsToReady"] == calc_custom["monthsToReady"]
    assert plan_custom["baseline"]["readyMonth"] == calc_custom["readyMonth"]

    # 5. 更新（改名 + 关闭联动）并确认 created_at 不被覆盖
    raw_before = app.state.state.get_house_scenario(cid)
    update_payload = {
        **create_payload,
        "name": "示例 · 已重命名方案",
        "autoCostItems": False,
        "costItems": [
            {"key": "deed_tax", "label": "契税", "amountYuan": 5000, "enabled": True, "autoRule": "deed_tax"},
            {"key": "reno", "label": "装修预算", "amountYuan": 30000, "enabled": True, "autoRule": "none"},
        ],
    }
    updated_resp = c.put(f"{API_PREFIX}/house/scenarios/{cid}", json=update_payload)
    assert updated_resp.status_code == 200, updated_resp.text
    updated = updated_resp.json()
    assert updated["name"] == "示例 · 已重命名方案"
    assert updated["autoCostItems"] is False
    assert updated["result"]["autoCostItems"] is False
    assert updated["result"]["otherCostsYuan"] == 35000.0
    raw_after = app.state.state.get_house_scenario(cid)
    assert raw_after["created_at"] == raw_before["created_at"]

    # /house/calc 不传 autoCostItems 时沿用自定义方案的 auto_cost_items=False
    calc_after_upd = c.get(f"{API_PREFIX}/house/calc?scenarioId={cid}&cashflowBasis=plan").json()
    assert calc_after_upd["autoCostItems"] is False
    assert calc_after_upd["otherCostsYuan"] == 35000.0

    # 6. 内置方案不可 PUT/DELETE（返回 400 builtin_scenario_readonly）
    put_builtin = c.put(f"{API_PREFIX}/house/scenarios/{builtin_id}", json=update_payload)
    assert put_builtin.status_code == 400
    assert put_builtin.json()["error"]["code"] == "builtin_scenario_readonly"

    del_builtin = c.delete(f"{API_PREFIX}/house/scenarios/{builtin_id}")
    assert del_builtin.status_code == 400
    assert del_builtin.json()["error"]["code"] == "builtin_scenario_readonly"

    # 不存在的自定义方案 PUT/DELETE 返回 404
    assert c.put(f"{API_PREFIX}/house/scenarios/custom-missing", json=update_payload).status_code == 404
    assert c.delete(f"{API_PREFIX}/house/scenarios/custom-missing").status_code == 404

    # 7. 删除自定义方案，随后列表恢复、calc 返回 404
    del_resp = c.delete(f"{API_PREFIX}/house/scenarios/{cid}")
    assert del_resp.status_code == 204
    after_del = c.get(f"{API_PREFIX}/house/scenarios").json()
    assert len(after_del["scenarios"]) == builtin_count
    assert c.get(f"{API_PREFIX}/house/calc?scenarioId={cid}").status_code == 404
    assert c.get(f"{API_PREFIX}/plan/car-house?scenarioId={cid}").status_code == 404


def test_toggleable_cost_items_and_cost_items_json_sync_between_calc_and_plan(client):
    # 1. 构造两份仅有一项 enabled 不同的费用明细：取消勾选大额装修项应减少 otherCostsYuan 并缩短 monthsToReady
    items_all_on = [
        {"key": "deed_tax", "label": "契税", "amountYuan": 6000, "enabled": True, "autoRule": "deed_tax"},
        {"key": "reno", "label": "硬装", "amountYuan": 90000, "enabled": True, "autoRule": "none"},
        {"key": "emergency", "label": "应急金", "amountYuan": 15000, "enabled": True, "autoRule": "emergency"},
    ]
    items_reno_off = [
        {"key": "deed_tax", "label": "契税", "amountYuan": 6000, "enabled": True, "autoRule": "deed_tax"},
        {"key": "reno", "label": "硬装", "amountYuan": 90000, "enabled": False, "autoRule": "none"},
        {"key": "emergency", "label": "应急金", "amountYuan": 15000, "enabled": True, "autoRule": "emergency"},
    ]
    base_qs = "scenarioId=demo-new-home-basic&cashflowBasis=plan&cashYuan=50000&monthlySaveYuan=5000"
    res_on = client.get(f"{API_PREFIX}/house/calc?{base_qs}&costItemsJson={quote(json.dumps(items_all_on))}").json()
    res_off = client.get(f"{API_PREFIX}/house/calc?{base_qs}&costItemsJson={quote(json.dumps(items_reno_off))}").json()

    assert res_on["otherCostsYuan"] - res_off["otherCostsYuan"] == 90000.0
    assert res_off["monthsToReady"] < res_on["monthsToReady"]
    # 被取消勾选的项仍保留在 inputs.costItems 供界面回勾
    off_map = {x["key"]: x for x in res_off["inputs"]["costItems"]}
    assert "reno" in off_map
    assert off_map["reno"]["enabled"] is False
    assert off_map["reno"]["amountYuan"] == 90000.0
    assert off_map["reno"]["autoRule"] == "none"
    assert off_map["deed_tax"]["derived"] is True and off_map["deed_tax"]["autoRule"] == "deed_tax"

    # 2. 同一 costItemsJson 传给 /plan/car-house，其不买车基线必须与 /house/calc 完全一致
    plan_off = client.get(
        f"{API_PREFIX}/plan/car-house?{base_qs}&costItemsJson={quote(json.dumps(items_reno_off))}&downPayment=0.3&plan=A"
    ).json()
    assert plan_off["baseline"]["monthsToReady"] == res_off["monthsToReady"]
    assert plan_off["baseline"]["readyMonth"] == res_off["readyMonth"]

    # 3. 非法 costItemsJson 在 /house/calc 与 /plan/car-house 均返回 422
    for bad in [
        "{not-json",
        json.dumps({"not": "a-list"}),
        json.dumps([{"key": "x", "label": "负金额", "amountYuan": -100}]),
        json.dumps([{"key": f"k{i}", "label": f"项{i}", "amountYuan": 100} for i in range(31)]),
    ]:
        enc = quote(bad)
        r_calc = client.get(f"{API_PREFIX}/house/calc?costItemsJson={enc}")
        assert r_calc.status_code == 422 and r_calc.json()["error"]["code"] == "validation_failed"
        r_plan = client.get(f"{API_PREFIX}/plan/car-house?costItemsJson={enc}")
        assert r_plan.status_code == 422 and r_plan.json()["error"]["code"] == "validation_failed"


def test_zero_down_subsidy_surplus_flows_into_house_cash():
    """0% 首付且国补高于签约垫付时，补贴结余自动并入购房现金流。"""
    w = load_world(DEMO_ROOT, demo=True)
    car = w.cars[0]  # 12.98 万示例车
    fin0 = car_finance(
        price_yuan=car.price_yuan,
        policy=w.auto_policy,
        income_monthly_yuan=10000,
        upkeep_monthly_yuan=car.upkeep_monthly_yuan,
        down_payment=0.0,
        plan="A",
    )
    assert fin0.upfront_cash_yuan > 0
    assert fin0.first_payment_yuan < 0
    assert fin0.net_first_payment_yuan == 0
    assert fin0.subsidy_surplus_yuan == -fin0.first_payment_yuan

    base = HouseInputs(
        price_yuan=500000,
        down_yuan=100000,
        fund_direct=True,
        cost_items=[CostItem(key="all", label="费用", amount_yuan=80000)],
        loans=[Loan(kind="fund", principal_yuan=400000, annual_rate=0.026, years=30)],
        cash_yuan=50000,
        monthly_save_yuan=6000,
        fund_balance_yuan=10000,
        fund_monthly_yuan=2000,
        start_date=date(2026, 12, 1),
    )
    _baseline, rows = car_house_plan([(car, fin0)], base)
    # 第 0 月初始现金 = 50000 - first_payment_yuan = 50000 + subsidy_surplus_yuan
    assert rows[0].result.timeline[0].cash_yuan == 50000 + fin0.subsidy_surplus_yuan


def test_car_finance_options_and_overrides_sync_between_cars_and_plan(client):
    """选车与车房联动共用同一金融方案引擎：支持 best/standard、0% 首付补贴结余与单车覆写。"""
    # 1. 默认 best 模式 vs 单车覆写 xingye-m5 -> standard
    cars_best = client.get(f"{API_PREFIX}/car/cars?downPayment=0.3&plan=A").json()
    assert cars_best["financeMode"] == "best"
    m5_best = next(c for c in cars_best["cars"] if c["id"] == "xingye-m5")
    assert m5_best["recommendedFinanceOptionId"] == "zero_interest"
    assert m5_best["activeFinanceOptionId"] == "zero_interest"
    assert m5_best["finance"]["totalInterestYuan"] == 0.0
    assert m5_best["finance"]["optionId"] == "zero_interest"

    ov = quote(json.dumps({"xingye-m5": "standard"}))
    cars_ov = client.get(f"{API_PREFIX}/car/cars?downPayment=0.3&plan=A&financeOverridesJson={ov}").json()
    m5_ov = next(c for c in cars_ov["cars"] if c["id"] == "xingye-m5")
    assert m5_ov["recommendedFinanceOptionId"] == "zero_interest"
    assert m5_ov["activeFinanceOptionId"] == "standard"
    assert m5_ov["finance"]["totalInterestYuan"] > 0
    assert m5_ov["finance"]["monthlyTotalYuan"] > m5_best["finance"]["monthlyTotalYuan"]

    # 2. 车房联动同步响应同一 financeOverridesJson：切回常规贷后月总上升且买房推后
    base_qs = "scenarioId=demo-new-home-full&cashflowBasis=plan&cashYuan=80000&monthlySaveYuan=5000&downPayment=0.3&plan=A"
    plan_best = client.get(f"{API_PREFIX}/plan/car-house?{base_qs}").json()
    plan_ov = client.get(f"{API_PREFIX}/plan/car-house?{base_qs}&financeOverridesJson={ov}").json()
    assert plan_best["financeMode"] == "best"
    row_best = next(r for r in plan_best["rows"] if r["carId"] == "xingye-m5")
    row_ov = next(r for r in plan_ov["rows"] if r["carId"] == "xingye-m5")
    assert row_best["activeFinanceOptionId"] == "zero_interest"
    assert row_best["recommendedFinanceOptionId"] == "zero_interest"
    assert row_best["monthlyTotalYuan"] == m5_best["finance"]["monthlyTotalYuan"]
    assert row_best["totalInterestYuan"] == 0.0
    assert row_ov["activeFinanceOptionId"] == "standard"
    assert row_ov["monthlyTotalYuan"] == m5_ov["finance"]["monthlyTotalYuan"]
    assert row_ov["totalInterestYuan"] > 0
    assert row_ov["monthsToReady"] > row_best["monthsToReady"]
    assert row_ov["delayMonths"] > row_best["delayMonths"]

    # 3. 0% 首付：补贴结余字段与最低首付门槛检查
    plan_zero = client.get(f"{API_PREFIX}/plan/car-house?downPayment=0&plan=A").json()
    a3_zero = next(r for r in plan_zero["rows"] if r["carId"] == "qingyun-a3-max")
    assert a3_zero["upfrontCashYuan"] > 0
    assert a3_zero["firstPaymentYuan"] < 0
    assert a3_zero["netFirstPaymentYuan"] == 0
    assert a3_zero["subsidySurplusYuan"] == -a3_zero["firstPaymentYuan"]
    # beichen-l7 品牌要求首付 >= 3 万：在各车最佳模式下，即使全局首付 0%，也自动按政策最低首付 3 万使 0 息方案成立
    l7_zero = next(r for r in plan_zero["rows"] if r["carId"] == "beichen-l7")
    assert l7_zero["recommendedFinanceOptionId"] == "zero_interest"
    assert l7_zero["activeFinanceOptionId"] == "zero_interest"
    assert l7_zero["policyDownApplied"] is True
    assert l7_zero["downPaymentYuan"] == 30000
    l7_zero_opt = next(o for o in l7_zero["financeOptions"] if o["id"] == "zero_interest")
    assert l7_zero_opt["policyDownApplied"] is True and l7_zero_opt["downPaymentYuan"] == 30000

    # 4. 非法 financeOverridesJson 在两处接口均返回 422 validation_failed
    for bad in ["{bad-json", json.dumps(["not-a-dict"]), json.dumps({"car": 123})]:
        enc = quote(bad)
        r1 = client.get(f"{API_PREFIX}/car/cars?financeOverridesJson={enc}")
        assert r1.status_code == 422 and r1.json()["error"]["code"] == "validation_failed"
        r2 = client.get(f"{API_PREFIX}/plan/car-house?financeOverridesJson={enc}")
        assert r2.status_code == 422 and r2.json()["error"]["code"] == "validation_failed"

    # 5. /car/prefs 持久化保存 financeMode 与 financeOverrides
    saved = client.put(
        f"{API_PREFIX}/car/prefs",
        json={"financeMode": "standard", "financeOverrides": {"xingye-m5": "zero_interest"}},
    ).json()
    assert saved["financeMode"] == "standard"
    assert saved["financeOverrides"] == {"xingye-m5": "zero_interest"}
    loaded = client.get(f"{API_PREFIX}/car/prefs").json()
    assert loaded["financeMode"] == "standard"
    assert loaded["financeOverrides"] == {"xingye-m5": "zero_interest"}


def test_demo_override_from_zero_interest_to_standard_delays_house():
    """演示数据验证：将 5 年 0 息车型切回常规低息会抬高月支出并推迟买房落地月。"""
    app = create_app(Settings(data_root=DEMO_ROOT, demo=True, state_db=None, web_dist=None, fixed_today=date(2026, 12, 17)))
    c = TestClient(app)
    car_id = "xingye-m5"
    ov = quote(json.dumps({car_id: "standard"}))

    p_best = c.get(f"{API_PREFIX}/plan/car-house?downPayment=0.3&plan=A&cashflowBasis=plan").json()
    p_std = c.get(f"{API_PREFIX}/plan/car-house?downPayment=0.3&plan=A&cashflowBasis=plan&financeOverridesJson={ov}").json()
    r_best = next(r for r in p_best["rows"] if r["carId"] == car_id)
    r_std = next(r for r in p_std["rows"] if r["carId"] == car_id)
    assert r_best["activeFinanceOptionId"] == "zero_interest"
    assert r_std["activeFinanceOptionId"] == "standard"
    assert r_std["monthlyTotalYuan"] > r_best["monthlyTotalYuan"]
    assert r_std["totalInterestYuan"] > r_best["totalInterestYuan"]
    assert r_std["monthsToReady"] is not None and r_best["monthsToReady"] is not None
    assert r_std["monthsToReady"] >= r_best["monthsToReady"]


def test_overview_car_house_and_facts_brief_sync_ledger_balance():
    """总控台、买车、买房与 AI 事实快照在有账本时统一联动账本银行卡最新余额。"""
    app = create_app(
        Settings(data_root=DEMO_ROOT, demo=True, state_db=None, web_dist=None, fixed_today=date(2027, 1, 8))
    )
    c = TestClient(app)

    ledger_ov = c.get(f"{API_PREFIX}/ledger/overview").json()
    closing_bal = ledger_ov["totals"]["balanceClosingYuan"]
    assert closing_bal is not None

    overview = c.get(f"{API_PREFIX}/overview").json()
    cars_ledger = c.get(f"{API_PREFIX}/car/cars").json()
    cars_plan = c.get(f"{API_PREFIX}/car/cars?cashflowBasis=plan").json()
    house_ledger = c.get(f"{API_PREFIX}/house/scenarios").json()

    # 总控台、买车(账本口径)、买房(账本口径)全部一致指向账本最新银行卡余额
    assert overview["cashflow"]["savingsYuan"] == closing_bal
    assert overview["cashflow"]["savingsSource"] == "ledger"
    assert overview["cashflow"]["savingsConfirmed"] is True
    assert overview["cashflow"]["savingsAsOf"] is not None
    assert house_ledger["baseline"]["cashYuan"] == closing_bal
    assert cars_ledger["affordability"]["cashSavingsYuan"] == closing_bal
    assert cars_ledger["affordability"]["cashSavingsSource"] == "ledger"
    assert cars_ledger["affordability"]["cashSavingsAsOf"] == overview["cashflow"]["savingsAsOf"]

    # 买车切回计划口径时，存款同步回退个人画像静态值
    assert cars_plan["affordability"]["cashSavingsSource"] == "plan"
    assert cars_plan["affordability"]["cashSavingsYuan"] == 80000.0
    assert cars_plan["affordability"]["cashSavingsAsOf"] == "2026-12-01"

    # L2 facts_brief 快照也联动最新银行卡余额
    w = load_world(DEMO_ROOT, demo=True)
    snap, _ = app.state.snapshots.get(
        "facts_brief",
        world=w,
        store=app.state.state,
        ledger=app.state.ledger,
        today=date(2027, 1, 8),
    )
    assert snap["payload"]["profile"]["cash_savings_yuan"] == closing_bal
    assert snap["payload"]["profile"]["cash_savings_source"] == "ledger"
    assert str(closing_bal) in snap["payload_md"]
