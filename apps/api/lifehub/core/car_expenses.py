# -*- coding: utf-8 -*-
"""现用车手账：从收支账本自动识别并汇总当前车辆实际支出。纯函数，不读数据库。金额单位一律为元。"""
from __future__ import annotations

import copy
import hashlib
import re
from collections.abc import Sequence
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Literal

import yaml

from lifehub.core.finance import round_fen

CarExpenseCategory = Literal[
    "fuel",
    "charging",
    "wash",
    "maintenance",
    "repair",
    "parking",
    "insurance",
    "toll",
    "tax_inspection",
    "violation_rescue",
    "supplies",
    "other",
]
CarExpenseRange = Literal["all", "12m", "ytd", "year"]
CarExpenseGroup = Literal["energy", "care", "fixed", "trip", "other"]
CarExpenseMatchSource = Literal["override", "auto_category", "auto_keyword"]
CarExpenseConfidence = Literal["high", "review"]
CarExpenseOverrideAction = Literal["include", "exclude"]

CAR_EXPENSE_CATEGORIES: tuple[dict[str, Any], ...] = (
    {"key": "fuel", "label": "加油", "group": "energy", "hint": "汽油、柴油、加油站消费", "suggested_extra": False},
    {"key": "charging", "label": "充电", "group": "energy", "hint": "纯电/插混公共快慢充、家充桩电费、充电卡", "suggested_extra": True},
    {"key": "wash", "label": "洗车美容", "group": "care", "hint": "普洗/精洗、打蜡镀晶、内饰清洁、车衣贴膜", "suggested_extra": False},
    {"key": "maintenance", "label": "保养", "group": "care", "hint": "常规小保/大保、机油机滤、空调滤芯、刹车油、四轮定位", "suggested_extra": False},
    {"key": "repair", "label": "维修", "group": "care", "hint": "汽修、故障维修、钣金喷漆、补胎换胎、蓄电池、事故自费", "suggested_extra": False},
    {"key": "parking", "label": "停车", "group": "fixed", "hint": "临时停车、商场/景区停车、月租/年费车位、车位管理费", "suggested_extra": False},
    {"key": "insurance", "label": "保险", "group": "fixed", "hint": "交强险、商业车险、三者险、车损险、驾意险、随保车船税", "suggested_extra": False},
    {"key": "toll", "label": "高速过路", "group": "trip", "hint": "高速通行费、ETC 扣费、过桥费、跨海轮渡费", "suggested_extra": True},
    {"key": "tax_inspection", "label": "年检税费", "group": "fixed", "hint": "上线年检/尾气检测、独立缴纳的车船税、补换牌证/过户费", "suggested_extra": True},
    {"key": "violation_rescue", "label": "违章/代驾/救援", "group": "trip", "hint": "交通违章罚款、酒后/送修代驾、拖车搭电道路救援", "suggested_extra": True},
    {"key": "supplies", "label": "用品配件", "group": "care", "hint": "玻璃水、雨刮、记录仪、脚垫、座套、车充支架、应急工具", "suggested_extra": True},
    {"key": "other", "label": "其他养车", "group": "other", "hint": "未细分的爱车养车支出、借车/拼车油费补贴等", "suggested_extra": False},
)

CAR_EXPENSE_CATEGORY_MAP: dict[str, dict[str, Any]] = {
    item["key"]: item for item in CAR_EXPENSE_CATEGORIES
}
CAR_EXPENSE_CATEGORY_LABELS: dict[str, str] = {
    item["key"]: str(item["label"]) for item in CAR_EXPENSE_CATEGORIES
}
CAR_EXPENSE_CATEGORY_ORDER: dict[str, int] = {
    item["key"]: idx for idx, item in enumerate(CAR_EXPENSE_CATEGORIES)
}
VALID_CAR_EXPENSE_CATEGORIES: frozenset[str] = frozenset(CAR_EXPENSE_CATEGORY_MAP.keys())

_DATA_OVERRIDE_RELPATH = "买车/数据/现用车手账.yaml"

# 类目名直连映射（按顺序匹配子串，优先级从具体到宽泛）
_DIRECT_CATEGORY_RULES: tuple[tuple[tuple[str, ...], CarExpenseCategory], ...] = (
    (("加油", "油费", "燃油"), "fuel"),
    (("汽车充电", "新能源充电", "充电桩"), "charging"),
    (("洗车", "汽车美容", "车辆美容"), "wash"),
    (("汽车保养", "车辆保养", "常规保养"), "maintenance"),
    (("汽修", "汽车维修", "车辆维修"), "repair"),
    (("停车", "车位"), "parking"),
    (("车险", "汽车保险", "机动车保险"), "insurance"),
    (("高速", "过路", "过桥"), "toll"),
    (("年检", "审车", "车船税"), "tax_inspection"),
    (("违章", "代驾", "道路救援"), "violation_rescue"),
    (("车载用品", "汽车用品", "汽车配件"), "supplies"),
)

