# -*- coding: utf-8 -*-
"""全渠道合并、方案 A（详情优先）双向跨源消重与资金闭环勾稽纯函数（零 IO / 零数据库副作用）。"""
from __future__ import annotations

import re
from datetime import date
from typing import Any

from lifehub.core.billing.types import CrossLinkProposal
from lifehub.core.finance import round_fen

DETAIL_PLATFORMS = {"wechat", "alipay"}
BANK_PLATFORMS = {"bank", "bank_debit", "cmb_credit", "icbc_credit"}

CHANNEL_KEYWORDS = {
    "wechat": ("财付通", "微信", "wechat", "tenpay"),
    "alipay": ("支付宝", "alipay"),
}

BANK_KEYWORDS_MAP = {
    "cmb_credit": ("招商", "招行"),
    "icbc_credit": ("工商", "工行", "牡丹"),
    "cmb": ("招商", "招行"),
    "icbc": ("工商", "工行"),
    "ccb": ("建设", "建行"),
    "abc": ("农业", "农行"),
    "boc": ("中国银行", "中行"),
    "rcb": ("农商", "农信", "农村商业"),
}

CARD_LAST4_RE = re.compile(r"[（(](\d{4})[)）]")


def _parse_date(s: str | None) -> date | None:
    if not s or len(s) < 10:
        return None
    try:
        return date.fromisoformat(str(s)[:10])
    except ValueError:
        return None


def _extract_last4(text: str) -> str:
    if not text:
        return ""
    if m := CARD_LAST4_RE.search(text):
        return m.group(1)
    parts = text.split(":")
    if len(parts) >= 3 and re.fullmatch(r"\d{4}", parts[-1]):
        return parts[-1]
    return ""


def _bank_hints_for_tx(tx: dict[str, Any]) -> tuple[str, ...]:
    plat = str(tx.get("platform") or "")
    acct = str(tx.get("account_key") or "")
    pay = str(tx.get("pay_method") or "")
    hints: list[str] = list(BANK_KEYWORDS_MAP.get(plat, ()))
    for code, kws in BANK_KEYWORDS_MAP.items():
        if f":{code}:" in acct or acct.endswith(f":{code}") or any(k in pay for k in kws):
            hints.extend(kws)
    return tuple(dict.fromkeys(hints))


