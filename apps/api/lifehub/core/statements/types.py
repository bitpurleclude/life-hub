# -*- coding: utf-8 -*-
"""银行对账单解析内核的数据结构与异常定义（纯数据，无 IO）。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

BankCode = Literal["cmb_credit", "icbc_credit"]
TxKind = Literal["expense", "refund", "repayment", "installment", "fee", "deposit", "transfer", "other"]


@dataclass(frozen=True)
class EmailAttachment:
    filename: str
    content_type: str
    payload: bytes


@dataclass(frozen=True)
class EmailDocument:
    message_id: str
    subject: str
    normalized_subject: str
    sender: str
    date_header: str
    html_body: str
    text_body: str
    attachments: tuple[EmailAttachment, ...] = ()


@dataclass(frozen=True)
class ParsedTx:
    card_last4: str
    tx_date: str
    posted_date: str | None
    amount_yuan: float              # life-hub 符号：消费/费用为负，还款/退款/溢缴款存入为正
    orig_amount: float | None
    orig_currency: str
    tx_kind: TxKind
    raw_merchant: str
    pay_channel: str
    merchant: str
    summary: str
    raw_row: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ParsedStatement:
    bank_code: BankCode
    bill_period: str                # YYYY-MM
    cycle_start: str | None
    cycle_end: str | None
    due_date: str | None
    currency: str
    prev_balance_yuan: float | None
    new_charges_yuan: float | None
    payments_credits_yuan: float | None
    statement_total_yuan: float
    min_payment_yuan: float | None
    parser_version: str
    transactions: tuple[ParsedTx, ...]
    currency_summaries: dict[str, dict[str, float]] = field(default_factory=dict)


@dataclass(frozen=True)
class ReconcileResult:
    ok: bool
    parsed_net_yuan: float
    expected_yuan: float
    diff_yuan: float
    formula: str
    message: str


@dataclass(frozen=True)
class LinkProposal:
    parent_id: int
    child_id: int
    kind: Literal["repay_of", "refund_of", "dedup_of"]
    confidence: Literal["high", "medium"]
    note: str = ""
    inherited_category: str | None = None


class StatementParseError(ValueError):
    """账单解析失败异常，携带已识别出的银行/账期元信息便于原件留档与告警。"""

    def __init__(
        self,
        message: str,
        *,
        bank_code: str = "unknown",
        bill_period: str = "unknown",
        parser_version: str = "unknown",
    ):
        super().__init__(message)
        self.bank_code = bank_code
        self.bill_period = bill_period
        self.parser_version = parser_version
