# -*- coding: utf-8 -*-
"""全渠道账单解析与核平内核的数据结构与异常定义（纯数据，无 IO）。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from lifehub.core.statements.types import ReconcileResult

ChannelCode = Literal["wechat", "alipay", "cmb_credit", "icbc_credit", "bank_debit", "jd", "meituan", "other"]
DirectionCode = Literal["expense", "income", "transfer"]
AccountType = Literal["debit", "credit", "wallet", "credit_line"]


@dataclass(frozen=True)
class CanonicalTx:
    """全渠道统一标准化流水（所有适配器输出同构结构）。"""

    channel: str
    account_key: str
    tx_time: str                           # YYYY-MM-DD HH:MM:SS
    posted_date: str | None
    amount_yuan: float                     # 支出为负，收入为正；退款 direction='expense' 且 amount > 0
    direction: DirectionCode
    tx_kind: str                           # expense / income / refund / repayment / transfer / deposit / fee / installment
    counterparty: str                      # 清洗后的净商户/对方
    raw_merchant: str                      # 原始摘要/商户文本
    item: str                              # 商品说明/备注明细
    summary: str                           # 交易类型/摘要
    pay_method: str                        # 支付方式（如 招商银行信用卡(9012) / 零钱）
    pay_channel: str                       # 支付宝 / 微信支付 / 直刷 / 储蓄卡 等
    order_no: str = ""                     # 微信/支付宝交易单号（L1 精确幂等键）
    balance_yuan: float | None = None      # 储蓄卡逐笔余额
    card_last4: str = ""
    orig_amount: float | None = None
    orig_currency: str = "CNY"
    raw_row: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ParsedBatch:
    """单份账单文件的标准化解析结果（含账户元信息与核平表头）。"""

    channel: str
    institution: str
    account_type: AccountType
    account_key: str
    account_display_name: str
    card_last4: str
    bill_period: str                       # YYYY-MM 或 YYYY-MM-DD~YYYY-MM-DD
    parser_version: str
    transactions: tuple[CanonicalTx, ...]
    currency: str = "CNY"
    cycle_start: str | None = None
    cycle_end: str | None = None
    due_date: str | None = None
    date_from: str | None = None
    date_to: str | None = None
    opening_balance_yuan: float | None = None
    closing_balance_yuan: float | None = None
    prev_balance_yuan: float | None = None
    new_charges_yuan: float | None = None
    payments_credits_yuan: float | None = None
    statement_total_yuan: float | None = None
    declared_tx_count: int | None = None
    declared_income_yuan: float | None = None
    declared_expense_yuan: float | None = None


@dataclass(frozen=True)
class CrossLinkProposal:
    """跨源消重与资金闭环配对提案（方案 A：详情优先）。"""

    parent_id: int
    child_id: int
    kind: Literal["dedup_of", "repay_of", "transfer_pair", "refund_of", "detail_of"]
    confidence: Literal["high", "medium"]
    note: str = ""
    inherited_category: str | None = None
    exclude_child: bool = False            # True 时将 child 置 direction='excluded' + duplicate_of=parent_id
    migrate_manual_from_child: bool = False


class BillParseError(ValueError):
    """账单内容解析失败异常，保留已识别的渠道与账期以便留档与重解析。"""

    def __init__(
        self,
        message: str,
        *,
        channel: str = "unknown",
        bill_period: str = "",
        parser_version: str = "unknown",
    ):
        super().__init__(message)
        self.channel = channel
        self.bill_period = bill_period
        self.parser_version = parser_version


__all__ = [
    "AccountType",
    "BillParseError",
    "CanonicalTx",
    "ChannelCode",
    "CrossLinkProposal",
    "DirectionCode",
    "ParsedBatch",
    "ReconcileResult",
]
