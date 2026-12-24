# -*- coding: utf-8 -*-
"""招商银行信用卡「每日信用管家」邮件解析器（纯函数，兼容自动转发与手动转发 HTML/纯文本）。"""
from __future__ import annotations

import re
from html.parser import HTMLParser

from lifehub.core.billing.types import BillParseError, CanonicalTx, ParsedBatch, ReconcileResult
from lifehub.core.finance import round_fen
from lifehub.core.statements.merchant import clean_merchant
from lifehub.core.statements.types import EmailDocument

CHANNEL = "cmb_credit"
INSTITUTION = "招商银行"
ACCOUNT_LABEL = "招行信用卡"
PARSER_VERSION = "cmb_credit_daily_v1"

DATE_SECTION_RE = re.compile(
    r"(\d{4})\s*[/年.-]\s*(\d{1,2})\s*[/月.-]\s*(\d{1,2})\s*日?\s*您的(?:消费|交易|账务|刷卡)?明细如下"
)
TIME_LINE_RE = re.compile(r"^(\d{1,2}):(\d{2})(?::(\d{2}))?$")
CUR_MONEY_RE = re.compile(
    r"^(?:(CNY|RMB|USD|EUR|SGD|HKD|JPY|GBP|AUD|CAD|CHF|NZD|THB|KRW|MOP)\s*)?([+-]?\s*[¥￥]?\s*\d[\d,]*(?:\.\d{1,2})?)(?:\s*(CNY|RMB|USD|EUR|SGD|HKD|JPY|GBP|AUD|CAD|CHF|NZD|THB|KRW|MOP))?$",
    re.IGNORECASE,
)
DETAIL_RE = re.compile(
    r"尾号\s*(\d{4})\s*(消费|预授权撤销|预授权|退款|退货|冲正|撤销|还款|取现|预借现金|分期|手续费|利息|年费|违约金|费用|存入|转入)?\s*(.*)$"
)
AVAIL_LIMIT_RE = re.compile(r"可用额度\s*[:：]?\s*(?:RMB|CNY|人民币)?\s*[¥￥]?\s*([\d,]+\.\d{1,2})")

REFUND_ACTIONS = {"退款", "退货", "冲正", "撤销", "预授权撤销"}
REPAY_ACTIONS = {"还款", "存入", "转入"}
FEE_ACTIONS = {"手续费", "利息", "年费", "违约金", "费用"}
INSTALLMENT_ACTIONS = {"分期"}


