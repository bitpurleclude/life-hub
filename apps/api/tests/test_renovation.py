# -*- coding: utf-8 -*-
"""装修全案核心计算与默认模板单测。"""
from __future__ import annotations

from lifehub.core.renovation import (
    FUNDING_SOURCE_LABELS,
    PITFALL_SEVERITY_LABELS,
    RENOVATION_MODE_LABELS,
    RENOVATION_NOTE_KIND_LABELS,
    RENOVATION_TIER_LABELS,
    STAGE_STATUS_LABELS,
    WISHLIST_CATEGORY_LABELS,
    WISHLIST_PRIORITY_LABELS,
    WISHLIST_ROOM_LABELS,
    WISHLIST_STATUS_LABELS,
    default_renovation_entries,
    default_renovation_profile,
    summarize_renovation,
)


def test_default_profile_integrity_and_isolation():
    p1 = default_renovation_profile()
    p2 = default_renovation_profile()

    assert p1["mode"] == "planning"
    assert p1["mode"] in RENOVATION_MODE_LABELS
    assert p1["active_tier"] == "standard"
    assert p1["active_tier"] in RENOVATION_TIER_LABELS
    assert p1["gross_area_sqm"] == 75.0
    assert p1["usable_area_sqm"] == 60.0
    assert p1["reserve_ratio"] == 0.10
    assert p1["family_support_yuan"] == 0.0
    assert p1["ref_house_scenario_id"] == ""
    assert len(p1["style_tags"]) >= 3
    assert len(p1["living_priorities"]) == 5

    # 返回独立副本，避免修改污染后续调用
    p1["style_tags"].append("测试标签")
    assert "测试标签" not in p2["style_tags"]


def test_default_entries_integrity_and_schema():
    entries = default_renovation_entries()
    ids = [e["id"] for e in entries]
    assert len(ids) == len(set(ids))

    pitfalls = [e for e in entries if e["kind"] == "pitfall"]
    wishlists = [e for e in entries if e["kind"] == "wishlist"]
    stages = [e for e in entries if e["kind"] == "stage"]
    notes = [e for e in entries if e["kind"] == "note"]

    assert len(pitfalls) == 16
    assert len(wishlists) == 16
    assert len(stages) == 8
    assert len(notes) == 6
    assert len(entries) == 46

    expected_pitfall_categories = {
        "验房与收房",
        "格局与设计",
        "合同与报价",
        "水电改造",
        "防水与泥瓦",
        "木工与油漆",
        "全屋定制与门窗",
        "家具与家电",
    }
    actual_pitfall_categories = {e["payload"]["category"] for e in pitfalls}
    assert actual_pitfall_categories == expected_pitfall_categories

    for e in pitfalls:
        p = e["payload"]
        assert p["severity"] in PITFALL_SEVERITY_LABELS
        assert p["checked"] is False
        assert p["title"] and p["pitfall"] and p["strategy"]
        assert isinstance(p["tags"], list) and len(p["tags"]) >= 1

    for e in wishlists:
        p = e["payload"]
        assert p["category"] in WISHLIST_CATEGORY_LABELS
        assert p["room"] in WISHLIST_ROOM_LABELS
        assert p["priority"] in WISHLIST_PRIORITY_LABELS
        assert p["status"] in WISHLIST_STATUS_LABELS
        assert p["funding_source"] in FUNDING_SOURCE_LABELS
        assert p["budget_yuan"] > 0
        assert p["actual_yuan"] is None
        assert p["name"] and p["buying_tips"]

    checklist_ids: list[str] = []
    for e in stages:
        p = e["payload"]
        assert p["status"] in STAGE_STATUS_LABELS
        assert p["est_days"] > 0
        assert p["stage_key"] and p["title"] and p["summary"]
        assert 4 <= len(p["checklist"]) <= 5
        for item in p["checklist"]:
            checklist_ids.append(item["id"])
            assert item["text"]
            assert isinstance(item["critical"], bool)
            assert item["checked"] is False
    assert len(checklist_ids) == len(set(checklist_ids))

    for e in notes:
        p = e["payload"]
        assert p["note_kind"] in RENOVATION_NOTE_KIND_LABELS
        assert p["title"] and p["content"]


