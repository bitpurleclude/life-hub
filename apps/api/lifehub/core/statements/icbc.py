# -*- coding: utf-8 -*-
"""工商银行信用卡（牡丹卡）电子对账单解析器（纯函数，支持传统应还式与多币种余额式 HTML 模板）。"""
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
PARSER_VERSION = "icbc_html_v2"

CREDIT_MARKERS = ("存入", "贷", "CR", "还款", "退货", "退款", "转入", "汇入")
DEBIT_MARKERS = ("支出", "借", "DR", "消费")
REPAY_KEYWORDS = ("还款", "自动还款", "约定还款", "网银还款", "转账还款")
TRANSFER_KEYWORDS = ("个人购汇", "购汇", "结汇", "换汇")
DEPOSIT_KEYWORDS = ("存入", "溢缴款", "转入", "汇入", "存款")
REFUND_KEYWORDS = ("退货", "退款", "冲正", "退税")
FEE_KEYWORDS = ("年费", "利息", "违约金", "手续费", "滞纳金")
INSTALLMENT_KEYWORDS = ("分期",)

CURRENCY_NAME_MAP: tuple[tuple[tuple[str, ...], str], ...] = (
    (("人民币", "本位币", "RMB", "CNY"), "CNY"),
    (("美元", "USD"), "USD"),
    (("新加坡元", "SGD"), "SGD"),
    (("欧元", "EUR"), "EUR"),
    (("港币", "港元", "HKD"), "HKD"),
    (("日元", "JPY"), "JPY"),
    (("英镑", "GBP"), "GBP"),
    (("澳大利亚元", "澳元", "AUD"), "AUD"),
    (("加拿大元", "加元", "CAD"), "CAD"),
    (("瑞士法郎", "CHF"), "CHF"),
    (("新西兰元", "NZD"), "NZD"),
    (("泰铢", "THB"), "THB"),
    (("韩元", "KRW"), "KRW"),
    (("澳门元", "MOP"), "MOP"),
)


def is_icbc_statement(doc: EmailDocument) -> bool:
    """判断邮件是否为工商银行信用卡/牡丹卡电子对账单（兼容转发邮件）。"""
    haystack = "\n".join((doc.sender, doc.subject, doc.normalized_subject, doc.html_body[:8000], doc.text_body[:4000]))
    has_icbc = ("工商银行" in haystack) or ("牡丹卡" in haystack) or ("icbc.com.cn" in haystack.lower())
    has_bill = any(k in haystack for k in ("牡丹卡对账单", "信用卡电子对账单", "电子对账单", "对账单", "本期应还款额"))
    return has_icbc and has_bill


def _detect_currency_code(text: str) -> str | None:
    s = (text or "").strip().upper()
    if not s:
        return None
    for kws, code in CURRENCY_NAME_MAP:
        if any(k.upper() in s for k in kws):
            return code
    return None


def _parse_icbc_amount_and_side(cell: str) -> tuple[float | None, str | None]:
    """解析工行金额单元格（如 '128.50(支出)'、'500.00(存入)'、'RMB 32.00/支出'、'300.00/RMB(存入)'）。"""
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


def _extract_cell_currency(cell: str, fallback: str = "CNY") -> str:
    s = (cell or "").strip().upper()
    m = re.search(r"/\s*([A-Z]{3})\b", s) or re.search(r"\b(RMB|CNY|USD|EUR|SGD|HKD|JPY|GBP|AUD|CAD|CHF|NZD|THB|KRW|MOP)\b", s)
    if m:
        cur = m.group(1)
        return "CNY" if cur == "RMB" else cur
    return fallback


def _classify_icbc_kind(tx_type: str, merchant: str, side: str | None) -> TxKind:
    combined = f"{tx_type} {merchant}"
    if any(k in combined for k in TRANSFER_KEYWORDS):
        return "transfer"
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


