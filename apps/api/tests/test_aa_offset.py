# -*- coding: utf-8 -*-
"""AA 分摊回款冲抵全链路测试（纯虚构测试数据）。"""
from __future__ import annotations

import sqlite3
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient

from lifehub.api.main import create_app
from lifehub.core.aa_offset import compute_aa_net_expense, compute_aa_signed_net, rank_aa_candidates
from lifehub.ledger import SCHEMA, connect
from lifehub.ledger_import import import_from_archive
from lifehub.settings import DEMO_ROOT, Settings


def test_core_aa_net_and_ranking():
    assert compute_aa_net_expense(-300.0, 225.0) == 75.0
    assert compute_aa_net_expense(-100.0, 120.0) == 0.0
    assert compute_aa_signed_net(-300.0, 225.0, 3) == -75.0
    assert compute_aa_signed_net(-300.0, 0.0, 0) is None

    parent = {
        "id": 10,
        "platform": "wechat",
        "tx_time": "2026-10-15 20:00:00",
        "amount_yuan": -240.0,
        "category": "餐饮美食",
    }
    candidates = [
        # 3 笔同额微信群收款（60 x 3 = 180）
        {"id": 11, "platform": "wechat", "tx_time": "2026-10-15 21:00:00", "amount_yuan": 60.0, "counterparty": "甲同学", "item": "群收款,计入微信收入", "summary": "微信收入", "category": "微信收入", "aa_parent_id": None},
        {"id": 12, "platform": "wechat", "tx_time": "2026-10-15 21:05:00", "amount_yuan": 60.0, "counterparty": "乙同学", "item": "群收款,计入微信收入", "summary": "微信收入", "category": "微信收入", "aa_parent_id": None},
        {"id": 13, "platform": "wechat", "tx_time": "2026-10-16 08:30:00", "amount_yuan": 60.0, "counterparty": "丙同学", "item": "群收款,计入微信收入", "summary": "微信收入", "category": "微信收入", "aa_parent_id": None},
        # 提前 1 天转来的熟人转账（先收后付场景）
        {"id": 14, "platform": "wechat", "tx_time": "2026-10-14 19:00:00", "amount_yuan": 30.0, "counterparty": "丁球友", "item": "转账,计入微信收入", "summary": "微信收入", "category": "微信收入", "aa_parent_id": None},
        # 工资收入（应自动过滤）
        {"id": 15, "platform": "bank", "tx_time": "2026-10-15 10:00:00", "amount_yuan": 8000.0, "counterparty": "测试公司", "item": "月度工资", "summary": "工资收入", "category": "工资收入", "aa_parent_id": None},
        # 已被其他主单占用（应排在后面且不推荐）
        {"id": 16, "platform": "wechat", "tx_time": "2026-10-15 21:10:00", "amount_yuan": 60.0, "counterparty": "戊同学", "item": "群收款,计入微信收入", "summary": "微信收入", "category": "微信收入", "aa_parent_id": 999},
    ]

    ranked = rank_aa_candidates(parent, candidates, window_days=7)
    ids = [r["tx"]["id"] for r in ranked]
    assert 15 not in ids  # 工资不进入候选
    assert ids[:3] == [11, 12, 13]
    assert all(r["recommended"] for r in ranked[:3])
    assert "同额群收款簇" in ranked[0]["reason"]
    # 先收后付（days_diff == -1）在候选里
    pre_item = next(r for r in ranked if r["tx"]["id"] == 14)
    assert pre_item["days_diff"] == -1
    # 被占用项不可推荐且排最后
    busy_item = next(r for r in ranked if r["tx"]["id"] == 16)
    assert busy_item["recommended"] is False
    assert busy_item["linked_to_other_id"] == 999


