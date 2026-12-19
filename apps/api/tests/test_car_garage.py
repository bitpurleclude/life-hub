# -*- coding: utf-8 -*-
"""用车手账（car_garage）纯函数计算与默认模板单元测试。"""
from __future__ import annotations

from datetime import date

import pytest

from lifehub.core.car_garage import (
    ACCESSORY_CATEGORY_LABELS,
    ACCESSORY_PRIORITY_LABELS,
    ACCESSORY_STATUS_LABELS,
    GARAGE_MODE_LABELS,
    PITFALL_CATEGORY_LABELS,
    PITFALL_SEVERITY_LABELS,
    POWER_KIND_LABELS,
    SCHEDULE_CATEGORY_LABELS,
    SCHEDULE_STATUS_LABELS,
    STAGE_STATUS_LABELS,
    default_car_garage_entries,
    default_car_garage_profile,
    summarize_car_garage,
)


def test_default_profile_integrity():
    p1 = default_car_garage_profile()
    p2 = default_car_garage_profile()
    assert p1 == p2
    assert p1 is not p2

    assert p1["mode"] == "planning"
    assert p1["mode"] in GARAGE_MODE_LABELS
    assert p1["power_kind"] == "bev"
    assert p1["power_kind"] in POWER_KIND_LABELS
    assert p1["purchase_price_yuan"] == 150000.0
    assert p1["purchase_date"] == ""
    assert p1["odometer_km"] == 0
    assert p1["annual_km"] == 12000
    assert p1["energy_per_100km"] == 14.5
    assert p1["home_charge_ratio"] == 0.75
    assert p1["home_elec_price_yuan"] == 0.55
    assert p1["public_elec_price_yuan"] == 1.35
    assert p1["annual_insurance_yuan"] == 4500.0
    assert p1["monthly_parking_yuan"] == 250.0
    assert p1["annual_maintenance_yuan"] == 600.0
    assert p1["annual_toll_wash_yuan"] == 1200.0
    assert p1["decision_upkeep_baseline_yuan"] == 700.0
    assert p1["warranty_notes"]
    assert p1["usage_notes"]


def test_default_entries_integrity():
    entries = default_car_garage_entries()
    assert len(entries) == 35

    ids = [e["id"] for e in entries]
    assert len(ids) == len(set(ids)), "所有模板条目 ID 必须唯一"

    by_kind: dict[str, list[dict]] = {"pitfall": [], "accessory": [], "checklist": [], "schedule": []}
    for e in entries:
        assert set(e.keys()) == {"id", "kind", "sort_order", "payload"}
        assert isinstance(e["sort_order"], int)
        assert e["kind"] in by_kind
        by_kind[e["kind"]].append(e)

    # 14 避坑，覆盖全部分类
    assert len(by_kind["pitfall"]) == 14
    pitfall_cats = set()
    for e in by_kind["pitfall"]:
        pl = e["payload"]
        assert pl["category"] in PITFALL_CATEGORY_LABELS
        assert pl["severity"] in PITFALL_SEVERITY_LABELS
        assert pl["checked"] is False
        assert isinstance(pl["tags"], list) and len(pl["tags"]) >= 1
        assert isinstance(pl["note"], str)
        assert pl["title"] and pl["pitfall"] and pl["strategy"]
        pitfall_cats.add(pl["category"])
    assert pitfall_cats == set(PITFALL_CATEGORY_LABELS.keys())

    # 12 配件，覆盖全部分类与优先级
    assert len(by_kind["accessory"]) == 12
    acc_cats = set()
    acc_prios = set()
    for e in by_kind["accessory"]:
        pl = e["payload"]
        assert pl["category"] in ACCESSORY_CATEGORY_LABELS
        assert pl["priority"] in ACCESSORY_PRIORITY_LABELS
        assert pl["status"] == "planning" and pl["status"] in ACCESSORY_STATUS_LABELS
        assert pl["budget_yuan"] > 0
        assert pl["actual_yuan"] is None
        assert pl["reference_url"] == ""
        assert pl["name"] and pl["brand_model"] and pl["buying_tips"]
        acc_cats.add(pl["category"])
        acc_prios.add(pl["priority"])
    assert acc_cats == set(ACCESSORY_CATEGORY_LABELS.keys())
    assert acc_prios == set(ACCESSORY_PRIORITY_LABELS.keys())

    # 4 提车清单阶段，具体子项数量 6 / 5 / 4 / 4
    assert len(by_kind["checklist"]) == 4
    stage_expected = [
        ("delivery_inspect", 6),
        ("paperwork", 5),
        ("registration_charge", 4),
        ("first_month", 4),
    ]
    for e, (exp_key, exp_cnt) in zip(by_kind["checklist"], stage_expected):
        pl = e["payload"]
        assert pl["stage_key"] == exp_key
        assert pl["status"] == "pending" and pl["status"] in STAGE_STATUS_LABELS
        assert pl["est_days"] >= 1
        assert len(pl["checklist"]) == exp_cnt
        item_ids = [item["id"] for item in pl["checklist"]]
        assert len(item_ids) == len(set(item_ids))
        for item in pl["checklist"]:
            assert isinstance(item["critical"], bool)
            assert item["checked"] is False
            assert isinstance(item["note"], str)
            assert item["text"]

    # 5 周期提醒模板
    assert len(by_kind["schedule"]) == 5
    for e in by_kind["schedule"]:
        pl = e["payload"]
        assert pl["category"] in SCHEDULE_CATEGORY_LABELS
        assert pl["status"] == "planned" and pl["status"] in SCHEDULE_STATUS_LABELS
        assert pl["interval_months"] > 0
        assert pl["last_date"] == ""
        assert pl["last_km"] is None
        assert pl["next_due_date"] == ""
        assert pl["est_yuan"] >= 0
        assert pl["title"] and pl["note"]


