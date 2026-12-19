# -*- coding: utf-8 -*-
"""对账单关系配对纯函数：信用卡还款配对、消费退款配对、跨源重复检测（零数据库/IO 副作用）。"""
from __future__ import annotations

from datetime import date
from typing import Any

from lifehub.core.statements.types import LinkProposal

CHANNEL_TO_PLATFORM = {
    "支付宝": "alipay",
    "微信支付": "wechat",
    "美团支付": "meituan",
    "京东支付": "jd",
}

BANK_HINTS = {
    "cmb_credit": ("招行", "招商"),
    "icbc_credit": ("工行", "工商", "牡丹"),
}


def _parse_date(s: str | None) -> date | None:
    if not s or len(s) < 10:
        return None
    try:
        return date.fromisoformat(s[:10])
    except ValueError:
        return None


def match_repayments(
    statement_rows: list[dict[str, Any]],
    bank_transfers: list[dict[str, Any]],
) -> list[LinkProposal]:
    """将信用卡还款（amount > 0, transfer）与储蓄卡出账（platform='bank', amount < 0）在 ±2 天内做 1 对 1 配对。"""
    proposals: list[LinkProposal] = []
    used_bank_ids: set[int] = set()

    for stx in statement_rows:
        if stx.get("tx_kind") not in {"repayment", "deposit"}:
            continue
        s_date = _parse_date(stx.get("date") or stx.get("tx_time"))
        s_amt = abs(float(stx.get("amount") or 0.0))
        if s_date is None or s_amt <= 0:
            continue

        best: tuple[int, dict[str, Any]] | None = None
        for btx in bank_transfers:
            bid = int(btx["id"])
            if bid in used_bank_ids:
                continue
            b_amt = abs(float(btx.get("amount") or 0.0))
            if abs(b_amt - s_amt) > 0.01:
                continue
            b_date = _parse_date(btx.get("tx_time"))
            if b_date is None:
                continue
            delta = abs((s_date - b_date).days)
            if delta > 2:
                continue
            # 优先同日且摘要含银行/信用卡字样
            text = f"{btx.get('counterparty') or ''} {btx.get('item') or ''}"
            hints = BANK_HINTS.get(str(stx.get("platform") or ""), ())
            bonus = 0 if any(h in text or "信用卡" in text or "还款" in text for h in hints) else 1
            score = delta * 10 + bonus
            if best is None or score < best[0]:
                best = (score, btx)

        if best is not None:
            bid = int(best[1]["id"])
            used_bank_ids.add(bid)
            proposals.append(
                LinkProposal(
                    parent_id=bid,
                    child_id=int(stx["id"]),
                    kind="repay_of",
                    confidence="high",
                    note="储蓄卡还信用卡自动配对",
                )
            )
    return proposals


def match_refunds(
    statement_rows: list[dict[str, Any]],
    same_card_expenses: list[dict[str, Any]],
) -> list[LinkProposal]:
    """将信用卡退款（tx_kind='refund', amount > 0）与近 60 天同卡消费做配对，并继承原消费类目。"""
    proposals: list[LinkProposal] = []
    used_parent_ids: set[int] = set()

    for rtx in statement_rows:
        if rtx.get("tx_kind") != "refund":
            continue
        r_date = _parse_date(rtx.get("date") or rtx.get("tx_time"))
        r_amt = abs(float(rtx.get("amount") or 0.0))
        if r_date is None or r_amt <= 0:
            continue
        r_cp = (rtx.get("counterparty") or "").strip().lower()
        r_acct = str(rtx.get("account_key") or "")

        best: tuple[int, dict[str, Any]] | None = None
        for etx in same_card_expenses:
            eid = int(etx["id"])
            if eid == int(rtx["id"]) or eid in used_parent_ids:
                continue
            e_date = _parse_date(etx.get("tx_time"))
            if e_date is None:
                continue
            delta = (r_date - e_date).days
            if delta < 0 or delta > 60:
                continue
            e_amt = abs(float(etx.get("amount") or 0.0))
            # 允许全额退款或部分退款（退款额 <= 原消费额）
            if r_amt > e_amt + 0.01:
                continue
            exact_amt = abs(e_amt - r_amt) <= 0.01
            e_cp = (etx.get("counterparty") or "").strip().lower()
            cp_match = bool(r_cp and e_cp and (r_cp in e_cp or e_cp in r_cp))
            if not exact_amt and not cp_match:
                continue
            acct_match = (not r_acct) or (str(etx.get("account_key") or "") == r_acct)
            if not acct_match:
                continue
            score = (0 if exact_amt else 50) + (0 if cp_match else 20) + delta
            if best is None or score < best[0]:
                best = (score, etx)

        if best is not None:
            parent = best[1]
            used_parent_ids.add(int(parent["id"]))
            proposals.append(
                LinkProposal(
                    parent_id=int(parent["id"]),
                    child_id=int(rtx["id"]),
                    kind="refund_of",
                    confidence="high",
                    note="同卡消费退款自动配对",
                    inherited_category=parent.get("eff_category"),
                )
            )
    return proposals


