# -*- coding: utf-8 -*-
"""工商银行信用卡（牡丹卡）电子对账单解析器（协议预留 + 标准 HTML 结构实现，支持 0 额度溢缴款与多币种）。"""
from __future__ import annotations

import re

from lifehub.core.finance import round_fen
from lifehub.core.statements.cmb import (
    CARD_LAST4_RE,
    CYCLE_RE,
    PERIOD_YM_RE,
    YYYYMMDD_RE,
    _RowExtractor,
    _extract_due_date,
    _extract_labeled_money,
    _infer_date,
    parse_money,
)
from lifehub.core.statements.merchant import clean_merchant
from lifehub.core.statements.types import (
    EmailDocument,
    ParsedStatement,
    ParsedTx,
    ReconcileResult,
    StatementParseError,
    TxKind,
)

BANK_CODE = "icbc_credit"
PARSER_VERSION = "icbc_html_v1"

CREDIT_MARKERS = ("存入", "贷", "CR", "还款", "退货", "退款", "转入")
DEBIT_MARKERS = ("支出", "借", "DR", "消费")
REPAY_KEYWORDS = ("还款", "自动还款", "约定还款", "网银还款", "转账还款")
DEPOSIT_KEYWORDS = ("存入", "溢缴款", "转入", "存款")
REFUND_KEYWORDS = ("退货", "退款", "冲正", "退税")
FEE_KEYWORDS = ("年费", "利息", "违约金", "手续费", "滞纳金")
INSTALLMENT_KEYWORDS = ("分期",)


def is_icbc_statement(doc: EmailDocument) -> bool:
    """判断邮件是否为工商银行信用卡/牡丹卡电子对账单（兼容转发邮件）。"""
    haystack = "\n".join((doc.sender, doc.subject, doc.normalized_subject, doc.html_body[:8000], doc.text_body[:4000]))
    has_icbc = ("工商银行" in haystack) or ("牡丹卡" in haystack) or ("icbc.com.cn" in haystack.lower())
    has_bill = any(k in haystack for k in ("牡丹卡对账单", "信用卡电子对账单", "电子对账单", "对账单", "本期应还款额"))
    return has_icbc and has_bill


def _parse_icbc_amount_and_side(cell: str) -> tuple[float | None, str | None]:
    """解析工行金额单元格（如 '128.50(支出)'、'500.00(存入)'、'RMB 32.00/支出'、'-50.00'）。"""
    s = (cell or "").strip()
    if not s:
        return (None, None)
    val = parse_money(s)
    if val is None:
        return (None, None)
    side: str | None = None
    if any(k in s for k in CREDIT_MARKERS):
        side = "credit"
    elif any(k in s for k in DEBIT_MARKERS):
        side = "debit"
    elif val < 0:
        side = "credit"
    return (abs(val), side)


def _classify_icbc_kind(tx_type: str, merchant: str, side: str | None) -> TxKind:
    combined = f"{tx_type} {merchant}"
    if any(k in combined for k in REPAY_KEYWORDS):
        return "repayment"
    if any(k in combined for k in REFUND_KEYWORDS):
        return "refund"
    if any(k in combined for k in FEE_KEYWORDS):
        return "fee"
    if any(k in combined for k in INSTALLMENT_KEYWORDS):
        return "installment"
    if side == "credit":
        if any(k in combined for k in DEPOSIT_KEYWORDS):
            return "deposit"
        return "repayment"
    return "expense"


