# -*- coding: utf-8 -*-
"""验证账本重导时保留用户人工确认位、手改类目、备注和自定义规则，不因重导或重启而丢失。"""
from __future__ import annotations

import json
import zipfile
from pathlib import Path

from lifehub.ledger import LedgerManager, connect
from lifehub.ledger_import import import_from_archive


def _make_demo_xlsx(path: Path) -> None:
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
    sheet1 = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
        '<row r="1"><c r="A1" t="inlineStr"><is><t>日期</t></is></c><c r="B1" t="inlineStr"><is><t>来源</t></is></c>'
        '<c r="C1" t="inlineStr"><is><t>分类</t></is></c><c r="D1" t="inlineStr"><is><t>对方</t></is></c>'
        '<c r="E1" t="inlineStr"><is><t>说明</t></is></c><c r="F1" t="inlineStr"><is><t>金额</t></is></c></row>'
        '<row r="2"><c r="A2" t="inlineStr"><is><t>2026-11-10</t></is></c><c r="B2" t="inlineStr"><is><t>支付宝</t></is></c>'
        '<c r="C2" t="inlineStr"><is><t>其他支出</t></is></c><c r="D2" t="inlineStr"><is><t>示例商店</t></is></c>'
        '<c r="E2" t="inlineStr"><is><t>示例商品</t></is></c><c r="F2"><v>42.5</v></c></row>'
        '</sheetData></worksheet>'
    )
    empty = '<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData/></worksheet>'
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("xl/workbook.xml", workbook)
        zf.writestr("xl/_rels/workbook.xml.rels", rels)
        zf.writestr("xl/worksheets/sheet1.xml", sheet1)
        zf.writestr("xl/worksheets/sheet2.xml", empty)
        zf.writestr("xl/worksheets/sheet3.xml", empty)


def _make_demo_review_zip(path: Path) -> None:
    rules_json = {
        "categories": [
            {"name": "其他支出", "kind": "expense", "star": False, "note": ""},
            {"name": "餐饮美食", "kind": "expense", "star": False, "note": ""},
        ],
        "rules": [
            {"platform": "any", "scope": "counterparty", "pattern": "示例食堂", "category": "餐饮美食", "priority": 50, "enabled": True, "builtin": True}
        ],
    }
    review_csv = (
        "id,platform,tx_time,amount,counterparty,item,pay_method,status,category,category_user,note_auto,note_user,classify_by\n"
        "1,alipay,2026-11-10 12:30:00,-42.5,示例商店,示例商品,余额宝,交易成功,其他支出,,,,fallback:无规则\n"
    )
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("rules.json", json.dumps(rules_json, ensure_ascii=False))
        zf.writestr("review.csv", review_csv)
        zf.writestr("manifest.json", json.dumps({"generated_at": "2026-11-11 10:00:00"}))


def test_reimport_preserves_manual_confirm_category_note_and_custom_rules(tmp_path: Path):
    xlsx = tmp_path / "demo.xlsx"
    rzip = tmp_path / "review.zip"
    db = tmp_path / "ledger.db"
    _make_demo_xlsx(xlsx)
    _make_demo_review_zip(rzip)

    info1 = import_from_archive(db, xlsx, rzip)
    assert info1["pending"] == 1

    # 模拟用户在网页上确认归类、改类目、写备注、新增自定义规则
    led = connect(db)
    tx_id = led.q1("SELECT id FROM transactions")["id"]
    led.patch(tx_id, category="餐饮美食", note="示例备注", confirmed=1)
    led.add_rule(platform="alipay", scope="counterparty", pattern="示例咖啡", category="餐饮美食", priority=30)
    assert led.pending_count() == 0
    led.conn.close()

    # 再次导入（例如归档了新一期报表）
    info2 = import_from_archive(db, xlsx, rzip)
    assert info2["pending"] == 0

    # 重新连接（模拟服务重启）验证全部人工位与手工规则仍在
    led2 = connect(db)
    assert led2.pending_count() == 0
    row = led2.get(led2.q1("SELECT id FROM transactions")["id"])
    assert row["status"] == "confirmed"
    assert row["category"] == "餐饮美食"
    assert row["note"] == "示例备注"
    assert any(r["pattern"] == "示例咖啡" and not r["builtin"] for r in led2.rules())
    led2.conn.close()