def match_cross_source_duplicates(
    statement_rows: list[dict[str, Any]],
    other_platform_txs: list[dict[str, Any]],
) -> list[LinkProposal]:
    """检测信用卡账单消费与已有支付宝/微信/京东/美团流水的跨源重复，防止过渡期或偶发导入重复统计。"""
    proposals: list[LinkProposal] = []
    used_other_ids: set[int] = set()

    for stx in statement_rows:
        if stx.get("direction") != "expense" or float(stx.get("amount") or 0.0) >= 0:
            continue
        s_date = _parse_date(stx.get("date") or stx.get("tx_time"))
        s_amt = abs(float(stx.get("amount") or 0.0))
        if s_date is None or s_amt <= 0:
            continue

        expected_plat = CHANNEL_TO_PLATFORM.get(str(stx.get("pay_channel") or ""))
        bank_hints = BANK_HINTS.get(str(stx.get("platform") or ""), ())
        s_cp = (stx.get("counterparty") or "").strip().lower()

        best: tuple[int, str, dict[str, Any]] | None = None
        for otx in other_platform_txs:
            oid = int(otx["id"])
            if oid in used_other_ids:
                continue
            o_amt = abs(float(otx.get("amount") or 0.0))
            if abs(o_amt - s_amt) > 0.01:
                continue
            o_date = _parse_date(otx.get("tx_time"))
            if o_date is None:
                continue
            delta = abs((s_date - o_date).days)
            if delta > 2:
                continue

            o_plat = str(otx.get("platform") or "")
            o_pay = str(otx.get("pay_method") or "")
            o_cp = (otx.get("counterparty") or "").strip().lower()
            o_item = (otx.get("item") or "").strip().lower()

            plat_hit = expected_plat is not None and o_plat == expected_plat
            card_hit = any(h in o_pay for h in bank_hints) or ("信用卡" in o_pay)
            merchant_hit = bool(s_cp and (s_cp in o_cp or o_cp in s_cp or s_cp in o_item))

            if (plat_hit and (card_hit or merchant_hit or delta == 0)) or (card_hit and merchant_hit):
                conf = "high"
                score = delta * 10 + (0 if card_hit else 3) + (0 if merchant_hit else 2)
            elif plat_hit or merchant_hit:
                conf = "medium"
                score = 100 + delta * 10
            else:
                continue

            if best is None or score < best[0]:
                best = (score, conf, otx)

        if best is not None:
            _, conf, parent = best
            used_other_ids.add(int(parent["id"]))
            proposals.append(
                LinkProposal(
                    parent_id=int(parent["id"]),
                    child_id=int(stx["id"]),
                    kind="dedup_of",
                    confidence=conf,
                    note="与第三方支付账单跨源去重配对" if conf == "high" else "疑似跨源重复（待复核）",
                )
            )
    return proposals
