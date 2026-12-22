# -*- coding: utf-8 -*-
"""第一批止血回归测试：check --demo、真实模式 501、重导四类人工修订保护、真勾稽、独立修订表与规则引擎。"""
from __future__ import annotations

import json
import sqlite3
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from lifehub import cli
from lifehub.api.main import create_app
from lifehub.core.classify import classify_transaction, match_rule
from lifehub.ledger import LEDGER_SCHEMA_VERSION, LedgerManager, connect, migrate_ledger_schema
from lifehub.ledger_import import import_from_archive
from lifehub.settings import DEMO_ROOT, Settings


def _xml_escape(s: str) -> str:
    return (
        str(s)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _sheet_xml(headers: list[str], rows: list[list[object]]) -> str:
    cols = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    parts = ['<?xml version="1.0" encoding="UTF-8"?>', '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>']
    all_rows = [headers, *rows]
    for r_idx, row in enumerate(all_rows, start=1):
        cells = []
        for c_idx, val in enumerate(row):
            ref = f"{cols[c_idx]}{r_idx}"
            if isinstance(val, (int, float)):
                cells.append(f'<c r="{ref}"><v>{val}</v></c>')
            else:
                cells.append(f'<c r="{ref}" t="inlineStr"><is><t>{_xml_escape(val)}</t></is></c>')
        parts.append(f'<row r="{r_idx}">{"".join(cells)}</row>')
    parts.append("</sheetData></worksheet>")
    return "".join(parts)


def _build_xlsx(
    path: Path,
    *,
    expenses: list[list[object]] | None = None,
    incomes: list[list[object]] | None = None,
    transfers: list[list[object]] | None = None,
    bank_rows: list[list[object]] | None = None,
) -> None:
    sheets = [
        ("支出明细", ["日期", "来源", "分类", "对方", "说明", "金额"], expenses or []),
        ("收入明细", ["日期", "来源", "类型", "对方", "说明", "金额"], incomes or []),
        ("划转与还款", ["日期", "来源", "类型", "对方", "说明", "金额"], transfers or []),
    ]
    if bank_rows is not None:
        sheets.append(("银行流水全明细", ["日期", "时间", "摘要", "金额", "余额", "分类", "备注"], bank_rows))

    wb_sheets = "".join(
        f'<sheet name="{name}" sheetId="{i}" r:id="rId{i}"/>' for i, (name, _, _) in enumerate(sheets, start=1)
    )
    wb = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f"<sheets>{wb_sheets}</sheets></workbook>"
    )
    rels_items = "".join(
        f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml"/>'
        for i in range(1, len(sheets) + 1)
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f"{rels_items}</Relationships>"
    )
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("xl/workbook.xml", wb)
        zf.writestr("xl/_rels/workbook.xml.rels", rels)
        for i, (_, headers, rows) in enumerate(sheets, start=1):
            zf.writestr(f"xl/worksheets/sheet{i}.xml", _sheet_xml(headers, rows))


def test_cli_check_accepts_demo_flag_after_subcommand():
    assert cli.main(["check", "--demo"]) == 0
    assert cli.main(["--demo", "check"]) == 0


def test_real_mode_blocks_demo_recon_and_report_endpoints(tmp_path: Path):
    reports = tmp_path / "收支" / "报表"
    reports.mkdir(parents=True)
    xlsx = reports / "统一收支报表_20261101-20261110.xlsx"
    _build_xlsx(
        xlsx,
        expenses=[["2026-11-10", "支付宝", "餐饮美食", "示例餐馆", "午饭", 35.0]],
    )
    db = tmp_path / "ledger.db"
    import_from_archive(db, xlsx, None)

    app = create_app(
        Settings(
            data_root=DEMO_ROOT,
            demo=False,
            state_db=tmp_path / "state.db",
            web_dist=None,
            ledger_db=db,
        )
    )
    client = TestClient(app)

    imp = client.get("/api/v1/ledger/imports")
    assert imp.status_code == 200
    caps = imp.json()["capabilities"]
    assert caps["excel_report"] is False
    assert caps["review_pack"] is False

    r_recon = client.post("/api/v1/ledger/recon")
    assert r_recon.status_code == 200
    assert isinstance(r_recon.json()["findings"], list)
    assert any(f["code"] == "cross_dedup" for f in r_recon.json()["findings"])

    r_excel = client.post("/api/v1/ledger/reports/excel")
    assert r_excel.status_code == 501
    r_pack = client.post("/api/v1/ledger/reports/review-pack")
    assert r_pack.status_code == 501


