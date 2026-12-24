# -*- coding: utf-8 -*-
"""全渠道内容特征路由器（纯函数）：根据文件内容与表头精准分发解析适配器。"""
from __future__ import annotations

from lifehub.core.billing.adapters.alipay import is_alipay_rows, parse_alipay_rows, verify_alipay_batch
from lifehub.core.billing.adapters.credit_cards import (
    is_icbc_credit_pdf,
    parse_icbc_pdf_statement,
    parsed_statement_to_batch,
)
from lifehub.core.billing.adapters.debit_pdf import parse_debit_pdf
from lifehub.core.billing.adapters.wechat import (
    decode_csv_rows,
    is_wechat_rows,
    parse_wechat_rows,
    read_xlsx_first_sheet_rows,
    verify_wechat_batch,
)
from lifehub.core.billing.types import BillParseError, ParsedBatch, ReconcileResult
from lifehub.core.billing.adapters.cmb_credit_daily import (
    is_cmb_credit_daily,
    parse_cmb_credit_daily_batch,
)
from lifehub.core.billing.adapters.cmb_debit_alert import (
    is_cmb_debit_alert,
    parse_cmb_debit_alert_batch,
)
from lifehub.core.statements import (
    StatementParseError,
    parse_eml_bytes,
    parse_html_bytes,
    parse_statement_document,
)


def parse_bill_payload(
    *,
    file_format: str,
    raw_bytes: bytes = b"",
    filename: str = "",
    pdf_full_text: str = "",
    pdf_pages_tables: tuple[tuple[tuple[str, ...], ...], ...] = (),
) -> tuple[ParsedBatch, ReconcileResult]:
    """根据已解密的载荷格式与内容特征路由至对应适配器并执行 L0 硬核平。"""
    fmt = (file_format or "").strip().lower().lstrip(".")

    if fmt in {"eml", "html", "htm"}:
        doc = parse_html_bytes(raw_bytes, filename=filename) if fmt in {"html", "htm"} else parse_eml_bytes(raw_bytes)
        if is_cmb_debit_alert(doc):
            return parse_cmb_debit_alert_batch(doc)
        if is_cmb_credit_daily(doc):
            return parse_cmb_credit_daily_batch(doc)
        try:
            stmt, recon = parse_statement_document(doc)
        except StatementParseError as exc:
            raise BillParseError(
                str(exc),
                channel=exc.bank_code or "unknown",
                bill_period=exc.bill_period,
                parser_version=exc.parser_version,
            ) from exc
        return parsed_statement_to_batch(stmt), recon

    if fmt == "pdf":
        if is_icbc_credit_pdf(pdf_full_text):
            return parse_icbc_pdf_statement(pdf_full_text, pdf_pages_tables, filename=filename)
        return parse_debit_pdf(pdf_full_text, pdf_pages_tables, filename=filename)

    if fmt == "xlsx":
        rows = read_xlsx_first_sheet_rows(raw_bytes)
        if is_wechat_rows(rows):
            batch = parse_wechat_rows(rows)
            return batch, verify_wechat_batch(batch)
        if is_alipay_rows(rows):
            batch = parse_alipay_rows(rows)
            return batch, verify_alipay_batch(batch)
        raise BillParseError(
            f"未识别该 XLSX 为微信或支付宝原始账单（文件：{filename or '未命名'}）",
            channel="unknown",
            parser_version="router_v2",
        )

    if fmt == "csv":
        rows = decode_csv_rows(raw_bytes)
        if is_alipay_rows(rows):
            batch = parse_alipay_rows(rows)
            return batch, verify_alipay_batch(batch)
        if is_wechat_rows(rows):
            batch = parse_wechat_rows(rows)
            return batch, verify_wechat_batch(batch)
        raise BillParseError(
            f"未识别该 CSV 为支付宝或微信账单（文件：{filename or '未命名'}）",
            channel="unknown",
            parser_version="router_v2",
        )

    raise BillParseError(
        f"暂不支持的账单格式：{fmt or '未知'}（文件：{filename or '未命名'}）",
        channel="unknown",
        parser_version="router_v2",
    )
