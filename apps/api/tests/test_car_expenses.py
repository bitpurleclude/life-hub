# -*- coding: utf-8 -*-
"""现用车手账（car_expenses）纯函数识别/汇总与端到端 API 集成测试。"""
from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient

from lifehub.api.main import create_app
from lifehub.core.car_expenses import (
    CAR_EXPENSE_CATEGORIES,
    build_expense_candidates,
    classify_car_expense_tx,
    default_car_expense_config,
    make_override_id,
    summarize_car_expenses,
)
from lifehub.settings import DEMO_ROOT, Settings


def _tx(
    tx_id: int,
    day: str,
    amount: float,
    *,
    ledger_category: str = "其他支出",
    counterparty: str = "",
    item: str = "",
    summary: str = "",
    platform: str = "alipay",
    aa_offset: float = 0.0,
) -> dict:
    ckey = f'["{platform}","{day}","-{amount:.2f}","{counterparty}","{item}",1]'
    return {
        "tx_id": tx_id,
        "content_key": ckey,
        "platform": platform,
        "platform_label": platform,
        "tx_time": f"{day} 10:00:00",
        "date": day,
        "time": "10:00",
        "gross_amount_yuan": amount + aa_offset,
        "aa_offset_yuan": aa_offset,
        "amount_yuan": amount,
        "summary": summary,
        "counterparty": counterparty,
        "item": item,
        "pay_method": "",
        "ledger_category": ledger_category,
        "note": "",
        "source": "import",
    }


def test_classify_all_12_categories_and_generic_umbrella():
    cases = [
        (_tx(1, "2026-05-01", 300, ledger_category="加油", counterparty="示例油站"), "fuel", "high"),
        (_tx(2, "2026-05-02", 42, ledger_category="交通出行", counterparty="示例特来电快充站"), "charging", "high"),
        (_tx(3, "2026-05-03", 38, ledger_category="交通出行", counterparty="示例洗车店", item="精洗"), "wash", "high"),
        (_tx(4, "2026-05-04", 350, ledger_category="其他支出", counterparty="示例途虎养车", item="常规小保养机油机滤"), "maintenance", "high"),
        (_tx(5, "2026-05-05", 120, ledger_category="其他支出", counterparty="示例汽修厂", item="补胎与钣金"), "repair", "high"),
        (_tx(6, "2026-05-06", 15, ledger_category="交通出行", counterparty="示例商场", item="在【示例停车场】支付停车费15元"), "parking", "high"),
        (_tx(7, "2026-05-07", 3600, ledger_category="其他支出", counterparty="示例保险", item="交强险+商业车险+车船税"), "insurance", "high"),
        (_tx(8, "2026-05-08", 68, ledger_category="交通出行", counterparty="示例高速", item="高速通行费ETC扣费"), "toll", "high"),
        (_tx(9, "2026-05-09", 260, ledger_category="其他支出", counterparty="示例检测站", item="机动车上线年检尾气检测"), "tax_inspection", "high"),
        (_tx(10, "2026-05-10", 98, ledger_category="交通出行", counterparty="示例代驾", item="代驾服务"), "violation_rescue", "high"),
        (_tx(11, "2026-05-11", 79, ledger_category="商超日用", counterparty="示例百货", item="四季防冻玻璃水与雨刮片"), "supplies", "high"),
        (_tx(12, "2026-05-12", 120, ledger_category="爱车养车", counterparty="示例汽车服务", item="扫码付款"), "other", "review"),
        (_tx(13, "2026-05-13", 60, ledger_category="爱车养车", counterparty="示例汽服", item="车辆美容打蜡"), "wash", "high"),
        (_tx(14, "2026-05-14", 35, ledger_category="其他支出", counterparty="示例充电", item="汽车充电快充费用"), "charging", "high"),
        (_tx(15, "2026-05-15", 220, ledger_category="其他支出", counterparty="示例养车", item="轮胎换位与四轮动平衡"), "maintenance", "high"),
        (_tx(16, "2026-05-16", 85, ledger_category="其他支出", counterparty="示例汽修厂", item="右后轮扎钉补胎与动平衡"), "repair", "high"),
    ]
    for tx, exp_cat, exp_conf in cases:
        res = classify_car_expense_tx(tx)
        assert res is not None, tx
        assert res["excluded"] is False
        assert res["category"] == exp_cat, (tx, res)
        assert res["confidence"] == exp_conf, (tx, res)