def test_reimport_4a_single_manual_edit_not_duplicated_to_sibling_tx(tmp_path: Path):
    """4a: 同日同平台同金额同对方两笔交易，只标一笔重复，重导后不得复制到第二笔。"""
    xlsx = tmp_path / "report.xlsx"
    db = tmp_path / "ledger.db"
    _build_xlsx(
        xlsx,
        expenses=[
            ["2026-11-01", "支付宝", "餐饮美食", "示例主交易", "主单", 50.0],
            ["2026-11-10", "支付宝", "商超日用", "示例超市", "购买纸巾", 40.0],
            ["2026-11-10", "支付宝", "商超日用", "示例超市", "购买牛奶", 40.0],
        ],
    )
    import_from_archive(db, xlsx, None)

    led = connect(db)
    rows = led.q("SELECT id, item FROM transactions ORDER BY id")
    master_id = rows[0]["id"]
    first_40 = next(r["id"] for r in rows if r["item"] == "购买纸巾")
    led.patch(first_40, duplicate_of=master_id)
    assert round(led.totals()["spend"], 2) == 90.0  # 50 + 40，只有一笔被排除
    led.conn.close()

    info = import_from_archive(db, xlsx, None)
    assert info["unclaimed_edits"] == 0

    led2 = connect(db)
    assert round(led2.totals()["spend"], 2) == 90.0
    all_tx = led2.scoped("1=1", order="t.id")
    dup_items = [t for t in all_tx if t["status"] == "duplicate"]
    assert len(dup_items) == 1
    assert dup_items[0]["item"] == "购买纸巾"
    led2.conn.close()


def test_reimport_4b_upstream_amount_change_reports_unclaimed_warn(tmp_path: Path):
    """4b: 上游修改某笔金额导致历史修订失配时，必须统计 unclaimed_edits 并写 warn 进勾稽。"""
    xlsx1 = tmp_path / "r1.xlsx"
    xlsx2 = tmp_path / "r2.xlsx"
    db = tmp_path / "ledger.db"
    _build_xlsx(xlsx1, expenses=[["2026-11-10", "支付宝", "餐饮美食", "示例商店", "套餐", 42.5]])
    import_from_archive(db, xlsx1, None)

    led = connect(db)
    tx_id = led.q1("SELECT id FROM transactions")["id"]
    led.patch(tx_id, note="人工备注", confirmed=1)
    led.conn.close()

    _build_xlsx(xlsx2, expenses=[["2026-11-10", "支付宝", "餐饮美食", "示例商店", "套餐", 48.0]])
    info = import_from_archive(db, xlsx2, None)
    assert info["unclaimed_edits"] == 1

    led2 = connect(db)
    findings = led2.imports_info()["last_recon"]["findings"]
    assert any(f["level"] == "warn" and f["code"] == "unclaimed_edits" for f in findings)
    # 历史修订保留在 manual_edits 表中，不静默销毁
    assert led2.q1("SELECT COUNT(*) AS n FROM manual_edits")["n"] == 1
    led2.conn.close()