def parse_icbc_statement(doc: EmailDocument) -> ParsedStatement:
    """解析工商银行信用卡电子对账单；若邮件仅为加密 PDF 附件，明确报错保留原件待后续 PDF 适配。"""
    has_pdf = any(a.filename.lower().endswith(".pdf") or "pdf" in a.content_type.lower() for a in doc.attachments)
    source_html = doc.html_body or doc.text_body
    if not source_html.strip():
        if has_pdf:
            raise StatementParseError(
                "工行对账单仅含 PDF 附件，暂未启用 PDF 解密解析器，原件已保留待后续适配",
                bank_code=BANK_CODE,
                parser_version=PARSER_VERSION,
            )
        raise StatementParseError("工行对账单正文为空", bank_code=BANK_CODE, parser_version=PARSER_VERSION)

    parser = _RowExtractor()
    parser.feed(source_html)
    rows = parser.rows
    full_text = re.sub(r"[ \t]+", " ", "".join(parser.text_chunks))

    cycle_start: str | None = None
    cycle_end: str | None = None
    bill_period = ""
    m_cycle = CYCLE_RE.search(full_text)
    if m_cycle:
        sy, sm, sd, ey, em, ed = (int(m_cycle.group(i)) for i in range(1, 7))
        cycle_start = f"{sy:04d}-{sm:02d}-{sd:02d}"
        cycle_end = f"{ey:04d}-{em:02d}-{ed:02d}"
        bill_period = f"{ey:04d}-{em:02d}"
    if not bill_period:
        m_ym = PERIOD_YM_RE.search(doc.normalized_subject) or PERIOD_YM_RE.search(full_text)
        if m_ym:
            bill_period = f"{int(m_ym.group(1)):04d}-{int(m_ym.group(2)):02d}"
    if not bill_period:
        raise StatementParseError(
            "未能从工行账单识别账单周期或月份（如为 PDF 附件或新版模板，原件已保留待适配）",
            bank_code=BANK_CODE,
            parser_version=PARSER_VERSION,
        )

    due_date = _extract_due_date(full_text, rows, cycle_end, bill_period)
    prev_balance = _extract_labeled_money(full_text, rows, ("上期账单余额", "上期余额", "上期应还款额"))
    new_charges = _extract_labeled_money(full_text, rows, ("本期新增应还款额", "本期支出总额", "本期消费金额"))
    payments_credits = _extract_labeled_money(full_text, rows, ("本期已还款额", "本期存入总额", "本期还款金额"))
    statement_total = _extract_labeled_money(full_text, rows, ("本期应还款额", "本期应还金额", "应还款总额", "贷记卡余额"))
    min_payment = _extract_labeled_money(full_text, rows, ("最低还款额", "本期最低还款额"))

    if statement_total is None:
        if has_pdf:
            raise StatementParseError(
                f"工行 {bill_period} 账单正文未见 HTML 汇总表（检测到 PDF 附件），原件已留档待 PDF 解析器适配",
                bank_code=BANK_CODE,
                bill_period=bill_period,
                parser_version=PARSER_VERSION,
            )
        raise StatementParseError(
            f"未能从工行 {bill_period} 账单识别「本期应还款额」",
            bank_code=BANK_CODE,
            bill_period=bill_period,
            parser_version=PARSER_VERSION,
        )

    # 解析工行明细表：典型列序 [卡号后四位, 交易日, 记账日, 交易类型, 商户名称/摘要, 交易金额/币种, 记账金额/币种]
    txs: list[ParsedTx] = []
    in_detail = False
    for row in rows:
        joined = " ".join(row)
        if ("交易日" in joined or "交易日期" in joined) and ("商户" in joined or "摘要" in joined) and ("金额" in joined):
            in_detail = True
            continue
        if not in_detail or len(row) < 5:
            continue

        # 探测卡号后四位列偏移（有些版本第 0 列是卡号末四位，有些版本第 0 列直接是交易日）
        offset = 0
        card_last4 = ""
        if CARD_LAST4_RE.fullmatch(row[0].strip()) and not YYYYMMDD_RE.match(row[0].strip()):
            card_last4 = row[0].strip()
            offset = 1
        elif len(row[0].strip()) >= 4 and CARD_LAST4_RE.fullmatch(row[0].strip()[-4:]) and "*" in row[0]:
            card_last4 = row[0].strip()[-4:]
            offset = 1

        if len(row) < offset + 4:
            continue
        tx_date = _infer_date(row[offset], cycle_start=cycle_start, cycle_end=cycle_end, bill_period=bill_period)
        if tx_date is None:
            continue
        posted_date = _infer_date(row[offset + 1], cycle_start=cycle_start, cycle_end=cycle_end, bill_period=bill_period)
        if posted_date is not None and len(row) >= offset + 5:
            tx_type = row[offset + 2].strip()
            desc_cell = row[offset + 3].strip()
            amt_cell = row[-1].strip()
            orig_cell = row[offset + 4].strip() if len(row) >= offset + 6 else ""
        else:
            tx_type = row[offset + 1].strip()
            desc_cell = row[offset + 2].strip()
            amt_cell = row[-1].strip()
            orig_cell = ""

        abs_amt, side = _parse_icbc_amount_and_side(amt_cell)
        if abs_amt is None:
            continue
        tx_kind = _classify_icbc_kind(tx_type, desc_cell, side)
        pay_channel, merchant = clean_merchant(desc_cell)

        if tx_kind in {"repayment", "deposit", "refund"}:
            lh_amount = round_fen(abs_amt)
        else:
            lh_amount = round_fen(-abs_amt)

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
                raw_row={"cols": row, "side": side},
            )
        )

    if not txs and has_pdf and abs(statement_total) > 0.01:
        raise StatementParseError(
            f"工行 {bill_period} 账单正文未见明细表（含 PDF 附件），原件已留档待 PDF 解析器适配",
            bank_code=BANK_CODE,
            bill_period=bill_period,
            parser_version=PARSER_VERSION,
        )
    if not txs and abs(statement_total) > 0.01:
        raise StatementParseError(
            f"工行 {bill_period} 账单应还 {statement_total:.2f} 元但未解析到任何交易明细（可能模板未匹配）",
            bank_code=BANK_CODE,
            bill_period=bill_period,
            parser_version=PARSER_VERSION,
        )

    return ParsedStatement(
        bank_code=BANK_CODE,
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
        parser_version=PARSER_VERSION,
        transactions=tuple(txs),
    )