# 宽泛养车类目：先尝试按文本细分，未细分则落入 other 并提示复核
_GENERIC_CAR_CATEGORY_TERMS: tuple[str, ...] = (
    "爱车养车",
    "养车",
    "用车",
    "汽车服务",
    "车辆支出",
    "汽车费用",
)

# 正文关键词规则（按顺序匹配，确保具体词如“车载充电器”“交强险+车船税”“停车费”优先命中）
_KEYWORD_RULES: tuple[tuple[CarExpenseCategory, tuple[str, ...]], ...] = (
    (
        "parking",
        (
            "停车场",
            "停车费",
            "停车缴费",
            "临时停车",
            "临停",
            "月租车位",
            "车位费",
            "车位年费",
            "车位管理费",
            "地库停车",
            "地面停车",
            "道闸停车",
            "etcp",
            "捷停车",
            "蜜蜂停车",
            "小强停车",
            "停简单",
        ),
    ),
    (
        "insurance",
        (
            "车险",
            "汽车保险",
            "机动车保险",
            "交强险",
            "商业车险",
            "车损险",
            "三者险",
            "第三者责任险",
            "医保外用药",
            "机动车统筹",
            "人保车险",
            "平安车险",
            "太保车险",
            "大地车险",
            "阳光车险",
            "国寿财车险",
        ),
    ),
    (
        "supplies",
        (
            "玻璃水",
            "雨刮",
            "雨刷",
            "行车记录仪",
            "汽车脚垫",
            "全包围脚垫",
            "后备箱垫",
            "汽车座套",
            "车载充电器",
            "车载快充",
            "车充头",
            "点烟器充电",
            "车载支架",
            "车载吸尘器",
            "车载香薰",
            "车载香水",
            "车载充气泵",
            "搭电宝",
            "应急启动电源",
            "汽车遮阳挡",
            "汽车防晒",
            "划痕蜡",
            "补漆笔",
            "汽车灭火器",
            "三角警示牌",
            "车载垃圾桶",
            "汽车头枕",
            "汽车腰靠",
            "汽车钥匙壳",
            "汽车钥匙套",
            "轮毂刷",
            "洗车泥",
            "洗车液",
            "洗车毛巾",
            "汽车蜡",
            "防雾剂",
            "除胶剂",
            "胎压监测",
            "汽车用品",
            "汽车配件",
            "车用",
            "车载",
        ),
    ),
    (
        "fuel",
        (
            "加油站",
            "石油加油",
            "油站",
            "加油费",
            "汽油",
            "柴油",
            "92#",
            "95#",
            "98#",
            "中石化",
            "中石油",
            "中海油",
            "中油bp",
            "壳牌",
            "道达尔",
        ),
    ),
    (
        "charging",
        (
            "充电站",
            "快充站",
            "慢充站",
            "超充",
            "特来电",
            "星星充电",
            "云快充",
            "小桔充电",
            "国家电网充电",
            "e充电",
            "蔚来换电",
            "蔚来超充",
            "小鹏超充",
            "理想超充",
            "特斯拉超充",
            "极氪能源",
            "充电桩",
            "汽车充电",
            "新能源充电",
            "充电卡",
        ),
    ),
    (
        "wash",
        (
            "洗车",
            "精洗",
            "普洗",
            "自助洗车",
            "打蜡",
            "镀晶",
            "镀膜",
            "隐形车衣",
            "车衣",
            "改色膜",
            "太阳膜",
            "汽车贴膜",
            "汽车美容",
            "内饰清洁",
            "内饰精洗",
            "发动机舱清洗",
            "驿公里",
            "车爵仕",
        ),
    ),
    (
        "repair",
        (
            "汽修",
            "汽车维修",
            "车辆维修",
            "修车",
            "钣金",
            "喷漆",
            "补漆",
            "补胎",
            "换胎",
            "汽车轮胎",
            "汽车电瓶",
            "蓄电池",
            "刹车片",
            "刹车盘",
            "减震器",
            "离合器",
            "正时皮带",
            "汽车玻璃",
            "前挡风玻璃",
            "车辆定损",
            "事故维修",
        ),
    ),
    (
        "maintenance",
        (
            "汽车保养",
            "车辆保养",
            "常规保养",
            "小保养",
            "大保养",
            "首保",
            "机油",
            "机滤",
            "空滤",
            "空调滤芯",
            "空气滤芯",
            "汽滤",
            "火花塞",
            "刹车油",
            "变速箱油",
            "冷却液",
            "防冻液",
            "减速器油",
            "四轮定位",
            "动平衡",
            "轮胎换位",
            "三电检测",
            "途虎养车",
            "京东养车",
            "天猫养车",
        ),
    ),
    (
        "toll",
        (
            "高速费",
            "高速通行",
            "高速收费",
            "高速etc",
            "etc扣费",
            "etc通行",
            "办理etc",
            "过路费",
            "过桥费",
            "轮渡费",
            "粤通卡",
            "速通卡",
            "沪通卡",
            "苏通卡",
        ),
    ),
    (
        "tax_inspection",
        (
            "年检",
            "年审",
            "车辆检测",
            "尾气检测",
            "机动车检测",
            "环保检测",
            "上线检车",
            "车船税",
            "补办行驶证",
            "换领号牌",
            "车管所",
            "车辆过户",
            "上牌费",
            "临牌",
        ),
    ),
    (
        "violation_rescue",
        (
            "违章",
            "交通违法",
            "罚单",
            "交警罚款",
            "代驾",
            "滴滴代驾",
            "e代驾",
            "拖车",
            "搭电",
            "道路救援",
            "困境救援",
        ),
    ),
)