def test_summarize_bev_default_tco():
    profile = default_car_garage_profile()
    entries = default_car_garage_entries()
    summary = summarize_car_garage(profile, entries, today=date(2026, 12, 18))

    # 12000 / 100 * 14.5 = 1740 kWh; weighted price = 0.75*0.55 + 0.25*1.35 = 0.75 元/kWh
    # annual_energy = 1740 * 0.75 = 1305.0
    assert summary["annual_energy_yuan"] == 1305.0
    assert summary["annual_insurance_yuan"] == 4500.0
    assert summary["annual_parking_yuan"] == 3000.0
    assert summary["annual_maintenance_yuan"] == 600.0
    assert summary["annual_toll_wash_yuan"] == 1200.0
    assert summary["annual_total_yuan"] == 10605.0
    assert summary["monthly_avg_yuan"] == 883.75
    assert summary["cost_per_km_yuan"] == 0.88
    assert summary["energy_cost_per_km_yuan"] == 0.11
    assert summary["decision_upkeep_baseline_yuan"] == 700.0
    assert summary["vs_decision_diff_yuan"] == 183.75

    # 成本拆解校验
    breakdown = summary["cost_breakdown"]
    assert [row["key"] for row in breakdown] == [
        "energy",
        "insurance",
        "parking",
        "maintenance",
        "toll_wash",
    ]
    assert sum(row["annual_yuan"] for row in breakdown) == summary["annual_total_yuan"]
    assert sum(row["ratio"] for row in breakdown) == pytest.approx(1.0, abs=0.001)
    assert breakdown[0]["label"] == "充电电费"
    assert breakdown[1]["monthly_yuan"] == 375.0

    # 模板默认统计
    assert summary["accessories_count"] == 12
    assert summary["accessories_bought_count"] == 0
    assert summary["accessories_essential_yuan"] == 2280.0
    assert summary["accessories_recommended_yuan"] == 4750.0
    assert summary["accessories_total_yuan"] == 5150.0
    assert summary["pitfall_total"] == 14
    assert summary["pitfall_redline_count"] == 7
    assert summary["pitfall_checked_count"] == 0
    assert summary["stage_total"] == 4
    assert summary["stage_done_count"] == 0
    assert summary["checklist_total"] == 19
    assert summary["checklist_checked_count"] == 0
    assert summary["schedule_total"] == 5
    assert summary["upcoming_schedule_count"] == 0