def verify_icbc_statement(stmt: ParsedStatement) -> ReconcileResult:
    """核平工行信用卡账单金额（支持 0 额度卡余额为 0 或溢缴款负应还场景）。"""
    bill_delta = round_fen(sum(-tx.amount_yuan for tx in stmt.transactions))
    if stmt.prev_balance_yuan is not None:
        computed = round_fen(stmt.prev_balance_yuan + bill_delta)
        diff = round_fen(computed - stmt.statement_total_yuan)
        ok = abs(diff) <= 0.01
        formula = f"上期余额 {stmt.prev_balance_yuan:.2f} + 明细净变动 {bill_delta:+.2f} = {computed:.2f} vs 本期应还 {stmt.statement_total_yuan:.2f}"
        msg = f"工行 {stmt.bill_period} 账单已核平（差额 {diff:.2f} 元）" if ok else f"工行 {stmt.bill_period} 账单未核平：{formula}，差额 {diff:+.2f} 元"
        return ReconcileResult(ok=ok, parsed_net_yuan=computed, expected_yuan=stmt.statement_total_yuan, diff_yuan=diff, formula=formula, message=msg)

    diff = round_fen(bill_delta - stmt.statement_total_yuan)
    ok = abs(diff) <= 0.01
    formula = f"明细净变动 {bill_delta:.2f} vs 本期应还 {stmt.statement_total_yuan:.2f}"
    msg = f"工行 {stmt.bill_period} 账单已核平（差额 {diff:.2f} 元）" if ok else f"工行 {stmt.bill_period} 账单未核平：{formula}，差额 {diff:+.2f} 元"
    return ReconcileResult(ok=ok, parsed_net_yuan=bill_delta, expected_yuan=stmt.statement_total_yuan, diff_yuan=diff, formula=formula, message=msg)
