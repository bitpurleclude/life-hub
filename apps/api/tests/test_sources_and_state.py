# -*- coding: utf-8 -*-
"""源加载与状态库。"""
from datetime import date
from pathlib import Path

import pytest

from lifehub.settings import DEMO_ROOT, API_ROOT, REPO_ROOT, repo_root_of
from lifehub.sources import Car, load_world, signature
from lifehub.state import StateStore


def test_repo_root_survives_the_flat_container_layout():
    # 镜像里代码直接放在 /app，上面没有“仓库根”，不能因此起不来
    assert repo_root_of(Path("/srv/life-hub/apps/api")) == Path("/srv/life-hub")
    assert repo_root_of(Path("/app")) == Path("/app")
    assert REPO_ROOT == repo_root_of(API_ROOT) and API_ROOT.name == "api"


def test_load_demo_world(demo_world):
    assert demo_world.errors == []
    assert demo_world.profile.income.monthly_net_yuan.value == 15000
    assert len(demo_world.cars) == 10 and len(demo_world.tasks) == 5
    assert set(demo_world.matters) == {"car", "house", "ledger"}
    assert demo_world.conclusion["car"][0] == date(2026, 12, 1)
    assert demo_world.scenario(None).id == "demo-new-home-basic" and demo_world.scenario("nope") is None


def test_month_granular_dates_and_comments(tmp_path: Path):
    import shutil

    shutil.copytree(DEMO_ROOT / "事实" / "政策", tmp_path / "事实" / "政策")
    (tmp_path / "事实/个人画像.yaml").write_text(
        "as_of: 2026-11\n_comment: 任意层级的注释都会被丢掉\n"
        "income:\n  monthly_net_yuan:\n    value: 1\n    as_of: 2026-02\n    source: 示例\n    _comment: 闰月\n"
        "living:\n"
        "  narrow_monthly_yuan: {value: 1, as_of: 2026-11, source: 示例}\n"
        "  full_monthly_yuan: {value: 1, as_of: 2026-11, source: 示例}\n"
        "  cash_save_monthly_yuan: {value: 1, as_of: 2026-11, source: 示例}\n"
        "savings: {cash_yuan: {value: 1, as_of: 2026-11, source: 示例}}\n"
        "housing_fund:\n"
        "  monthly_deposit_yuan: {value: 1, as_of: 2026-11, source: 示例}\n"
        "  balance_yuan: {value: 1, as_of: 2026-11, source: 示例}\n",
        encoding="utf-8")
    w = load_world(tmp_path, demo=True)
    assert w.errors == []
    assert w.profile.as_of == date(2026, 11, 30)                       # 只到月 → 当月最后一天
    assert w.profile.income.monthly_net_yuan.as_of == date(2026, 2, 28)

    # 第 17 项：缺少 as_of 或 source 必须报结构错误
    (tmp_path / "事实/个人画像.yaml").write_text(
        "as_of: 2026-11\n"
        "income: {monthly_net_yuan: {value: 1}}\n"
        "living:\n"
        "  narrow_monthly_yuan: {value: 1, as_of: 2026-11, source: 示例}\n"
        "  full_monthly_yuan: {value: 1, as_of: 2026-11, source: 示例}\n"
        "  cash_save_monthly_yuan: {value: 1, as_of: 2026-11, source: 示例}\n"
        "savings: {cash_yuan: {value: 1, as_of: 2026-11, source: 示例}}\n"
        "housing_fund:\n"
        "  monthly_deposit_yuan: {value: 1, as_of: 2026-11, source: 示例}\n"
        "  balance_yuan: {value: 1, as_of: 2026-11, source: 示例}\n",
        encoding="utf-8")
    w_bad = load_world(tmp_path, demo=True)
    assert any("as_of" in e for e in w_bad.errors)
    assert any("source" in e for e in w_bad.errors)


def test_structural_errors_are_collected_not_raised(tmp_path: Path):
    (tmp_path / "事实").mkdir()
    (tmp_path / "事实/个人画像.yaml").write_text("as_of: 2026-11-01\nincome: {monthly_net: {value: 1}}\n", encoding="utf-8")
    (tmp_path / "事实/政策").mkdir()
    (tmp_path / "事实/政策/购车.yaml").write_text("as_of: [unclosed\n", encoding="utf-8")
    (tmp_path / "买房").mkdir()
    (tmp_path / "买房/事项.yaml").write_text("key: house\nname: 买房\ntype: decision\nas_of: 2026-11-01\nroute: /house\n", encoding="utf-8")
    (tmp_path / "买房/待办.yaml").write_text("items:\n  - {id: a, kind: verify, matter: house, title: t, deadine: 2026-01-01}\n", encoding="utf-8")
    w = load_world(tmp_path, demo=True)
    assert w.profile is None and w.auto_policy is None and list(w.matters) == ["house"]
    assert any("个人画像.yaml" in e for e in w.errors)
    assert any("YAML 语法错误" in e for e in w.errors)
    assert any("买房/待办.yaml" in e and "Extra inputs" in e for e in w.errors)   # 拼错的键不会被悄悄放过
    (tmp_path / "买房/待办.yaml").write_text("items:\n  - {id: a, kind: verify, matter: ghost, title: t}\n", encoding="utf-8")
    w2 = load_world(tmp_path, demo=True)
    assert w2.tasks == [] and any("matter 指向不存在的事项 ghost" in e for e in w2.errors)
    assert w.tasks == []


def test_unknown_status_and_missing_scores_are_reported():
    w = load_world(DEMO_ROOT, demo=True)
    w.cars.append(Car(id="x", name="示例X", status="sold_out", price_yuan=100, scores={"adas": 1}, as_of=date(2026, 12, 1)))
    w.cars.append(w.cars[0].model_copy(update={"id": "dup-of-first"}))
    from lifehub.checks import run_checks
    codes = [x.code for x in run_checks(w)]
    assert "car_status_unknown" in codes and "car_score_keys" in codes


def test_signature_changes_when_a_source_changes(tmp_path: Path):
    import os

    f = tmp_path / "事实/个人画像.yaml"
    f.parent.mkdir()
    f.write_text("x: 1\n", encoding="utf-8")
    before = signature(tmp_path)
    f.write_text("x: 2\n", encoding="utf-8")
    os.utime(f, ns=(2_000_000_000_000_000_000,) * 2)       # 文件时间戳粒度较粗，手动拨快
    assert signature(tmp_path) != before


def test_state_store_round_trip(tmp_path: Path):
    for store in (StateStore(None), StateStore(tmp_path / "s.db")):
        assert store.all() == {}
        assert store.set("t1", "done", "同意")["status"] == "done"
        assert store.set("t1", "done")["resolution"] == "同意"          # 不传结论就保留旧结论
        assert store.set("t1", "dismissed", "否")["status"] == "dismissed"
        assert store.set("t2", "done")["resolution"] == ""
        assert set(store.all()) == {"t1", "t2"}
        assert store.set("t1", "open")["status"] == "open" and "t1" not in store.all()


def test_state_store_persists_on_disk(tmp_path: Path):
    path = tmp_path / "nested" / "state.db"
    StateStore(path).set("t1", "done", "拍板")
    assert StateStore(path).all()["t1"]["resolution"] == "拍板"