def test_default_seed_budget_ranges_match_75sqm_reference():
    profile = default_renovation_profile()
    entries = default_renovation_entries()

    minimal_summary = summarize_renovation({**profile, "active_tier": "minimal"}, entries)
    standard_summary = summarize_renovation({**profile, "active_tier": "standard"}, entries)
    full_summary = summarize_renovation({**profile, "active_tier": "full"}, entries)

    # 极简入住档：硬装主材 ~36k-40k（参考 37.5k），家电家具 ~14k-16k（参考 15k）
    assert 36000.0 <= minimal_summary["active_hard_yuan"] <= 40000.0
    assert 14000.0 <= minimal_summary["active_furniture_yuan"] <= 16000.0
    assert minimal_summary["active_subtotal_yuan"] == minimal_summary["minimal_total_yuan"]

    # 正常简装档：硬装主材 ~65k-70k（参考 67.5k），家电家具软装 ~24k-26k（参考 25k）
    assert 65000.0 <= standard_summary["active_hard_yuan"] <= 70000.0
    assert 24000.0 <= standard_summary["active_furniture_yuan"] <= 26000.0
    assert standard_summary["active_subtotal_yuan"] == standard_summary["standard_total_yuan"]

    # 入住后补升级项 ~12k-18k
    optional_delta = full_summary["full_total_yuan"] - standard_summary["standard_total_yuan"]
    assert 12000.0 <= optional_delta <= 18000.0
    assert full_summary["active_subtotal_yuan"] == full_summary["full_total_yuan"]

    # 三档严格递增
    assert (
        minimal_summary["minimal_total_yuan"]
        < standard_summary["standard_total_yuan"]
        < full_summary["full_total_yuan"]
    )


def test_summarize_tiers_breakdown_and_reserve():
    profile = default_renovation_profile()
    profile["reserve_ratio"] = 0.12
    entries = default_renovation_entries()

    for tier in ("minimal", "standard", "full"):
        res = summarize_renovation({**profile, "active_tier": tier}, entries)
        assert res["active_tier"] == tier
        assert res["active_hard_yuan"] + res["active_furniture_yuan"] == res["active_subtotal_yuan"]
        assert res["reserve_yuan"] == round(res["active_subtotal_yuan"] * 0.12)
        assert res["active_total_yuan"] == res["active_subtotal_yuan"] + res["reserve_yuan"]
        assert res["unit_price_yuan_per_sqm"] == round(res["active_total_yuan"] / 75.0)

        # 分类与房间明细求和等于当前档位小计
        assert sum(row["budget_yuan"] for row in res["by_category"]) == res["active_subtotal_yuan"]
        assert sum(row["budget_yuan"] for row in res["by_room"]) == res["active_subtotal_yuan"]
        assert all(row["count"] > 0 for row in res["by_category"])
        assert all(row["count"] > 0 for row in res["by_room"])


def test_family_support_and_self_pay_calculation():
    profile = {
        "active_tier": "standard",
        "gross_area_sqm": 80.0,
        "reserve_ratio": 0.10,
        "family_support_yuan": 15000.0,
    }
    entries = [
        {
            "id": "w1",
            "kind": "wishlist",
            "sort_order": 1,
            "payload": {
                "category": "hard_fit",
                "room": "whole",
                "priority": "minimal",
                "budget_yuan": 40000.0,
                "funding_source": "self",
            },
        },
        {
            "id": "w2",
            "kind": "wishlist",
            "sort_order": 2,
            "payload": {
                "category": "appliance",
                "room": "kitchen",
                "priority": "standard",
                "budget_yuan": 10000.0,
                "funding_source": "family",
            },
        },
        {
            "id": "w3",
            "kind": "wishlist",
            "sort_order": 3,
            "payload": {
                "category": "furniture",
                "room": "living",
                "priority": "optional",
                "budget_yuan": 20000.0,
                "funding_source": "family",
            },
        },
    ]

    # standard 档下：小计 50000，备用金 5000，总计 55000；
    # 档内 family 明细为 10000（w3 不在 standard 档内），画像支持 15000，取大值 15000
    res_std = summarize_renovation(profile, entries)
    assert res_std["active_subtotal_yuan"] == 50000.0
    assert res_std["reserve_yuan"] == 5000.0
    assert res_std["active_total_yuan"] == 55000.0
    assert res_std["family_support_yuan"] == 15000.0
    assert res_std["self_pay_yuan"] == 40000.0

    # full 档下：小计 70000，备用金 7000，总计 77000；
    # 档内 family 明细合计 30000 > 画像支持 15000，取 30000
    res_full = summarize_renovation({**profile, "active_tier": "full"}, entries)
    assert res_full["active_total_yuan"] == 77000.0
    assert res_full["family_support_yuan"] == 30000.0
    assert res_full["self_pay_yuan"] == 47000.0

    # 家人支持超过总预算时自筹封底为 0
    res_capped = summarize_renovation({**profile, "family_support_yuan": 90000.0}, entries)
    assert res_capped["family_support_yuan"] == 90000.0
    assert res_capped["self_pay_yuan"] == 0.0