def _parse_currency_summaries(rows: list[list[str]]) -> tuple[dict[str, dict[str, float]], str]:
    """解析工行「本期交易汇总」多币种余额表，返回 (currency_summaries, primary_last4)。"""
    summaries: dict[str, dict[str, float]] = {}
    primary_last4 = ""
    in_summary = False
    cur_code: str | None = None
    cur_single_card: dict[str, float] | None = None

    for row in rows:
        joined = re.sub(r"\s+", "", " ".join(row))
        if "本期交易汇总" in joined:
            in_summary = True
            continue
        if in_summary and "交易明细" in joined:
            break
        if not in_summary:
            continue
        if "上期余额" in joined and "本期收入" in joined and "本期支出" in joined:
            continue

        if len(row) == 1:
            cell = row[0].strip()
            detected = _detect_currency_code(cell)
            if detected:
                if cur_code and cur_code not in summaries and cur_single_card is not None:
                    summaries[cur_code] = cur_single_card
                cur_code = detected
                cur_single_card = None
            continue

        if len(row) >= 5 and cur_code:
            label = row[0].strip()
            opening = parse_money(row[1])
            income = parse_money(row[2])
            expense = parse_money(row[3])
            closing = parse_money(row[4])
            if opening is None or income is None or expense is None or closing is None:
                continue
            vals = {
                "opening": round_fen(opening),
                "income": round_fen(income),
                "expense": round_fen(expense),
                "closing": round_fen(closing),
            }
            if "合计" in label:
                summaries[cur_code] = vals
                cur_single_card = None
            elif CARD_LAST4_RE.fullmatch(label):
                if not primary_last4:
                    primary_last4 = label
                cur_single_card = vals

    if cur_code and cur_code not in summaries and cur_single_card is not None:
        summaries[cur_code] = cur_single_card
    return summaries, primary_last4


