# -*- coding: utf-8 -*-
"""确定性巡检检测器（纯代码零幻觉）：重复订阅识别、大额异常扣款、待办到期与每周简报。"""
from __future__ import annotations

import hashlib
import re
import statistics
from datetime import date, timedelta
from typing import Any

from lifehub.services.house_service import build_house_baseline
from lifehub.core.finance import round_fen, savings_rate
from lifehub.core.house import house_calc, resolve_house_inputs, scenario_inputs
from lifehub.ledger import EFF_DIRECTION, Ledger
from lifehub.sources import World
from lifehub.state import StateStore

_NOISE_RE = re.compile(r"[\s\-_/（）()【】\[\]\d]{2,}")


def _normalize_merchant(counterparty: str, summary: str, item: str) -> str:
    raw = (counterparty or summary or item or "").strip()
    if not raw:
        return ""
    cleaned = _NOISE_RE.sub("", raw).lower()
    return cleaned[:24]


def _fp(*parts: str) -> str:
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()[:20]


def detect_ledger_anomalies(
    led: Ledger | None,
    *,
    today: date,
    lookback_days: int = 120,
    spike_window_days: int = 14,
    anomaly_multiplier: float = 2.5,
    anomaly_min_yuan: float = 200.0,
) -> dict[str, Any]:
    """扫描近 120 天账本流水：识别周期性固定扣费/重复订阅、近期异常大额支出与待确认积压。"""
    if led is None:
        return {"connected": False, "subscriptions": [], "spikes": [], "alerts": []}

    since_all = (today - timedelta(days=max(30, int(lookback_days)))).isoformat()
    since_recent = (today - timedelta(days=max(3, int(spike_window_days)))).isoformat()
    rows = led.scoped(
        f"{EFF_DIRECTION} = 'expense' AND t.tx_time >= ?",
        (since_all,),
        order="t.tx_time ASC, t.id ASC",
        limit=5000,
    )

    # 1. 识别周期性固定扣费 / 疑似重复订阅（跨月 25~35 天且金额相差 <= 5%）
    by_merchant: dict[str, list[dict[str, Any]]] = {}
    by_category_amounts: dict[str, list[tuple[int, float]]] = {}
    for r in rows:
        amt = abs(float(r["amount_yuan"]))
        if amt <= 0:
            continue
        cat = str(r.get("category") or "未分类")
        by_category_amounts.setdefault(cat, []).append((int(r["id"]), amt))
        key = _normalize_merchant(str(r.get("counterparty") or ""), str(r.get("summary") or ""), str(r.get("item") or ""))
        if len(key) >= 2:
            by_merchant.setdefault(key, []).append(
                {
                    "id": int(r["id"]),
                    "day": str(r["tx_time"])[:10],
                    "amount_yuan": round_fen(amt),
                    "label": str(r.get("counterparty") or r.get("summary") or r.get("item") or key)[:40],
                    "category": cat,
                    "platform": str(r["platform"]),
                }
            )

    subscriptions: list[dict[str, Any]] = []
    alerts: list[dict[str, Any]] = []

    for mkey, items in by_merchant.items():
        if len(items) < 2:
            continue
        # 按日期排序并检查是否存在 25~35 天间隔且金额近似的周期扣费
        monthly_hits: list[dict[str, Any]] = []
        duplicate_same_month = False
        for i in range(1, len(items)):
            prev_it, cur_it = items[i - 1], items[i]
            try:
                d_prev = date.fromisoformat(prev_it["day"])
                d_cur = date.fromisoformat(cur_it["day"])
            except ValueError:
                continue
            gap = (d_cur - d_prev).days
            hi = max(prev_it["amount_yuan"], cur_it["amount_yuan"])
            lo = min(prev_it["amount_yuan"], cur_it["amount_yuan"])
            similar_amt = hi > 0 and ((hi - lo) / hi) <= 0.05
            if similar_amt and 25 <= gap <= 35:
                if not monthly_hits:
                    monthly_hits.append(prev_it)
                monthly_hits.append(cur_it)
            elif similar_amt and 0 < gap <= 5 and prev_it["platform"] != cur_it["platform"]:
                duplicate_same_month = True

        if len(monthly_hits) >= 2:
            avg_amt = round_fen(sum(x["amount_yuan"] for x in monthly_hits) / len(monthly_hits))
            sub = {
                "merchant_key": mkey,
                "label": monthly_hits[-1]["label"],
                "category": monthly_hits[-1]["category"],
                "avg_monthly_yuan": avg_amt,
                "est_annual_yuan": round_fen(avg_amt * 12),
                "occurrences": len(monthly_hits),
                "last_day": monthly_hits[-1]["day"],
                "possible_duplicate": duplicate_same_month,
            }
            subscriptions.append(sub)
            if duplicate_same_month or avg_amt >= 30.0:
                sev = "high" if duplicate_same_month else "low"
                alerts.append(
                    {
                        "fingerprint": _fp("sub", mkey, monthly_hits[-1]["day"][:7]),
                        "kind": "recurring_subscription",
                        "severity": sev,
                        "domain": "ledger",
                        "title": (
                            f"疑似跨平台重复订阅：{sub['label']}（约 {avg_amt} 元/月）"
                            if duplicate_same_month
                            else f"周期性固定扣费：{sub['label']}（约 {avg_amt} 元/月）"
                        ),
                        "summary": (
                            f"近 {lookback_days} 天检测到 {len(monthly_hits)} 次近似周期扣费，"
                            f"估算年化 {sub['est_annual_yuan']} 元，最近扣款日 {sub['last_day']}。"
                        ),
                        "detail": sub,
                    }
                )

    subscriptions.sort(key=lambda x: x["est_annual_yuan"], reverse=True)

    # 2. 近期异常大额支出检测（超过同类目历史均值 * multiplier 且 >= anomaly_min_yuan）
    spikes: list[dict[str, Any]] = []
    for r in rows:
        day_str = str(r["tx_time"])[:10]
        if day_str < since_recent:
            continue
        amt = round_fen(abs(float(r["amount_yuan"])))
        if amt < anomaly_min_yuan:
            continue
        cat = str(r.get("category") or "未分类")
        cur_id = int(r["id"])
        hist = [v for tid, v in by_category_amounts.get(cat, []) if tid != cur_id and v > 0]
        if len(hist) < 3:
            continue
        baseline = statistics.median(hist)
        mean_val = sum(hist) / len(hist)
        ref = max(baseline, mean_val)
        if ref > 0 and amt >= ref * anomaly_multiplier:
            ratio = round(amt / ref, 2)
            label = str(r.get("counterparty") or r.get("summary") or r.get("item") or cat)[:40]
            spike = {
                "tx_id": int(r["id"]),
                "day": day_str,
                "category": cat,
                "label": label,
                "amount_yuan": amt,
                "baseline_yuan": round_fen(ref),
                "ratio": ratio,
            }
            spikes.append(spike)
            alerts.append(
                {
                    "fingerprint": _fp("spike", str(r["id"])),
                    "kind": "spending_spike",
                    "severity": "high" if ratio >= 4.0 else "medium",
                    "domain": "ledger",
                    "title": f"大额异常支出：{label} {amt} 元（{cat}均值 {ratio}x）",
                    "summary": f"{day_str} 发生支出 {amt} 元，显著高于「{cat}」近期基线 {round_fen(ref)} 元，建议核对是否正常消费或需改分类。",
                    "detail": spike,
                }
            )

    # 3. 待确认积压告警（>= 15 笔提醒清理）
    pending_cnt = led.pending_count()
    if pending_cnt >= 15:
        alerts.append(
            {
                "fingerprint": _fp("pending_backlog", today.strftime("%Y-W%W")),
                "kind": "pending_backlog",
                "severity": "low",
                "domain": "ledger",
                "title": f"待确认交易积压：{pending_cnt} 笔待核验",
                "summary": f"当前账本共有 {pending_cnt} 笔待确认交易，可在交易明细页或助手抽屉批量复核。",
                "detail": {"pending_count": pending_cnt},
            }
        )

    return {
        "connected": True,
        "subscriptions": subscriptions[:20],
        "spikes": spikes[:15],
        "pending_count": pending_cnt,
        "alerts": alerts,
    }