def test_reimport_4c_duplicate_of_resolves_new_rowid_and_clears_missing_target(tmp_path: Path):
    """4c: 新归档插入更早流水导致行号后移时，duplicate_of 按内容键解析到新行号；目标消失时去掉重复标记并计入未认领。"""
    xlsx1 = tmp_path / "r1.xlsx"
    xlsx2 = tmp_path / "r2.xlsx"
    xlsx3 = tmp_path / "r3.xlsx"
    db = tmp_path / "ledger.db"
    _build_xlsx(
        xlsx1,
        expenses=[
            ["2026-11-10", "支付宝", "餐饮美食", "示例餐厅A", "主交易", 60.0],
            ["2026-11-11", "银行卡", "餐饮美食", "示例餐厅A", "重复流水", 60.0],
        ],
    )
    import_from_archive(db, xlsx1, None)

    led = connect(db)
    rows = led.q("SELECT id, item FROM transactions ORDER BY id")
    id_a = next(r["id"] for r in rows if r["item"] == "主交易")
    id_b = next(r["id"] for r in rows if r["item"] == "重复流水")
    assert id_a == 1 and id_b == 2
    with pytest.raises(ValueError):
        led.patch(id_b, duplicate_of=id_b)  # 自引用必须拒绝
    led.patch(id_b, duplicate_of=id_a)
    led.conn.close()

    # 新一期归档在更早日期插入两笔流水，使原 A 行号从 1 变成 3、B 从 2 变成 4
    _build_xlsx(
        xlsx2,
        expenses=[
            ["2026-10-01", "支付宝", "交通出行", "示例地铁", "早鸟1", 5.0],
            ["2026-10-02", "支付宝", "交通出行", "示例地铁", "早鸟2", 6.0],
            ["2026-11-10", "支付宝", "餐饮美食", "示例餐厅A", "主交易", 60.0],
            ["2026-11-11", "银行卡", "餐饮美食", "示例餐厅A", "重复流水", 60.0],
        ],
    )
    info2 = import_from_archive(db, xlsx2, None)
    assert info2["unclaimed_edits"] == 0

    led2 = connect(db)
    all_tx = led2.scoped("1=1", order="t.id")
    tx_a = next(t for t in all_tx if t["item"] == "主交易")
    tx_b = next(t for t in all_tx if t["item"] == "重复流水")
    assert tx_a["id"] == 3
    assert tx_b["id"] == 4
    assert tx_b["status"] == "duplicate"
    assert tx_b["duplicate_of"] == tx_a["id"]  # 指向新行号 3，而非旧行号 1
    assert round(led2.totals()["spend"], 2) == 71.0
    led2.conn.close()

    # 新一期删掉主交易 A：B 的重复标记应被清除、恢复计入支出，且计入 unclaimed_edits
    _build_xlsx(
        xlsx3,
        expenses=[
            ["2026-10-01", "支付宝", "交通出行", "示例地铁", "早鸟1", 5.0],
            ["2026-11-11", "银行卡", "餐饮美食", "示例餐厅A", "重复流水", 60.0],
        ],
    )
    info3 = import_from_archive(db, xlsx3, None)
    assert info3["unclaimed_edits"] == 1
    led3 = connect(db)
    tx_b3 = next(t for t in led3.scoped("1=1", order="t.id") if t["item"] == "重复流水")
    assert tx_b3["status"] == "confirmed"
    assert tx_b3["duplicate_of"] is None
    assert round(led3.totals()["spend"], 2) == 65.0
    led3.conn.close()


def test_reimport_4d_corrupt_xlsx_keeps_old_db_and_does_not_retry_every_request(tmp_path: Path, monkeypatch):
    """4d: 归档目录出现坏 xlsx 时，保留旧连接与旧库，清理 .tmp，且后续请求不反复重试。"""
    reports = tmp_path / "报表"
    reports.mkdir()
    db = tmp_path / "ledger.db"
    good = reports / "统一收支报表_20261101-20261110.xlsx"
    _build_xlsx(good, expenses=[["2026-11-10", "支付宝", "餐饮美食", "示例餐厅", "午饭", 30.0]])

    mgr = LedgerManager(db, reports)
    led1 = mgr.get()
    assert led1 is not None
    assert round(led1.totals()["spend"], 2) == 30.0

    # 放入一个文件名更新但内容损坏的 xlsx
    bad = reports / "统一收支报表_20261101-20261120.xlsx"
    bad.write_bytes(b"not-a-valid-xlsx")

    calls = {"n": 0}
    orig_sync = mgr.sync_from_archive

    def tracked_sync(*, force: bool = True):
        calls["n"] += 1
        return orig_sync(force=force)

    monkeypatch.setattr(mgr, "sync_from_archive", tracked_sync)

    # 第一次请求尝试导入失败，但仍返回可用旧连接，且不留 .tmp
    led_after_1 = mgr.get()
    assert led_after_1 is not None
    assert round(led_after_1.totals()["spend"], 2) == 30.0
    assert mgr.last_import_error is not None
    assert not db.with_suffix(".db.tmp").exists()
    assert calls["n"] == 1

    # 后续请求不再反复重试坏文件
    led_after_2 = mgr.get()
    assert led_after_2 is led_after_1
    assert calls["n"] == 1