class _LineExtractor(HTMLParser):
    """按块级/表格单元边界提取干净行列表，避免手动转发外层表格嵌套导致字段粘连。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip = 0
        self._buf: list[str] = []
        self.lines: list[str] = []

    def _flush(self) -> None:
        if not self._buf:
            return
        line = re.sub(r"\s+", " ", "".join(self._buf)).strip()
        self._buf.clear()
        if line:
            self.lines.append(line)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t in {"script", "style"}:
            self._skip += 1
            return
        if self._skip:
            return
        if t in {"br", "p", "div", "tr", "td", "th", "li", "h1", "h2", "h3", "h4"}:
            self._flush()

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in {"script", "style"}:
            self._skip = max(0, self._skip - 1)
            return
        if self._skip:
            return
        if t in {"p", "div", "tr", "td", "th", "li", "h1", "h2", "h3", "h4"}:
            self._flush()

    def handle_data(self, data: str) -> None:
        if self._skip:
            return
        self._buf.append(data.replace("\xa0", " "))

    def get_lines(self) -> list[str]:
        self._flush()
        return self.lines


def _extract_lines(doc: EmailDocument) -> list[str]:
    if doc.html_body and doc.html_body.strip():
        p = _LineExtractor()
        p.feed(doc.html_body)
        lines = p.get_lines()
        if lines:
            return lines
    if doc.text_body and doc.text_body.strip():
        out: list[str] = []
        for raw in doc.text_body.splitlines():
            s = re.sub(r"\s+", " ", raw.replace("\xa0", " ").replace("&nbsp;", " ")).strip()
            if s:
                out.append(s)
        return out
    return []


def is_cmb_credit_daily(doc: EmailDocument) -> bool:
    """判断邮件是否为招商银行信用卡「每日信用管家」（兼容直收、自动转发与手动转发）。"""
    haystack = "\n".join((doc.sender, doc.subject, doc.normalized_subject, doc.html_body[:8000], doc.text_body[:4000]))
    has_cmb = (
        "cmbchina.com" in haystack.lower()
        or "招商银行信用卡" in haystack
        or "每日信用管家" in haystack
    )
    if not has_cmb:
        return False
    return (
        "每日信用管家" in doc.normalized_subject
        or "每日信用管家" in haystack
        or bool(DATE_SECTION_RE.search(haystack))
    )


def _parse_cur_money(line: str) -> tuple[str, float] | None:
    s = (line or "").strip()
    m = CUR_MONEY_RE.match(s)
    if not m:
        return None
    cur = (m.group(1) or m.group(3) or "CNY").upper()
    if cur == "RMB":
        cur = "CNY"
    num_s = m.group(2).replace("¥", "").replace("￥", "").replace(",", "").replace(" ", "")
    try:
        return cur, round_fen(float(num_s))
    except ValueError:
        return None


def _parse_inline_tx(line: str, cur_date: str) -> CanonicalTx | None:
    """兼容同一行拼合的变体（如 '17:45:58 CNY 42.50 尾号1234 消费 商户'）。"""
    m = re.match(
        r"^(\d{1,2}):(\d{2})(?::(\d{2}))?\s+((?:CNY|RMB|USD|EUR|SGD|HKD|JPY|GBP|AUD|CAD)?\s*[+-]?[¥￥]?\d[\d,]*(?:\.\d{1,2})?)\s+(尾号\s*\d{4}.+)$",
        line.strip(),
        re.IGNORECASE,
    )
    if not m:
        return None
    hh, mm, ss = int(m.group(1)), int(m.group(2)), int(m.group(3) or 0)
    parsed_amt = _parse_cur_money(m.group(4))
    if parsed_amt is None:
        return None
    return _build_tx(cur_date, f"{hh:02d}:{mm:02d}:{ss:02d}", parsed_amt[0], parsed_amt[1], m.group(5))


def _build_tx(tx_date: str, tx_hms: str, currency: str, raw_amt: float, detail_line: str) -> CanonicalTx | None:
    md = DETAIL_RE.search(detail_line.strip())
    if not md:
        return None
    last4 = md.group(1)
    action = (md.group(2) or "消费").strip()
    raw_merchant = re.sub(r"\s+", " ", (md.group(3) or "")).strip() or action
    pay_channel, merchant = clean_merchant(raw_merchant)
    abs_amt = abs(round_fen(raw_amt))

    if action in REPAY_ACTIONS:
        direction = "transfer"
        tx_kind = "repayment"
        signed_bill = abs_amt
    elif action in REFUND_ACTIONS or raw_amt < 0:
        direction = "expense"
        tx_kind = "refund"
        signed_bill = abs_amt
    elif action in FEE_ACTIONS:
        direction = "expense"
        tx_kind = "fee"
        signed_bill = -abs_amt
    elif action in INSTALLMENT_ACTIONS:
        direction = "expense"
        tx_kind = "installment"
        signed_bill = -abs_amt
    else:
        direction = "expense"
        tx_kind = "expense"
        signed_bill = -abs_amt

    is_fx = currency != "CNY"
    amount_yuan = 0.0 if is_fx else signed_bill
    orig_amount = abs_amt if is_fx else None
    raw_row: dict = {
        "source": "cmb_credit_daily",
        "action": action,
        "tx_currency": currency,
        "orig_bill_amount": raw_amt,
    }
    if is_fx:
        raw_row["fx_unconverted"] = True
        raw_row["fx_rate_source"] = "unconverted"

    pay_parts = [f"{ACCOUNT_LABEL}({last4})"]
    if pay_channel and pay_channel != "直刷":
        pay_parts.append(pay_channel)

    return CanonicalTx(
        channel=CHANNEL,
        account_key=f"credit:{CHANNEL}:{last4}",
        tx_time=f"{tx_date} {tx_hms}",
        posted_date=None,
        amount_yuan=amount_yuan,
        direction=direction,
        tx_kind=tx_kind,
        counterparty=merchant,
        raw_merchant=raw_merchant,
        item=raw_merchant,
        summary=f"每日信用管家·{action}",
        pay_method="·".join(pay_parts),
        pay_channel=pay_channel,
        card_last4=last4,
        orig_amount=orig_amount,
        orig_currency=currency,
        raw_row=raw_row,
    )


def parse_cmb_credit_daily_batch(doc: EmailDocument) -> tuple[ParsedBatch, ReconcileResult]:
    """解析招行信用卡「每日信用管家」邮件为标准 ParsedBatch（bill_period 为精确日期避免覆盖其他天）。"""
    lines = _extract_lines(doc)
    if not lines:
        raise BillParseError("招行每日信用管家正文为空", channel=CHANNEL, parser_version=PARSER_VERSION)

    txs: list[CanonicalTx] = []
    cur_date: str | None = None
    i = 0
    while i < len(lines):
        line = lines[i]
        m_date = DATE_SECTION_RE.search(line)
        if m_date:
            y, mo, d = int(m_date.group(1)), int(m_date.group(2)), int(m_date.group(3))
            cur_date = f"{y:04d}-{mo:02d}-{d:02d}"
            i += 1
            continue

        if cur_date is None:
            i += 1
            continue

        # 变体 1：单行拼合
        inline_tx = _parse_inline_tx(line, cur_date)
        if inline_tx is not None:
            txs.append(inline_tx)
            i += 1
            continue

        # 变体 2：标准三行（时间 / 币种金额 / 尾号...）
        mt = TIME_LINE_RE.match(line)
        if mt and i + 2 < len(lines):
            parsed_amt = _parse_cur_money(lines[i + 1])
            detail_line = lines[i + 2]
            if parsed_amt is not None and "尾号" in detail_line:
                hh, mm, ss = int(mt.group(1)), int(mt.group(2)), int(mt.group(3) or 0)
                tx = _build_tx(cur_date, f"{hh:02d}:{mm:02d}:{ss:02d}", parsed_amt[0], parsed_amt[1], detail_line)
                if tx is not None:
                    txs.append(tx)
                    i += 3
                    continue
        i += 1

    if not txs:
        raise BillParseError(
            "未能从招行每日信用管家识别到任何交易明细（可能为无消费通知或模板已改版）",
            channel=CHANNEL,
            bill_period=cur_date or "",
            parser_version=PARSER_VERSION,
        )

    dates = sorted({t.tx_time[:10] for t in txs})
    d_from, d_to = dates[0], dates[-1]
    # 使用精确交易日期作为 bill_period，避免同月多封每日管家触发信用卡同账期 superseded 互删
    bill_period = d_to if d_from == d_to else f"{d_from}~{d_to}"
    primary_last4 = txs[0].card_last4
    acct_key = f"credit:{CHANNEL}:{primary_last4}" if primary_last4 else f"credit:{CHANNEL}"
    display_name = f"{ACCOUNT_LABEL}({primary_last4})" if primary_last4 else ACCOUNT_LABEL

    cny_net = round_fen(sum(t.amount_yuan for t in txs if t.orig_currency == "CNY"))
    fx_count = sum(1 for t in txs if t.orig_currency != "CNY")

    batch = ParsedBatch(
        channel=CHANNEL,
        institution=INSTITUTION,
        account_type="credit",
        account_key=acct_key,
        account_display_name=display_name,
        card_last4=primary_last4,
        bill_period=bill_period,
        parser_version=PARSER_VERSION,
        transactions=tuple(txs),
        currency="CNY",
        date_from=d_from,
        date_to=d_to,
        statement_total_yuan=round_fen(-cny_net),
    )

    extra = f"，另含 {fx_count} 笔外币待核汇率" if fx_count else ""
    avail_m = AVAIL_LIMIT_RE.search("\n".join(lines))
    avail_hint = f"，可用额度 ¥{avail_m.group(1)}" if avail_m else ""
    recon = ReconcileResult(
        ok=True,
        parsed_net_yuan=cny_net,
        expected_yuan=cny_net,
        diff_yuan=0.0,
        formula=f"每日信用管家 {len(txs)} 笔明细净额 {cny_net:+.2f} 元{extra}",
        message=f"招行每日信用管家（{bill_period}）已解析 {len(txs)} 笔（人民币净额 {cny_net:+.2f} 元{extra}{avail_hint}）",
    )
    return batch, recon
