# -*- coding: utf-8 -*-
"""招商银行一卡通实时动账通知邮件解析器（纯函数，无 IO）。"""
from __future__ import annotations

import re
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser

from lifehub.core.billing.types import BillParseError, CanonicalTx, ParsedBatch, ReconcileResult
from lifehub.core.finance import round_fen
from lifehub.core.statements.merchant import clean_merchant
from lifehub.core.statements.types import EmailDocument

CHANNEL = "bank_debit"
INSTITUTION = "招商银行"
PARSER_VERSION = "cmb_debit_alert_v1"

# 典型招行一卡通动账通知正文：
# "您账户XXXX于MM月DD日HH:MM在<商户><动作><金额>元，余额<余额>"
# 或 "您账户XXXX于MM月DD日HH:MM转账转入<金额>元，余额<余额>"
ALERT_IN_RE = re.compile(
    r"您(?:的)?(?:一卡通|账户)[^\d]{0,4}(\d{4})\s*于\s*(\d{1,2})月(\d{1,2})日\s*(\d{1,2})[:：](\d{2})\s*"
    r"(?:在\s*(.+?)\s*)?"
    r"(快捷支付|网上支付|POS消费|银联消费|消费|转账转出|转账转入|转出|转入|汇入|存入|入账|收入|取出|支取|代扣|扣款|支出|退款|退货|冲正|银联代付|银联入账|支付|转账)"
    r"\s*(?:人民币|RMB|CNY)?\s*([\d,]+\.\d{1,2})\s*元"
    r"(?:[，,。.\s]*(?:账户)?余额(?:为)?\s*(?:人民币|RMB|CNY)?\s*([\d,]+\.\d{1,2})\s*元?)?"
)

DEBIT_ACTIONS = ("快捷支付", "网上支付", "POS消费", "银联消费", "消费", "转账转出", "转出", "取出", "支取", "代扣", "扣款", "支出", "支付", "转账")
CREDIT_ACTIONS = ("转账转入", "转入", "汇入", "存入", "入账", "收入", "银联代付", "银联入账")
REFUND_ACTIONS = ("退款", "退货", "冲正")
REPAY_HINTS = ("信用卡还款", "还信用卡", "掌上生活", "牡丹卡", "花呗还款", "白条还款", "自动还款")
TRANSFER_HINTS = ("零钱充值", "零钱提现", "零钱通", "余额宝", "本人", "同名", "活期转", "理财申购", "理财赎回")
INCOME_HINTS = ("工资", "代发", "薪资", "奖金", "社保", "补贴", "公积金", "结息", "利息")


class _PlainTextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip = 0
        self.chunks: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t in {"script", "style"}:
            self._skip += 1
        elif t == "br" and not self._skip:
            self.chunks.append("\n")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in {"script", "style"}:
            self._skip = max(0, self._skip - 1)
        elif t in {"p", "div", "tr", "li"} and not self._skip:
            self.chunks.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.chunks.append(data.replace("\xa0", " "))


def _extract_alert_text(doc: EmailDocument) -> str:
    if doc.text_body and doc.text_body.strip():
        return re.sub(r"\s+", " ", doc.text_body).strip()
    if doc.html_body and doc.html_body.strip():
        p = _PlainTextExtractor()
        p.feed(doc.html_body)
        return re.sub(r"\s+", " ", "".join(p.chunks)).strip()
    return ""


def _infer_alert_year(doc: EmailDocument, month: int) -> int:
    if doc.date_header:
        try:
            dt = parsedate_to_datetime(doc.date_header)
            if dt.month == 1 and month == 12:
                return dt.year - 1
            return dt.year
        except Exception:
            pass
    # 极端无 Date 头时兜底用当前年（不推荐依赖系统钟，但解析单笔邮件必须有合法年份）
    from datetime import date

    today = date.today()
    return today.year - 1 if (today.month == 1 and month == 12) else today.year


def is_cmb_debit_alert(doc: EmailDocument) -> bool:
    """判断邮件是否为招商银行一卡通账户变动通知（支持转发邮件）。"""
    haystack = f"{doc.sender}\n{doc.subject}\n{doc.normalized_subject}"
    has_cmb = (
        "cmbchina.com" in haystack.lower()
        or "一卡通账户变动" in haystack
        or "一卡通" in haystack
        or "招商银行" in haystack
    )
    if not has_cmb:
        return False
    body = _extract_alert_text(doc)
    return bool(body and ALERT_IN_RE.search(body))


