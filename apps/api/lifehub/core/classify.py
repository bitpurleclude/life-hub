# -*- coding: utf-8 -*-
"""记账纯函数：交易内容键生成与分类规则匹配（无数据库/IO 副作用）。"""
from __future__ import annotations

import json
from typing import Any


def content_base_tuple(
    platform: str,
    tx_time_or_date: str,
    amount: float,
    counterparty: str | None = "",
    item: str | None = "",
) -> tuple[str, str, float, str, str]:
    """构成一笔交易的基础内容五元组：(平台, 日期, 金额, 对方, 说明)。"""
    return (
        (platform or "").strip(),
        str(tx_time_or_date or "")[:10],
        round(float(amount), 2),
        (counterparty or "").strip(),
        (item or "").strip(),
    )


def make_content_key(
    platform: str,
    tx_time_or_date: str,
    amount: float,
    counterparty: str | None = "",
    item: str | None = "",
    seq: int = 1,
) -> str:
    """生成交易内容键（JSON 数组字符串，避免分隔符碰撞，同键多笔用出现序号 seq>=1 区分）。"""
    p, d, amt, cp, it = content_base_tuple(platform, tx_time_or_date, amount, counterparty, item)
    return json.dumps([p, d, f"{amt:.2f}", cp, it, int(seq)], ensure_ascii=False, separators=(",", ":"))


def parse_content_key(key: str | None) -> tuple[str, str, float, str, str, int] | None:
    """反解内容键；格式不合法时返回 None。"""
    if not key:
        return None
    try:
        arr = json.loads(key)
        if not isinstance(arr, list) or len(arr) != 6:
            return None
        return (str(arr[0]), str(arr[1]), round(float(arr[2]), 2), str(arr[3]), str(arr[4]), int(arr[5]))
    except Exception:
        return None


def assign_content_keys(records: list[dict[str, Any]]) -> None:
    """按当前顺序为一批交易记录原地分配 content_key（同五元组按出现次数 1, 2, ... 递增）。"""
    seen: dict[tuple[str, str, float, str, str], int] = {}
    for rec in records:
        base = content_base_tuple(
            rec.get("platform", ""),
            rec.get("tx_time", ""),
            float(rec.get("amount", 0.0)),
            rec.get("counterparty", ""),
            rec.get("item", ""),
        )
        seq = seen.get(base, 0) + 1
        seen[base] = seq
        rec["content_key"] = make_content_key(base[0], base[1], base[2], base[3], base[4], seq)


def match_rule(tx: dict[str, Any], rule: dict[str, Any]) -> bool:
    """判断单条分类规则是否命中指定交易（纯函数）。"""
    if not rule.get("enabled", True):
        return False
    r_plat = (rule.get("platform") or "any").strip()
    if r_plat and r_plat != "any" and r_plat != (tx.get("platform") or ""):
        return False

    r_amt = rule.get("amount")
    if r_amt is not None:
        try:
            if abs(abs(float(tx.get("amount", 0.0))) - abs(float(r_amt))) > 0.01:
                return False
        except (TypeError, ValueError):
            return False

    r_date = (rule.get("date") or "").strip()
    if r_date:
        tx_date = str(tx.get("tx_time") or "")[:10]
        if tx_date != r_date:
            return False

    pattern = (rule.get("pattern") or "").strip().lower()
    if not pattern:
        return False

    scope = (rule.get("scope") or "any").strip()
    cp = str(tx.get("counterparty") or "")
    item = str(tx.get("item") or "")
    summary = str(tx.get("summary") or "")
    pay = str(tx.get("pay_method") or "")

    if scope == "counterparty":
        haystack = cp
    elif scope == "item":
        haystack = item
    elif scope == "summary":
        haystack = summary
    elif scope == "pay":
        haystack = pay
    else:
        haystack = " ".join((cp, item, summary, pay))

    return pattern in haystack.lower()


def classify_transaction(tx: dict[str, Any], rules: list[dict[str, Any]]) -> tuple[str, str] | None:
    """按 (priority, id) 顺序匹配启用规则；命中返回 (category, classify_by)，否则 None。"""
    ordered = sorted(
        (r for r in rules if r.get("enabled", True)),
        key=lambda r: (int(r.get("priority") if r.get("priority") is not None else 100), int(r.get("id") or 0)),
    )
    for rule in ordered:
        if match_rule(tx, rule):
            rid = rule.get("id")
            pat = (rule.get("pattern") or "").strip()
            tag = f"rule#{rid}:{pat}" if rid is not None else f"rule:{pat}"
            return str(rule["category"]), tag
    return None
