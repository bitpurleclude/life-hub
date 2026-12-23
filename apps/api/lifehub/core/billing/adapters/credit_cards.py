# -*- coding: utf-8 -*-
"""信用卡电子账单适配器（纯函数）：统一适配招行 HTML、工行 HTML 与工行加密 PDF 对账单。"""
from __future__ import annotations

import re

from lifehub.core.billing.types import BillParseError, CanonicalTx, ParsedBatch, ReconcileResult
from lifehub.core.finance import round_fen
from lifehub.core.statements.cmb import (
    CARD_LAST4_RE,
    CYCLE_RE,
    PERIOD_YM_RE,
    YYYYMMDD_RE,
    _extract_due_date,
    _extract_labeled_money,
    _infer_date,
    parse_money,
)
from lifehub.core.statements.icbc import (
    BANK_CODE as ICBC_CODE,
    _classify_icbc_kind,
    _parse_icbc_amount_and_side,
    verify_icbc_statement,
)
from lifehub.core.statements.merchant import clean_merchant
from lifehub.core.statements.types import ParsedStatement, ParsedTx

ICBC_PDF_PARSER_VERSION = "icbc_pdf_v1"

BANK_META = {
    "cmb_credit": ("招商银行", "招行信用卡"),
    "icbc_credit": ("工商银行", "工行信用卡"),
}


def parsed_statement_to_batch(stmt: ParsedStatement) -> ParsedBatch:
    """将既有 ParsedStatement（招行/工行 HTML）无损转换为全渠道统一 ParsedBatch。"""
    institution, label = BANK_META.get(stmt.bank_code, (stmt.bank_code, stmt.bank_code))
    last4s = [t.card_last4 for t in stmt.transactions if t.card_last4]
    primary_last4 = last4s[0] if last4s else ""
    acct_key = f"credit:{stmt.bank_code}:{primary_last4}" if primary_last4 else f"credit:{stmt.bank_code}"
    display_name = f"{label}({primary_last4})" if primary_last4 else label

    txs: list[CanonicalTx] = []
    for t in stmt.transactions:
        tx_acct = f"credit:{stmt.bank_code}:{t.card_last4}" if t.card_last4 else acct_key
        pay_parts = [f"{label}({t.card_last4})" if t.card_last4 else label]
        if t.pay_channel and t.pay_channel != "直刷":
            pay_parts.append(t.pay_channel)
        if t.tx_kind in {"repayment", "deposit"}:
            direction = "transfer"
            signed = abs(round_fen(t.amount_yuan))
        elif t.tx_kind == "transfer":
            direction = "transfer"
            signed = round_fen(t.amount_yuan)
        elif t.tx_kind == "refund":
            direction = "expense"
            signed = abs(round_fen(t.amount_yuan))
        else:
            direction = "expense"
            signed = -abs(round_fen(t.amount_yuan)) if t.amount_yuan != 0 else 0.0

        txs.append(
            CanonicalTx(
                channel=stmt.bank_code,
                account_key=tx_acct,
                tx_time=f"{t.tx_date} 12:00:00",
                posted_date=t.posted_date,
                amount_yuan=signed,
                direction=direction,
                tx_kind=t.tx_kind,
                counterparty=t.merchant,
                raw_merchant=t.raw_merchant,
                item=t.raw_merchant,
                summary=t.summary,
                pay_method="·".join(pay_parts),
                pay_channel=t.pay_channel,
                card_last4=t.card_last4,
                orig_amount=t.orig_amount,
                orig_currency=t.orig_currency,
                raw_row=dict(t.raw_row),
            )
        )

    dates = [t.tx_time[:10] for t in txs]
    return ParsedBatch(
        channel=stmt.bank_code,
        institution=institution,
        account_type="credit",
        account_key=acct_key,
        account_display_name=display_name,
        card_last4=primary_last4,
        bill_period=stmt.bill_period,
        parser_version=stmt.parser_version,
        transactions=tuple(txs),
        currency=stmt.currency,
        cycle_start=stmt.cycle_start,
        cycle_end=stmt.cycle_end,
        due_date=stmt.due_date,
        date_from=stmt.cycle_start or (min(dates) if dates else None),
        date_to=stmt.cycle_end or (max(dates) if dates else None),
        prev_balance_yuan=stmt.prev_balance_yuan,
        new_charges_yuan=stmt.new_charges_yuan,
        payments_credits_yuan=stmt.payments_credits_yuan,
        statement_total_yuan=stmt.statement_total_yuan,
    )