def test_recon_balance_actually_checks_math_and_missing_balances(tmp_path: Path):
    """第 5 项：真实核算 期初 + 流水 = 期末；缺期初/期末报无法核对，差额超 1 分报 error 且 ok=False。"""
    # 1. 无银行明细且无 manifest：无法核对（不写假的“已核平”）
    xlsx_missing = tmp_path / "missing.xlsx"
    db_missing = tmp_path / "missing.db"
    _build_xlsx(xlsx_missing, expenses=[["2026-11-10", "支付宝", "餐饮美食", "示例店", "饭", 20.0]])
    info_m = import_from_archive(db_missing, xlsx_missing, None)
    assert info_m["recon_ok"] is True
    led_m = connect(db_missing)
    findings_m = led_m.imports_info()["last_recon"]["findings"]
    assert any(f["code"] == "balance_unavailable" and f["level"] == "warn" for f in findings_m)
    assert not any("已核平" in f["message"] for f in findings_m)
    led_m.conn.close()

    # 2. 期初 + 流水 = 期末：核平
    xlsx_ok = tmp_path / "ok.xlsx"
    db_ok = tmp_path / "ok.db"
    _build_xlsx(
        xlsx_ok,
        expenses=[["2026-11-02", "银行卡", "餐饮美食", "示例店", "消费", 100.0]],
        bank_rows=[
            ["2026-11-01", "09:00:00", "工资", 1000.0, 2000.0, "工资收入", ""],
            ["2026-11-02", "12:00:00", "消费", -100.0, 1900.0, "餐饮美食", ""],
        ],
    )
    info_ok = import_from_archive(db_ok, xlsx_ok, None)
    assert info_ok["recon_ok"] is True
    led_ok = connect(db_ok)
    assert led_ok.imports_info()["last_recon"]["ok"] is True
    assert any(f["code"] == "balance" and f["level"] == "ok" for f in led_ok.imports_info()["last_recon"]["findings"])
    led_ok.conn.close()

    # 3. 期初 + 流水 != 期末（差额 50 元）：报 error 且 recon_ok=False
    xlsx_bad = tmp_path / "bad.xlsx"
    db_bad = tmp_path / "bad.db"
    _build_xlsx(
        xlsx_bad,
        expenses=[["2026-11-02", "银行卡", "餐饮美食", "示例店", "消费", 100.0]],
        bank_rows=[
            ["2026-11-01", "09:00:00", "工资", 1000.0, 2000.0, "工资收入", ""],
            ["2026-11-02", "12:00:00", "消费", -100.0, 1950.0, "餐饮美食", ""],
        ],
    )
    info_bad = import_from_archive(db_bad, xlsx_bad, None)
    assert info_bad["recon_ok"] is False
    led_bad = connect(db_bad)
    last_recon = led_bad.imports_info()["last_recon"]
    assert last_recon["ok"] is False
    assert any(f["code"] == "balance_mismatch" and f["level"] == "error" for f in last_recon["findings"])
    led_bad.conn.close()


def test_import_preserves_history_and_unknown_platform_not_bank(tmp_path: Path):
    """第 6 项顺带：保留历史导入记录；未识别来源归 other 而非 bank。"""
    xlsx1 = tmp_path / "r1.xlsx"
    xlsx2 = tmp_path / "r2.xlsx"
    db = tmp_path / "ledger.db"
    _build_xlsx(xlsx1, expenses=[["2026-11-10", "云闪付", "商超日用", "示例百货", "日用品", 25.0]])
    _build_xlsx(xlsx2, expenses=[["2026-11-10", "云闪付", "商超日用", "示例百货", "日用品", 25.0]])

    import_from_archive(db, xlsx1, None)
    import_from_archive(db, xlsx2, None)

    led = connect(db)
    tx = led.scoped("1=1")[0]
    assert tx["platform"] == "other"
    assert tx["platform_label"] == "其他渠道"
    assert len(led.imports_info()["history"]) == 2
    led.conn.close()