def test_summarize_phev_energy_formula():
    profile = {
        **default_car_garage_profile(),
        "power_kind": "phev",
        "annual_km": 15000,
        "energy_per_100km": 16.0,
        "home_charge_ratio": 0.80,
        "home_elec_price_yuan": 0.50,
        "public_elec_price_yuan": 1.50,
        "phev_ev_ratio": 0.60,
        "phev_fuel_per_100km": 5.5,
        "fuel_price_yuan": 8.0,
        "annual_insurance_yuan": 4800.0,
        "monthly_parking_yuan": 200.0,
        "annual_maintenance_yuan": 1200.0,
        "annual_toll_wash_yuan": 1000.0,
        "decision_upkeep_baseline_yuan": 1100.0,
    }
    summary = summarize_car_garage(profile, [])
    # weighted_elec = 0.8*0.5 + 0.2*1.5 = 0.70
    # ev_km = 9000 -> 90 * 16 * 0.70 = 1008.0
    # fuel_km = 6000 -> 60 * 5.5 * 8.0 = 2640.0
    # annual_energy = 3648.0
    assert summary["annual_energy_yuan"] == 3648.0
    assert summary["annual_parking_yuan"] == 2400.0
    assert summary["annual_total_yuan"] == 13048.0
    assert summary["monthly_avg_yuan"] == 1087.33
    assert summary["vs_decision_diff_yuan"] == -12.67
    assert summary["cost_per_km_yuan"] == 0.87
    assert summary["energy_cost_per_km_yuan"] == 0.24
    assert summary["cost_breakdown"][0]["label"] == "油电补能"
    assert sum(row["ratio"] for row in summary["cost_breakdown"]) == pytest.approx(1.0, abs=0.001)


def test_summarize_ice_energy_formula():
    profile = {
        "power_kind": "ice",
        "annual_km": 10000,
        "energy_per_100km": 7.5,
        "fuel_price_yuan": 8.0,
        "annual_insurance_yuan": 3600.0,
        "monthly_parking_yuan": 300.0,
        "annual_maintenance_yuan": 1800.0,
        "annual_toll_wash_yuan": 1000.0,
        "decision_upkeep_baseline_yuan": 1200.0,
    }
    summary = summarize_car_garage(profile, [])
    # 10000 / 100 * 7.5 * 8.0 = 6000.0
    assert summary["annual_energy_yuan"] == 6000.0
    assert summary["annual_parking_yuan"] == 3600.0
    assert summary["annual_total_yuan"] == 16000.0
    assert summary["monthly_avg_yuan"] == 1333.33
    assert summary["cost_per_km_yuan"] == 1.6
    assert summary["energy_cost_per_km_yuan"] == 0.6
    assert summary["vs_decision_diff_yuan"] == 133.33
    assert summary["cost_breakdown"][0]["label"] == "燃油费用"
    assert sum(row["ratio"] for row in summary["cost_breakdown"]) == pytest.approx(1.0, abs=0.001)


def test_accessory_budget_priority_and_actual_override():
    entries = [
        {
            "id": "a1",
            "kind": "accessory",
            "sort_order": 10,
            "payload": {"priority": "essential", "budget_yuan": 500, "actual_yuan": 420.5, "status": "installed"},
        },
        {
            "id": "a2",
            "kind": "accessory",
            "sort_order": 20,
            "payload": {"priority": "essential", "budget_yuan": 300, "actual_yuan": None, "status": "planning"},
        },
        {
            "id": "a3",
            "kind": "accessory",
            "sort_order": 30,
            "payload": {"priority": "recommended", "budget_yuan": 1000, "actual_yuan": 950, "status": "bought"},
        },
        {
            "id": "a4",
            "kind": "accessory",
            "sort_order": 40,
            "payload": {"priority": "optional", "budget_yuan": 250, "actual_yuan": None, "status": "planning"},
        },
    ]
    summary = summarize_car_garage(default_car_garage_profile(), entries)
    assert summary["accessories_count"] == 4
    assert summary["accessories_bought_count"] == 2
    assert summary["accessories_essential_yuan"] == 720.5
    assert summary["accessories_recommended_yuan"] == 1670.5
    assert summary["accessories_total_yuan"] == 1920.5