def _make_demo_xlsx_with_extra(path: Path, extra_amount: float) -> None:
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
    sheet1 = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
        '<row r="1"><c r="A1" t="inlineStr"><is><t>日期</t></is></c><c r="B1" t="inlineStr"><is><t>来源</t></is></c>'
        '<c r="C1" t="inlineStr"><is><t>分类</t></is></c><c r="D1" t="inlineStr"><is><t>对方</t></is></c>'
        '<c r="E1" t="inlineStr"><is><t>说明</t></is></c><c r="F1" t="inlineStr"><is><t>金额</t></is></c></row>'
        '<row r="2"><c r="A2" t="inlineStr"><is><t>2026-11-10</t></is></c><c r="B2" t="inlineStr"><is><t>支付宝</t></is></c>'
        '<c r="C2" t="inlineStr"><is><t>其他支出</t></is></c><c r="D2" t="inlineStr"><is><t>示例商店</t></is></c>'
        '<c r="E2" t="inlineStr"><is><t>示例商品</t></is></c><c r="F2"><v>42.5</v></c></row>'
        f'<row r="3"><c r="A3" t="inlineStr"><is><t>2026-11-12</t></is></c><c r="B3" t="inlineStr"><is><t>支付宝</t></is></c>'
        f'<c r="C3" t="inlineStr"><is><t>餐饮美食</t></is></c><c r="D3" t="inlineStr"><is><t>示例餐馆</t></is></c>'
        f'<c r="E3" t="inlineStr"><is><t>新增消费</t></is></c><c r="F3"><v>{extra_amount}</v></c></row>'
        '</sheetData></worksheet>'
    )
    empty = '<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData/></worksheet>'
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("xl/workbook.xml", workbook)
        zf.writestr("xl/_rels/workbook.xml.rels", rels)
        zf.writestr("xl/worksheets/sheet1.xml", sheet1)
        zf.writestr("xl/worksheets/sheet2.xml", empty)
        zf.writestr("xl/worksheets/sheet3.xml", empty)


def test_ledger_manager_hot_reloads_new_archive_without_restart(tmp_path: Path):
    reports = tmp_path / "报表"
    reports.mkdir()
    db = tmp_path / "ledger.db"
    xlsx1 = reports / "统一收支报表_20261101-20261110.xlsx"
    _make_demo_xlsx(xlsx1)

    mgr = LedgerManager(db, reports)
    led1 = mgr.get()
    assert led1 is not None
    assert round(led1.totals()["spend"], 2) == 42.5

    # 不重启服务，直接放入新一期报表：下次请求自动热导入并切库
    xlsx2 = reports / "统一收支报表_20261101-20261115.xlsx"
    _make_demo_xlsx_with_extra(xlsx2, 88.0)
    led2 = mgr.get()
    assert led2 is not None
    assert round(led2.totals()["spend"], 2) == 130.5

    # 外部进程直接替换 ledger.db（新 inode），也能自动热重连
    xlsx3 = tmp_path / "ext.xlsx"
    _make_demo_xlsx_with_extra(xlsx3, 100.0)
    import_from_archive(db, xlsx3, None)
    led3 = mgr.get()
    assert led3 is not None
    assert round(led3.totals()["spend"], 2) == 142.5


def test_complete_monthly_flow_aligns_delayed_end_of_month_salaries():
    led = connect()
    txs = [
        ("2026-08-25 12:00:00", 5000.0, "income", "工资收入"),
        ("2026-08-30 12:00:00", 2500.0, "income", "工资收入"),
        ("2026-08-26 12:00:00", -3000.0, "expense", "餐饮美食"),
        ("2026-09-25 12:00:00", 5000.0, "income", "工资收入"),
        ("2026-09-26 12:00:00", -3000.0, "expense", "餐饮美食"),
        ("2026-10-08 12:00:00", 2500.0, "income", "工资收入"),   # 9 月迟发绩效
        ("2026-10-28 12:00:00", 5000.0, "income", "工资收入"),
        ("2026-10-29 12:00:00", -3200.0, "expense", "餐饮美食"),
        ("2026-11-25 12:00:00", 5000.0, "income", "工资收入"),
        ("2026-11-28 12:00:00", -3100.0, "expense", "餐饮美食"),
        ("2026-12-02 12:00:00", 2500.0, "income", "工资收入"),   # 10 月迟发绩效
        ("2026-12-04 12:00:00", 700.0, "income", "社保补贴"),    # 11 月迟发补贴
        ("2026-12-04 12:00:00", 2500.0, "income", "工资收入"),   # 11 月迟发绩效
        ("2026-12-04 12:00:00", -50.0, "expense", "餐饮美食"),
    ]
    for i, (ts, amt, direc, cat) in enumerate(txs, 1):
        led.conn.execute(
            "INSERT INTO transactions(platform, dedup_key, tx_time, amount, direction, category_auto) VALUES(?,?,?,?,?,?)",
            ("bank", f"k{i}", ts, amt, direc, cat),
        )
    led.conn.commit()
    flow = led.complete_monthly_flow(6)
    by_m = {r["k"]: r["income"] for r in flow}
    assert list(by_m) == ["2026-08", "2026-09", "2026-10", "2026-11"]
    assert by_m["2026-08"] == 7500.0
    assert by_m["2026-09"] == 7500.0
    assert by_m["2026-10"] == 7500.0
    assert by_m["2026-11"] == 8200.0

    progress = led.latest_month_progress(flow[-1]["k"])
    assert progress == {"month": "2026-12", "expense_yuan": 50.0, "last_date": "2026-12-04"}
    assert led.latest_month_progress("2026-12") is None
    assert led.latest_month_progress(None) is None
