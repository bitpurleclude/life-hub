# -*- coding: utf-8 -*-
"""第四批回归测试：口径归位 core/、舍入一致、缓存签名范围、按事项错误隔离、状态库清空、上传安全与前端对接字段。"""
from __future__ import annotations

import shutil
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from lifehub.api.main import API_PREFIX, create_app
from lifehub.core.finance import align_monthly_flow, mom_ratio, savings_rate
from lifehub.core.house import resolve_house_inputs, scenario_inputs
from lifehub.core.tags import evaluate_car_tags
from lifehub.ledger import connect
from lifehub.ledger_import import import_from_archive
from lifehub.settings import DEMO_ROOT, Settings, load_settings
from lifehub.sources import get_world, load_world, signature
from lifehub.state import StateStore


def test_align_monthly_flow_and_month_endpoint_consistent(tmp_path: Path):
    """第 21 项：迟发工资归月纯函数与月度页口径完全一致。"""
    monthly = [
        {"k": "2026-09", "income": 5000.0, "expense": 2000.0, "max_day": 28, "n": 10},
        {"k": "2026-10", "income": 7500.0, "expense": 2100.0, "max_day": 29, "n": 12},
        {"k": "2026-11", "income": 5000.0, "expense": 2200.0, "max_day": 28, "n": 11},
        {"k": "2026-12", "income": 2500.0, "expense": 300.0, "max_day": 5, "n": 2},
    ]
    salaries = [
        {"m": "2026-09", "d": 25, "cat": "工资收入", "amount": 5000.0},
        {"m": "2026-10", "d": 5, "cat": "工资收入", "amount": 2500.0},   # 9 月迟发
        {"m": "2026-10", "d": 26, "cat": "工资收入", "amount": 5000.0},
        {"m": "2026-11", "d": 25, "cat": "工资收入", "amount": 5000.0},
        {"m": "2026-12", "d": 4, "cat": "工资收入", "amount": 2500.0},   # 10 月或 11 月迟发
    ]
    res = align_monthly_flow(monthly, salaries, limit=None, drop_incomplete_tail=False)
    by_m = {r["k"]: r["income"] for r in res}
    assert by_m["2026-09"] == 7500.0
    assert by_m["2026-10"] == 5000.0
    assert by_m["2026-11"] == 7500.0
    assert by_m["2026-12"] == 0.0

    # 验证 /ledger/months/{month} 也按同一迟发工资归月口径返回
    led = connect()
    txs = [
        ("2026-09-25 12:00:00", 5000.0, "income", "工资收入"),
        ("2026-09-26 12:00:00", -2000.0, "expense", "餐饮美食"),
        ("2026-10-05 12:00:00", 2500.0, "income", "工资收入"),
        ("2026-10-26 12:00:00", 5000.0, "income", "工资收入"),
        ("2026-10-27 12:00:00", -2500.0, "expense", "餐饮美食"),
    ]
    for i, (ts, amt, direc, cat) in enumerate(txs, 1):
        led.conn.execute(
            "INSERT INTO transactions(platform, dedup_key, tx_time, amount, direction, category_auto) VALUES(?,?,?,?,?,?)",
            ("bank", f"m{i}", ts, amt, direc, cat),
        )
    led.conn.commit()
    app = create_app(Settings(data_root=DEMO_ROOT, demo=True, state_db=None, web_dist=None))
    app.state.ledger = led
    c = TestClient(app)
    sep = c.get(f"{API_PREFIX}/ledger/months/2026-09").json()
    assert sep["incomeYuan"] == 7500.0
    assert sep["netYuan"] == 5500.0
    assert sep["savingsRate"] == savings_rate(7500.0, 2000.0)


