# -*- coding: utf-8 -*-
"""装修全案：纯函数预算测算、预留对标与毛坯刚需新房默认模板。金额单位一律为元。"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Literal

from lifehub.core.finance import round_yuan

RenovationTier = Literal["minimal", "standard", "full"]
RenovationMode = Literal["planning", "active"]
PitfallSeverity = Literal["redline", "important", "tip"]
WishlistCategory = Literal[
    "hard_fit",
    "material",
    "appliance",
    "furniture",
    "soft_decor",
    "other",
]
WishlistRoom = Literal[
    "whole",
    "living",
    "kitchen",
    "bathroom",
    "master_bed",
    "second_bed",
    "balcony",
    "entry",
]
WishlistPriority = Literal["minimal", "standard", "optional"]
WishlistStatus = Literal["planning", "comparing", "ordered", "delivered", "accepted"]
FundingSource = Literal["self", "family", "shared"]
StageStatus = Literal["pending", "in_progress", "done"]
RenovationNoteKind = Literal["style", "dimension", "vendor", "reference"]
RenovationEntryKind = Literal["pitfall", "wishlist", "stage", "note"]

RENOVATION_TIER_LABELS: dict[str, str] = {
    "minimal": "极简入住",
    "standard": "正常简装",
    "full": "全量愿景",
}

RENOVATION_MODE_LABELS: dict[str, str] = {
    "planning": "筹备规划中",
    "active": "施工执行中",
}

PITFALL_SEVERITY_LABELS: dict[str, str] = {
    "redline": "硬性红线",
    "important": "重点关注",
    "tip": "实用建议",
}

WISHLIST_CATEGORY_LABELS: dict[str, str] = {
    "hard_fit": "基础硬装",
    "material": "主材与定制",
    "appliance": "大家电",
    "furniture": "家具",
    "soft_decor": "软装与小件",
    "other": "设计/杂费/备用",
}

WISHLIST_ROOM_LABELS: dict[str, str] = {
    "whole": "全屋通用",
    "living": "客餐厅",
    "kitchen": "厨房",
    "bathroom": "卫生间",
    "master_bed": "主卧",
    "second_bed": "次卧/书房",
    "balcony": "阳台",
    "entry": "玄关",
}

WISHLIST_PRIORITY_LABELS: dict[str, str] = {
    "minimal": "极简必做/必买",
    "standard": "简装完善",
    "optional": "入住后补",
}

WISHLIST_STATUS_LABELS: dict[str, str] = {
    "planning": "规划中",
    "comparing": "比价中",
    "ordered": "已下单",
    "delivered": "已到货",
    "accepted": "已验收",
}

FUNDING_SOURCE_LABELS: dict[str, str] = {
    "self": "自筹",
    "family": "家人支持",
    "shared": "共同分摊",
}

STAGE_STATUS_LABELS: dict[str, str] = {
    "pending": "未开始",
    "in_progress": "进行中",
    "done": "已完成",
}

RENOVATION_NOTE_KIND_LABELS: dict[str, str] = {
    "style": "风格灵感",
    "dimension": "尺寸规范",
    "vendor": "商家与工艺",
    "reference": "参考资料",
}

HARD_FIT_CATEGORIES: frozenset[str] = frozenset({"hard_fit", "material", "other"})
FURNITURE_CATEGORIES: frozenset[str] = frozenset({"appliance", "furniture", "soft_decor"})

TIER_PRIORITIES: dict[str, frozenset[str]] = {
    "minimal": frozenset({"minimal"}),
    "standard": frozenset({"minimal", "standard"}),
    "full": frozenset({"minimal", "standard", "optional"}),
}


from lifehub.core.renovation_defaults import (  # noqa: E402,F401
    default_renovation_entries,
    default_renovation_profile,
)


def summarize_renovation(
    profile: dict[str, Any],
    entries: Sequence[dict[str, Any]],
    *,
    house_reserved_renovation_yuan: float | None = None,
    house_reserved_furniture_yuan: float | None = None,
    house_scenario_id: str | None = None,
    house_scenario_name: str | None = None,
) -> dict[str, Any]:
    """汇总装修全案预算、分档对比、购房预留差额、避坑进度与施工阶段进度（纯函数）。

    差额口径（house_ref）：
    - diff_renovation_yuan = active_hard_yuan - reserved_renovation_yuan
    - diff_furniture_yuan = active_furniture_yuan - reserved_furniture_yuan
    - diff_total_yuan = active_subtotal_yuan - reserved_total_yuan
    （正数表示当前档位预算超出购房方案预留，负数表示低于预留有结余。）
    """
    raw_tier = str(profile.get("active_tier") or "standard")
    active_tier: RenovationTier = raw_tier if raw_tier in TIER_PRIORITIES else "standard"  # type: ignore[assignment]
    active_priorities = TIER_PRIORITIES[active_tier]

    gross_area_sqm = max(0.0, float(profile.get("gross_area_sqm") or 0.0))
    reserve_ratio = max(0.0, float(profile.get("reserve_ratio", 0.10) or 0.0))
    profile_family_support = max(0.0, float(profile.get("family_support_yuan") or 0.0))

    minimal_raw = 0.0
    standard_raw = 0.0
    full_raw = 0.0
    active_hard_raw = 0.0
    active_furniture_raw = 0.0
    item_family_raw = 0.0

    cat_totals: dict[str, float] = {}
    cat_counts: dict[str, int] = {}
    room_totals: dict[str, float] = {}
    room_counts: dict[str, int] = {}

    pitfall_total = 0
    pitfall_redline_count = 0
    pitfall_checked_count = 0

    stage_total = 0
    stage_done_count = 0
    checklist_total = 0
    checklist_checked_count = 0
    total_est_days = 0

    wishlist_count = 0
    note_count = 0

    for entry in entries:
        kind = entry.get("kind")
        payload = entry.get("payload") or {}

        if kind == "wishlist":
            wishlist_count += 1
            budget = max(0.0, float(payload.get("budget_yuan") or 0.0))
            priority = str(payload.get("priority") or "standard")
            category = str(payload.get("category") or "other")
            room = str(payload.get("room") or "whole")
            funding_source = str(payload.get("funding_source") or "self")

            full_raw += budget
            if priority == "minimal":
                minimal_raw += budget
                standard_raw += budget
            elif priority == "standard":
                standard_raw += budget

            if priority in active_priorities:
                if category in FURNITURE_CATEGORIES:
                    active_furniture_raw += budget
                else:
                    active_hard_raw += budget

                if funding_source == "family":
                    item_family_raw += budget

                cat_totals[category] = cat_totals.get(category, 0.0) + budget
                cat_counts[category] = cat_counts.get(category, 0) + 1
                room_totals[room] = room_totals.get(room, 0.0) + budget
                room_counts[room] = room_counts.get(room, 0) + 1

        elif kind == "pitfall":
            pitfall_total += 1
            if payload.get("severity") == "redline":
                pitfall_redline_count += 1
            if bool(payload.get("checked")):
                pitfall_checked_count += 1

        elif kind == "stage":
            stage_total += 1
            if payload.get("status") == "done":
                stage_done_count += 1
            total_est_days += max(0, int(payload.get("est_days") or 0))
            checklist = payload.get("checklist") or []
            for check_item in checklist:
                checklist_total += 1
                if bool(check_item.get("checked")):
                    checklist_checked_count += 1

        elif kind == "note":
            note_count += 1

    minimal_total_yuan = float(round_yuan(minimal_raw))
    standard_total_yuan = float(round_yuan(standard_raw))
    full_total_yuan = float(round_yuan(full_raw))

    active_subtotal_map = {
        "minimal": minimal_total_yuan,
        "standard": standard_total_yuan,
        "full": full_total_yuan,
    }
    active_subtotal_yuan = active_subtotal_map[active_tier]
    reserve_yuan = float(round_yuan(active_subtotal_yuan * reserve_ratio))
    active_total_yuan = float(round_yuan(active_subtotal_yuan + reserve_yuan))
    active_hard_yuan = float(round_yuan(active_hard_raw))
    active_furniture_yuan = float(round_yuan(active_furniture_raw))

    unit_price_yuan_per_sqm = (
        float(round_yuan(active_total_yuan / gross_area_sqm))
        if gross_area_sqm > 0
        else 0.0
    )

    family_support_yuan = float(round_yuan(max(profile_family_support, item_family_raw)))
    self_pay_yuan = float(round_yuan(max(0.0, active_total_yuan - family_support_yuan)))

    house_ref: dict[str, Any] | None = None
    if house_reserved_renovation_yuan is not None or house_reserved_furniture_yuan is not None:
        reserved_renovation = float(round_yuan(house_reserved_renovation_yuan or 0.0))
        reserved_furniture = float(round_yuan(house_reserved_furniture_yuan or 0.0))
        reserved_total = float(round_yuan(reserved_renovation + reserved_furniture))
        house_ref = {
            "scenario_id": house_scenario_id or "",
            "scenario_name": house_scenario_name or "",
            "reserved_renovation_yuan": reserved_renovation,
            "reserved_furniture_yuan": reserved_furniture,
            "reserved_total_yuan": reserved_total,
            "diff_renovation_yuan": float(round_yuan(active_hard_yuan - reserved_renovation)),
            "diff_furniture_yuan": float(round_yuan(active_furniture_yuan - reserved_furniture)),
            "diff_total_yuan": float(round_yuan(active_subtotal_yuan - reserved_total)),
        }

    cat_order = {key: idx for idx, key in enumerate(WISHLIST_CATEGORY_LABELS)}
    by_category = [
        {
            "key": key,
            "label": WISHLIST_CATEGORY_LABELS.get(key, key),
            "budget_yuan": float(round_yuan(cat_totals[key])),
            "count": cat_counts[key],
        }
        for key in sorted(
            cat_counts,
            key=lambda k: (-cat_totals[k], cat_order.get(k, 999), k),
        )
    ]

    room_order = {key: idx for idx, key in enumerate(WISHLIST_ROOM_LABELS)}
    by_room = [
        {
            "key": key,
            "label": WISHLIST_ROOM_LABELS.get(key, key),
            "budget_yuan": float(round_yuan(room_totals[key])),
            "count": room_counts[key],
        }
        for key in sorted(
            room_counts,
            key=lambda k: (-room_totals[k], room_order.get(k, 999), k),
        )
    ]

    return {
        "active_tier": active_tier,
        "gross_area_sqm": gross_area_sqm,
        "minimal_total_yuan": minimal_total_yuan,
        "standard_total_yuan": standard_total_yuan,
        "full_total_yuan": full_total_yuan,
        "active_subtotal_yuan": active_subtotal_yuan,
        "reserve_yuan": reserve_yuan,
        "active_total_yuan": active_total_yuan,
        "active_hard_yuan": active_hard_yuan,
        "active_furniture_yuan": active_furniture_yuan,
        "unit_price_yuan_per_sqm": unit_price_yuan_per_sqm,
        "family_support_yuan": family_support_yuan,
        "self_pay_yuan": self_pay_yuan,
        "house_ref": house_ref,
        "by_category": by_category,
        "by_room": by_room,
        "pitfall_total": pitfall_total,
        "pitfall_redline_count": pitfall_redline_count,
        "pitfall_checked_count": pitfall_checked_count,
        "stage_total": stage_total,
        "stage_done_count": stage_done_count,
        "checklist_total": checklist_total,
        "checklist_checked_count": checklist_checked_count,
        "total_est_days": total_est_days,
        "wishlist_count": wishlist_count,
        "note_count": note_count,
    }