def _seed_test_db(db_path: Path) -> None:
    conn = sqlite3.connect(db_path)
    conn.executescript(SCHEMA)
    conn.execute("INSERT INTO categories(name, kind, display_order) VALUES ('餐饮美食', 'expense', 1)")
    conn.execute("INSERT INTO categories(name, kind, display_order) VALUES ('体育健身', 'expense', 2)")
    conn.execute("INSERT INTO categories(name, kind, display_order) VALUES ('微信收入', 'income', 10)")
    conn.execute("INSERT INTO categories(name, kind, display_order) VALUES ('工资收入', 'income', 11)")

    txs = [
        # id=1: 聚餐垫付 280 元
        ("wechat", "k1", "2026-10-15 20:00:00", -280.0, "餐饮美食", "测试聚餐馆", "晚餐聚餐", "零钱", "expense", "餐饮美食"),
        # id=2,3,4: 3人AA群收款各70元
        ("wechat", "k2", "2026-10-15 21:00:00", 70.0, "微信收入", "同学A", "群收款,计入微信收入", "零钱", "income", "微信收入"),
        ("wechat", "k3", "2026-10-15 21:05:00", 70.0, "微信收入", "同学B", "群收款,计入微信收入", "零钱", "income", "微信收入"),
        ("wechat", "k4", "2026-10-16 08:00:00", 70.0, "微信收入", "同学C", "群收款,计入微信收入", "零钱", "income", "微信收入"),
        # id=5: 球馆费 100 元（非大额，但冲抵聚餐后应成为本月最大净支出！）
        ("wechat", "k5", "2026-10-18 18:00:00", -100.0, "体育健身", "星光羽毛球馆", "场地费", "零钱", "expense", "体育健身"),
        # id=6: 球友提前1天转来 25 元
        ("wechat", "k6", "2026-10-17 12:00:00", 25.0, "微信收入", "球友D", "转账,计入微信收入", "零钱", "income", "微信收入"),
        # id=7: 月度工资 6000 元
        ("bank", "k7", "2026-10-25 10:00:00", 6000.0, "工资收入", "测试企业", "月度工资", "银行卡", "income", "工资收入"),
    ]
    for plat, dk, tm, amt, sm, cp, item, pm, dr, cat in txs:
        conn.execute(
            "INSERT INTO transactions(platform, dedup_key, tx_time, amount, summary, counterparty, item, pay_method, "
            "source, search_text, direction, category_auto, classify_by) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (plat, dk, tm, amt, sm, cp, item, pm, "archive_xlsx", f"{sm} {cp} {item} {cat}", dr, cat, "test"),
        )
    conn.commit()
    conn.close()


def test_aa_offset_api_end_to_end(tmp_path: Path):
    db_path = tmp_path / "ledger.db"
    _seed_test_db(db_path)

    app = create_app(
        Settings(data_root=DEMO_ROOT, demo=False, ledger_db=db_path, state_db=tmp_path / "state.db", web_dist=None)
    )
    client = TestClient(app)

    # 1. 绑定前总览：支出 380，收入 6235，净结余 5855
    ov_before = client.get("/api/v1/ledger/overview").json()
    assert ov_before["totals"]["spendYuan"] == 380.0
    assert ov_before["totals"]["incomeYuan"] == 6235.0
    assert ov_before["totals"]["netYuan"] == 5855.0

    # 2. 候选推荐：聚餐 #1 应推荐 #2,#3,#4 且过滤工资 #7
    cand_resp = client.get("/api/v1/ledger/transactions/1/aa-candidates?windowDays=7")
    assert cand_resp.status_code == 200
    cand_body = cand_resp.json()
    rec_ids = [item["tx"]["id"] for item in cand_body["items"] if item["recommended"]]
    assert rec_ids == [2, 3, 4]
    assert all(item["tx"]["id"] != 7 for item in cand_body["items"])

    # 3. 批量绑定 3 笔群收款到聚餐 #1
    bind_resp = client.post("/api/v1/ledger/transactions/1/aa-offsets", json={"childIds": [2, 3, 4], "note": "4人聚餐AA"})
    assert bind_resp.status_code == 200
    tx1 = bind_resp.json()
    assert tx1["amountYuan"] == -280.0
    assert tx1["aaOffsetYuan"] == 210.0
    assert tx1["aaOffsetCount"] == 3
    assert tx1["netAmountYuan"] == -70.0
    assert len([lk for lk in tx1["links"] if lk["kind"] == "aa_offset"]) == 3

    # 4. 绑定后全站聚合口径核验：支出降为 170 (70 + 100)，收入降为 6025，净结余严格守恒 = 5855！
    ov_after = client.get("/api/v1/ledger/overview").json()
    assert ov_after["totals"]["spendYuan"] == 170.0
    assert ov_after["totals"]["incomeYuan"] == 6025.0
    assert ov_after["totals"]["netYuan"] == 5855.0
    cat_map = {c["key"]: c["amountYuan"] for c in ov_after["byCategory"]}
    assert cat_map["餐饮美食"] == 70.0
    assert cat_map["体育健身"] == 100.0

    # 5. 月度视图：大额支出榜首应从聚餐(-70净)变为球馆(-100净)
    month_body = client.get("/api/v1/ledger/months/2026-10").json()
    assert month_body["expenseYuan"] == 170.0
    assert month_body["topExpenses"][0]["id"] == 5
    assert month_body["topExpenses"][1]["id"] == 1
    assert month_body["topExpenses"][1]["netAmountYuan"] == -70.0

    # 6. 全景与单日抽屉口径严格一致（2026-10-15 支出应为 70.0、收入为 0.0）
    day_body = client.get("/api/v1/ledger/days/2026-10-15").json()
    assert day_body["expenseYuan"] == 70.0
    assert day_body["incomeYuan"] == 0.0
    pano_body = client.get("/api/v1/ledger/panorama").json()
    oct_days = pano_body["years"][0]["months"][9]["days"]
    assert oct_days["15"]["expenseYuan"] == 70.0
    assert oct_days["15"]["incomeYuan"] == 0.0

    # 7. 防止同一子单被重复绑定到另一主单 #5
    dup_bind = client.post("/api/v1/ledger/transactions/5/aa-offsets", json={"childIds": [2]})
    assert dup_bind.status_code == 400

    # 8. 先收后付：将提前1天的球友转账 #6 绑定到球馆费 #5
    pre_bind = client.post("/api/v1/ledger/transactions/5/aa-offsets", json={"childIds": [6], "note": "球友预转"})
    assert pre_bind.status_code == 200
    assert pre_bind.json()["netAmountYuan"] == -75.0

    # 9. 解除冲抵：解除 #2 后，聚餐净额回升为 -140，#2 恢复为 income
    del_resp = client.delete("/api/v1/ledger/transactions/1/aa-offsets/2")
    assert del_resp.status_code == 200
    assert del_resp.json()["netAmountYuan"] == -140.0
    tx2 = client.get("/api/v1/ledger/transactions/2").json()
    assert tx2["direction"] == "income"
    assert tx2["aaParentId"] is None


