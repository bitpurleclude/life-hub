# -*- coding: utf-8 -*-
"""用车手账：养车 TCO 测算与默认规划模板。纯函数，不读文件。金额单位一律为元。"""
from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from typing import Any, Literal

from lifehub.core.finance import round_fen

GarageMode = Literal["planning", "owned"]
PowerKind = Literal["bev", "phev", "ice"]
GarageEntryKind = Literal["pitfall", "accessory", "checklist", "schedule"]
GaragePitfallCategory = Literal["delivery", "insurance", "charging", "maintenance", "adas", "daily"]
PitfallSeverity = Literal["redline", "important", "tip"]
AccessoryCategory = Literal["protection", "charging", "safety", "comfort", "storage", "electronics"]
AccessoryPriority = Literal["essential", "recommended", "optional"]
AccessoryStatus = Literal["planning", "bought", "installed"]
ScheduleCategory = Literal["insurance", "maintenance", "inspection", "tire", "other"]
ScheduleStatus = Literal["planned", "upcoming", "done"]
StageStatus = Literal["pending", "in_progress", "done"]

GARAGE_MODE_LABELS: dict[GarageMode, str] = {
    "planning": "购车筹备中",
    "owned": "已提车持有",
}

POWER_KIND_LABELS: dict[PowerKind, str] = {
    "bev": "纯电",
    "phev": "插混/增程",
    "ice": "燃油",
}

PITFALL_CATEGORY_LABELS: dict[GaragePitfallCategory, str] = {
    "delivery": "提车验车",
    "insurance": "车险避坑",
    "charging": "充电与家充桩",
    "maintenance": "保养与质保",
    "adas": "智驾与安全",
    "daily": "日常用车",
}

PITFALL_SEVERITY_LABELS: dict[PitfallSeverity, str] = {
    "redline": "红线必避",
    "important": "重点注意",
    "tip": "实用技巧",
}

ACCESSORY_CATEGORY_LABELS: dict[AccessoryCategory, str] = {
    "protection": "防护与膜类",
    "charging": "充电与补能",
    "safety": "应急与安全",
    "comfort": "座舱舒适",
    "storage": "收纳整理",
    "electronics": "数码与车机",
}

ACCESSORY_PRIORITY_LABELS: dict[AccessoryPriority, str] = {
    "essential": "提车必备",
    "recommended": "建议添置",
    "optional": "按需选配",
}

ACCESSORY_STATUS_LABELS: dict[AccessoryStatus, str] = {
    "planning": "计划采购",
    "bought": "已购买",
    "installed": "已安装",
}

SCHEDULE_CATEGORY_LABELS: dict[ScheduleCategory, str] = {
    "insurance": "车险续保",
    "maintenance": "定期保养",
    "inspection": "年检审车",
    "tire": "轮胎与易损件",
    "other": "其他提醒",
}

SCHEDULE_STATUS_LABELS: dict[ScheduleStatus, str] = {
    "planned": "已排期",
    "upcoming": "临近到期",
    "done": "已完成",
}

STAGE_STATUS_LABELS: dict[StageStatus, str] = {
    "pending": "待开始",
    "in_progress": "进行中",
    "done": "已完成",
}

_ENERGY_BREAKDOWN_LABELS: dict[str, str] = {
    "bev": "充电电费",
    "phev": "油电补能",
    "ice": "燃油费用",
}


from lifehub.core.car_garage_defaults import (  # noqa: E402,F401
    default_car_garage_entries,
    default_car_garage_profile,
)