def test_house_reserved_budget_comparison():
    profile = default_renovation_profile()
    entries = default_renovation_entries()

    # 未传购房预留时返回 None
    no_ref = summarize_renovation(profile, entries)
    assert no_ref["house_ref"] is None

    # 场景 1：购房预留低于当前预算（超支 -> diff 为正）
    over = summarize_renovation(
        profile,
        entries,
        house_reserved_renovation_yuan=60000.0,
        house_reserved_furniture_yuan=20000.0,
        house_scenario_id="plan-a",
        house_scenario_name="紧凑两房",
    )
    ref_over = over["house_ref"]
    assert ref_over is not None
    assert ref_over["scenario_id"] == "plan-a"
    assert ref_over["scenario_name"] == "紧凑两房"
    assert ref_over["reserved_renovation_yuan"] == 60000.0
    assert ref_over["reserved_furniture_yuan"] == 20000.0
    assert ref_over["reserved_total_yuan"] == 80000.0
    assert ref_over["diff_renovation_yuan"] == over["active_hard_yuan"] - 60000.0
    assert ref_over["diff_furniture_yuan"] == over["active_furniture_yuan"] - 20000.0
    assert ref_over["diff_total_yuan"] == over["active_subtotal_yuan"] - 80000.0
    assert ref_over["diff_total_yuan"] > 0

    # 场景 2：购房预留高于当前预算（有结余 -> diff 为负）
    under = summarize_renovation(
        {**profile, "active_tier": "minimal"},
        entries,
        house_reserved_renovation_yuan=67500.0,
        house_reserved_furniture_yuan=25000.0,
        house_scenario_id="plan-b",
        house_scenario_name="标准刚需",
    )
    ref_under = under["house_ref"]
    assert ref_under is not None
    assert ref_under["reserved_total_yuan"] == 92500.0
    assert ref_under["diff_renovation_yuan"] < 0
    assert ref_under["diff_furniture_yuan"] < 0
    assert ref_under["diff_total_yuan"] < 0


def test_pitfall_and_stage_progress_counting():
    profile = default_renovation_profile()
    entries = default_renovation_entries()

    # 勾选 3 条避坑，标记 2 个阶段完成、勾选若干检查项
    checked_pitfalls = 0
    for e in entries:
        if e["kind"] == "pitfall" and checked_pitfalls < 3:
            e["payload"]["checked"] = True
            checked_pitfalls += 1

    stage_idx = 0
    for e in entries:
        if e["kind"] == "stage":
            if stage_idx < 2:
                e["payload"]["status"] = "done"
                for item in e["payload"]["checklist"]:
                    item["checked"] = True
            elif stage_idx == 2:
                e["payload"]["status"] = "in_progress"
                e["payload"]["checklist"][0]["checked"] = True
            stage_idx += 1

    res = summarize_renovation(profile, entries)
    assert res["pitfall_total"] == 16
    assert res["pitfall_redline_count"] == 8
    assert res["pitfall_checked_count"] == 3
    assert res["stage_total"] == 8
    assert res["stage_done_count"] == 2
    assert res["checklist_total"] == 36
    assert res["checklist_checked_count"] == 9  # st1(4) + st2(4) + st3(1)
    assert res["total_est_days"] == 79
    assert res["wishlist_count"] == 16
    assert res["note_count"] == 6


def test_edge_cases_empty_entries_zero_area_and_invalid_tier():
    res = summarize_renovation(
        {
            "active_tier": "non_existent",
            "gross_area_sqm": 0.0,
            "reserve_ratio": 0.10,
            "family_support_yuan": 0.0,
        },
        [],
    )
    assert res["active_tier"] == "standard"
    assert res["gross_area_sqm"] == 0.0
    assert res["minimal_total_yuan"] == 0.0
    assert res["standard_total_yuan"] == 0.0
    assert res["full_total_yuan"] == 0.0
    assert res["active_subtotal_yuan"] == 0.0
    assert res["reserve_yuan"] == 0.0
    assert res["active_total_yuan"] == 0.0
    assert res["active_hard_yuan"] == 0.0
    assert res["active_furniture_yuan"] == 0.0
    assert res["unit_price_yuan_per_sqm"] == 0.0
    assert res["family_support_yuan"] == 0.0
    assert res["self_pay_yuan"] == 0.0
    assert res["house_ref"] is None
    assert res["by_category"] == []
    assert res["by_room"] == []
    assert res["pitfall_total"] == 0
    assert res["stage_total"] == 0
    assert res["checklist_total"] == 0
    assert res["total_est_days"] == 0
    assert res["wishlist_count"] == 0
    assert res["note_count"] == 0