def match_cross_source_dedup_plan_a(all_txs: list[dict[str, Any]]) -> list[CrossLinkProposal]:
    """方案 A（详情优先 · 双向消重）：

    将微信/支付宝有效支出与银行卡（储蓄卡/信用卡）同笔代扣消费做 1 对 1 匹配：
    - 高置信度：保留微信/支付宝（详情更丰富）为有效主记录，银行卡代扣行标记 dedup_of 并置 excluded（仍保留余额链）；
    - 中置信度：仅建 medium 置信度关联供复核，不自动剔除；
    - 支持任意导入顺序（先导银行后补微信，或先导微信后收信用卡邮件），且指示无损迁移人工修订。
    """
    detail_txs = [
        t
        for t in all_txs
        if str(t.get("platform") or "") in DETAIL_PLATFORMS
        and str(t.get("direction") or "") == "expense"
        and float(t.get("amount") or 0.0) < 0
    ]
    bank_txs = [
        t
        for t in all_txs
        if str(t.get("platform") or "") in BANK_PLATFORMS
        and str(t.get("direction") or "") == "expense"
        and float(t.get("amount") or 0.0) < 0
    ]

    proposals: list[CrossLinkProposal] = []
    used_bank_ids: set[int] = set()

    # 按金额绝对值分桶加速匹配
    bank_by_amt: dict[int, list[dict[str, Any]]] = {}
    for b in bank_txs:
        fen = int(round(abs(float(b["amount"])) * 100))
        bank_by_amt.setdefault(fen, []).append(b)

    for dtx in sorted(detail_txs, key=lambda x: (str(x.get("tx_time") or ""), int(x["id"]))):
        d_date = _parse_date(dtx.get("tx_time"))
        if d_date is None:
            continue
        d_fen = int(round(abs(float(dtx["amount"])) * 100))
        cands = [
            b
            for delta_fen in (0, -1, 1)
            for b in bank_by_amt.get(d_fen + delta_fen, ())
            if int(b["id"]) not in used_bank_ids
        ]
        if not cands:
            continue

        d_plat = str(dtx.get("platform") or "")
        d_pay = str(dtx.get("pay_method") or "")
        d_last4 = _extract_last4(d_pay)
        d_cp = str(dtx.get("counterparty") or "").strip().lower()
        d_item = str(dtx.get("item") or "").strip().lower()
        gw_kws = CHANNEL_KEYWORDS.get(d_plat, ())

        # 微信零钱 / 支付宝余额 / 花呗 / 零钱通 消费不会走银行卡代扣，避免误杀
        if any(k in d_pay for k in ("零钱", "余额宝", "余额", "花呗", "亲属卡")) and not d_last4 and "银行" not in d_pay and "卡" not in d_pay:
            continue

        best: tuple[int, str, dict[str, Any]] | None = None
        for btx in cands:
            b_date = _parse_date(btx.get("tx_time"))
            if b_date is None:
                continue
            delta_days = abs((d_date - b_date).days)
            if delta_days > 2:
                continue

            b_acct = str(btx.get("account_key") or "")
            b_pay = str(btx.get("pay_method") or "")
            b_last4 = _extract_last4(b_acct) or _extract_last4(b_pay)
            b_text = f"{btx.get('counterparty') or ''} {btx.get('item') or ''} {btx.get('summary') or ''} {b_pay}".lower()
            b_cp = str(btx.get("counterparty") or "").strip().lower()

            last4_hit = bool(d_last4 and b_last4 and d_last4 == b_last4)
            if d_last4 and b_last4 and d_last4 != b_last4:
                # 明确卡尾号冲突直接排除
                continue

            b_hints = _bank_hints_for_tx(btx)
            bank_name_hit = bool(b_hints and any(h in d_pay for h in b_hints))
            is_credit_pair = ("信用卡" in d_pay) and str(btx.get("platform") or "").endswith("_credit")
            is_debit_pair = ("储蓄卡" in d_pay or "借记卡" in d_pay) and str(btx.get("platform") or "") in {"bank", "bank_debit"}
            gw_hit = any(kw in b_text for kw in gw_kws)
            # 若银行侧已明确标明另一家支付网关（例如 支付宝-xxx vs 微信明细），禁止跨网关错配
            other_gw_kws = [kw for p_k, kws in CHANNEL_KEYWORDS.items() if p_k != d_plat for kw in kws]
            if not gw_hit and any(okw in b_text for okw in other_gw_kws):
                continue
            merchant_hit = bool(d_cp and b_cp and (d_cp in b_cp or b_cp in d_cp or d_cp in b_text or (d_item and b_cp in d_item)))

            if last4_hit and (gw_hit or delta_days <= 1 or merchant_hit):
                conf = "high"
                score = delta_days * 10
            elif (bank_name_hit or is_credit_pair or is_debit_pair) and (gw_hit or merchant_hit):
                conf = "high"
                score = 15 + delta_days * 10 + (0 if gw_hit else 3) + (0 if merchant_hit else 2)
            elif gw_hit and merchant_hit and delta_days <= 1:
                conf = "high"
                score = 25 + delta_days * 10
            elif gw_hit and delta_days == 0:
                conf = "medium"
                score = 100
            elif merchant_hit and delta_days <= 1:
                conf = "medium"
                score = 110 + delta_days * 10
            else:
                continue

            if best is None or score < best[0]:
                best = (score, conf, btx)

        if best is not None:
            _, conf, btx = best
            used_bank_ids.add(int(btx["id"]))
            proposals.append(
                CrossLinkProposal(
                    parent_id=int(dtx["id"]),
                    child_id=int(btx["id"]),
                    kind="dedup_of",
                    confidence=conf,
                    note="方案A详情优先：保留支付明细，排除银行卡同笔代扣重复" if conf == "high" else "疑似跨源重复（待复核）",
                    exclude_child=(conf == "high"),
                    migrate_manual_from_child=(conf == "high"),
                )
            )
    return proposals


