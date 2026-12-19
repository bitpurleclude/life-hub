# -*- coding: utf-8 -*-
"""检查闸门：每类问题都要能被报出来，而且只报告、不改数据。"""
from datetime import date

import pytest

from lifehub.checks import freshness, run_checks
from lifehub.core.finance import car_finance
from lifehub.settings import DEMO_ROOT, REPO_ROOT
from lifehub.sources import load_world


def codes(findings):
    return [x.code for x in findings]


def by_code(findings, code):
    return [x for x in findings if x.code == code]


def test_demo_world_is_clean(demo_world):
    f = run_checks(demo_world)
    assert not [x for x in f if x.level == "error"]
    assert set(codes(f)) == {"fact_unconfirmed", "deadline_soon"}        # 演示数据故意保留两种提示


def test_real_world_passes_all_anchors(real_world):
    """回归闸门：候选车和买房方案的锚点必须原样复现内核计算结果。"""
    f = run_checks(real_world)
    assert real_world.errors == []
    assert not [x for x in f if x.level == "error"], [x.message for x in f if x.level == "error"]
    assert len(real_world.cars) > 0 and len(real_world.car_anchors) > 0
    # 手填的购入分若与阶梯不符，闸门应标成 warn（不报错）
    assert all(x.level == "warn" for x in by_code(f, "purchase_score_mismatch"))
    assert not by_code(f, "missing_anchor")
    assert not by_code(f, "orphan_anchor")


def test_anchor_mismatch_is_an_error():
    w = load_world(DEMO_ROOT, demo=True)
    first = next(iter(w.car_anchors))
    w.car_anchors[first] = w.car_anchors[first].model_copy(update={"monthly_total_yuan": 1})
    hits = by_code(run_checks(w), "anchor_mismatch")
    assert hits and all(x.level == "error" and first in x.message for x in hits)


def test_weights_must_sum_to_one():
    w = load_world(DEMO_ROOT, demo=True)
    w.car_rules.axes[0].weight = 0.9
    assert by_code(run_checks(w), "weights_sum")


def test_hand_filled_purchase_score_is_checked_against_ladder():
    w = load_world(DEMO_ROOT, demo=True)
    car = w.cars[0]
    w.cars[0] = car.model_copy(update={"scores": {**car.scores, "purchase": 3}})
    hit = by_code(run_checks(w), "purchase_score_mismatch")
    assert hit and "待你定" in hit[0].message and hit[0].matter == "car"


def test_stale_data_and_overdue_deadlines():
    w = load_world(DEMO_ROOT, demo=True)
    later = date(2027, 9, 1)
    f = run_checks(w, later)
    assert {x.matter for x in by_code(f, "stale_data")} >= {"car", "house"}
    overdue = by_code(f, "deadline_overdue")
    assert overdue
    # 第 10 项：已完成或已忽略的逾期待办不再报 error
    done_states = {x.subject: {"status": "done"} for x in overdue if x.subject}
    assert not by_code(run_checks(w, later, task_states=done_states), "deadline_overdue")
    dismissed_states = {x.subject: {"status": "dismissed"} for x in overdue if x.subject}
    assert not by_code(run_checks(w, later, task_states=dismissed_states), "deadline_overdue")
    fresh = freshness(w, later)
    assert {x.level for x in fresh} == {"stale"}
    assert all(x.level == "fresh" for x in freshness(w, date(2026, 12, 9)))


def test_missing_required_source_files_produce_errors(tmp_path):
    """第 9 项：关键源文件缺失时 check 必须报 error。"""
    import shutil

    copy_root = tmp_path / "demo_copy"
    shutil.copytree(DEMO_ROOT, copy_root)
    (copy_root / "买车" / "规则.yaml").unlink()
    w = load_world(copy_root, demo=True)
    errs = [x for x in run_checks(w) if x.level == "error"]
    assert any("规则.yaml" in x.message for x in errs)


def test_orphan_anchor_errors_and_missing_main_alt_anchor_warns():
    """第 9 项：孤儿锚点报 error，主推或备选车没有锚点报 warn。"""
    w = load_world(DEMO_ROOT, demo=True)
    first_id = next(c.id for c in w.cars if c.status in {"main", "alt"})
    anchor_sample = w.car_anchors.pop(first_id)
    w.car_anchors["ghost-car-id"] = anchor_sample
    f = run_checks(w)
    orphans = by_code(f, "orphan_anchor")
    missing = by_code(f, "missing_anchor")
    assert orphans and orphans[0].level == "error" and orphans[0].subject == "ghost-car-id"
    assert missing and missing[0].level == "warn" and missing[0].subject == first_id


def test_freshness_still_runs_without_car_rules_and_policy_expiry_is_checked():
    """第 17 & 19 项：买车规则缺失时仍检查画像/房产新鲜度；购车政策到期时报 warn。"""
    w = load_world(DEMO_ROOT, demo=True)
    w.car_rules = None
    later = date(2028, 2, 1)
    fresh = freshness(w, later)
    assert {x.key for x in fresh} >= {"profile", "house", "policy.auto"}
    findings = run_checks(w, later)
    assert any(x.code == "stale_data" and x.matter == "house" for x in findings)
    assert any(x.code == "policy_expired" and x.level == "warn" for x in findings)


def test_house_anchor_mismatch():
    w = load_world(DEMO_ROOT, demo=True)
    w.house.anchors[0].months_to_ready += 1
    hit = by_code(run_checks(w), "anchor_mismatch")
    assert hit and hit[0].matter == "house"


def test_checks_never_modify_sources():
    before = sorted((p, p.stat().st_mtime_ns) for p in DEMO_ROOT.rglob("*") if p.is_file())
    run_checks(load_world(DEMO_ROOT, demo=True))
    assert before == sorted((p, p.stat().st_mtime_ns) for p in DEMO_ROOT.rglob("*") if p.is_file())


@pytest.mark.skipif(not (REPO_ROOT / "事实/个人画像.yaml").is_file(), reason="没有真实数据")
def test_demo_data_contains_no_real_names():
    """演示数据只能给前端和外部模型看，不能混进真实的车名或地名。"""
    real = load_world(REPO_ROOT, demo=False)
    needles = [c.name for c in real.cars] + [real.profile.household.get("city", "")]
    blobs = [p.read_text(encoding="utf-8") for p in DEMO_ROOT.rglob("*") if p.is_file() and p.suffix in {".yaml", ".md"}]
    leaked = sorted({n for n in needles if n and any(n in b for b in blobs)})
    assert leaked == [], f"演示数据里出现了真实名称：{leaked}"
    assert all("示例" in c.name for c in load_world(DEMO_ROOT, demo=True).cars)
