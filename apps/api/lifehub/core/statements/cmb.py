# -*- coding: utf-8 -*-
"""招商银行信用卡电子账单 HTML 解析器（纯函数，标准库 html.parser 实现）。"""
from __future__ import annotations

import re
from datetime import date
from html.parser import HTMLParser

from lifehub.core.finance import round_fen
from lifehub.core.statements.merchant import clean_merchant
from lifehub.core.statements.types import (
    EmailDocument,
    ParsedStatement,
    ParsedTx,
    ReconcileResult,
    StatementParseError,
    TxKind,
)

BANK_CODE = "cmb_credit"
PARSER_VERSION = "cmb_html_v1"

MONEY_RE = re.compile(r"([+-]?\s*[¥￥$]?\s*\d{1,3}(?:,\d{3})*(?:\.\d{1,2})?|[+-]?\s*[¥￥$]?\s*\d+(?:\.\d{1,2})?)")
MMDD_RE = re.compile(r"^(\d{1,2})[/.-](\d{1,2})$")
YYYYMMDD_RE = re.compile(r"^(\d{4})[/.-](\d{1,2})[/.-](\d{1,2})$")
CARD_LAST4_RE = re.compile(r"^\d{4}$")
CYCLE_RE = re.compile(
    r"(\d{4})\s*[/年.-]\s*(\d{1,2})\s*[/月.-]\s*(\d{1,2})日?\s*[-~～至到—]+\s*(\d{4})\s*[/年.-]\s*(\d{1,2})\s*[/月.-]\s*(\d{1,2})日?"
)
PERIOD_YM_RE = re.compile(r"(\d{4})\s*年\s*(\d{1,2})\s*月")
FOREIGN_AMT_RE = re.compile(r"([+-]?\d[\d,]*(?:\.\d+)?)\s*\(?([A-Z]{3})\)?|([A-Z]{3})\s*([+-]?\d[\d,]*(?:\.\d+)?)")

SECTION_KIND_MAP: tuple[tuple[tuple[str, ...], TxKind], ...] = (
    (("还款", "自动还款", "转入"), "repayment"),
    (("退款", "退货", "冲正"), "refund"),
    (("分期",), "installment"),
    (("费用", "利息", "年费", "滞纳金", "违约金"), "fee"),
    (("取现", "预借现金"), "expense"),
    (("消费",), "expense"),
)

REPAYMENT_HINTS = ("还款", "掌上生活还款", "自动还款", "银联跨行还款", "转账还款", "支付宝还款", "微信还款")
REFUND_HINTS = ("退款", "退货", "冲正", "退税", "返还", "退回")
FEE_HINTS = ("年费", "利息", "违约金", "滞纳金", "分期手续费", "手续费", "挂失费")
INSTALLMENT_HINTS = ("分期", "账单分期", "消费分期")


