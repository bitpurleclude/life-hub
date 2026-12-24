# -*- coding: utf-8 -*-
"""旅行 / 专项账本纯计算内核（公式唯一出处，零 IO / 零数据库副作用）。

核心口径：
- 行程内有效毛支出 = 有效支出绝对值之和（排除 role='excluded'、status='duplicate'、direction='transfer'）
- 退款冲抵 = 行程内退款（正向金额且 direction='expense'，或显式 role='refund'）之和
- AA 回款冲抵 = 复用交易主单已关联的 aa_offset_yuan 之和
- 个人净花费 = max(0, 毛支出 - 退款冲抵 - AA 回款冲抵)
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Literal

from lifehub.core.finance import round_fen

TripBucket = Literal["transport", "stay", "food", "activity", "shopping", "other"]
TripStatus = Literal["planning", "active", "settled"]
TripItemRole = Literal["expense", "refund", "excluded"]

BUCKET_ORDER: tuple[TripBucket, ...] = ("transport", "stay", "food", "activity", "shopping", "other")

BUCKET_LABELS: dict[str, str] = {
    "transport": "交通/租车",
    "stay": "住宿",
    "food": "餐饮",
    "activity": "门票/玩乐",
    "shopping": "采购/特产",
    "other": "其他",
}

BUCKET_KEYWORDS: tuple[tuple[TripBucket, tuple[str, ...]], ...] = (
    ("transport", ("租车", "汽车租赁", "机票", "航空", "高铁", "火车", "12306", "动车", "打车", "网约车", "加油", "充电", "停车", "高速", "ETC", "过路", "轮渡", "地铁", "大巴", "交通")),
    ("stay", ("酒店", "民宿", "客栈", "旅馆", "宾馆", "青旅", "住宿", "度假村")),
    ("food", ("餐饮", "美食", "餐厅", "饭店", "火锅", "烧烤", "小吃", "咖啡", "奶茶", "饮料", "零食", "早餐", "午饭", "晚饭", "宵夜", "堂食")),
    ("activity", ("门票", "景区", "景点", "风景区", "乐园", "博物馆", "展览", "演出", "游船", "缆车", "滑雪", "潜水", "露营", "游玩")),
    ("shopping", ("超市", "百货", "特产", "纪念品", "购物", "便利店", "药店", "器材", "用品")),
)

STRONG_TRAVEL_KEYWORDS: tuple[str, ...] = (
    "租车", "机票", "航空", "高铁", "火车", "12306", "动车",
    "酒店", "民宿", "客栈", "携程", "飞猪", "去哪儿", "同程", "途牛",
    "景区", "景点", "风景区", "门票", "旅游", "自驾", "高速", "ETC", "过路",
)


def parse_iso_date(raw: str | None) -> date | None:
    s = (raw or "")[:10]
    if len(s) != 10:
        return None
    try:
        return date.fromisoformat(s)
    except ValueError:
        return None


def trip_days(start_date: str, end_date: str) -> int:
    """计算闭区间行程天数（至少为 1）。"""
    sd = parse_iso_date(start_date)
    ed = parse_iso_date(end_date)
    if sd is None or ed is None:
        return 1
    return max(1, (ed - sd).days + 1)


def infer_trip_bucket(
    category: str | None = "",
    counterparty: str | None = "",
    item: str | None = "",
    summary: str | None = "",
) -> TripBucket:
    """依据商户/商品/摘要关键词与类目自动推导成本结构桶（行/住/吃/玩/购/其他）。"""
    text = " ".join(str(x or "") for x in (counterparty, item, summary, category))
    for bucket, kws in BUCKET_KEYWORDS:
        if any(kw in text for kw in kws):
            return bucket
    cat = str(category or "")
    if "旅游" in cat or "酒店" in cat:
        return "stay"
    if "交通" in cat or "加油" in cat or "停车" in cat:
        return "transport"
    if "餐饮" in cat or "零食" in cat or "生鲜" in cat:
        return "food"
    if "购物" in cat or "百货" in cat:
        return "shopping"
    return "other"


def compute_trip_summary(trip: dict[str, Any], items: list[dict[str, Any]]) -> dict[str, Any]:
    """计算单趟行程的核心花费口径、日均/人均参考、预算偏差与成本结构拆解。"""
    days = trip_days(str(trip.get("start_date") or ""), str(trip.get("end_date") or ""))
    companions = max(1, int(trip.get("companions") or 1))
    budget_raw = trip.get("budget_yuan")
    budget_yuan = round_fen(float(budget_raw)) if budget_raw is not None else None

    gross = 0.0
    refund = 0.0
    aa_offset = 0.0
    valid_count = 0
    bucket_totals: dict[str, dict[str, Any]] = {
        b: {"amount": 0.0, "count": 0} for b in BUCKET_ORDER
    }

    for it in items:
        role = str(it.get("role") or "expense")
        if role == "excluded":
            continue
        status = str(it.get("status") or "")
        direction = str(it.get("direction") or "")
        if status == "duplicate" or direction == "transfer":
            continue
        raw_amt = float(it.get("amount_yuan") or 0.0)
        eff_bucket = str(it.get("bucket") or "").strip() or infer_trip_bucket(
            it.get("category"), it.get("counterparty"), it.get("item"), it.get("summary")
        )
        if eff_bucket not in bucket_totals:
            eff_bucket = "other"

        if role == "refund" or raw_amt > 0:
            r_amt = abs(raw_amt)
            refund = round_fen(refund + r_amt)
            bucket_totals[eff_bucket]["amount"] = round_fen(bucket_totals[eff_bucket]["amount"] - r_amt)
            valid_count += 1
            continue

        g_amt = abs(raw_amt)
        aa = max(0.0, float(it.get("aa_offset_yuan") or 0.0))
        net_line = max(0.0, g_amt - aa)
        gross = round_fen(gross + g_amt)
        aa_offset = round_fen(aa_offset + aa)
        bucket_totals[eff_bucket]["amount"] = round_fen(bucket_totals[eff_bucket]["amount"] + net_line)
        bucket_totals[eff_bucket]["count"] += 1
        valid_count += 1

    net = round_fen(max(0.0, gross - refund - aa_offset))
    group_net = round_fen(max(0.0, gross - refund))
    daily_avg = round_fen(net / days)
    per_person = round_fen(group_net / companions)
    budget_diff = round_fen(net - budget_yuan) if budget_yuan is not None else None
    budget_ratio = round(net / budget_yuan, 4) if (budget_yuan is not None and budget_yuan > 0) else None

    positive_bucket_sum = sum(max(0.0, v["amount"]) for v in bucket_totals.values()) or 1.0
    buckets: list[dict[str, Any]] = []
    for b in BUCKET_ORDER:
        amt = round_fen(max(0.0, bucket_totals[b]["amount"]))
        cnt = int(bucket_totals[b]["count"])
        if amt <= 0 and cnt == 0:
            continue
        buckets.append(
            {
                "bucket": b,
                "label": BUCKET_LABELS[b],
                "amount_yuan": amt,
                "count": cnt,
                "ratio": round(amt / positive_bucket_sum, 4),
            }
        )
    buckets.sort(key=lambda x: x["amount_yuan"], reverse=True)

    return {
        "days": days,
        "companions": companions,
        "tx_count": valid_count,
        "gross_expense_yuan": gross,
        "refund_yuan": refund,
        "aa_offset_yuan": aa_offset,
        "net_expense_yuan": net,
        "daily_avg_yuan": daily_avg,
        "per_person_yuan": per_person,
        "budget_yuan": budget_yuan,
        "budget_diff_yuan": budget_diff,
        "budget_ratio": budget_ratio,
        "buckets": buckets,
    }


def compute_trips_rollup(summaries: list[dict[str, Any]]) -> dict[str, Any]:
    """聚合全部行程的顶部 KPI 指标。"""
    count = len(summaries)
    gross = round_fen(sum(float(s.get("gross_expense_yuan") or 0.0) for s in summaries))
    refund = round_fen(sum(float(s.get("refund_yuan") or 0.0) for s in summaries))
    aa = round_fen(sum(float(s.get("aa_offset_yuan") or 0.0) for s in summaries))
    net = round_fen(sum(float(s.get("net_expense_yuan") or 0.0) for s in summaries))
    avg = round_fen(net / count) if count > 0 else 0.0
    return {
        "trip_count": count,
        "total_gross_yuan": gross,
        "total_refund_yuan": refund,
        "total_aa_offset_yuan": aa,
        "total_net_yuan": net,
        "avg_net_per_trip_yuan": avg,
    }


def rank_trip_candidates(
    trip: dict[str, Any],
    candidates: list[dict[str, Any]],
    *,
    assigned_map: dict[str, int] | None = None,
    days_before: int = 14,
    days_after: int = 5,
    query: str = "",
) -> list[dict[str, Any]]:
    """按预订窗口（默认提前 14 天至延后 5 天）与旅行关键词为行程智能推荐候选流水。"""
    sd = parse_iso_date(str(trip.get("start_date") or ""))
    ed = parse_iso_date(str(trip.get("end_date") or ""))
    if sd is None or ed is None:
        return []
    win_start = sd - timedelta(days=max(0, int(days_before)))
    win_end = ed + timedelta(days=max(0, int(days_after)))
    trip_id = int(trip["id"])
    assigned = assigned_map or {}
    q_low = query.strip().lower()

    scored: list[dict[str, Any]] = []
    for tx in candidates:
        ckey = str(tx.get("content_key") or "")
        if ckey and assigned.get(ckey) == trip_id:
            continue
        direction = str(tx.get("direction") or "")
        status = str(tx.get("status") or "")
        if status == "duplicate" or direction not in {"expense", "income"}:
            continue
        # 仅保留消费支出与退款（正向非工资收入暂不推荐）
        amt = float(tx.get("amount_yuan") or 0.0)
        cat = str(tx.get("category") or "")
        if direction == "income" and "退款" not in f"{cat} {tx.get('summary') or ''} {tx.get('item') or ''}":
            continue

        tx_d = parse_iso_date(str(tx.get("tx_time") or ""))
        if tx_d is None:
            continue
        if not q_low and not (win_start <= tx_d <= win_end):
            continue

        text = " ".join(str(tx.get(k) or "") for k in ("counterparty", "item", "summary", "category", "note"))
        if q_low and q_low not in text.lower():
            continue

        score = 0
        reasons: list[str] = []
        in_dates = sd <= tx_d <= ed
        if in_dates:
            score += 45
            reasons.append("行程日期内")
        elif tx_d < sd:
            days_gap = (sd - tx_d).days
            score += max(5, 25 - days_gap)
            reasons.append(f"提前 {days_gap} 天")
        else:
            days_gap = (tx_d - ed).days
            score += max(5, 20 - days_gap * 2)
            reasons.append(f"返程后 {days_gap} 天")

        kw_hits = [kw for kw in STRONG_TRAVEL_KEYWORDS if kw in text]
        if kw_hits:
            score += 40
            reasons.append(f"命中「{kw_hits[0]}」")
        if "旅游" in cat or "酒店" in cat:
            score += 35
            reasons.append("旅游类目")
        elif "交通" in cat or "加油" in cat or "停车" in cat:
            score += 20
            reasons.append("出行类目")
        elif in_dates and ("餐饮" in cat or "零食" in cat):
            score += 15
            reasons.append("行程餐饮")

        if amt > 0:
            reasons.append("退款候选")

        suggested_role: TripItemRole = "refund" if amt > 0 else "expense"
        suggested_bucket = infer_trip_bucket(cat, tx.get("counterparty"), tx.get("item"), tx.get("summary"))
        other_trip_id = assigned.get(ckey) if ckey else None

        scored.append(
            {
                "tx": tx,
                "score": score,
                "recommended": score >= 50,
                "reasons": reasons,
                "suggested_role": suggested_role,
                "suggested_bucket": suggested_bucket,
                "assigned_trip_id": other_trip_id,
            }
        )

    scored.sort(key=lambda x: (-x["score"], str(x["tx"].get("tx_time") or "")))
    return scored
