# -*- coding: utf-8 -*-
"""AA 分摊回款冲抵纯计算与智能候选匹配模块。

公式与业务规则集中维护于 core 层：
- 支出净额 = max(0, |原支出金额| - 已关联AA回款总额)
- 候选匹配支持「先垫付后群收款」与「先收熟人转账后统一付款」两种双向时间窗口，
  自动识别同额群收款簇（如多人等额 AA）并过滤工资/社保补贴类收入。
"""
from __future__ import annotations

from collections import Counter
from datetime import date
from typing import Any

from lifehub.core.finance import round_fen

# 不应被推荐为 AA 回款的收入类目
EXCLUDED_AA_INCOME_CATEGORIES = frozenset({"工资收入", "社保补贴", "银行利息"})

# 强 AA 信号关键词（微信群收款/转账等）
AA_STRONG_KEYWORDS = ("群收款", "aa", "AA", "分摊", "羽毛球", "聚餐", "饭钱", "拼单")
AA_TRANSFER_KEYWORDS = ("转账", "微信收入", "微信转账", "红包")


def compute_aa_net_expense(raw_amount_yuan: float, offset_yuan: float) -> float:
    """计算支出主单经 AA 回款冲抵后的净支出正数（元，下限为 0）。"""
    gross = abs(float(raw_amount_yuan))
    off = max(0.0, float(offset_yuan or 0.0))
    return round_fen(max(0.0, gross - off))


def compute_aa_signed_net(raw_amount_yuan: float, offset_yuan: float, offset_count: int) -> float | None:
    """存在 AA 冲抵时返回带负号的净支出金额；无冲抵时返回 None。"""
    if int(offset_count or 0) <= 0:
        return None
    net_pos = compute_aa_net_expense(raw_amount_yuan, offset_yuan)
    return 0.0 if net_pos == 0.0 else -net_pos


def _parse_iso_date(tx_time: str) -> date | None:
    raw = (tx_time or "")[:10]
    if len(raw) != 10:
        return None
    try:
        return date.fromisoformat(raw)
    except ValueError:
        return None


def _text_of(tx: dict[str, Any]) -> str:
    return " ".join(
        str(tx.get(k) or "")
        for k in ("counterparty", "item", "summary", "pay_method", "category", "note")
    )


def rank_aa_candidates(
    parent_tx: dict[str, Any],
    candidates: list[dict[str, Any]],
    *,
    linked_child_ids: set[int] | None = None,
    window_days: int = 7,
) -> list[dict[str, Any]]:
    """为支出主单对收入候选做智能打分排序，识别同额群收款簇与双向熟人转账。

    参数：
    - parent_tx: 支出主单字典（需包含 id, tx_time, amount_yuan, platform, category 等）
    - candidates: 候选收入交易列表（每项可带 aa_parent_id 表示已被哪笔主单占用）
    - linked_child_ids: 已关联到当前主单的子单 ID 集合
    - window_days: 日期窗口（主单前后各 window_days 天，含边界）
    """
    linked_set = set(linked_child_ids or ())
    parent_id = int(parent_tx["id"])
    parent_date = _parse_iso_date(str(parent_tx.get("tx_time") or ""))
    parent_gross = abs(float(parent_tx.get("amount_yuan") or 0.0))

    # 仅保留合法正向收入候选（排除自身、排除工资/社保/利息，除非已关联）
    filtered: list[tuple[dict[str, Any], int | None]] = []
    for c in candidates:
        cid = int(c["id"])
        if cid == parent_id:
            continue
        amt = float(c.get("amount_yuan") or 0.0)
        if amt <= 0:
            continue
        cat = str(c.get("category") or "")
        if cid not in linked_set and cat in EXCLUDED_AA_INCOME_CATEGORIES:
            continue
        c_date = _parse_iso_date(str(c.get("tx_time") or ""))
        dd: int | None = None
        if parent_date is not None and c_date is not None:
            dd = (c_date - parent_date).days
            if cid not in linked_set and abs(dd) > window_days:
                continue
        filtered.append((c, dd))

    # 统计微信侧同额收入簇（金额精确到分），用于识别多人 AA 群收款
    cluster_counts: Counter[float] = Counter()
    for c, dd in filtered:
        if c.get("platform") == "wechat" and (dd is None or abs(dd) <= 3):
            cluster_counts[round_fen(float(c["amount_yuan"]))] += 1

    scored: list[dict[str, Any]] = []
    for c, dd in filtered:
        cid = int(c["id"])
        amt = round_fen(float(c["amount_yuan"]))
        other_parent = c.get("aa_parent_id")
        already_linked = cid in linked_set
        linked_to_other = int(other_parent) if (other_parent is not None and int(other_parent) != parent_id) else None

        score = 0
        reasons: list[str] = []
        txt = _text_of(c)
        is_wechat = c.get("platform") == "wechat"
        is_group_pay = "群收款" in txt
        is_transfer = any(kw in txt for kw in AA_TRANSFER_KEYWORDS)

        if is_wechat:
            score += 20
        if is_group_pay:
            score += 35
            reasons.append("微信群收款")
        elif any(kw in txt for kw in AA_STRONG_KEYWORDS):
            score += 25
            reasons.append("含AA关键词")
        elif is_wechat and is_transfer:
            score += 18
            reasons.append("微信熟人转账")

        # 同额群收款簇判定（如 6 人各 48.15、8 人各 11.12）
        same_amt_n = cluster_counts.get(amt, 0) if is_wechat else 0
        if same_amt_n >= 2 and parent_gross > 0 and amt < parent_gross:
            cluster_total = round_fen(amt * same_amt_n)
            if cluster_total <= round_fen(parent_gross * 1.15):
                score += 45
                reasons.insert(0, f"同额群收款簇（{same_amt_n}笔）")
            else:
                score += 20
                reasons.append(f"同额收款（{same_amt_n}笔）")

        # 金额合理性
        if parent_gross > 0 and amt <= round_fen(parent_gross * 1.05):
            score += 15
        elif parent_gross > 0 and amt > parent_gross * 1.5:
            score -= 25

        # 时间接近度（兼容先垫后收 dd>=0 与先收后付 dd<0）
        if dd is not None:
            abs_d = abs(dd)
            if abs_d == 0:
                score += 30
                reasons.append("同日")
            elif abs_d == 1:
                score += 24
                reasons.append("次日" if dd > 0 else "前1日")
            elif abs_d <= 3:
                score += 14
                reasons.append(f"{dd:+d}天")
            else:
                score += 4
                reasons.append(f"{dd:+d}天")

        # 已被其他主单占用的降权，避免误抢
        if linked_to_other is not None:
            score -= 40

        # 高置信推荐阈值：未被其他主单占用、且具备群收款簇或近窗微信群收款/转账高分
        recommended = (
            not already_linked
            and linked_to_other is None
            and (
                (same_amt_n >= 2 and score >= 85)
                or (is_group_pay and dd is not None and abs(dd) <= 2 and parent_gross > 0 and amt <= parent_gross)
            )
        )

        scored.append(
            {
                "tx": c,
                "score": score,
                "recommended": recommended,
                "reason": " · ".join(reasons[:3]) if reasons else "窗口期内收入",
                "days_diff": dd,
                "already_linked": already_linked,
                "linked_to_other_id": linked_to_other,
            }
        )

    scored.sort(
        key=lambda item: (
            0 if item["already_linked"] else 1,
            0 if item["recommended"] else 1,
            -item["score"],
            abs(item["days_diff"]) if item["days_diff"] is not None else 999,
            str(item["tx"].get("tx_time") or ""),
            int(item["tx"]["id"]),
        )
    )
    return scored