def test_core_house_split_and_helpers():
    """第 21 项：贷款拆分纯函数与环比/储蓄率纯函数。"""
    w = load_world(DEMO_ROOT, demo=True)
    s = w.scenario(None)
    p = w.profile
    base = scenario_inputs(s, w.house.as_of, p.savings.cash_yuan.value, p.living.cash_save_monthly_yuan.value,
                           p.housing_fund.balance_yuan.value, p.housing_fund.monthly_deposit_yuan.value)
    inp = resolve_house_inputs(s, base, w.housing_policy, loan_yuan=500000, fund_loan_cap_yuan=200000, years=25)
    assert [(l.kind, l.principal_yuan, l.years) for l in inp.loans] == [("fund", 200000, 25), ("commercial", 300000, 25)]
    assert inp.price_yuan == s.down_yuan + 500000
    assert mom_ratio(110, 100) == 0.1
    assert mom_ratio(100, 0) is None
    assert savings_rate(0, 100) is None

    # evaluate_car_tags 的 today 必须是必传参数
    with pytest.raises(TypeError):
        evaluate_car_tags(car=w.cars[0], brand=None, rules=w.car_rules, fin=None)  # type: ignore[call-arg]


def test_panorama_rounds_only_at_output_boundary():
    """第 22 项：全景聚合保留原始浮点累加，不在中间层舍入导致合计差 1 分。"""
    led = connect()
    for d in (1, 2, 3):
        led.conn.execute(
            "INSERT INTO transactions(platform, dedup_key, tx_time, amount, direction, category_auto) VALUES(?,?,?,?,?,?)",
            ("alipay", f"f{d}", f"2026-11-0{d} 12:00:00", -0.004, "expense", "餐饮美食"),
        )
    led.conn.commit()
    pano = led.panorama()
    nov = pano["years"][0]["months"][10]
    assert nov["expense_yuan"] == 0.01  # 3 * 0.004 = 0.012 -> 0.01（若逐日舍入再加会错误得到 0.00）
    assert pano["totals"]["expense_yuan"] == 0.01


def test_signature_ignores_unrelated_root_files_and_cache_splits_demo(tmp_path: Path):
    """第 23 项：signature 只遍历 事实/ 与含 事项.yaml 的事项目录；缓存键带 demo。"""
    root = tmp_path / "repo"
    shutil.copytree(DEMO_ROOT, root)
    sig1 = signature(root)
    (root / "README.md").write_text("# 改动无关 README", encoding="utf-8")
    (root / "misc_dir").mkdir()
    (root / "misc_dir" / "notes.md").write_text("非事项目录", encoding="utf-8")
    assert signature(root) == sig1

    w_demo = get_world(root, demo=True)
    w_real = get_world(root, demo=False)
    assert w_demo.demo is True and w_real.demo is False


def test_matter_error_isolation_returns_503_without_breaking_other_matters(tmp_path: Path):
    """第 24 项：买车源文件写坏时，车页返回 503，但买房页依然 200。"""
    root = tmp_path / "repo"
    shutil.copytree(DEMO_ROOT, root)
    (root / "买车" / "规则.yaml").write_text("as_of: [broken\n", encoding="utf-8")
    c = TestClient(create_app(Settings(data_root=root, demo=True, state_db=None, web_dist=None)))
    r_car = c.get(f"{API_PREFIX}/car/cars")
    assert r_car.status_code == 503
    assert r_car.json()["error"]["code"] == "source_invalid"
    r_house = c.get(f"{API_PREFIX}/house/scenarios")
    assert r_house.status_code == 200


def test_state_store_can_clear_resolution_and_sets_user_version(tmp_path: Path):
    """第 26 项：空字符串能真正清空拍板结论，且状态库设置了 PRAGMA user_version。"""
    store = StateStore(tmp_path / "state.db")
    assert store.conn.execute("PRAGMA user_version").fetchone()[0] >= 1
    assert store.set("t1", "done", "旧结论")["resolution"] == "旧结论"
    assert store.set("t1", "done", None)["resolution"] == "旧结论"      # None 保留旧值
    assert store.set("t1", "done", "")["resolution"] == ""              # 空串真正清空
    store.conn.close()