def test_pitfall_checklist_and_schedule_counting():
    today = date(2026, 6, 1)
    entries = [
        {
            "id": "p1",
            "kind": "pitfall",
            "sort_order": 10,
            "payload": {"severity": "redline", "checked": True},
        },
        {
            "id": "p2",
            "kind": "pitfall",
            "sort_order": 20,
            "payload": {"severity": "redline", "checked": False},
        },
        {
            "id": "p3",
            "kind": "pitfall",
            "sort_order": 30,
            "payload": {"severity": "tip", "checked": True},
        },
        {
            "id": "c1",
            "kind": "checklist",
            "sort_order": 10,
            "payload": {
                "status": "done",
                "checklist": [
                    {"id": "i1", "checked": True},
                    {"id": "i2", "checked": True},
                ],
            },
        },
        {
            "id": "c2",
            "kind": "checklist",
            "sort_order": 20,
            "payload": {
                "status": "in_progress",
                "checklist": [
                    {"id": "i3", "checked": True},
                    {"id": "i4", "checked": False},
                ],
            },
        },
        # 临近到期：60天整（2026-06-01 + 60天 = 2026-07-31）-> 计入
        {
            "id": "s_exact_60",
            "kind": "schedule",
            "sort_order": 10,
            "payload": {"status": "planned", "next_due_date": "2026-07-31"},
        },
        # 61天后（2026-08-01）-> 不计入
        {
            "id": "s_61_days",
            "kind": "schedule",
            "sort_order": 20,
            "payload": {"status": "planned", "next_due_date": "2026-08-01"},
        },
        # 已逾期且未完成 -> 计入
        {
            "id": "s_overdue",
            "kind": "schedule",
            "sort_order": 30,
            "payload": {"status": "planned", "next_due_date": "2026-05-20"},
        },
        # 状态显式为 upcoming（即使无日期）-> 计入
        {
            "id": "s_flag_upcoming",
            "kind": "schedule",
            "sort_order": 40,
            "payload": {"status": "upcoming", "next_due_date": ""},
        },
        # 已完成（即使日期很近）-> 不计入
        {
            "id": "s_done",
            "kind": "schedule",
            "sort_order": 50,
            "payload": {"status": "done", "next_due_date": "2026-06-05"},
        },
        # 非法日期字符串 -> 安全忽略
        {
            "id": "s_bad_date",
            "kind": "schedule",
            "sort_order": 60,
            "payload": {"status": "planned", "next_due_date": "invalid-date"},
        },
    ]

    summary = summarize_car_garage(default_car_garage_profile(), entries, today=today)
    assert summary["pitfall_total"] == 3
    assert summary["pitfall_redline_count"] == 2
    assert summary["pitfall_checked_count"] == 2
    assert summary["stage_total"] == 2
    assert summary["stage_done_count"] == 1
    assert summary["checklist_total"] == 4
    assert summary["checklist_checked_count"] == 3
    assert summary["schedule_total"] == 6
    assert summary["upcoming_schedule_count"] == 3


def test_edge_cases_zero_km_empty_entries_and_wrapped_profile():
    # annual_km = 0，所有费用 = 0，空条目
    zero_profile = {
        "power_kind": "bev",
        "annual_km": 0,
        "energy_per_100km": 15.0,
        "home_charge_ratio": 1.5,  # 越界值应被钳位至 1.0
        "home_elec_price_yuan": 0.5,
        "public_elec_price_yuan": 1.5,
        "annual_insurance_yuan": 0.0,
        "monthly_parking_yuan": 0.0,
        "annual_maintenance_yuan": 0.0,
        "annual_toll_wash_yuan": 0.0,
        "decision_upkeep_baseline_yuan": 0.0,
    }
    summary = summarize_car_garage(zero_profile, [])
    assert summary["annual_energy_yuan"] == 0.0
    assert summary["annual_total_yuan"] == 0.0
    assert summary["monthly_avg_yuan"] == 0.0
    assert summary["cost_per_km_yuan"] == 0.0
    assert summary["energy_cost_per_km_yuan"] == 0.0
    assert all(row["ratio"] == 0.0 for row in summary["cost_breakdown"])
    assert summary["accessories_total_yuan"] == 0.0
    assert summary["pitfall_total"] == 0
    assert summary["stage_total"] == 0
    assert summary["checklist_total"] == 0
    assert summary["schedule_total"] == 0
    assert summary["upcoming_schedule_count"] == 0

    # 支持直接传入 state.get_workspace_profile 返回的包装结构
    wrapped = {
        "workspace_key": "car_garage",
        "payload": default_car_garage_profile(),
        "updated_at": "2026-12-18T12:00:00",
    }
    wrapped_summary = summarize_car_garage(wrapped, [])
    assert wrapped_summary["annual_energy_yuan"] == 1305.0
    assert wrapped_summary["annual_total_yuan"] == 10605.0