# 仅在宽泛“爱车养车”类目上下文中启用的短关键词，避免跨类目误伤
_GENERIC_CAR_CONTEXT_KEYWORDS: tuple[tuple[CarExpenseCategory, tuple[str, ...]], ...] = (
    ("wash", ("美容", "清洗", "清洁", "贴膜", "抛光")),
    ("maintenance", ("保养", "滤芯", "定位", "换油")),
    ("repair", ("维修", "修理", "更换", "轮胎", "电瓶", "凹陷")),
    ("fuel", ("加油", "油费", "石油", "能源")),
    ("charging", ("充电", "电费")),
    ("parking", ("停车", "车位")),
    ("insurance", ("保险", "保单", "交强", "三者")),
    ("toll", ("高速", "过路", "过桥")),
    ("tax_inspection", ("检车", "过户", "上牌", "办证")),
    ("violation_rescue", ("罚款", "救援", "搭电", "代驾", "拖车")),
    ("supplies", ("脚垫", "座套", "记录仪", "配件", "用品")),
)

# 明确不属于现用车养车的常见干扰项
_EXCLUDE_TRANSIT_TERMS: tuple[str, ...] = (
    "打车",
    "网约车",
    "滴滴快车",
    "滴滴专车",
    "滴滴出行",
    "高德打车",
    "花小猪",
    "t3出行",
    "曹操出行",
    "享道出行",
    "神州专车",
    "顺风车",
    "公交",
    "地铁",
    "高铁",
    "动车组",
    "动车票",
    "火车票",
    "12306",
    "机票",
    "货拉拉",
    "快狗打车",
    "搬家",
    "共享单车",
    "哈啰单车",
    "青桔",
    "美团单车",
)

_EXCLUDE_NON_CAR_INSURANCE: tuple[str, ...] = (
    "医疗险",
    "重疾险",
    "意外险",
    "健康险",
    "寿险",
    "年金险",
    "运费险",
    "退货险",
    "碎屏险",
    "延保",
    "宠物险",
    "旅行险",
    "航空险",
)

_EXCLUDE_NON_CAR_CHARGING: tuple[str, ...] = (
    "充电宝",
    "充电头",
    "数据线",
    "快充线",
    "共享充电",
    "街电",
    "怪兽充电",
    "来电科技",
    "小电科技",
    "美团充电",
    "宿舍电费",
    "住宅电费",
    "家庭电费",
    "物业电费",
    "电费(宿舍)",
    "电动车充电",
    "电瓶车充电",
    "两轮充电",
)

_EXCLUDE_NON_CAR_CARE: tuple[str, ...] = (
    "洗牙",
    "洁牙",
    "洗衣",
    "干洗",
    "洗鞋",
    "洗头",
    "洗发",
    "护肤",
    "皮肤保养",
    "空调清洗",
    "油烟机清洗",
    "家电清洗",
    "手机维修",
    "电脑维修",
    "家电维修",
    "屏幕维修",
    "水管维修",
    "眼镜护理",
)

_UPPER_ETC_RE = re.compile(r"(?<![A-Za-z])ETC(?![A-Za-z])")
_CAR_PARKING_OVERRIDE_TERMS = ("停车场", "停车费", "车位费", "车位年费")


def make_override_id(content_key: str) -> str:
    """根据稳定 content_key 生成确定性的覆盖条目 ID（幂等）。"""
    digest = hashlib.sha1(content_key.encode("utf-8")).hexdigest()[:12]
    return f"tx_ovr-{digest}"


def _strip_comments(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: _strip_comments(v) for k, v in obj.items() if k != "_comment"}
    if isinstance(obj, list):
        return [_strip_comments(v) for v in obj]
    return obj