def is_icbc_credit_pdf(full_text: str) -> bool:
    """判断已解密 PDF 文本是否为工商银行信用卡/牡丹卡对账单。"""
    head = (full_text or "")[:4000]
    has_icbc = ("工商银行" in head) or ("牡丹卡" in head) or ("ICBC" in head.upper())
    has_credit = any(k in head for k in ("牡丹卡对账单", "信用卡对账单", "电子对账单", "本期应还款额", "最低还款额", "贷记卡"))
    return has_icbc and has_credit


def parse_icbc_pdf_statement(
    full_text: str,
    pages_tables: tuple[tuple[tuple[str, ...], ...], ...],
    *,
    filename: str = "",
) -> tuple[ParsedBatch, ReconcileResult]:
    """解析工行信用卡解密 PDF（优先表格行，无表格时回退文本行）并核平应还总额。"""
    rows: list[list[str]] = [list(r) for page_rows in pages_tables for r in page_rows if any(c.strip() for c in r)]

    cycle_start: str | None = None
    cycle_end: str | None = None
    bill_period = ""
    if m_cycle := CYCLE_RE.search(full_text):
        sy, sm, sd, ey, em, ed = (int(m_cycle.group(i)) for i in range(1, 7))
        cycle_start = f"{sy:04d}-{sm:02d}-{sd:02d}"
        cycle_end = f"{ey:04d}-{em:02d}-{ed:02d}"
        bill_period = f"{ey:04d}-{em:02d}"
    if not bill_period:
        if m_ym := (PERIOD_YM_RE.search(full_text) or PERIOD_YM_RE.search(filename)):
            bill_period = f"{int(m_ym.group(1)):04d}-{int(m_ym.group(2)):02d}"
    if not bill_period:
        m_num = re.search(r"(20\d{2})[-_]?([01]\d)", filename)
        if m_num and 1 <= int(m_num.group(2)) <= 12:
            bill_period = f"{m_num.group(1)}-{m_num.group(2)}"
    if not bill_period:
        raise BillParseError("未能从工行 PDF 账单识别账期", channel=ICBC_CODE, parser_version=ICBC_PDF_PARSER_VERSION)

    due_date = _extract_due_date(full_text, rows, cycle_end, bill_period)
    prev_balance = _extract_labeled_money(full_text, rows, ("上期账单余额", "上期余额", "上期应还款额"))
    new_charges = _extract_labeled_money(full_text, rows, ("本期新增应还款额", "本期支出总额", "本期消费金额"))
    payments_credits = _extract_labeled_money(full_text, rows, ("本期已还款额", "本期存入总额", "本期还款金额"))
    statement_total = _extract_labeled_money(full_text, rows, ("本期应还款额", "本期应还金额", "应还款总额", "贷记卡余额"))
    min_payment = _extract_labeled_money(full_text, rows, ("最低还款额", "本期最低还款额"))

    if statement_total is None:
        raise BillParseError(
            f"未能从工行 {bill_period} PDF 账单识别「本期应还款额」",
            channel=ICBC_CODE,
            bill_period=bill_period,
            parser_version=ICBC_PDF_PARSER_VERSION,
        )

    txs: list[ParsedTx] = []

    def _try_parse_row(row: list[str]) -> None:
        cleaned = [c.strip() for c in row if c.strip()]
        if len(cleaned) < 4:
            return
        offset = 0
        card_last4 = ""
        if CARD_LAST4_RE.fullmatch(cleaned[0]) and not YYYYMMDD_RE.match(cleaned[0]):
            card_last4 = cleaned[0]
            offset = 1
        elif len(cleaned[0]) >= 4 and CARD_LAST4_RE.fullmatch(cleaned[0][-4:]) and "*" in cleaned[0]:
            card_last4 = cleaned[0][-4:]
            offset = 1
        if len(cleaned) < offset + 3:
            return
        tx_date = _infer_date(cleaned[offset], cycle_start=cycle_start, cycle_end=cycle_end, bill_period=bill_period)
        if tx_date is None:
            return
        posted_date = _infer_date(cleaned[offset + 1], cycle_start=cycle_start, cycle_end=cycle_end, bill_period=bill_period)
        if posted_date is not None and len(cleaned) >= offset + 5:
            tx_type = cleaned[offset + 2]
            desc_cell = cleaned[offset + 3]
            amt_cell = cleaned[-1]
            orig_cell = cleaned[offset + 4] if len(cleaned) >= offset + 6 else ""
        elif posted_date is not None and len(cleaned) == offset + 4:
            tx_type = ""
            desc_cell = cleaned[offset + 2]
            amt_cell = cleaned[-1]
            orig_cell = ""
        else:
            tx_type = cleaned[offset + 1] if len(cleaned) >= offset + 4 else ""
            desc_cell = cleaned[offset + 2] if len(cleaned) >= offset + 4 else cleaned[offset + 1]
            amt_cell = cleaned[-1]
            orig_cell = ""

        abs_amt, side = _parse_icbc_amount_and_side(amt_cell)
        if abs_amt is None:
            return
        tx_kind = _classify_icbc_kind(tx_type, desc_cell, side)
        pay_channel, merchant = clean_merchant(desc_cell)
        lh_amount = round_fen(abs_amt) if tx_kind in {"repayment", "deposit", "refund"} else round_fen(-abs_amt)

        orig_amt: float | None = None
        orig_cur = "CNY"
        if orig_cell:
            m_cur = re.search(r"\b(USD|EUR|JPY|GBP|HKD|AUD|CAD|SGD)\b", orig_cell.upper())
            if m_cur:
                orig_cur = m_cur.group(1)
                orig_amt = parse_money(orig_cell)

        txs.append(
            ParsedTx(
                card_last4=card_last4,
                tx_date=tx_date,
                posted_date=posted_date,
                amount_yuan=lh_amount,
                orig_amount=abs(orig_amt) if orig_amt is not None else None,
                orig_currency=orig_cur,
                tx_kind=tx_kind,
                raw_merchant=desc_cell,
                pay_channel=pay_channel,
                merchant=merchant,
                summary=tx_type or ("存入" if side == "credit" else "消费"),
                raw_row={"cols": cleaned, "side": side},
            )
        )

    for row in rows:
        _try_parse_row(row)

    # 无框线 PDF 兜底：逐行按空白拆解
    if not txs:
        line_re = re.compile(
            r"^(?:(\d{4})\s+)?(\d{4}[-/]\d{2}[-/]\d{2})\s+(?:(\d{4}[-/]\d{2}[-/]\d{2})\s+)?(.+?)\s+"
            r"([+-]?\d[\d,]*\.\d{2}(?:\s*[(（](?:支出|存入|借|贷|DR|CR)[)）]|/(?:支出|存入))?)$"
        )
        for line in full_text.splitlines():
            m = line_re.match(line.strip())
            if not m:
                continue
            parts = [p for p in (m.group(1), m.group(2), m.group(3), m.group(4), m.group(5)) if p]
            _try_parse_row(parts)

    if not txs and abs(statement_total) > 0.01:
        raise BillParseError(
            f"工行 {bill_period} PDF 账单应还 {statement_total:.2f} 元但未解析到明细",
            channel=ICBC_CODE,
            bill_period=bill_period,
            parser_version=ICBC_PDF_PARSER_VERSION,
        )

    stmt = ParsedStatement(
        bank_code=ICBC_CODE,
        bill_period=bill_period,
        cycle_start=cycle_start,
        cycle_end=cycle_end,
        due_date=due_date,
        currency="CNY",
        prev_balance_yuan=prev_balance,
        new_charges_yuan=new_charges,
        payments_credits_yuan=payments_credits,
        statement_total_yuan=statement_total,
        min_payment_yuan=min_payment,
        parser_version=ICBC_PDF_PARSER_VERSION,
        transactions=tuple(txs),
    )
    return parsed_statement_to_batch(stmt), verify_icbc_statement(stmt)
