# -*- coding: utf-8 -*-
"""银行信用卡对账单解析与核平内核（纯函数，无 IO）。"""
from lifehub.core.statements.merchant import clean_merchant
from lifehub.core.statements.mime import parse_eml_bytes, parse_html_bytes
from lifehub.core.statements.reconcile import (
    match_cross_source_duplicates,
    match_refunds,
    match_repayments,
)
from lifehub.core.statements.registry import detect_bank, parse_statement_document
from lifehub.core.statements.types import (
    BankCode,
    EmailAttachment,
    EmailDocument,
    LinkProposal,
    ParsedStatement,
    ParsedTx,
    ReconcileResult,
    StatementParseError,
    TxKind,
)

__all__ = [
    "BankCode",
    "EmailAttachment",
    "EmailDocument",
    "LinkProposal",
    "ParsedStatement",
    "ParsedTx",
    "ReconcileResult",
    "StatementParseError",
    "TxKind",
    "clean_merchant",
    "detect_bank",
    "match_cross_source_duplicates",
    "match_refunds",
    "match_repayments",
    "parse_eml_bytes",
    "parse_html_bytes",
    "parse_statement_document",
]