def detect_upcoming_deadlines(
    w: World,
    states: dict[str, dict[str, Any]],
    *,
    today: date,
    horizon_days: int = 14,
) -> list[dict[str, Any]]:
    """扫描临近截止或已逾期的未完成待办，生成去重告警。"""
    alerts: list[dict[str, Any]] = []
    for t in w.tasks:
        if states.get(t.id, {}).get("status", "open") != "open":
            continue
        if t.deadline is None:
            continue
        days_left = (t.deadline - today).days
        if days_left > horizon_days:
            continue
        if days_left < 0:
            sev = "high"
            title = f"待办已逾期 {abs(days_left)} 天：{t.title}"
        elif days_left <= 3:
            sev = "high"
            title = f"待办紧急到期（剩 {days_left} 天）：{t.title}"
        else:
            sev = "medium"
            title = f"待办即将到期（剩 {days_left} 天）：{t.title}"
        alerts.append(
            {
                "fingerprint": _fp("deadline", t.id, today.strftime("%Y-W%W")),
                "kind": "deadline_soon",
                "severity": sev,
                "domain": t.matter,
                "title": title,
                "summary": f"[{t.matter}] 截止日 {t.deadline.isoformat()}。{t.detail or t.proposal}".strip(),
                "detail": {
                    "task_id": t.id,
                    "matter": t.matter,
                    "deadline": t.deadline.isoformat(),
                    "days_left": days_left,
                },
            }
        )
    return alerts