def _make_minimal_xlsx(path: Path) -> None:
    """用标准库生成含 支出明细 / 收入明细 的最小合法测试 xlsx。"""
    import xml.sax.saxutils as sax

    def sheet_xml(rows: list[list[object]]) -> str:
        out = ['<?xml version="1.0" encoding="UTF-8"?>', '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>']
        for r_idx, row in enumerate(rows, 1):
            out.append(f'<row r="{r_idx}">')
            for c_idx, val in enumerate(row):
                col = chr(ord("A") + c_idx)
                ref = f"{col}{r_idx}"
                if isinstance(val, (int, float)):
                    out.append(f'<c r="{ref}"><v>{val}</v></c>')
                else:
                    esc = sax.escape(str(val))
                    out.append(f'<c r="{ref}" t="inlineStr"><is><t>{esc}</t></is></c>')
            out.append("</row>")
        out.append("</sheetData></worksheet>")
        return "".join(out)

    exp_rows = [
        ["日期", "来源", "分类", "交易对方", "商品说明/备注", "金额(元)"],
        ["2026-10-15", "微信", "餐饮美食", "示例餐厅", "晚餐聚餐", 200.0],
    ]
    inc_rows = [
        ["日期", "来源", "类型", "对方", "说明", "金额(元)"],
        ["2026-10-15", "微信", "微信收入", "示例好友A", "群收款,计入微信收入", 50.0],
        ["2026-10-15", "微信", "微信收入", "示例好友B", "群收款,计入微信收入", 50.0],
    ]
    trf_rows = [["日期", "来源", "类型", "对方", "说明", "金额(元)"]]

    workbook = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets>'
        '<sheet name="支出明细" sheetId="1" r:id="rId1"/>'
        '<sheet name="收入明细" sheetId="2" r:id="rId2"/>'
        '<sheet name="划转与还款" sheetId="3" r:id="rId3"/>'
        '</sheets></workbook>'
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet2.xml"/>'
        '<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet3.xml"/>'
        '</Relationships>'
    )
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("xl/workbook.xml", workbook)
        zf.writestr("xl/_rels/workbook.xml.rels", rels)
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml(exp_rows))
        zf.writestr("xl/worksheets/sheet2.xml", sheet_xml(inc_rows))
        zf.writestr("xl/worksheets/sheet3.xml", sheet_xml(trf_rows))


def test_aa_offset_preserved_across_archive_reimport(tmp_path: Path):
    xlsx = tmp_path / "统一收支报表_20261001-20261031.xlsx"
    db_path = tmp_path / "ledger.db"
    _make_minimal_xlsx(xlsx)

    import_from_archive(db_path, xlsx, None)
    led = connect(db_path)
    txs = led.transactions(month=None, platform=None, category=None, direction=None, status=None, q=None, date=None, page=1, page_size=50)["items"]
    parent = next(t for t in txs if t["direction"] == "expense")
    children = [t for t in txs if t["direction"] == "income"]
    assert len(children) == 2

    led.add_aa_offsets(parent["id"], [c["id"] for c in children], note="聚餐AA")
    assert led.totals()["spend"] == 100.0
    assert led.totals()["income"] == 0.0
    led.conn.close()

    # 重新导入归档报表后，AA 冲抵关系必须 100% 无损保留
    import_from_archive(db_path, xlsx, None)
    led2 = connect(db_path)
    try:
        assert led2.totals()["spend"] == 100.0
        assert led2.totals()["income"] == 0.0
        txs2 = led2.transactions(month=None, platform=None, category=None, direction=None, status=None, q=None, date=None, page=1, page_size=50)["items"]
        parent2 = next(t for t in txs2 if t["direction"] == "expense")
        assert parent2["aa_offset_count"] == 2
        assert parent2["aa_offset_yuan"] == 100.0
        assert parent2["net_amount_yuan"] == -100.0
    finally:
        led2.conn.close()