def test_classify_excludes_common_false_positives():
    non_car = [
        _tx(1, "2026-06-01", 25, ledger_category="交通出行", counterparty="高德打车", item="打车订单"),
        _tx(2, "2026-06-02", 5, ledger_category="交通出行", counterparty="示例地铁", item="地铁乘车"),
        _tx(3, "2026-06-03", 120, ledger_category="交通出行", counterparty="示例铁路", item="火车票"),
        _tx(4, "2026-06-04", 88, ledger_category="搬家货运", counterparty="货拉拉", item="货运订单"),
        _tx(5, "2026-06-05", 199, ledger_category="其他支出", counterparty="示例保险", item="百万医疗险"),
        _tx(6, "2026-06-06", 12, ledger_category="其他支出", counterparty="示例店铺", item="网购运费险"),
        _tx(7, "2026-06-07", 99, ledger_category="数码电器", counterparty="示例数码", item="快充充电宝"),
        _tx(8, "2026-06-08", 120, ledger_category="电费(宿舍)", counterparty="示例供电", item="宿舍电费"),
        _tx(9, "2026-06-09", 45, ledger_category="生活缴费", counterparty="示例家政", item="空调清洗"),
        _tx(10, "2026-06-10", 150, ledger_category="医疗健康", counterparty="示例口腔", item="洁牙洗牙"),
        _tx(11, "2026-06-11", 280, ledger_category="数码电器", counterparty="示例维修", item="手机维修屏幕维修"),
        _tx(12, "2026-06-12", 18, ledger_category="餐饮美食", counterparty="示例奶茶", item="加油鸭饮品"),
        _tx(13, "2026-06-13", 10, ledger_category="其他支出", counterparty="示例店铺", item="books etc. note"),
    ]
    for tx in non_car:
        assert classify_car_expense_tx(tx) is None, tx


def test_rules_overrides_and_odometer_summary():
    txs = [
        _tx(1, "2026-05-10", 300.0, ledger_category="加油", counterparty="示例油站", aa_offset=100.0),
        _tx(2, "2026-06-15", 50.0, ledger_category="其他支出", counterparty="示例未知小店", item="神秘消费"),
        _tx(3, "2026-07-01", 40.0, ledger_category="其他支出", counterparty="示例洗车工坊", item="洗车"),
        _tx(4, "2026-08-01", 60.0, ledger_category="我的车务", counterparty="示例商户", item="代办"),
        _tx(5, "2026-04-01", 500.0, ledger_category="加油", counterparty="旧车加油站"),
        _tx(6, "2026-09-01", 80.0, ledger_category="交通出行", counterparty="示例停车场", item="出差报销停车费"),
    ]
    cfg = {
        **default_car_expense_config(),
        "start_date": "2026-05-01",
        "odometer_start_km": 10000,
        "odometer_current_km": 11000,
        "include_categories": ["我的车务"],
        "exclude_keywords": ["出差报销"],
        "custom_rules": [{"keyword": "神秘消费", "category": "supplies"}],
    }
    overrides = [
        {
            "id": make_override_id(txs[2]["content_key"]),
            "kind": "tx_override",
            "payload": {"content_key": txs[2]["content_key"], "action": "exclude", "category": None, "note": "帮朋友垫付"},
        },
        {
            "id": make_override_id(txs[3]["content_key"]),
            "kind": "tx_override",
            "payload": {"content_key": txs[3]["content_key"], "action": "include", "category": "tax_inspection", "note": "年检代办"},
        },
    ]

    summary = summarize_car_expenses(
        txs,
        cfg,
        overrides,
        ledger_connected=True,
        today=date(2026, 9, 10),
        range_key="all",
        planned_monthly_yuan=600.0,
    )

    assert len(summary["by_category"]) == len(CAR_EXPENSE_CATEGORIES) == 12
    assert summary["window_from"] == "2026-05-01"
    assert summary["total_yuan"] == 410.0  # 300(净额) + 50(supplies) + 60(tax_inspection)
    assert summary["fuel_and_charging_yuan"] == 300.0
    assert summary["driven_km"] == 1000
    assert summary["cost_per_km_yuan"] == 0.41
    assert summary["energy_cost_per_km_yuan"] == 0.3
    assert summary["tx_count"] == 3
    assert summary["included_override_count"] == 1
    assert summary["excluded_override_count"] == 1
    assert summary["is_partial_year"] is True
    assert summary["compare_baseline_label"] == "沙盘预估月均"
    assert summary["compare_baseline_yuan"] == 600.0

    # 候选搜索状态校验
    cands = build_expense_candidates(txs, cfg, overrides, q="示例")
    status_by_id = {c["tx_id"]: c["status"] for c in cands}
    assert status_by_id[1] == "included"
    assert status_by_id[2] == "included"
    assert status_by_id[3] == "excluded"
    assert status_by_id[4] == "included"
    assert status_by_id[6] == "unmatched"


