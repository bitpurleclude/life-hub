# -*- coding: utf-8 -*-
"""旅行 / 专项账本纯公式与 API 集成测试（100% 虚构样本）。"""
from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from lifehub.api.main import create_app
from lifehub.core.trips import compute_trip_summary, infer_trip_bucket, rank_trip_candidates, trip_days
from lifehub.ledger import connect
from lifehub.ledger_trips import add_trip_items, create_trip, get_trip_detail, remove_trip_item
from lifehub.settings import DEMO_ROOT, Settings


def test_trip_summary_net_refund_aa_and_buckets():
    assert trip_days("2027-01-01", "2027-01-03") == 3
    assert infer_trip_bucket("酒店旅游", "示例租车", "押金与租金") == "transport"
    assert infer_trip_bucket("餐饮美食", "示例火锅") == "food"
    assert infer_trip_bucket("酒店旅游", "示例客栈") == "stay"

    trip = {"start_date": "2027-01-01", "end_date": "2027-01-03", "companions": 3, "budget_yuan": 1500.0}
    items = [
        {"role": "expense", "status": "confirmed", "direction": "expense", "amount_yuan": -1200.0, "aa_offset_yuan": 400.0, "category": "酒店旅游", "counterparty": "示例租车"},
        {"role": "expense", "status": "confirmed", "direction": "expense", "amount_yuan": -600.0, "aa_offset_yuan": 0.0, "category": "餐饮美食", "counterparty": "示例饭店"},
        {"role": "refund", "status": "confirmed", "direction": "expense", "amount_yuan": 300.0, "aa_offset_yuan": 0.0, "category": "酒店旅游", "counterparty": "示例租车退款"},
        {"role": "excluded", "status": "confirmed", "direction": "expense", "amount_yuan": -999.0, "aa_offset_yuan": 0.0, "category": "其他支出", "counterparty": "示例无关"},
    ]
    res = compute_trip_summary(trip, items)
    assert res["days"] == 3
    assert res["companions"] == 3
    assert res["gross_expense_yuan"] == 1800.0
    assert res["refund_yuan"] == 300.0
    assert res["aa_offset_yuan"] == 400.0
    assert res["net_expense_yuan"] == 1100.0  # 1800 - 300 - 400
    assert res["per_person_yuan"] == 500.0    # (1800 - 300) / 3
    assert res["budget_diff_yuan"] == -400.0  # 结余 400
    buckets = {b["bucket"]: b["amount_yuan"] for b in res["buckets"]}
    assert buckets["food"] == 600.0
    assert buckets["transport"] == 500.0      # 1200 - 400(AA) - 300(退款)


def test_rank_trip_candidates_captures_advance_booking():
    trip = {"id": 1, "start_date": "2027-01-01", "end_date": "2027-01-03"}
    cands = [
        {"id": 1, "content_key": "k1", "tx_time": "2026-12-23 20:00:00", "direction": "expense", "status": "confirmed", "amount_yuan": -900.0, "category": "酒店旅游", "counterparty": "示例租车"},
        {"id": 2, "content_key": "k2", "tx_time": "2027-01-02 12:00:00", "direction": "expense", "status": "confirmed", "amount_yuan": -120.0, "category": "餐饮美食", "counterparty": "示例餐馆"},
        {"id": 3, "content_key": "k3", "tx_time": "2026-10-01 12:00:00", "direction": "expense", "status": "confirmed", "amount_yuan": -50.0, "category": "餐饮美食", "counterparty": "示例旧账"},
    ]
    ranked = rank_trip_candidates(trip, cands, assigned_map={})
    ids = [r["tx"]["id"] for r in ranked]
    assert ids == [1, 2]
    assert ranked[0]["recommended"] is True
    assert ranked[0]["suggested_bucket"] == "transport"


def test_trips_api_crud_and_exclude_trips_overview(tmp_path: Path):
    db_path = tmp_path / "ledger.db"
    led = connect(db_path)
    with led.transaction():
        led.conn.execute(
            "INSERT INTO transactions(platform, dedup_key, content_key, tx_time, amount, counterparty, item, direction, category_auto, flags) "
            "VALUES('alipay','d1','ck1','2026-12-23 18:00:00',-900.0,'示例租车','租车订单','expense','酒店旅游','{}'),"
            "('alipay','d2','ck2','2026-12-20 12:00:00',-100.0,'示例食堂','午饭','expense','餐饮美食','{}'),"
            "('bank','d3','ck3','2026-12-10 09:00:00',5000.0,'示例公司','工资','income','工资收入','{}')"
        )
    led.conn.close()

    app = create_app(
        Settings(
            data_root=DEMO_ROOT,
            demo=False,
            state_db=tmp_path / "state.db",
            web_dist=None,
            ledger_db=db_path,
            radar_scheduler_enabled=False,
            statement_sync_scheduler_enabled=False,
        )
    )
    client = TestClient(app)

    r_create = client.post(
        "/api/v1/ledger/trips",
        json={"name": "示例元旦自驾", "startDate": "2027-01-01", "endDate": "2027-01-03", "companions": 3, "budgetYuan": 1500},
    )
    assert r_create.status_code == 201
    trip_id = r_create.json()["id"]

    r_cands = client.get(f"/api/v1/ledger/trips/{trip_id}/candidates")
    assert r_cands.status_code == 200
    assert len(r_cands.json()["items"]) == 2

    r_add = client.post(f"/api/v1/ledger/trips/{trip_id}/items", json={"txIds": [1]})
    assert r_add.status_code == 200
    assert r_add.json()["trip"]["netExpenseYuan"] == 900.0
    assert r_add.json()["trip"]["perPersonYuan"] == 300.0

    # 验证总览含旅行 vs 剔除旅行口径
    ov_all = client.get("/api/v1/ledger/overview").json()
    ov_ex = client.get("/api/v1/ledger/overview?excludeTrips=true").json()
    assert ov_all["totals"]["spendYuan"] == 1000.0
    assert ov_all["excludedTripExpenseYuan"] == 900.0
    assert ov_ex["totals"]["spendYuan"] == 100.0

    # 验证交易列表带 tripId / tripName
    txs = client.get("/api/v1/ledger/transactions").json()["items"]
    tx1 = next(x for x in txs if x["id"] == 1)
    assert tx1["tripId"] == trip_id
    assert tx1["tripName"] == "示例元旦自驾"

    # 验证移出与删除
    r_rm = client.delete(f"/api/v1/ledger/trips/{trip_id}/items/1")
    assert r_rm.status_code == 200
    assert r_rm.json()["txCount"] == 0
    assert client.delete(f"/api/v1/ledger/trips/{trip_id}").status_code == 204


def test_demo_mode_includes_trips():
    app = create_app(Settings(data_root=DEMO_ROOT, demo=True, state_db=None, web_dist=None))
    client = TestClient(app)
    r = client.get("/api/v1/ledger/trips")
    assert r.status_code == 200
    body = r.json()
    assert body["rollup"]["tripCount"] >= 2
    assert len(body["items"]) >= 2