def match_repayments_all(all_txs: list[dict[str, Any]]) -> list[CrossLinkProposal]:
    """储蓄卡划转出账 ↔ 信用卡/花呗还款入账（±2 天同额 1 对 1 闭环）。"""
    debit_outs = [
        t
        for t in all_txs
        if str(t.get("platform") or "") in {"bank", "bank_debit"}
        and str(t.get("direction") or "") == "transfer"
        and float(t.get("amount") or 0.0) < 0
    ]
    credit_ins = [
        t
        for t in all_txs
        if str(t.get("platform") or "") in {"cmb_credit", "icbc_credit"}
        and str(t.get("direction") or "") == "transfer"
        and float(t.get("amount") or 0.0) > 0
    ]

    proposals: list[CrossLinkProposal] = []
    used_debit: set[int] = set()
    for ctx in credit_ins:
        c_date = _parse_date(ctx.get("tx_time"))
        c_amt = abs(float(ctx.get("amount") or 0.0))
        if c_date is None or c_amt <= 0:
            continue
        best: tuple[int, dict[str, Any]] | None = None
        for dtx in debit_outs:
            did = int(dtx["id"])
            if did in used_debit:
                continue
            if abs(abs(float(dtx.get("amount") or 0.0)) - c_amt) > 0.01:
                continue
            d_date = _parse_date(dtx.get("tx_time"))
            if d_date is None:
                continue
            delta = abs((c_date - d_date).days)
            if delta > 2:
                continue
            text = f"{dtx.get('counterparty') or ''} {dtx.get('item') or ''} {dtx.get('summary') or ''}"
            hints = _bank_hints_for_tx(ctx)
            bonus = 0 if any(h in text or "信用卡" in text or "还款" in text for h in hints) else 1
            score = delta * 10 + bonus
            if best is None or score < best[0]:
                best = (score, dtx)
        if best is not None:
            did = int(best[1]["id"])
            used_debit.add(did)
            proposals.append(
                CrossLinkProposal(
                    parent_id=did,
                    child_id=int(ctx["id"]),
                    kind="repay_of",
                    confidence="high",
                    note="储蓄卡还信用卡闭环配对",
                )
            )
    return proposals


def match_internal_transfers(all_txs: list[dict[str, Any]]) -> list[CrossLinkProposal]:
    """跨账户内部资金搬运配对（储蓄卡互转 / 储蓄卡 ↔ 微信零钱 / 支付宝余额，±2 天反向同额）。"""
    outs = [t for t in all_txs if str(t.get("direction") or "") == "transfer" and float(t.get("amount") or 0.0) < 0]
    ins = [
        t
        for t in all_txs
        if str(t.get("direction") or "") == "transfer"
        and float(t.get("amount") or 0.0) > 0
        and str(t.get("platform") or "") not in {"cmb_credit", "icbc_credit"}
    ]
    proposals: list[CrossLinkProposal] = []
    used_in: set[int] = set()
    for otx in outs:
        o_date = _parse_date(otx.get("tx_time"))
        o_amt = abs(float(otx.get("amount") or 0.0))
        if o_date is None or o_amt <= 0:
            continue
        o_acct = str(otx.get("account_key") or otx.get("platform") or "")
        best: tuple[int, dict[str, Any]] | None = None
        for itx in ins:
            iid = int(itx["id"])
            if iid in used_in or iid == int(otx["id"]):
                continue
            i_acct = str(itx.get("account_key") or itx.get("platform") or "")
            if o_acct and i_acct and o_acct == i_acct:
                continue
            if abs(abs(float(itx.get("amount") or 0.0)) - o_amt) > 0.01:
                continue
            i_date = _parse_date(itx.get("tx_time"))
            if i_date is None:
                continue
            delta = abs((i_date - o_date).days)
            if delta > 2:
                continue
            if best is None or delta < best[0]:
                best = (delta, itx)
        if best is not None:
            iid = int(best[1]["id"])
            used_in.add(iid)
            proposals.append(
                CrossLinkProposal(
                    parent_id=int(otx["id"]),
                    child_id=iid,
                    kind="transfer_pair",
                    confidence="high",
                    note="跨账户内部资金互转配对",
                )
            )
    return proposals