def _apply_fx_rates(raw_txs: list[dict]) -> list[ParsedTx]:
    """用同账单内的购汇/结汇记录推导真实成交汇率（同日优先，其次账单加权平均）折算外币明细。"""
    # 收集同账单购汇配对信息
    cny_ex_by_date: dict[str, float] = {}
    cny_ex_total = 0.0
    fx_ex_by_date: dict[tuple[str, str], float] = {}
    fx_ex_total: dict[str, float] = {}

    for item in raw_txs:
        if item["tx_kind"] != "transfer":
            continue
        cur = item["currency"]
        amt = abs(item["orig_amt"])
        if cur == "CNY" and item["side"] == "debit":
            cny_ex_by_date[item["tx_date"]] = round_fen(cny_ex_by_date.get(item["tx_date"], 0.0) + amt)
            cny_ex_total = round_fen(cny_ex_total + amt)
        elif cur != "CNY" and item["side"] == "credit":
            key = (item["tx_date"], cur)
            fx_ex_by_date[key] = round_fen(fx_ex_by_date.get(key, 0.0) + amt)
            fx_ex_total[cur] = round_fen(fx_ex_total.get(cur, 0.0) + amt)

    fx_currencies_seen = set(fx_ex_total.keys())
    # 仅在同账单只有一种外币购汇时，才安全用总人民币购汇额计算加权平均汇率
    single_fx_cur = next(iter(fx_currencies_seen)) if len(fx_currencies_seen) == 1 else None

    out: list[ParsedTx] = []
    for item in raw_txs:
        cur = item["currency"]
        orig_abs = abs(item["orig_amt"])
        side = item["side"]
        tx_kind: TxKind = item["tx_kind"]
        sign = 1.0 if side == "credit" else -1.0
        raw_row = dict(item["raw_row"])
        raw_row["tx_currency"] = cur
        raw_row["tx_side"] = side
        raw_row["orig_side_amount"] = round_fen(sign * orig_abs)

        if cur == "CNY":
            lh_amount = round_fen(sign * orig_abs)
            out.append(
                ParsedTx(
                    card_last4=item["card_last4"],
                    tx_date=item["tx_date"],
                    posted_date=item["posted_date"],
                    amount_yuan=lh_amount,
                    orig_amount=item.get("orig_cell_amount"),
                    orig_currency=item.get("orig_cell_currency") or "CNY",
                    tx_kind=tx_kind,
                    raw_merchant=item["desc_cell"],
                    pay_channel=item["pay_channel"],
                    merchant=item["merchant"],
                    summary=item["summary"],
                    raw_row=raw_row,
                )
            )
            continue

        # 外币交易：尝试用同日购汇或账单加权平均购汇汇率折算人民币
        rate: float | None = None
        rate_source = "unconverted"
        day_fx = fx_ex_by_date.get((item["tx_date"], cur), 0.0)
        day_cny = cny_ex_by_date.get(item["tx_date"], 0.0)
        if day_fx > 0 and day_cny > 0 and (
            len({c for d, c in fx_ex_by_date if d == item["tx_date"]}) == 1
        ):
            rate = day_cny / day_fx
            rate_source = "same_day_exchange"
        elif single_fx_cur == cur and fx_ex_total[cur] > 0 and cny_ex_total > 0:
            rate = cny_ex_total / fx_ex_total[cur]
            rate_source = "statement_avg_exchange"

        if rate is not None:
            lh_amount = round_fen(sign * orig_abs * rate)
            raw_row["fx_rate"] = round(rate, 6)
            raw_row["fx_rate_source"] = rate_source
        else:
            lh_amount = 0.0
            raw_row["fx_unconverted"] = True
            raw_row["fx_rate_source"] = "unconverted"

        if tx_kind == "transfer":
            raw_row["fx_exchange_leg"] = True

        out.append(
            ParsedTx(
                card_last4=item["card_last4"],
                tx_date=item["tx_date"],
                posted_date=item["posted_date"],
                amount_yuan=lh_amount,
                orig_amount=orig_abs,
                orig_currency=cur,
                tx_kind=tx_kind,
                raw_merchant=item["desc_cell"],
                pay_channel=item["pay_channel"],
                merchant=item["merchant"],
                summary=item["summary"],
                raw_row=raw_row,
            )
        )
    return out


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
    currency_summaries, _summary_last4 = _parse_currency_summaries(rows)

    prev_balance = _extract_labeled_money(full_text, rows, ("上期账单余额", "上期余额", "上期应还款额"))
    new_charges = _extract_labeled_money(full_text, rows, ("本期新增应还款额", "本期支出总额", "本期消费金额"))
    payments_credits = _extract_labeled_money(full_text, rows, ("本期已还款额", "本期存入总额", "本期还款金额"))
    statement_total = _extract_labeled_money(full_text, rows, ("本期应还款额", "本期应还金额", "应还款总额", "贷记卡余额"))
    min_payment = _extract_labeled_money(full_text, rows, ("最低还款额", "本期最低还款额"))

    # 兼容零欠款/多币种溢缴款余额式工行 HTML 账单（「本期交易汇总」表）
    if statement_total is None and "CNY" in currency_summaries:
        cny_sum = currency_summaries["CNY"]
        prev_balance = round_fen(-cny_sum["opening"])
        payments_credits = round_fen(cny_sum["income"])
        new_charges = round_fen(cny_sum["expense"])
        statement_total = round_fen(-cny_sum["closing"])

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

    # 解析工行明细表：区分「人民币(本位币) 交易明细」与「外币交易明细」
    raw_txs: list[dict] = []
    in_detail = False
    section_currency = "CNY"
    for row in rows:
        joined = " ".join(row)
        compact = re.sub(r"\s+", "", joined)
        if "交易明细" in compact and len(row) == 1:
            if "外币" in compact:
                section_currency = "FOREIGN"
            elif "人民币" in compact or "本位币" in compact:
                section_currency = "CNY"
            continue
        if ("交易日" in joined or "交易日期" in joined) and ("商户" in joined or "摘要" in joined) and ("金额" in joined):
            in_detail = True
            continue
        if not in_detail:
            continue
        if len(row) == 1:
            cell = row[0].strip()
            if "主卡" in cell or "副卡" in cell or "附卡" in cell:
                continue
            detected = _detect_currency_code(cell)
            if detected:
                section_currency = detected
                continue
            if "信息" in cell or "重要提示" in cell or "温馨提示" in cell:
                in_detail = False
                continue
            continue
        if len(row) < 5:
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
        if side is None:
            side = "credit" if tx_kind in {"repayment", "deposit", "refund"} else "debit"

        fallback_cur = "CNY" if section_currency in {"CNY", "FOREIGN"} else section_currency
        tx_currency = _extract_cell_currency(amt_cell, fallback=fallback_cur)
        orig_cell_cur = "CNY"
        orig_cell_amt: float | None = None
        if orig_cell:
            m_cur = re.search(r"\b(USD|EUR|JPY|GBP|HKD|AUD|CAD|SGD|CHF|NZD|THB|KRW|MOP)\b", orig_cell.upper())
            if m_cur:
                orig_cell_cur = m_cur.group(1)
                parsed_orig = parse_money(orig_cell)
                orig_cell_amt = abs(parsed_orig) if parsed_orig is not None else None
                if tx_currency == "CNY" and section_currency != "CNY":
                    tx_currency = orig_cell_cur

        pay_channel, merchant = clean_merchant(desc_cell)
        raw_txs.append(
            {
                "card_last4": card_last4,
                "tx_date": tx_date,
                "posted_date": posted_date,
                "orig_amt": abs_amt,
                "side": side,
                "currency": tx_currency,
                "orig_cell_currency": orig_cell_cur,
                "orig_cell_amount": orig_cell_amt,
                "tx_kind": tx_kind,
                "desc_cell": desc_cell,
                "pay_channel": pay_channel,
                "merchant": merchant,
                "summary": tx_type or ("存入" if side == "credit" else "消费"),
                "raw_row": {"cols": row, "side": side},
            }
        )

    txs = _apply_fx_rates(raw_txs)

    if not txs and has_pdf and abs(statement_total) > 0.01:
        raise StatementParseError(
            f"工行 {bill_period} 账单正文未见明细表（含 PDF 附件），原件已留档待 PDF 解析器适配",
            bank_code=BANK_CODE,
            bill_period=bill_period,
            parser_version=PARSER_VERSION,
        )
    if not txs and abs(statement_total) > 0.01 and not currency_summaries:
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
        currency_summaries=currency_summaries,
    )