def build_weekly_digest(
    w: World,
    store: StateStore,
    led: Ledger | None,
    *,
    today: date,
) -> dict[str, Any]:
    """构建确定性每周收支与重大决策复盘简报（零 LLM 费用、零数值幻觉）。"""
    week_start = (today - timedelta(days=6)).isoformat()
    week_end = today.isoformat()
    states = store.all()

    ledger_block: dict[str, Any] = {"connected": False}
    if led is not None:
        wk = led.totals("WHERE t.tx_time >= ? AND t.tx_time <= ?", (f"{week_start}", f"{week_end} 23:59:59"))
        months = led.months()
        cur_m = months[-1] if months else None
        mon_totals = led.totals("WHERE t.tx_time LIKE ?", (f"{cur_m}-%",)) if cur_m else {"income": 0.0, "spend": 0.0}
        ledger_block = {
            "connected": True,
            "week_expense_yuan": round_fen(wk["spend"]),
            "week_income_yuan": round_fen(wk["income"]),
            "current_month": cur_m,
            "month_expense_yuan": round_fen(mon_totals["spend"]),
            "month_income_yuan": round_fen(mon_totals["income"]),
            "month_savings_rate": savings_rate(float(mon_totals["income"]), float(mon_totals["spend"])),
            "pending_count": led.pending_count(),
        }

    radar_counts = store.radar_counts()
    house_ready: str | None = None
    if w.house and w.profile and w.housing_policy:
        sc = w.scenario(None)
        if sc is not None:
            bl = build_house_baseline(w, led, today, "ledger")
            inp = resolve_house_inputs(
                sc,
                scenario_inputs(sc, bl.start_date, bl.cash_yuan, bl.monthly_save_yuan, bl.fund_balance_yuan, bl.fund_monthly_yuan),
                w.housing_policy,
                auto_cost_items=True,
            )
            house_ready = house_calc(inp).ready_month

    deadlines = detect_upcoming_deadlines(w, states, today=today, horizon_days=14)
    open_decisions = [
        {"id": t.id, "matter": t.matter, "title": t.title}
        for t in w.tasks
        if t.kind == "decision" and states.get(t.id, {}).get("status", "open") == "open"
    ]

    lines = [f"周期：{week_start} ~ {week_end}"]
    if ledger_block["connected"]:
        lines.append(
            f"• 近 7 天收支：支出 {ledger_block['week_expense_yuan']} 元｜收入 {ledger_block['week_income_yuan']} 元｜"
            f"待确认 {ledger_block['pending_count']} 笔"
        )
        if ledger_block.get("current_month"):
            lines.append(
                f"• {ledger_block['current_month']} 月累计：支出 {ledger_block['month_expense_yuan']} 元｜"
                f"收入 {ledger_block['month_income_yuan']} 元"
            )
    lines.append(
        f"• 车市雷达：未读 {radar_counts['unread']} 条（高优 {radar_counts['unread_high']} 条，星标 {radar_counts['starred']} 条）"
    )
    if house_ready:
        lines.append(f"• 购房推荐方案最早落地月：{house_ready}")
    lines.append(f"• 待拍板决策：{len(open_decisions)} 项｜14 天内截止提醒：{len(deadlines)} 项")

    return {
        "week_start": week_start,
        "week_end": week_end,
        "ledger": ledger_block,
        "radar_counts": {
            "unread": radar_counts["unread"],
            "unread_high": radar_counts["unread_high"],
            "starred": radar_counts["starred"],
        },
        "house_ready_month": house_ready,
        "open_decisions": open_decisions[:8],
        "upcoming_deadlines": [d["title"] for d in deadlines[:8]],
        "summary_lines": lines,
        "markdown": "\n".join(lines),
    }
