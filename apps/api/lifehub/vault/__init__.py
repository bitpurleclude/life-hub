# -*- coding: utf-8 -*-
"""轻量文档域资料库（Vault）与 L4 内容寻址解析缓存（CAS）包入口。"""
from __future__ import annotations

from lifehub.vault.cas import VaultCasCache
from lifehub.vault.manager import ALLOWED_DOMAINS, VaultManager, sanitize_filename, validate_domain
from lifehub.vault.parsers import (
    PARSER_VERSION,
    build_document_summary,
    chunk_text,
    extract_structured,
    extract_text,
)

__all__ = [
    "ALLOWED_DOMAINS",
    "PARSER_VERSION",
    "VaultCasCache",
    "VaultManager",
    "build_document_summary",
    "chunk_text",
    "extract_structured",
    "extract_text",
    "sanitize_filename",
    "validate_domain",
]