def default_car_expense_config(data_root: Path | None = None) -> dict[str, Any]:
    """返回现用车手账默认配置（支持私有数据仓 买车/数据/现用车手账.yaml 覆写）。"""
    base: dict[str, Any] = {
        "vehicle_name": "当前现用车",
        "plate_label": "",
        "power_kind": "ice",
        "start_date": "",
        "odometer_start_km": None,
        "odometer_current_km": None,
        "monthly_budget_yuan": 0.0,
        "include_categories": [],
        "exclude_keywords": [],
        "custom_rules": [],
    }
    if data_root is not None:
        override_path = Path(data_root) / _DATA_OVERRIDE_RELPATH
        if override_path.is_file():
            try:
                raw = yaml.safe_load(override_path.read_text(encoding="utf-8"))
                cleaned = _strip_comments(raw)
                if isinstance(cleaned, dict):
                    cfg = cleaned.get("config") if isinstance(cleaned.get("config"), dict) else cleaned
                    for key in base:
                        if key in cfg and cfg[key] is not None:
                            base[key] = copy.deepcopy(cfg[key])
            except Exception:
                # 私有覆写异常时回退默认配置，避免拖垮页面
                pass
    return base


def _to_float(value: Any, default: float = 0.0) -> float:
    if value is None or isinstance(value, bool):
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _to_optional_int(value: Any) -> int | None:
    if value is None or isinstance(value, bool) or value == "":
        return None
    try:
        return int(value)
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


def _clean_terms(raw: Any) -> list[str]:
    if not isinstance(raw, list):
        return []
    out: list[str] = []
    seen: set[str] = set()
    for item in raw:
        t = str(item or "").strip()
        low = t.lower()
        if t and low not in seen:
            seen.add(low)
            out.append(t)
    return out


