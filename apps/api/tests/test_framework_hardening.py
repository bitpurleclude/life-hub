# -*- coding: utf-8 -*-
"""系统框架加固回归测试：SQLite WAL/快路径迁移、LedgerManager 无误重连与上传解耦、sources 缓存签名边界。"""
from __future__ import annotations

import shutil
import sqlite3
from pathlib import Path

from lifehub.api.ledger_manager import LedgerManager
from lifehub.infra.notify import sanitize_http_url
from lifehub.ledger import LEDGER_SCHEMA_VERSION, connect, migrate_ledger_schema
from lifehub.ledger_import import import_from_archive
from lifehub.settings import DEMO_ROOT
from lifehub.sources import clear_world_cache, get_world, signature
from lifehub.state import StateStore
from tests.test_ledger_import_preserve import _make_demo_xlsx, _make_demo_xlsx_with_extra


def test_sqlite_enables_wal_and_busy_timeout_for_file_dbs(tmp_path: Path):
    state = StateStore(tmp_path / "state.db")
    try:
        mode = state.conn.execute("PRAGMA journal_mode").fetchone()[0]
        timeout = state.conn.execute("PRAGMA busy_timeout").fetchone()[0]
        assert str(mode).lower() == "wal"
        assert int(timeout) >= 5000
    finally:
        state.conn.close()

    led = connect(tmp_path / "ledger.db")
    try:
        mode = led.conn.execute("PRAGMA journal_mode").fetchone()[0]
        timeout = led.conn.execute("PRAGMA busy_timeout").fetchone()[0]
        assert str(mode).lower() == "wal"
        assert int(timeout) >= 5000
    finally:
        led.conn.close()


def test_migrate_ledger_schema_fast_path_skips_redundant_writes(tmp_path: Path):
    db = tmp_path / "ledger.db"
    led = connect(db)
    assert led.conn.execute("PRAGMA user_version").fetchone()[0] == LEDGER_SCHEMA_VERSION
    stats = migrate_ledger_schema(led.conn)
    assert stats["legacy_manual_count"] == 0
    assert stats["migrated_count"] == 0
    led.conn.close()


def test_ledger_manager_does_not_reopen_on_normal_writes_and_decouples_uploads(tmp_path: Path):
    repo_reports = tmp_path / "repo_reports"
    runtime_uploads = tmp_path / "runtime_reports"
    repo_reports.mkdir()
    db = tmp_path / "state" / "ledger.db"
    db.parent.mkdir()

    xlsx1 = repo_reports / "统一收支报表_20261101-20261110.xlsx"
    _make_demo_xlsx(xlsx1)

    mgr = LedgerManager(db, repo_reports, upload_dir=runtime_uploads)
    led1 = mgr.get()
    assert led1 is not None
    assert round(led1.totals()["spend"], 2) == 42.5

    # 普通进程内写入（改备注/确认）不应触发无意义的连接重建
    tx_id = led1.q1("SELECT id FROM transactions")["id"]
    led1.patch(tx_id, note="进程内普通写入", confirmed=1)
    led_same = mgr.get()
    assert led_same is led1

    # 网页上传新一期报表应写入 runtime_uploads，绝不写入只读 repo_reports
    tmp_xlsx2 = tmp_path / "upload_src.xlsx"
    _make_demo_xlsx_with_extra(tmp_xlsx2, 66.0)
    mgr.add_uploaded_file("统一收支报表_20261101-20261120.xlsx", tmp_xlsx2.read_bytes(), "alipay")

    assert (runtime_uploads / "统一收支报表_20261101-20261120.xlsx").is_file()
    assert not (repo_reports / "统一收支报表_20261101-20261120.xlsx").exists()

    # 下次请求自动识别 runtime_uploads 中更新的报表并热切换连接
    led2 = mgr.get()
    assert led2 is not None
    assert led2 is not led1
    assert round(led2.totals()["spend"], 2) == 108.5

    # 外部原子替换（新 inode）时仍可热重连且无遗留 WAL 干扰
    tmp_xlsx3 = tmp_path / "ext.xlsx"
    _make_demo_xlsx_with_extra(tmp_xlsx3, 100.0)
    import_from_archive(db, tmp_xlsx3, None)
    led3 = mgr.get()
    assert led3 is not None
    assert led3 is not led2
    assert round(led3.totals()["spend"], 2) == 142.5
    mgr._close_current()


def test_sources_signature_ignores_unrelated_dev_docs(tmp_path: Path):
    root = tmp_path / "world"
    shutil.copytree(DEMO_ROOT, root)
    clear_world_cache()

    sig_before = signature(root)
    w1 = get_world(root, demo=True)

    # 在事项目录下写入“开发文档/草稿.md”，不应改变源文件签名
    dev_docs = root / "收支" / "开发文档"
    dev_docs.mkdir(parents=True, exist_ok=True)
    (dev_docs / "临时说明.md").write_text("# 非运行期文档\n", encoding="utf-8")

    sig_after = signature(root)
    assert sig_after == sig_before
    assert isinstance(w1.matter_data, dict)
    clear_world_cache()


def test_infra_notify_url_sanitization():
    assert sanitize_http_url("https://open.feishu.cn/open-apis/bot/v2/hook/abc") is not None
    assert sanitize_http_url("file:///etc/passwd") is None
    assert sanitize_http_url("javascript:alert(1)") is None
    assert sanitize_http_url("") is None