def _to_float(value: Any, default: float = 0.0) -> float:
    if value is None or isinstance(value, bool):
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _to_optional_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool) or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _parse_iso_date(value: Any) -> date | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if len(text) < 10:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def summarize_car_garage(
    profile: dict[str, Any],
    entries: Sequence[dict[str, Any]],
    *,
    today: date | None = None,
) -> dict[str, Any]:
    """汇总用车手账的年度/月度养车成本（TCO）、配件预算及避坑/清单/提醒进度（纯函数）。"""
    p = (
        profile["payload"]
        if isinstance(profile.get("payload"), dict)
        and "power_kind" not in profile
        and "annual_km" not in profile
        else profile
    )
    ref_date = today or date.today()

    power_kind = str(p.get("power_kind") or "bev").strip().lower()
    annual_km = max(0.0, _to_float(p.get("annual_km"), 0.0))
    energy_per_100km = max(0.0, _to_float(p.get("energy_per_100km"), 0.0))
    home_charge_ratio = min(1.0, max(0.0, _to_float(p.get("home_charge_ratio"), 0.0)))
    home_elec_price = max(0.0, _to_float(p.get("home_elec_price_yuan"), 0.0))
    public_elec_price = max(0.0, _to_float(p.get("public_elec_price_yuan"), 0.0))
    fuel_price = max(0.0, _to_float(p.get("fuel_price_yuan"), 0.0))
    phev_ev_ratio = min(1.0, max(0.0, _to_float(p.get("phev_ev_ratio"), 0.0)))
    phev_fuel_per_100km = max(0.0, _to_float(p.get("phev_fuel_per_100km"), 0.0))

    weighted_elec_price = home_charge_ratio * home_elec_price + (1.0 - home_charge_ratio) * public_elec_price
    if power_kind == "ice":
        raw_annual_energy = (annual_km / 100.0) * energy_per_100km * fuel_price
    elif power_kind == "phev":
        ev_km = annual_km * phev_ev_ratio
        fuel_km = annual_km * (1.0 - phev_ev_ratio)
        raw_annual_energy = (
            (ev_km / 100.0) * energy_per_100km * weighted_elec_price
            + (fuel_km / 100.0) * phev_fuel_per_100km * fuel_price
        )
    else:
        kwh = (annual_km / 100.0) * energy_per_100km
        raw_annual_energy = kwh * weighted_elec_price

    annual_energy_yuan = round_fen(raw_annual_energy)
    annual_insurance_yuan = round_fen(max(0.0, _to_float(p.get("annual_insurance_yuan"), 0.0)))
    monthly_parking_yuan = max(0.0, _to_float(p.get("monthly_parking_yuan"), 0.0))
    annual_parking_yuan = round_fen(monthly_parking_yuan * 12.0)
    annual_maintenance_yuan = round_fen(max(0.0, _to_float(p.get("annual_maintenance_yuan"), 0.0)))
    annual_toll_wash_yuan = round_fen(max(0.0, _to_float(p.get("annual_toll_wash_yuan"), 0.0)))

    annual_total_yuan = round_fen(
        annual_energy_yuan
        + annual_insurance_yuan
        + annual_parking_yuan
        + annual_maintenance_yuan
        + annual_toll_wash_yuan
    )
    monthly_avg_yuan = round_fen(annual_total_yuan / 12.0)
    cost_per_km_yuan = round_fen(annual_total_yuan / annual_km) if annual_km > 0 else 0.0
    energy_cost_per_km_yuan = round_fen(annual_energy_yuan / annual_km) if annual_km > 0 else 0.0

    decision_upkeep_baseline_yuan = round_fen(max(0.0, _to_float(p.get("decision_upkeep_baseline_yuan"), 0.0)))
    vs_decision_diff_yuan = round_fen(monthly_avg_yuan - decision_upkeep_baseline_yuan)

    energy_label = _ENERGY_BREAKDOWN_LABELS.get(power_kind, "充电电费")
    breakdown_rows = [
        ("energy", energy_label, annual_energy_yuan),
        ("insurance", "车险费用", annual_insurance_yuan),
        ("parking", "停车费用", annual_parking_yuan),
        ("maintenance", "保养维修", annual_maintenance_yuan),
        ("toll_wash", "过路洗车", annual_toll_wash_yuan),
    ]
    cost_breakdown = [
        {
            "key": key,
            "label": label,
            "annual_yuan": amt,
            "monthly_yuan": round_fen(amt / 12.0),
            "ratio": round(amt / annual_total_yuan, 4) if annual_total_yuan > 0 else 0.0,
        }
        for key, label, amt in breakdown_rows
    ]

    acc_essential = 0.0
    acc_recommended = 0.0
    acc_total = 0.0
    acc_count = 0
    acc_bought_count = 0

    pitfall_total = 0
    pitfall_redline_count = 0
    pitfall_checked_count = 0

    stage_total = 0
    stage_done_count = 0
    checklist_total = 0
    checklist_checked_count = 0

    schedule_total = 0
    upcoming_schedule_count = 0

    for entry in entries:
        if not isinstance(entry, dict):
            continue
        kind = entry.get("kind")
        payload = entry.get("payload")
        if not isinstance(payload, dict):
            payload = {}

        if kind == "accessory":
            acc_count += 1
            actual = _to_optional_float(payload.get("actual_yuan"))
            budget = max(0.0, _to_float(payload.get("budget_yuan"), 0.0))
            eff_cost = max(0.0, actual) if actual is not None else budget
            priority = payload.get("priority")
            acc_total += eff_cost
            if priority == "essential":
                acc_essential += eff_cost
                acc_recommended += eff_cost
            elif priority == "recommended":
                acc_recommended += eff_cost
            if payload.get("status") in ("bought", "installed"):
                acc_bought_count += 1

        elif kind == "pitfall":
            pitfall_total += 1
            if payload.get("severity") == "redline":
                pitfall_redline_count += 1
            if bool(payload.get("checked")):
                pitfall_checked_count += 1

        elif kind == "checklist":
            stage_total += 1
            if payload.get("status") == "done":
                stage_done_count += 1
            items = payload.get("checklist")
            if isinstance(items, list):
                for item in items:
                    if not isinstance(item, dict):
                        continue
                    checklist_total += 1
                    if bool(item.get("checked")):
                        checklist_checked_count += 1

        elif kind == "schedule":
            schedule_total += 1
            status = payload.get("status")
            if status == "done":
                continue
            if status == "upcoming":
                upcoming_schedule_count += 1
            else:
                due = _parse_iso_date(payload.get("next_due_date"))
                if due is not None and (due - ref_date).days <= 60:
                    upcoming_schedule_count += 1

    return {
        "annual_energy_yuan": annual_energy_yuan,
        "annual_insurance_yuan": annual_insurance_yuan,
        "annual_parking_yuan": annual_parking_yuan,
        "annual_maintenance_yuan": annual_maintenance_yuan,
        "annual_toll_wash_yuan": annual_toll_wash_yuan,
        "annual_total_yuan": annual_total_yuan,
        "monthly_avg_yuan": monthly_avg_yuan,
        "cost_per_km_yuan": cost_per_km_yuan,
        "energy_cost_per_km_yuan": energy_cost_per_km_yuan,
        "decision_upkeep_baseline_yuan": decision_upkeep_baseline_yuan,
        "vs_decision_diff_yuan": vs_decision_diff_yuan,
        "cost_breakdown": cost_breakdown,
        "accessories_essential_yuan": round_fen(acc_essential),
        "accessories_recommended_yuan": round_fen(acc_recommended),
        "accessories_total_yuan": round_fen(acc_total),
        "accessories_count": acc_count,
        "accessories_bought_count": acc_bought_count,
        "pitfall_total": pitfall_total,
        "pitfall_redline_count": pitfall_redline_count,
        "pitfall_checked_count": pitfall_checked_count,
        "stage_total": stage_total,
        "stage_done_count": stage_done_count,
        "checklist_total": checklist_total,
        "checklist_checked_count": checklist_checked_count,
        "schedule_total": schedule_total,
        "upcoming_schedule_count": upcoming_schedule_count,
    }