def _make_client(tmp_path, *, demo: bool = True) -> TestClient:
    settings = Settings(
        data_root=DEMO_ROOT,
        demo=demo,
        state_db=tmp_path / "state.db",
        ledger_db=None,
        web_dist=None,
        fixed_today=date(2026, 12, 18),
    )
    return TestClient(create_app(settings))


def test_car_expenses_api_demo_crud_and_reset_isolation(tmp_path):
    client = _make_client(tmp_path, demo=True)

    # 1. 演示模式自动识别出预置车辆示例流水（涵盖核心项与易漏项、待复核）
    r = client.get("/api/v1/car/garage/expenses?range=all")
    assert r.status_code == 200
    d = r.json()
    assert d["ledgerConnected"] is True
    assert d["totalYuan"] > 4000
    assert d["reviewCount"] >= 1
    cat_map = {row["key"]: row for row in d["byCategory"]}
    for expected in ("fuel", "wash", "maintenance", "repair", "parking", "insurance", "toll", "supplies", "other"):
        assert cat_map[expected]["hasData"] is True, expected

    # 2. 检索账本候选
    rc = client.get("/api/v1/car/garage/expenses/candidates?q=示例洗车")
    assert rc.status_code == 200
    assert rc.json()["ledgerConnected"] is True
    assert len(rc.json()["items"]) >= 1

    # 3. 更新现用车配置
    r_cfg = client.put(
        "/api/v1/car/garage/expenses/config",
        json={
            "vehicleName": "示例代步燃油车",
            "plateLabel": "主力车",
            "powerKind": "ice",
            "startDate": "",
            "odometerStartKm": 20000,
            "odometerCurrentKm": 28000,
            "monthlyBudgetYuan": 900,
            "includeCategories": [],
            "excludeKeywords": [],
            "customRules": [],
        },
    )
    assert r_cfg.status_code == 200
    assert r_cfg.json()["config"]["vehicleName"] == "示例代步燃油车"
    assert r_cfg.json()["drivenKm"] == 8000
    assert r_cfg.json()["compareBaselineLabel"] == "自定义月预算"

    # 4. 手动将待复核流水归类为维修，并排除另一笔
    review_item = next(item for item in d["items"] if item["confidence"] == "review")
    r_ovr = client.put(
        "/api/v1/car/garage/expenses/overrides",
        json={
            "contentKey": review_item["contentKey"],
            "action": "include",
            "category": "repair",
            "note": "确认是小修理",
        },
    )
    assert r_ovr.status_code == 200
    ovr_item = next(i for i in r_ovr.json()["items"] if i["contentKey"] == review_item["contentKey"])
    assert ovr_item["expenseCategory"] == "repair"
    assert ovr_item["matchSource"] == "override"
    ovr_id = ovr_item["overrideId"]
    assert ovr_id

    # 5. 重置规划模板不应清空现用车手账的配置与覆盖
    r_reset = client.post("/api/v1/car/garage/reset")
    assert r_reset.status_code == 200
    d_after_reset = client.get("/api/v1/car/garage/expenses?range=all").json()
    assert d_after_reset["config"]["vehicleName"] == "示例代步燃油车"
    assert d_after_reset["includedOverrideCount"] == 1

    # 6. 删除覆盖恢复自动识别 & 404 检查
    r_del = client.delete(f"/api/v1/car/garage/expenses/overrides/{ovr_id}")
    assert r_del.status_code == 200
    assert r_del.json()["includedOverrideCount"] == 0
    assert client.delete("/api/v1/car/garage/expenses/overrides/not-exists").status_code == 404


def test_car_expenses_api_without_ledger(tmp_path):
    client = _make_client(tmp_path, demo=False)
    r = client.get("/api/v1/car/garage/expenses")
    assert r.status_code == 200
    d = r.json()
    assert d["ledgerConnected"] is False
    assert d["totalYuan"] == 0.0
    assert len(d["byCategory"]) == 12
    assert client.get("/api/v1/car/garage/expenses/candidates?q=a").json()["ledgerConnected"] is False