def _clean_custom_rules(raw: Any) -> list[dict[str, str]]:
    if not isinstance(raw, list):
        return []
    out: list[dict[str, str]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        kw = str(item.get("keyword") or "").strip()
        cat = str(item.get("category") or "").strip()
        if kw and cat in VALID_CAR_EXPENSE_CATEGORIES:
            out.append({"keyword": kw, "category": cat})
    return out


def _first_keyword_hit(text_low: str, rules: tuple[tuple[CarExpenseCategory, tuple[str, ...]], ...]) -> tuple[CarExpenseCategory, str] | None:
    for cat, words in rules:
        for word in words:
            if word.lower() in text_low:
                return cat, word
    return None


def classify_car_expense_tx(
    tx: dict[str, Any],
    *,
    config: dict[str, Any] | None = None,
    override: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """判断单笔支出流水是否属于现用车支出并归入 12 个子分类之一。

    返回字典 ``{category, match_source, confidence, match_reason, override_id, override_note}``，
    或 ``None``（不纳入）。若被人工排除，则返回 ``{excluded: True, ...}`` 供汇总端收集。
    """
    content_key = str(tx.get("content_key") or "")
    if override is not None:
        action = str(override.get("action") or "include")
        ovr_note = str(override.get("note") or "")
        ovr_id = str(override.get("id") or (make_override_id(content_key) if content_key else ""))
        if action == "exclude":
            return {
                "excluded": True,
                "category": None,
                "match_source": "override",
                "confidence": "high",
                "match_reason": ovr_note or "已手动排除",
                "override_id": ovr_id,
                "override_note": ovr_note,
            }
        ovr_cat = str(override.get("category") or "other")
        if ovr_cat not in VALID_CAR_EXPENSE_CATEGORIES:
            ovr_cat = "other"
        return {
            "excluded": False,
            "category": ovr_cat,
            "match_source": "override",
            "confidence": "high",
            "match_reason": ovr_note or "已人工归类",
            "override_id": ovr_id,
            "override_note": ovr_note,
        }

    cfg = config or {}
    ledger_cat = str(tx.get("ledger_category") or "").strip()
    counterparty = str(tx.get("counterparty") or "").strip()
    item = str(tx.get("item") or "").strip()
    summary = str(tx.get("summary") or "").strip()
    body_text = " ".join(part for part in (counterparty, item, summary) if part)
    full_text = f"{ledger_cat} {body_text}".strip()
    body_low = body_text.lower()
    full_low = full_text.lower()
    cat_low = ledger_cat.lower()

    # 1. 用户自定义排除词
    for exc_kw in _clean_terms(cfg.get("exclude_keywords")):
        if exc_kw.lower() in full_low:
            return None

    # 2. 用户自定义关键词规则（优先级高于内置排除与内置规则）
    for rule in _clean_custom_rules(cfg.get("custom_rules")):
        kw = rule["keyword"]
        if kw.lower() in full_low:
            return {
                "excluded": False,
                "category": rule["category"],
                "match_source": "auto_keyword",
                "confidence": "high",
                "match_reason": f"自定义规则：{kw}",
                "override_id": None,
                "override_note": "",
            }

    include_cats = {c.lower() for c in _clean_terms(cfg.get("include_categories"))}
    is_user_included_cat = bool(cat_low and cat_low in include_cats)

    # 3. 明确直连的类目（如“加油”“停车费(...)”“洗车”“车险”）
    for cat_terms, mapped_cat in _DIRECT_CATEGORY_RULES:
        if any(term.lower() in cat_low for term in cat_terms):
            # 防护：如用户某类目含“停车”但备注是“打车/网约车”且不含停车场词，交由下一步排除
            if mapped_cat == "parking" and any(w in body_low for w in ("打车", "网约车", "滴滴", "高德打车")) and not any(
                p in body_low for p in _CAR_PARKING_OVERRIDE_TERMS
            ):
                return None
            return {
                "excluded": False,
                "category": mapped_cat,
                "match_source": "auto_category",
                "confidence": "high",
                "match_reason": f"类目命中：{ledger_cat}",
                "override_id": None,
                "override_note": "",
            }

    # 4. 宽泛养车类目或用户指定纳入类目：优先按正文细分，无法细分则标为待复核 other
    is_generic_car_cat = is_user_included_cat or any(term in cat_low for term in _GENERIC_CAR_CATEGORY_TERMS)
    if is_generic_car_cat:
        hit = _first_keyword_hit(body_low, _KEYWORD_RULES)
        if hit is None:
            hit = _first_keyword_hit(body_low, _GENERIC_CAR_CONTEXT_KEYWORDS)
        if hit is not None:
            return {
                "excluded": False,
                "category": hit[0],
                "match_source": "auto_category",
                "confidence": "high",
                "match_reason": f"类目「{ledger_cat}」+ 关键词「{hit[1]}」",
                "override_id": None,
                "override_note": "",
            }
        return {
            "excluded": False,
            "category": "other",
            "match_source": "auto_category",
            "confidence": "review",
            "match_reason": f"类目命中：{ledger_cat}（建议确认子分类）",
            "override_id": None,
            "override_note": "",
        }

    # 5. 非车类干扰项保护（避免打车/地铁/医疗险/充电宝/家电清洗误入）
    if any(w in full_low for w in _EXCLUDE_NON_CAR_INSURANCE):
        return None
    if any(w in full_low for w in _EXCLUDE_NON_CAR_CHARGING) and "车载" not in full_low and "车充" not in full_low:
        return None
    if any(w in full_low for w in _EXCLUDE_NON_CAR_CARE):
        return None
    has_parking_term = any(p in body_low for p in _CAR_PARKING_OVERRIDE_TERMS)
    if any(w in full_low for w in _EXCLUDE_TRANSIT_TERMS):
        if not has_parking_term or any(w in body_low for w in ("打车", "网约车", "滴滴", "高德打车", "货拉拉")):
            return None

    # 6. 正文强关键词匹配（处理归在“交通出行”“网购”“其他支出”等类目下的汽车消费）
    hit = _first_keyword_hit(body_low, _KEYWORD_RULES)
    if hit is not None:
        return {
            "excluded": False,
            "category": hit[0],
            "match_source": "auto_keyword",
            "confidence": "high",
            "match_reason": f"关键词命中：{hit[1]}",
            "override_id": None,
            "override_note": "",
        }

    if _UPPER_ETC_RE.search(body_text):
        return {
            "excluded": False,
            "category": "toll",
            "match_source": "auto_keyword",
            "confidence": "review",
            "match_reason": "关键词命中：ETC（建议核对）",
            "override_id": None,
            "override_note": "",
        }

    return None


def _resolve_date_window(
    ledger_dates: Sequence[str],
    *,
    range_key: CarExpenseRange,
    year: int | None,
    start_date_str: str,
    today: date,
) -> tuple[str | None, str | None, CarExpenseRange, int | None]:
    if not ledger_dates:
        eff_range: CarExpenseRange = range_key
        if eff_range == "year" and year is None:
            eff_range = "all"
        return None, None, eff_range, year if eff_range == "year" else None

    ledger_min = min(ledger_dates)
    ledger_max = max(ledger_dates)
    ref_max = min(ledger_max, today.isoformat()) if ledger_max <= today.isoformat() else ledger_max

    eff_range = range_key
    eff_year: int | None = None
    if eff_range == "year":
        eff_year = year or int(ref_max[:4])
        win_from = f"{eff_year}-01-01"
        win_to = f"{eff_year}-12-31"
    elif eff_range == "ytd":
        win_from = f"{today.year}-01-01"
        win_to = today.isoformat()
    elif eff_range == "12m":
        win_from = (today - timedelta(days=364)).isoformat()
        win_to = today.isoformat()
    else:
        eff_range = "all"
        win_from = ledger_min
        win_to = ref_max

    # 将窗口裁剪至账本实际覆盖范围内
    eff_from = max(win_from, ledger_min)
    eff_to = min(win_to, ledger_max)

    cfg_start = _parse_iso_date(start_date_str)
    if cfg_start is not None:
        eff_from = max(eff_from, cfg_start.isoformat())

    if eff_from > eff_to:
        return eff_from, eff_to, eff_range, eff_year
    return eff_from, eff_to, eff_range, eff_year


def _months_between(start_iso: str, end_iso: str) -> list[str]:
    sy, sm = int(start_iso[:4]), int(start_iso[5:7])
    ey, em = int(end_iso[:4]), int(end_iso[5:7])
    months: list[str] = []
    y, m = sy, sm
    while (y, m) <= (ey, em):
        months.append(f"{y:04d}-{m:02d}")
        if m == 12:
            y, m = y + 1, 1
        else:
            m += 1
    return months


def _build_override_map(entries: Sequence[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        if entry.get("kind") != "tx_override":
            continue
        payload = entry.get("payload")
        if not isinstance(payload, dict):
            continue
        ckey = str(payload.get("content_key") or "").strip()
        if not ckey:
            continue
        out[ckey] = {
            **payload,
            "id": str(entry.get("id") or make_override_id(ckey)),
            "updated_at": entry.get("updated_at"),
        }
    return out


def summarize_car_expenses(
    transactions: Sequence[dict[str, Any]] | None,
    config: dict[str, Any],
    override_entries: Sequence[dict[str, Any]],
    *,
    ledger_connected: bool,
    today: date | None = None,
    range_key: CarExpenseRange = "all",
    year: int | None = None,
    category_filter: str | None = None,
    planned_monthly_yuan: float = 0.0,
) -> dict[str, Any]:
    """汇总现用车手账（纯函数）：分类统计、月度趋势、明细列表、单公里成本及与预算/沙盘对比。"""
    ref_date = today or date.today()
    safe_config: dict[str, Any] = {
        "vehicle_name": str(config.get("vehicle_name") or "当前现用车"),
        "plate_label": str(config.get("plate_label") or ""),
        "power_kind": str(config.get("power_kind") or "ice") if config.get("power_kind") in ("bev", "phev", "ice") else "ice",
        "start_date": str(config.get("start_date") or "").strip()[:10],
        "odometer_start_km": _to_optional_int(config.get("odometer_start_km")),
        "odometer_current_km": _to_optional_int(config.get("odometer_current_km")),
        "monthly_budget_yuan": round_fen(max(0.0, _to_float(config.get("monthly_budget_yuan"), 0.0))),
        "include_categories": _clean_terms(config.get("include_categories")),
        "exclude_keywords": _clean_terms(config.get("exclude_keywords")),
        "custom_rules": _clean_custom_rules(config.get("custom_rules")),
        "updated_at": config.get("updated_at"),
    }

    override_map = _build_override_map(override_entries)
    txs = list(transactions or []) if ledger_connected else []
    all_dates = [str(t.get("date") or "")[:10] for t in txs if len(str(t.get("date") or "")) >= 10]
    available_years = sorted({int(d[:4]) for d in all_dates if d[:4].isdigit()}, reverse=True)
    ledger_from = min(all_dates) if all_dates else None
    ledger_to = max(all_dates) if all_dates else None

    eff_from, eff_to, eff_range, eff_year = _resolve_date_window(
        all_dates,
        range_key=range_key,
        year=year,
        start_date_str=safe_config["start_date"],
        today=ref_date,
    )

    valid_window = bool(eff_from and eff_to and eff_from <= eff_to)
    if valid_window and eff_from and eff_to:
        span_days = max(1, (date.fromisoformat(eff_to) - date.fromisoformat(eff_from)).days + 1)
        span_months = round(max(1.0, span_days / 30.4375), 1)
        window_months = _months_between(eff_from, eff_to)
    else:
        span_months = 0.0
        window_months = []

    matched_items: list[dict[str, Any]] = []
    excluded_items: list[dict[str, Any]] = []

    for tx in txs:
        tx_date = str(tx.get("date") or "")[:10]
        if valid_window and eff_from and eff_to:
            if tx_date < eff_from or tx_date > eff_to:
                continue
        elif all_dates:
            # 窗口为空（例如 start_date 晚于全部流水），跳过所有记录
            continue

        amount_yuan = round_fen(max(0.0, _to_float(tx.get("amount_yuan"), 0.0)))
        ckey = str(tx.get("content_key") or "")
        ovr = override_map.get(ckey)
        cls_res = classify_car_expense_tx(tx, config=safe_config, override=ovr)
        if cls_res is None:
            continue

        base_item = {
            "tx_id": int(tx.get("tx_id") or 0),
            "content_key": ckey,
            "date": tx_date,
            "time": str(tx.get("time") or ""),
            "platform": str(tx.get("platform") or ""),
            "platform_label": str(tx.get("platform_label") or tx.get("platform") or ""),
            "counterparty": str(tx.get("counterparty") or ""),
            "item": str(tx.get("item") or ""),
            "summary": str(tx.get("summary") or ""),
            "ledger_category": str(tx.get("ledger_category") or "未分类"),
            "note": str(tx.get("note") or ""),
            "gross_amount_yuan": round_fen(max(0.0, _to_float(tx.get("gross_amount_yuan"), amount_yuan))),
            "aa_offset_yuan": round_fen(max(0.0, _to_float(tx.get("aa_offset_yuan"), 0.0))),
            "amount_yuan": amount_yuan,
            "override_id": cls_res["override_id"],
            "override_note": cls_res["override_note"],
        }

        if cls_res["excluded"]:
            excluded_items.append({**base_item, "match_reason": cls_res["match_reason"]})
            continue

        if amount_yuan <= 0:
            continue

        cat_key = str(cls_res["category"])
        matched_items.append({
            **base_item,
            "expense_category": cat_key,
            "expense_category_label": CAR_EXPENSE_CATEGORY_LABELS.get(cat_key, "其他养车"),
            "match_source": cls_res["match_source"],
            "confidence": cls_res["confidence"],
            "match_reason": cls_res["match_reason"],
        })

    # 聚合全部 12 个分类（不受 category_filter 影响，保证上方分类结构始终完整）
    cat_stats: dict[str, dict[str, Any]] = {
        meta["key"]: {
            "raw_total": 0.0,
            "count": 0,
            "last_date": "",
            "last_amount_yuan": None,
        }
        for meta in CAR_EXPENSE_CATEGORIES
    }
    monthly_raw: dict[str, dict[str, Any]] = {
        ym: {"raw_total": 0.0, "tx_count": 0, "by_cat": {}}
        for ym in window_months
    }

    raw_total = 0.0
    raw_energy = 0.0
    review_count = 0
    included_override_count = 0

    for item in matched_items:
        amt = float(item["amount_yuan"])
        cat_key = item["expense_category"]
        ym = item["date"][:7]
        raw_total += amt
        if cat_key in ("fuel", "charging"):
            raw_energy += amt
        if item["confidence"] == "review":
            review_count += 1
        if item["match_source"] == "override":
            included_override_count += 1

        st = cat_stats[cat_key]
        st["raw_total"] += amt
        st["count"] += 1
        if not st["last_date"] or item["date"] > st["last_date"]:
            st["last_date"] = item["date"]
            st["last_amount_yuan"] = round_fen(amt)

        if ym not in monthly_raw:
            monthly_raw[ym] = {"raw_total": 0.0, "tx_count": 0, "by_cat": {}}
        m_bucket = monthly_raw[ym]
        m_bucket["raw_total"] += amt
        m_bucket["tx_count"] += 1
        m_bucket["by_cat"][cat_key] = m_bucket["by_cat"].get(cat_key, 0.0) + amt

    total_yuan = round_fen(raw_total)
    fuel_and_charging_yuan = round_fen(raw_energy)
    monthly_avg_yuan = round_fen(total_yuan / span_months) if span_months > 0 else 0.0
    annualized_yuan = round_fen(monthly_avg_yuan * 12.0) if span_months > 0 else 0.0

    by_category: list[dict[str, Any]] = []
    for meta in CAR_EXPENSE_CATEGORIES:
        key = meta["key"]
        st = cat_stats[key]
        amt_yuan = round_fen(st["raw_total"])
        by_category.append({
            "key": key,
            "label": meta["label"],
            "group": meta["group"],
            "hint": meta["hint"],
            "suggested_extra": bool(meta["suggested_extra"]),
            "amount_yuan": amt_yuan,
            "monthly_yuan": round_fen(amt_yuan / span_months) if span_months > 0 else 0.0,
            "ratio": round(amt_yuan / total_yuan, 4) if total_yuan > 0 else 0.0,
            "count": int(st["count"]),
            "last_date": st["last_date"] or None,
            "last_amount_yuan": st["last_amount_yuan"],
            "has_data": st["count"] > 0,
        })
    by_category.sort(key=lambda row: (-row["amount_yuan"], CAR_EXPENSE_CATEGORY_ORDER[row["key"]]))

    monthly = [
        {
            "month": ym,
            "total_yuan": round_fen(monthly_raw[ym]["raw_total"]),
            "tx_count": int(monthly_raw[ym]["tx_count"]),
            "by_category": {k: round_fen(v) for k, v in monthly_raw[ym]["by_cat"].items()},
        }
        for ym in sorted(monthly_raw.keys())
    ]

    odo_start = safe_config["odometer_start_km"]
    odo_cur = safe_config["odometer_current_km"]
    driven_km: int | None = None
    cost_per_km_yuan: float | None = None
    energy_cost_per_km_yuan: float | None = None
    if odo_start is not None and odo_cur is not None and odo_cur > odo_start:
        driven_km = odo_cur - odo_start
        cost_per_km_yuan = round_fen(total_yuan / driven_km)
        energy_cost_per_km_yuan = round_fen(fuel_and_charging_yuan / driven_km)

    eff_budget = safe_config["monthly_budget_yuan"]
    compare_baseline = eff_budget if eff_budget > 0 else round_fen(max(0.0, planned_monthly_yuan))
    compare_label = "自定义月预算" if eff_budget > 0 else "沙盘预估月均"
    vs_compare_diff_yuan = round_fen(monthly_avg_yuan - compare_baseline) if compare_baseline > 0 else 0.0

    visible_items = (
        [item for item in matched_items if item["expense_category"] == category_filter]
        if category_filter and category_filter in VALID_CAR_EXPENSE_CATEGORIES
        else matched_items
    )

    covered_category_count = sum(1 for row in by_category if row["has_data"])
    return {
        "ledger_connected": ledger_connected,
        "config": safe_config,
        "available_years": available_years,
        "active_range": eff_range,
        "active_year": eff_year,
        "window_from": eff_from if valid_window else None,
        "window_to": eff_to if valid_window else None,
        "ledger_from": ledger_from,
        "ledger_to": ledger_to,
        "span_months": span_months,
        "is_partial_year": bool(0 < span_months < 10.5),
        "total_yuan": total_yuan,
        "monthly_avg_yuan": monthly_avg_yuan,
        "annualized_yuan": annualized_yuan,
        "tx_count": len(matched_items),
        "review_count": review_count,
        "covered_category_count": covered_category_count,
        "total_category_count": len(CAR_EXPENSE_CATEGORIES),
        "included_override_count": included_override_count,
        "excluded_override_count": len(excluded_items),
        "fuel_and_charging_yuan": fuel_and_charging_yuan,
        "driven_km": driven_km,
        "cost_per_km_yuan": cost_per_km_yuan,
        "energy_cost_per_km_yuan": energy_cost_per_km_yuan,
        "planned_monthly_yuan": round_fen(max(0.0, planned_monthly_yuan)),
        "compare_baseline_yuan": compare_baseline,
        "compare_baseline_label": compare_label,
        "vs_compare_diff_yuan": vs_compare_diff_yuan,
        "by_category": by_category,
        "monthly": monthly,
        "items": visible_items,
        "excluded_items": excluded_items,
    }


def build_expense_candidates(
    transactions: Sequence[dict[str, Any]],
    config: dict[str, Any],
    override_entries: Sequence[dict[str, Any]],
    *,
    q: str = "",
    month: str = "",
    limit: int = 30,
) -> list[dict[str, Any]]:
    """检索全部账本支出流水并标注现用车手账状态，供用户手动纳入/改类/排除。"""
    override_map = _build_override_map(override_entries)
    kw = (q or "").strip().lower()
    m_filter = (month or "").strip()
    max_items = max(1, min(100, int(limit)))

    results: list[dict[str, Any]] = []
    for tx in transactions:
        tx_date = str(tx.get("date") or "")[:10]
        if m_filter and not tx_date.startswith(m_filter):
            continue
        amount_yuan = round_fen(max(0.0, _to_float(tx.get("amount_yuan"), 0.0)))
        if amount_yuan <= 0:
            continue
        if kw:
            haystack = " ".join(
                str(tx.get(k) or "") for k in ("counterparty", "item", "summary", "ledger_category", "note", "date")
            ).lower()
            if kw not in haystack:
                continue

        ckey = str(tx.get("content_key") or "")
        ovr = override_map.get(ckey)
        cls_res = classify_car_expense_tx(tx, config=config, override=ovr)
        if cls_res is None:
            status = "unmatched"
            cat_key = None
            cat_label = None
            match_reason = ""
            override_id = None
        elif cls_res["excluded"]:
            status = "excluded"
            cat_key = None
            cat_label = None
            match_reason = cls_res["match_reason"]
            override_id = cls_res["override_id"]
        else:
            status = "included"
            cat_key = str(cls_res["category"])
            cat_label = CAR_EXPENSE_CATEGORY_LABELS.get(cat_key, "其他养车")
            match_reason = cls_res["match_reason"]
            override_id = cls_res["override_id"]

        results.append({
            "tx_id": int(tx.get("tx_id") or 0),
            "content_key": ckey,
            "date": tx_date,
            "time": str(tx.get("time") or ""),
            "platform": str(tx.get("platform") or ""),
            "platform_label": str(tx.get("platform_label") or tx.get("platform") or ""),
            "counterparty": str(tx.get("counterparty") or ""),
            "item": str(tx.get("item") or ""),
            "summary": str(tx.get("summary") or ""),
            "ledger_category": str(tx.get("ledger_category") or "未分类"),
            "note": str(tx.get("note") or ""),
            "amount_yuan": amount_yuan,
            "status": status,
            "expense_category": cat_key,
            "expense_category_label": cat_label,
            "match_reason": match_reason,
            "override_id": override_id,
        })
        if len(results) >= max_items:
            break
    return results