def test_rules_classify_engine_and_reapply_preserves_manual(tmp_path: Path):
    """第 7 项（方案甲）：规则纯函数匹配；增删改规则自动重算自动分类，绝不动人工改过的交易。"""
    tx = {"platform": "alipay", "tx_time": "2026-11-10 12:00:00", "amount": -38.0, "counterparty": "示例咖啡店", "item": "拿铁", "summary": "消费", "pay_method": "余额宝"}
    rule_low = {"id": 1, "platform": "any", "scope": "counterparty", "pattern": "示例咖啡", "category": "餐饮美食", "priority": 50, "enabled": 1}
    assert match_rule(tx, rule_low) is True
    assert classify_transaction(tx, [rule_low]) == ("餐饮美食", "rule#1:示例咖啡")

    xlsx = tmp_path / "r.xlsx"
    db = tmp_path / "ledger.db"
    _build_xlsx(
        xlsx,
        expenses=[
            ["2026-11-10", "支付宝", "其他支出", "示例咖啡馆", "美式", 22.0],
            ["2026-11-11", "支付宝", "其他支出", "示例咖啡馆", "手冲", 35.0],
        ],
    )
    import_from_archive(db, xlsx, None)
    led = connect(db)
    led.conn.execute("INSERT OR IGNORE INTO categories(name, kind) VALUES('餐饮美食', 'expense'), ('娱乐休闲', 'expense')")
    led.conn.commit()
    ids = [r["id"] for r in led.q("SELECT id FROM transactions ORDER BY id")]
    # 第二笔手工改为 娱乐休闲
    led.patch(ids[1], category="娱乐休闲", confirmed=1)

    # 新增规则：示例咖啡馆 -> 餐饮美食
    r = led.add_rule(platform="any", scope="counterparty", pattern="示例咖啡馆", category="餐饮美食", priority=20)
    assert led.get(ids[0])["category"] == "餐饮美食"     # 未手改的自动变更为 餐饮美食
    assert led.get(ids[1])["category"] == "娱乐休闲"     # 人工改过的保持 娱乐休闲 不变

    # 停用规则：未手改的恢复为原始自动分类 其他支出
    led.set_rule(r["id"], enabled=False)
    assert led.get(ids[0])["category"] == "其他支出"
    assert led.get(ids[1])["category"] == "娱乐休闲"

    # 重新启用后再删除规则，依然正确生效与恢复
    led.set_rule(r["id"], enabled=True)
    assert led.get(ids[0])["category"] == "餐饮美食"
    assert led.delete_rule(r["id"]) is True
    assert led.get(ids[0])["category"] == "其他支出"
    led.conn.close()


def test_legacy_db_migration_preserves_all_manual_edits(tmp_path: Path):
    """验证旧版 ledger.db（无 content_key / manual_edits）一次性迁移时人工位数量完全对齐。"""
    db = tmp_path / "legacy.db"
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE categories (name TEXT PRIMARY KEY, kind TEXT, star INTEGER, display_order INTEGER, note TEXT);
        CREATE TABLE transactions (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          platform TEXT NOT NULL, dedup_key TEXT NOT NULL, tx_time TEXT NOT NULL,
          amount REAL NOT NULL, summary TEXT DEFAULT '', counterparty TEXT DEFAULT '',
          item TEXT DEFAULT '', pay_method TEXT DEFAULT '', status TEXT DEFAULT '',
          order_no TEXT DEFAULT '', balance REAL, bill_period TEXT, source TEXT DEFAULT 'import',
          import_id INTEGER, search_text TEXT DEFAULT '', raw TEXT DEFAULT '{}',
          direction TEXT, direction_user TEXT, category_auto TEXT, note_auto TEXT,
          classify_by TEXT, category_user TEXT, note_user TEXT, confirmed INTEGER DEFAULT 0, flags TEXT DEFAULT '{}'
        );
        INSERT INTO categories VALUES ('其他支出','expense',0,1,''), ('餐饮美食','expense',0,2,'');
        INSERT INTO transactions(platform, dedup_key, tx_time, amount, counterparty, item, direction, category_auto, category_user, note_user, confirmed, flags)
        VALUES
          ('alipay','k1','2026-11-01 12:00:00',-30.0,'示例A','午饭','expense','其他支出','餐饮美食','手改1',1,'{}'),
          ('alipay','k2','2026-11-02 12:00:00',-30.0,'示例A','重复','expense','其他支出',NULL,NULL,0,'{"duplicate_of":1}');
        """
    )
    conn.commit()
    stats = migrate_ledger_schema(conn)
    assert stats["legacy_manual_count"] == 2
    assert stats["migrated_count"] == 2
    assert stats["total_manual_edits"] == 2
    assert conn.execute("PRAGMA user_version").fetchone()[0] == LEDGER_SCHEMA_VERSION
    conn.close()

    led = connect(db)
    tx1 = led.get(1)
    tx2 = led.get(2)
    assert tx1["category"] == "餐饮美食" and tx1["note"] == "手改1"
    assert tx2["status"] == "duplicate" and tx2["duplicate_of"] == 1
    led.conn.close()