def match_refunds_all(all_txs: list[dict[str, Any]]) -> list[CrossLinkProposal]:
    """全渠道退款配对（60 天内同平台/同账户消费，继承原消费分类）。"""
    refunds = [
        t
        for t in all_txs
        if str(t.get("direction") or "") == "expense" and float(t.get("amount") or 0.0) > 0
    ]
    expenses = [
        t
        for t in all_txs
        if str(t.get("direction") or "") == "expense" and float(t.get("amount") or 0.0) < 0
    ]
    proposals: list[CrossLinkProposal] = []
    used_exp: set[int] = set()
    for rtx in refunds:
        r_date = _parse_date(rtx.get("tx_time"))
        r_amt = abs(float(rtx.get("amount") or 0.0))
        if r_date is None or r_amt <= 0:
            continue
        r_plat = str(rtx.get("platform") or "")
        r_acct = str(rtx.get("account_key") or "")
        r_cp = str(rtx.get("counterparty") or "").strip().lower()
        best: tuple[int, dict[str, Any]] | None = None
        for etx in expenses:
            eid = int(etx["id"])
            if eid in used_exp or eid == int(rtx["id"]):
                continue
            if str(etx.get("platform") or "") != r_plat:
                continue
            if r_acct and str(etx.get("account_key") or "") and str(etx.get("account_key") or "") != r_acct:
                continue
            e_date = _parse_date(etx.get("tx_time"))
            if e_date is None:
                continue
            delta = (r_date - e_date).days
            if delta < 0 or delta > 60:
                continue
            e_amt = abs(float(etx.get("amount") or 0.0))
            if r_amt > e_amt + 0.01:
                continue
            exact = abs(e_amt - r_amt) <= 0.01
            e_cp = str(etx.get("counterparty") or "").strip().lower()
            cp_hit = bool(r_cp and e_cp and (r_cp in e_cp or e_cp in r_cp))
            if not exact and not cp_hit:
                continue
            score = (0 if exact else 50) + (0 if cp_hit else 20) + delta
            if best is None or score < best[0]:
                best = (score, etx)
        if best is not None:
            parent = best[1]
            used_exp.add(int(parent["id"]))
            proposals.append(
                CrossLinkProposal(
                    parent_id=int(parent["id"]),
                    child_id=int(rtx["id"]),
                    kind="refund_of",
                    confidence="high",
                    note="同渠道消费退款自动配对",
                    inherited_category=parent.get("eff_category") or parent.get("category_auto"),
                )
            )
    return proposals


def verify_account_balance_chains(all_txs: list[dict[str, Any]]) -> list[dict[str, str]]:
    """按储蓄卡账户独立校验余额链连续性（包含被跨源消重排除的代扣行，确保每张卡账实相符）。"""
    by_acct: dict[str, list[dict[str, Any]]] = {}
    for t in all_txs:
        if str(t.get("platform") or "") not in {"bank", "bank_debit"}:
            continue
        if t.get("balance") is None:
            continue
        akey = str(t.get("account_key") or "debit:bank")
        by_acct.setdefault(akey, []).append(t)

    findings: list[dict[str, str]] = []
    for akey, rows in sorted(by_acct.items()):
        rows.sort(key=lambda r: (str(r.get("tx_time") or ""), int(r["id"])))
        if len(rows) < 2:
            findings.append(
                {
                    "level": "ok",
                    "code": f"balance:{akey}",
                    "message": f"账户 {akey} 最新余额 ¥{round_fen(float(rows[-1]['balance'])):,.2f}（样本 {len(rows)} 笔）",
                }
            )
            continue
        # 仅当账户有连续逐笔余额（如直导储蓄卡 PDF）时检查步进差额
        has_mid = len(rows) >= 3
        if has_mid:
            broken = 0
            for i in range(1, len(rows)):
                prev_b = float(rows[i - 1]["balance"])
                cur_b = float(rows[i]["balance"])
                amt = float(rows[i]["amount"])
                if abs((prev_b + amt) - cur_b) > 0.01:
                    broken += 1
            opening = round_fen(float(rows[0]["balance"]) - float(rows[0]["amount"]))
            closing = round_fen(float(rows[-1]["balance"]))
            if broken == 0:
                findings.append(
                    {
                        "level": "ok",
                        "code": f"balance:{akey}",
                        "message": f"账户 {akey} 余额连续性核平（期初 ¥{opening:,.2f} → 期末 ¥{closing:,.2f}，共 {len(rows)} 笔）",
                    }
                )
            else:
                findings.append(
                    {
                        "level": "warn",
                        "code": f"balance_gap:{akey}",
                        "message": f"账户 {akey} 检测到 {broken} 处余额断档（可能缺少中间月份账单），期末余额 ¥{closing:,.2f}",
                    }
                )
        else:
            opening = round_fen(float(rows[0]["balance"]))
            closing = round_fen(float(rows[-1]["balance"]))
            findings.append(
                {
                    "level": "ok",
                    "code": f"balance:{akey}",
                    "message": f"账户 {akey} 期初 ¥{opening:,.2f} → 期末 ¥{closing:,.2f}",
                }
            )
    return findings