class _RowExtractor(HTMLParser):
    """把 HTML 中的 <tr>/<td>/<th> 按出现顺序提取为文本行，保留块级标题与纯文本流。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[list[str]] = []
        self.text_chunks: list[str] = []
        self._in_skip = 0
        self._cell_stack: list[list[str]] = []
        self._row_stack: list[list[str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t in {"script", "style"}:
            self._in_skip += 1
            return
        if self._in_skip:
            return
        if t == "tr":
            self._row_stack.append([])
        elif t in {"td", "th"}:
            self._cell_stack.append([])
        elif t == "br":
            if self._cell_stack:
                self._cell_stack[-1].append(" ")
            self.text_chunks.append("\n")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in {"script", "style"}:
            self._in_skip = max(0, self._in_skip - 1)
            return
        if self._in_skip:
            return
        if t in {"td", "th"} and self._cell_stack:
            cell_text = re.sub(r"\s+", " ", "".join(self._cell_stack.pop())).strip()
            if self._row_stack:
                self._row_stack[-1].append(cell_text)
        elif t == "tr" and self._row_stack:
            row = [c for c in self._row_stack.pop() if c != ""]
            if row:
                self.rows.append(row)
        elif t in {"p", "div", "li", "h1", "h2", "h3", "h4"}:
            self.text_chunks.append("\n")

    def handle_data(self, data: str) -> None:
        if self._in_skip:
            return
        cleaned = data.replace("\xa0", " ")
        self.text_chunks.append(cleaned)
        if self._cell_stack:
            self._cell_stack[-1].append(cleaned)


def parse_money(raw: str | None) -> float | None:
    if not raw:
        return None
    s = raw.replace("\xa0", " ").replace("￥", "").replace("¥", "").replace("RMB", "").replace("CNY", "").strip()
    m = re.search(r"([+-]?\s*\d{1,3}(?:,\d{3})*(?:\.\d{1,2})?|[+-]?\s*\d+(?:\.\d{1,2})?)", s)
    if not m:
        return None
    val_str = m.group(1).replace(",", "").replace(" ", "")
    try:
        return round_fen(float(val_str))
    except ValueError:
        return None


def is_cmb_statement(doc: EmailDocument) -> bool:
    """判断邮件是否为招商银行信用卡电子账单（兼容转发邮件，不依赖外层发件人；排除每日信用管家）。"""
    haystack = "\n".join((doc.sender, doc.subject, doc.normalized_subject, doc.html_body[:8000], doc.text_body[:4000]))
    if "每日信用管家" in doc.normalized_subject or "每日信用管家" in haystack:
        return False
    has_cmb = ("招商银行" in haystack) or ("cmbchina.com" in haystack.lower())
    has_bill = any(k in haystack for k in ("信用卡电子账单", "电子账单", "本期应还金额", "本期应还款额", "招商银行信用卡"))
    return has_cmb and has_bill


def _infer_date(raw_date: str, *, cycle_start: str | None, cycle_end: str | None, bill_period: str) -> str | None:
    s = (raw_date or "").strip()
    if not s:
        return None
    m_full = YYYYMMDD_RE.match(s)
    if m_full:
        y, mo, d = int(m_full.group(1)), int(m_full.group(2)), int(m_full.group(3))
        return f"{y:04d}-{mo:02d}-{d:02d}"

    m_md = MMDD_RE.match(s)
    if not m_md:
        return None
    mo, d = int(m_md.group(1)), int(m_md.group(2))

    # 优先依据账单周期推断年份（精确处理跨年周期，例如 2026-12-15 ~ 2027-01-14）
    if cycle_start and cycle_end:
        sy, sm = int(cycle_start[:4]), int(cycle_start[5:7])
        ey, em = int(cycle_end[:4]), int(cycle_end[5:7])
        if sy == ey:
            # 处理 1 月账单周期包含上年 12 月末交易（延迟记账）的情况
            if em == 1 and mo == 12:
                return f"{sy - 1:04d}-{mo:02d}-{d:02d}"
            return f"{sy:04d}-{mo:02d}-{d:02d}"
        # 跨年周期（如 2026-12 ~ 2027-01）
        if mo >= sm:
            return f"{sy:04d}-{mo:02d}-{d:02d}"
        return f"{ey:04d}-{mo:02d}-{d:02d}"

    # 兜底依据账单月推断
    if re.fullmatch(r"\d{4}-\d{2}", bill_period):
        by, bm = int(bill_period[:4]), int(bill_period[5:7])
        if bm == 1 and mo == 12:
            return f"{by - 1:04d}-{mo:02d}-{d:02d}"
        return f"{by:04d}-{mo:02d}-{d:02d}"
    return None


def _extract_labeled_money(full_text: str, rows: list[list[str]], labels: tuple[str, ...]) -> float | None:
    # 1. 先按表格同行“标签列 → 金额列”匹配
    for row in rows:
        for idx, cell in enumerate(row):
            if any(lbl in cell for lbl in labels):
                # 同一格内可能直接带金额，如 "本期应还金额：¥1,234.56"
                after = re.split(r"[:：]", cell, maxsplit=1)
                if len(after) == 2:
                    v = parse_money(after[1])
                    if v is not None:
                        return v
                # 否则看同行下一格
                if idx + 1 < len(row):
                    v = parse_money(row[idx + 1])
                    if v is not None:
                        return v
    # 2. 兜底在纯文本流里匹配
    for lbl in labels:
        m = re.search(rf"{re.escape(lbl)}\s*[:：]?\s*(?:RMB|CNY|人民币)?\s*([+-]?\s*[¥￥]?\s*\d[\d,]*(?:\.\d{{1,2}})?)", full_text)
        if m:
            v = parse_money(m.group(1))
            if v is not None:
                return v
    return None


def _extract_due_date(full_text: str, rows: list[list[str]], cycle_end: str | None, bill_period: str) -> str | None:
    labels = ("最后还款日", "到期还款日")
    for row in rows:
        for idx, cell in enumerate(row):
            if any(lbl in cell for lbl in labels):
                candidates = [cell] + (row[idx + 1: idx + 2] if idx + 1 < len(row) else [])
                for cand in candidates:
                    m_full = re.search(r"(\d{4})\s*[/年.-]\s*(\d{1,2})\s*[/月.-]\s*(\d{1,2})日?", cand)
                    if m_full:
                        return f"{int(m_full.group(1)):04d}-{int(m_full.group(2)):02d}-{int(m_full.group(3)):02d}"
                    m_md = re.search(r"(\d{1,2})\s*[/月.-]\s*(\d{1,2})日?", cand)
                    if m_md:
                        mo, d = int(m_md.group(1)), int(m_md.group(2))
                        ref_y = int((cycle_end or bill_period)[:4])
                        ref_m = int((cycle_end or bill_period)[5:7])
                        y = ref_y + 1 if mo < ref_m else ref_y
                        return f"{y:04d}-{mo:02d}-{d:02d}"
    m = re.search(r"(?:最后还款日|到期还款日)\s*[:：]?\s*(\d{4})\s*[/年.-]\s*(\d{1,2})\s*[/月.-]\s*(\d{1,2})", full_text)
    if m:
        return f"{int(m.group(1)):04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    return None


def _classify_cmb_tx_kind(section_kind: TxKind | None, raw_merchant: str, bill_amount: float) -> TxKind:
    if section_kind is not None:
        # 即使在消费区块里出现明确退款（负金额），也归一为 refund
        if section_kind == "expense" and bill_amount < 0:
            if any(k in raw_merchant for k in REPAYMENT_HINTS):
                return "repayment"
            return "refund"
        return section_kind
    if any(k in raw_merchant for k in REPAYMENT_HINTS):
        return "repayment"
    if any(k in raw_merchant for k in FEE_HINTS):
        return "fee"
    if any(k in raw_merchant for k in INSTALLMENT_HINTS):
        return "installment"
    if bill_amount < 0 or any(k in raw_merchant for k in REFUND_HINTS):
        return "refund"
    return "expense"


def _parse_foreign_cell(cell: str, bill_amount: float) -> tuple[float | None, str]:
    s = (cell or "").strip()
    if not s:
        return (None, "CNY")
    m = FOREIGN_AMT_RE.search(s)
    if m:
        if m.group(1) and m.group(2):
            amt_s, cur = m.group(1), m.group(2).upper()
        else:
            cur, amt_s = m.group(3).upper(), m.group(4)
        if cur not in {"CNY", "RMB"}:
            val = parse_money(amt_s)
            return (abs(val) if val is not None else None, cur)
    return (None, "CNY")


def parse_cmb_statement(doc: EmailDocument) -> ParsedStatement:
    """解析招商银行信用卡 HTML 电子账单，返回标准 ParsedStatement。"""
    source_html = doc.html_body or doc.text_body
    if not source_html.strip():
        raise StatementParseError("招行账单正文为空", bank_code=BANK_CODE, parser_version=PARSER_VERSION)

    parser = _RowExtractor()
    parser.feed(source_html)
    rows = parser.rows
    full_text = re.sub(r"[ \t]+", " ", "".join(parser.text_chunks))

    # 1. 提取账单周期与账单月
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
            "未能从招行账单中识别账单周期或账单月份",
            bank_code=BANK_CODE,
            parser_version=PARSER_VERSION,
        )

    due_date = _extract_due_date(full_text, rows, cycle_end, bill_period)
    prev_balance = _extract_labeled_money(full_text, rows, ("上期账单金额", "上期对账单余额", "上期账单余额"))
    new_charges = _extract_labeled_money(full_text, rows, ("本期账单金额", "本期新增消费", "本期消费金额"))
    payments_credits = _extract_labeled_money(full_text, rows, ("上期还款金额", "本期已还款", "本期还款金额"))
    statement_total = _extract_labeled_money(full_text, rows, ("本期应还金额", "本期应还款额", "应还总额"))
    min_payment = _extract_labeled_money(full_text, rows, ("最低还款额", "本期最低还款额"))

    if statement_total is None:
        raise StatementParseError(
            "未能从招行账单中识别「本期应还金额」",
            bank_code=BANK_CODE,
            bill_period=bill_period,
            parser_version=PARSER_VERSION,
        )

    # 2. 解析交易明细表（支持 6 列标准版：交易日 / 记账日 / 交易摘要 / 人民币金额 / 卡号末四位 / 交易地金额，兼容 5 列简化版）
    txs: list[ParsedTx] = []
    current_section: TxKind | None = None
    current_section_label = "消费"
    in_detail_table = False

    for row in rows:
        joined = " ".join(row)
        # 识别表头行
        if ("交易日" in joined and ("交易摘要" in joined or "商户" in joined)) and ("人民币" in joined or "金额" in joined):
            in_detail_table = True
            continue

        # 识别单格分组标题行（如 “还款”、“退款”、“消费”、“分期”）
        if len(row) == 1:
            cell = row[0].strip()
            if len(cell) <= 16:
                matched_sec = None
                for kws, kind in SECTION_KIND_MAP:
                    if any(cell == k or cell.startswith(k) for k in kws):
                        matched_sec = (kind, cell)
                        break
                if matched_sec is not None:
                    current_section, current_section_label = matched_sec
                    continue

        if not in_detail_table and current_section is None:
            continue

        # 尝试按明细行匹配：第 1 列为交易日 (MM/DD 或 YYYY-MM-DD)
        if len(row) < 4:
            continue
        tx_date = _infer_date(row[0], cycle_start=cycle_start, cycle_end=cycle_end, bill_period=bill_period)
        if tx_date is None:
            continue

        # 第 2 列可能是记账日，也可能是空缺（部分调整/利息行无交易日或无记账日）
        posted_date = _infer_date(row[1], cycle_start=cycle_start, cycle_end=cycle_end, bill_period=bill_period)
        if posted_date is not None and len(row) >= 4:
            desc_cell = row[2]
            amt_cell = row[3]
            card_cell = row[4] if len(row) >= 5 else ""
            orig_cell = row[5] if len(row) >= 6 else ""
        else:
            desc_cell = row[1]
            amt_cell = row[2]
            card_cell = row[3] if len(row) >= 4 else ""
            orig_cell = row[4] if len(row) >= 5 else ""

        bill_amt = parse_money(amt_cell)
        if bill_amt is None:
            continue

        card_last4 = card_cell.strip()[-4:] if CARD_LAST4_RE.search(card_cell.strip()[-4:]) else ""
        orig_amt, orig_cur = _parse_foreign_cell(orig_cell, bill_amt)
        raw_merchant = re.sub(r"\s+", " ", desc_cell).strip()
        tx_kind = _classify_cmb_tx_kind(current_section, raw_merchant, bill_amt)
        pay_channel, merchant = clean_merchant(raw_merchant)

        # 招行账单符号：消费/费用为正，还款/退款为负 -> 转为 life-hub 符号（消费为负，还款/退款为正）
        lh_amount = round_fen(-bill_amt)

        txs.append(
            ParsedTx(
                card_last4=card_last4,
                tx_date=tx_date,
                posted_date=posted_date,
                amount_yuan=lh_amount,
                orig_amount=orig_amt,
                orig_currency=orig_cur,
                tx_kind=tx_kind,
                raw_merchant=raw_merchant,
                pay_channel=pay_channel,
                merchant=merchant,
                summary=current_section_label,
                raw_row={
                    "cols": row,
                    "bill_amount_yuan": bill_amt,
                },
            )
        )

    if not txs and abs(statement_total) > 0.01:
        raise StatementParseError(
            f"招行 {bill_period} 账单应还 {statement_total:.2f} 元但未解析到任何交易明细（可能模板已改版）",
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


def verify_cmb_statement(stmt: ParsedStatement) -> ReconcileResult:
    """对解析出的招行账单做严格金额核平校验（差额 <= 0.01 元方可通过）。"""
    # 在银行账单视角下，每笔对账单余额的变动 = -life_hub_amount（消费增加应还，还款/退款减少应还）
    bill_delta = round_fen(sum(-tx.amount_yuan for tx in stmt.transactions))

    # 1. 优先用全等式校验：上期账单余额 + 本期所有明细净变动 == 本期应还金额
    if stmt.prev_balance_yuan is not None:
        computed_total = round_fen(stmt.prev_balance_yuan + bill_delta)
        diff = round_fen(computed_total - stmt.statement_total_yuan)
        ok = abs(diff) <= 0.01
        formula = f"上期账单 {stmt.prev_balance_yuan:.2f} + 明细净变动 {bill_delta:+.2f} = {computed_total:.2f} vs 本期应还 {stmt.statement_total_yuan:.2f}"
        msg = f"招行 {stmt.bill_period} 账单已核平（差额 {diff:.2f} 元）" if ok else f"招行 {stmt.bill_period} 账单未核平：{formula}，差额 {diff:+.2f} 元"
        return ReconcileResult(
            ok=ok,
            parsed_net_yuan=computed_total,
            expected_yuan=stmt.statement_total_yuan,
            diff_yuan=diff,
            formula=formula,
            message=msg,
        )

    # 2. 次选：无上期余额但有本期新增账单金额时，校验非还款明细净额 == 本期账单金额
    if stmt.new_charges_yuan is not None:
        charges_net = round_fen(sum(-tx.amount_yuan for tx in stmt.transactions if tx.tx_kind != "repayment"))
        diff = round_fen(charges_net - stmt.new_charges_yuan)
        ok = abs(diff) <= 0.01
        formula = f"本期消费/退款净额 {charges_net:.2f} vs 本期账单金额 {stmt.new_charges_yuan:.2f}"
        msg = f"招行 {stmt.bill_period} 消费明细已核平（差额 {diff:.2f} 元）" if ok else f"招行 {stmt.bill_period} 消费明细未核平：{formula}，差额 {diff:+.2f} 元"
        return ReconcileResult(
            ok=ok,
            parsed_net_yuan=charges_net,
            expected_yuan=stmt.new_charges_yuan,
            diff_yuan=diff,
            formula=formula,
            message=msg,
        )

    # 3. 兜底：直接核对明细净变动 vs 本期应还
    diff = round_fen(bill_delta - stmt.statement_total_yuan)
    ok = abs(diff) <= 0.01
    formula = f"明细净变动 {bill_delta:.2f} vs 本期应还 {stmt.statement_total_yuan:.2f}"
    msg = f"招行 {stmt.bill_period} 账单已核平（差额 {diff:.2f} 元）" if ok else f"招行 {stmt.bill_period} 账单未核平：{formula}，差额 {diff:+.2f} 元"
    return ReconcileResult(
        ok=ok,
        parsed_net_yuan=bill_delta,
        expected_yuan=stmt.statement_total_yuan,
        diff_yuan=diff,
        formula=formula,
        message=msg,
    )