def test_ledger_query_validation_upload_safety_and_unhandled_500(tmp_path: Path):
    """第 26 项：查询拼错报 422、上传超 20 个报 413、同名报 409、坏归档报 422、未捕获异常统一 JSON 500。"""
    from tests.test_ledger_fixes import _build_xlsx

    # 1. 查询拼错参数不再静默忽略
    demo_app = create_app(Settings(data_root=DEMO_ROOT, demo=True, state_db=None, web_dist=None))
    c_demo = TestClient(demo_app, raise_server_exceptions=False)
    assert c_demo.get(f"{API_PREFIX}/ledger/calendar?year=2026&moth=11").status_code == 422
    assert c_demo.get(f"{API_PREFIX}/ledger/panorama?dmeo=true").status_code == 422

    # 2. 上传超过 20 个文件返回 413
    too_many = [("files", (f"f{i}.csv", b"a,b\n1,2\n", "text/csv")) for i in range(21)]
    r_413 = c_demo.post(f"{API_PREFIX}/ledger/imports", files=too_many)
    assert r_413.status_code == 413 and r_413.json()["error"]["code"] == "too_many_files"

    # 3. 真实模式上传：同名 409、坏归档 422 且不污染 报表/
    root = tmp_path / "real_root"
    shutil.copytree(DEMO_ROOT, root)
    reports = root / "收支" / "报表"
    reports.mkdir(parents=True, exist_ok=True)
    xlsx = reports / "统一收支报表_20261101-20261110.xlsx"
    _build_xlsx(xlsx, expenses=[["2026-11-10", "支付宝", "餐饮美食", "示例店", "午饭", 20.0]])
    db = tmp_path / "ledger.db"
    import_from_archive(db, xlsx, None)

    real_app = create_app(Settings(data_root=root, demo=False, state_db=tmp_path / "state.db", web_dist=None, ledger_db=db))
    c_real = TestClient(real_app)

    # 同名归档 -> 409
    r_dup = c_real.post(f"{API_PREFIX}/ledger/imports", files=[("files", (xlsx.name, xlsx.read_bytes(), "application/octet-stream"))])
    assert r_dup.status_code == 409 and r_dup.json()["error"]["code"] == "file_already_exists"

    # 损坏归档 xlsx -> 422 且不写入 收支/报表/
    bad_name = "统一收支报表_20261101-20261120.xlsx"
    r_bad = c_real.post(f"{API_PREFIX}/ledger/imports", files=[("files", (bad_name, b"corrupt-data", "application/octet-stream"))])
    assert r_bad.status_code == 422 and r_bad.json()["error"]["code"] == "invalid_upload"
    assert not (reports / bad_name).exists()

    # 4. 未捕获异常返回统一 JSON 500 并回显 requestId
    @demo_app.get(f"{API_PREFIX}/_boom_test")
    def _boom():
        raise RuntimeError("synthetic boom")

    r_500 = c_demo.get(f"{API_PREFIX}/_boom_test", headers={"X-Request-ID": "req-boom-1"})
    assert r_500.status_code == 500
    body = r_500.json()
    assert body["error"]["code"] == "internal_error"
    assert body["error"]["requestId"] == "req-boom-1"


def test_default_compare_ids_and_load_settings_unified(monkeypatch, tmp_path: Path):
    """前端对接字段 defaultCompareIds 与 load_settings 统一路径解析。"""
    c = TestClient(create_app(Settings(data_root=DEMO_ROOT, demo=True, state_db=None, web_dist=None)))
    data = c.get(f"{API_PREFIX}/car/cars").json()
    ids = data["defaultCompareIds"]
    all_ids = {car["id"] for car in data["cars"]}
    assert 2 <= len(ids) <= 6 and set(ids) <= all_ids

    monkeypatch.setenv("LIFEHUB_DATA", "real")
    monkeypatch.setenv("LIFEHUB_DATA_ROOT", str(tmp_path))
    monkeypatch.delenv("LIFEHUB_STATE_DB", raising=False)
    monkeypatch.delenv("LIFEHUB_LEDGER_DB", raising=False)
    s = load_settings()
    assert s.demo is False
    assert s.reports_dir == tmp_path / "收支" / "报表"
    assert s.default_ledger_db == tmp_path / ".lifehub" / "ledger.db"
