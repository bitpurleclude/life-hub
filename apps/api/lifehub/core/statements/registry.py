# -*- coding: utf-8 -*-
"""银行对账单解析器注册与路由分发（纯函数）。"""
from __future__ import annotations

from lifehub.core.statements.cmb import (
    BANK_CODE as CMB_CODE,
    is_cmb_statement,
    parse_cmb_statement,
    verify_cmb_statement,
)
from lifehub.core.statements.icbc import (
    BANK_CODE as ICBC_CODE,
    is_icbc_statement,
    parse_icbc_statement,
    verify_icbc_statement,
)
from lifehub.core.statements.types import (
    BankCode,
    EmailDocument,
    ParsedStatement,
    ReconcileResult,
    StatementParseError,
)


def detect_bank(doc: EmailDocument) -> BankCode | None:
    """根据主题与正文特征识别银行类型，兼容转发邮件（不强依赖外层 From）。"""
    if is_cmb_statement(doc):
        return CMB_CODE
    if is_icbc_statement(doc):
        return ICBC_CODE
    return None


def parse_statement_document(doc: EmailDocument) -> tuple[ParsedStatement, ReconcileResult]:
    """路由至对应银行解析器并执行账单金额核平校验。"""
    bank = detect_bank(doc)
    if bank == CMB_CODE:
        stmt = parse_cmb_statement(doc)
        return stmt, verify_cmb_statement(stmt)
    if bank == ICBC_CODE:
        stmt = parse_icbc_statement(doc)
        return stmt, verify_icbc_statement(stmt)
    raise StatementParseError(
        f"未识别的银行对账单邮件（主题：{doc.normalized_subject or '无主题'}）",
        bank_code="unknown",
        parser_version="router_v1",
    )
