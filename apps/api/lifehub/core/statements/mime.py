# -*- coding: utf-8 -*-
"""RFC822 邮件解包器：兼容直收、自动转发（Fw:/转发:）与嵌套 message/rfc822 转发，支持 GB18030/UTF-8 编码容错。"""
from __future__ import annotations

import email
import re
from email.header import decode_header
from email.message import Message
from email.policy import default as default_policy

from lifehub.core.statements.types import EmailAttachment, EmailDocument

FORWARD_PREFIX_RE = re.compile(r"^(?:(?:\s*(?:fw|fwd|re|转发|答复|回复)\s*[:：]\s*)+)", re.IGNORECASE)
CHARSET_ALIASES = {
    "gb2312": "gb18030",
    "gbk": "gb18030",
    "gb_2312": "gb18030",
    "gb_2312-80": "gb18030",
    "x-gbk": "gb18030",
    "utf8": "utf-8",
}


def decode_mime_header(raw: str | None) -> str:
    if not raw:
        return ""
    parts: list[str] = []
    for chunk, charset in decode_header(str(raw)):
        if isinstance(chunk, bytes):
            parts.append(decode_bytes(chunk, charset))
        else:
            parts.append(str(chunk))
    return "".join(parts).strip()


def decode_bytes(data: bytes, declared_charset: str | None = None) -> str:
    if not data:
        return ""
    candidates: list[str] = []
    if declared_charset:
        norm = declared_charset.strip().lower().strip("\"'")
        candidates.append(CHARSET_ALIASES.get(norm, norm))
    for fb in ("utf-8", "gb18030"):
        if fb not in candidates:
            candidates.append(fb)
    for enc in candidates:
        try:
            return data.decode(enc)
        except (LookupError, UnicodeDecodeError):
            continue
    return data.decode("utf-8", errors="replace")


def normalize_subject(subject: str) -> str:
    return FORWARD_PREFIX_RE.sub("", (subject or "").strip()).strip()


def _extract_from_message(msg: Message) -> tuple[list[str], list[str], list[EmailAttachment], Message | None]:
    html_parts: list[str] = []
    text_parts: list[str] = []
    attachments: list[EmailAttachment] = []
    nested_rfc822: Message | None = None

    if msg.is_multipart():
        for part in msg.walk():
            if part.is_multipart():
                continue
            ctype = (part.get_content_type() or "").lower()
            disp = (part.get_content_disposition() or "").lower()
            fname = decode_mime_header(part.get_filename())
            if ctype == "message/rfc822":
                payload = part.get_payload()
                if isinstance(payload, list) and payload and isinstance(payload[0], Message):
                    nested_rfc822 = payload[0]
                elif isinstance(payload, Message):
                    nested_rfc822 = payload
                else:
                    raw_nested = part.get_payload(decode=True)
                    if isinstance(raw_nested, bytes) and raw_nested:
                        nested_rfc822 = email.message_from_bytes(raw_nested, policy=default_policy)
                continue
            payload_bytes = part.get_payload(decode=True)
            if payload_bytes is None:
                continue
            if disp == "attachment" or (fname and ctype not in {"text/html", "text/plain"}):
                attachments.append(
                    EmailAttachment(
                        filename=fname or "attachment.bin",
                        content_type=ctype,
                        payload=payload_bytes,
                    )
                )
            elif ctype == "text/html":
                html_parts.append(decode_bytes(payload_bytes, part.get_content_charset()))
            elif ctype == "text/plain":
                text_parts.append(decode_bytes(payload_bytes, part.get_content_charset()))
    else:
        ctype = (msg.get_content_type() or "").lower()
        payload_bytes = msg.get_payload(decode=True) or b""
        text = decode_bytes(payload_bytes, msg.get_content_charset())
        if ctype == "text/html" or "<html" in text.lower() or "<table" in text.lower():
            html_parts.append(text)
        else:
            text_parts.append(text)

    return html_parts, text_parts, attachments, nested_rfc822


def parse_eml_bytes(raw: bytes) -> EmailDocument:
    """将原始 .eml 字节流解包为标准 EmailDocument；若为纯 HTML 字节流则自动回退。"""
    stripped = raw.lstrip()
    if stripped.lower().startswith((b"<!doctype", b"<html", b"<table", b"<div")):
        return parse_html_bytes(raw)

    msg = email.message_from_bytes(raw, policy=default_policy)
    outer_mid = (msg.get("Message-ID") or "").strip()
    outer_subject = decode_mime_header(msg.get("Subject"))
    outer_sender = decode_mime_header(msg.get("From"))
    outer_date = str(msg.get("Date") or "").strip()

    html_parts, text_parts, attachments, nested = _extract_from_message(msg)

    # 若邮箱以 message/rfc822 附件方式转发原账单，且外层无有效 HTML，则自动解包内层原邮件
    if nested is not None and not any("<table" in h.lower() for h in html_parts):
        n_html, n_text, n_att, _ = _extract_from_message(nested)
        if n_html or n_text or n_att:
            html_parts = n_html or html_parts
            text_parts = n_text or text_parts
            attachments = n_att or attachments
            nested_subject = decode_mime_header(nested.get("Subject"))
            nested_sender = decode_mime_header(nested.get("From"))
            nested_date = str(nested.get("Date") or "").strip()
            if nested_subject:
                outer_subject = nested_subject
            if nested_sender:
                outer_sender = nested_sender
            if nested_date:
                outer_date = nested_date

    # 选最长且包含表格的 HTML 段落作为主正文
    html_body = ""
    if html_parts:
        html_body = max(html_parts, key=lambda h: (1 if "<table" in h.lower() else 0, len(h)))
    text_body = "\n".join(p for p in text_parts if p).strip()

    return EmailDocument(
        message_id=outer_mid,
        subject=outer_subject,
        normalized_subject=normalize_subject(outer_subject),
        sender=outer_sender,
        date_header=outer_date,
        html_body=html_body,
        text_body=text_body,
        attachments=tuple(attachments),
    )


def parse_html_bytes(raw: bytes, *, filename: str = "") -> EmailDocument:
    """将直接导出的 .html 账单文件封装为 EmailDocument，复用同一套解析流水线。"""
    html_text = decode_bytes(raw)
    title_match = re.search(r"<title[^>]*>(.*?)</title>", html_text, re.IGNORECASE | re.DOTALL)
    subject = re.sub(r"\s+", " ", title_match.group(1)).strip() if title_match else (filename or "")
    return EmailDocument(
        message_id="",
        subject=subject,
        normalized_subject=normalize_subject(subject),
        sender="",
        date_header="",
        html_body=html_text,
        text_body="",
        attachments=(),
    )