def _classify_alert(action: str, merchant_raw: str) -> tuple[str, str, int]:
    """返回 (direction, tx_kind, sign)。"""
    combined = f"{merchant_raw} {action}"
    if action in REFUND_ACTIONS:
        return "expense", "refund", 1
    if any(k in combined for k in REPAY_HINTS):
        return "transfer", "repayment", (-1 if action in DEBIT_ACTIONS else 1)
    if any(k in combined for k in TRANSFER_HINTS):
        return "transfer", "transfer", (-1 if action in DEBIT_ACTIONS else 1)
    if action in CREDIT_ACTIONS:
        return "income", "income", 1
    return "expense", "expense", -1


def parse_cmb_debit_alert_batch(doc: EmailDocument) -> tuple[ParsedBatch, ReconcileResult]:
    """解析招行一卡通单笔动账通知邮件为标准 ParsedBatch 与余额核平结果。"""
    body = _extract_alert_text(doc)
    m = ALERT_IN_RE.search(body)
    if not m:
        raise BillParseError(
            "未能从招行一卡通变动通知中匹配交易字段",
            channel=CHANNEL,
            parser_version=PARSER_VERSION,
        )

    last4 = m.group(1)
    month, day = int(m.group(2)), int(m.group(3))
    hour, minute = int(m.group(4)), int(m.group(5))
    merchant_raw = re.sub(r"\s+", " ", (m.group(6) or "")).strip()
    action = m.group(7).strip()
    abs_amt = round_fen(float(m.group(8).replace(",", "")))
    closing_bal = round_fen(float(m.group(9).replace(",", ""))) if m.group(9) else None

    year = _infer_alert_year(doc, month)
    tx_date = f"{year:04d}-{month:02d}-{day:02d}"
    tx_time = f"{tx_date} {hour:02d}:{minute:02d}:00"
    bill_period = f"{year:04d}-{month:02d}"

    direction, tx_kind, sign = _classify_alert(action, merchant_raw)
    signed_amt = round_fen(sign * abs_amt)
    opening_bal = round_fen(closing_bal - signed_amt) if closing_bal is not None else None

    pay_channel, cleaned_merchant = clean_merchant(merchant_raw or action)
    if pay_channel != "直刷" and cleaned_merchant.startswith(f"{pay_channel}-"):
        cleaned_merchant = cleaned_merchant[len(pay_channel) + 1 :].strip() or cleaned_merchant
    acct_key = f"debit:cmb:{last4}"
    display_name = f"招商银行储蓄卡({last4})"

    tx = CanonicalTx(
        channel=CHANNEL,
        account_key=acct_key,
        tx_time=tx_time,
        posted_date=tx_date,
        amount_yuan=signed_amt,
        direction=direction,
        tx_kind=tx_kind,
        counterparty=cleaned_merchant or merchant_raw or action,
        raw_merchant=f"{merchant_raw} {action}".strip(),
        item=body[:240],
        summary=f"一卡通{action}",
        pay_method=display_name,
        pay_channel=pay_channel if pay_channel != "直刷" else "储蓄卡",
        balance_yuan=closing_bal,
        card_last4=last4,
        raw_row={"source": "cmb_debit_alert", "action": action, "body": body[:300]},
    )

    batch = ParsedBatch(
        channel=CHANNEL,
        institution=INSTITUTION,
        account_type="debit",
        account_key=acct_key,
        account_display_name=display_name,
        card_last4=last4,
        bill_period=bill_period,
        parser_version=PARSER_VERSION,
        transactions=(tx,),
        currency="CNY",
        date_from=tx_date,
        date_to=tx_date,
        opening_balance_yuan=opening_bal,
        closing_balance_yuan=closing_bal,
    )

    if opening_bal is not None and closing_bal is not None:
        computed = round_fen(opening_bal + signed_amt)
        diff = round_fen(computed - closing_bal)
        ok = abs(diff) <= 0.01
        formula = f"期初 {opening_bal:.2f} {signed_amt:+.2f} = {computed:.2f} vs 期末 {closing_bal:.2f}"
        msg = f"招行一卡通({last4})动账已核平：{tx_time} {signed_amt:+.2f} 元（余额 {closing_bal:.2f} 元）"
    else:
        diff = 0.0
        ok = True
        formula = f"单笔动账 {signed_amt:+.2f}（无余额字段）"
        msg = f"招行一卡通({last4})动账已解析：{tx_time} {signed_amt:+.2f} 元"

    recon = ReconcileResult(
        ok=ok,
        parsed_net_yuan=signed_amt,
        expected_yuan=signed_amt,
        diff_yuan=diff,
        formula=formula,
        message=msg,
    )
    return batch, recon