def verify_icbc_statement(stmt: ParsedStatement) -> ReconcileResult:
    """核平工行信用卡账单金额（多币种余额式逐币种核平；传统应还式按应还款额核平）。"""
    if stmt.currency_summaries:
        by_cur: dict[str, list[float]] = {}
        for tx in stmt.transactions:
            cur = str(tx.raw_row.get("tx_currency") or tx.orig_currency or "CNY").upper()
            amt = tx.raw_row.get("orig_side_amount")
            if amt is None:
                amt = tx.amount_yuan if cur == "CNY" else (tx.orig_amount or 0.0)
            by_cur.setdefault(cur, []).append(float(amt))

        mismatches: list[str] = []
        parts: list[str] = []
        cny_computed = 0.0
        cny_expected = 0.0
        cny_diff = 0.0

        for cur, summary in stmt.currency_summaries.items():
            opening = float(summary["opening"])
            closing = float(summary["closing"])
            delta = round_fen(sum(by_cur.get(cur, ())))
            computed = round_fen(opening + delta)
            diff = round_fen(computed - closing)
            parts.append(f"{cur}: {opening:.2f}{delta:+.2f}={computed:.2f} vs {closing:.2f}")
            if abs(diff) > 0.01:
                mismatches.append(f"{cur}差额{diff:+.2f}")
            if cur == "CNY":
                cny_computed = round_fen(-computed)
                cny_expected = round_fen(-closing)
                cny_diff = round_fen(cny_computed - cny_expected)

        ok = not mismatches
        formula = "；".join(parts)
        msg = (
            f"工行 {stmt.bill_period} 多币种账单已核平（{len(stmt.currency_summaries)} 币种，RMB差额 {cny_diff:.2f} 元）"
            if ok
            else f"工行 {stmt.bill_period} 多币种账单未核平（{', '.join(mismatches)}）：{formula}"
        )
        return ReconcileResult(
            ok=ok,
            parsed_net_yuan=cny_computed,
            expected_yuan=cny_expected,
            diff_yuan=cny_diff,
            formula=formula,
            message=msg,
        )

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
