# -*- coding: utf-8 -*-
"""隐私脱敏防线：字段级投影（PrivacyProjector）+ 出网内容扫描（OutboundDLPFilter）。"""
from __future__ import annotations

import re
from typing import Any

# 18 位中国大陆居民身份证（含出生年份 1900-2099 范围过滤，降低误伤普通长编号）
_ID_CARD_RE = re.compile(
    r"(?<!\d)[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?!\d)"
)
# 16~19 位数字候选（需配合 Luhn 校验确认是否疑似银行卡号）
_CARD_CANDIDATE_RE = re.compile(r"(?<!\d)(\d{16,19})(?!\d)")
# 常见 API 秘钥与令牌格式
_SECRET_RE = re.compile(
    r"\b(?:sk-[A-Za-z0-9_-]{16,}|ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|AIza[0-9A-Za-z_-]{20,})\b"
    r"|(?i:\bBearer\s+[A-Za-z0-9._-]{16,})"
)
# 私有网段 IPv4（防内网拓扑外泄）
_PRIVATE_IP_RE = re.compile(
    r"(?<!\d)(?:10\.\d{1,3}\.\d{1,3}\.\d{1,3}"
    r"|192\.168\.\d{1,3}\.\d{1,3}"
    r"|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3})(?::\d{1,5})?(?!\d)"
)
# 中国大陆手机号（独立 11 位）
_PHONE_RE = re.compile(r"(?<!\d)(1[3-9]\d{9})(?!\d)")


def _luhn_valid(digits: str) -> bool:
    total = 0
    reverse = digits[::-1]
    for i, ch in enumerate(reverse):
        n = ord(ch) - 48
        if i % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


class OutboundDLPFilter:
    """所有数据发往外部云端 LLM 前的最后一道正则脱敏防线。"""

    @classmethod
    def redact_text(cls, text: str) -> tuple[str, int]:
        if not text:
            return text, 0
        count = 0

        def _sub_secret(_m: re.Match[str]) -> str:
            nonlocal count
            count += 1
            return "[REDACTED_SECRET]"

        def _sub_id(_m: re.Match[str]) -> str:
            nonlocal count
            count += 1
            return "[REDACTED_ID]"

        def _sub_card(m: re.Match[str]) -> str:
            nonlocal count
            digits = m.group(1)
            if _luhn_valid(digits):
                count += 1
                return "[REDACTED_CARD]"
            return digits

        def _sub_ip(_m: re.Match[str]) -> str:
            nonlocal count
            count += 1
            return "[REDACTED_HOST]"

        def _sub_phone(_m: re.Match[str]) -> str:
            nonlocal count
            count += 1
            return "[REDACTED_PHONE]"

        out = _SECRET_RE.sub(_sub_secret, text)
        out = _ID_CARD_RE.sub(_sub_id, out)
        out = _CARD_CANDIDATE_RE.sub(_sub_card, out)
        out = _PRIVATE_IP_RE.sub(_sub_ip, out)
        out = _PHONE_RE.sub(_sub_phone, out)
        return out, count

    @classmethod
    def redact_value(cls, value: Any) -> tuple[Any, int]:
        if isinstance(value, str):
            return cls.redact_text(value)
        if isinstance(value, list):
            total = 0
            out_list = []
            for item in value:
                r, c = cls.redact_value(item)
                out_list.append(r)
                total += c
            return out_list, total
        if isinstance(value, dict):
            total = 0
            out_dict: dict[str, Any] = {}
            for k, v in value.items():
                r, c = cls.redact_value(v)
                out_dict[k] = r
                total += c
            return out_dict, total
        return value, 0


class PrivacyProjector:
    """字段级投影脱敏器：确保交易原始 raw JSON 与完整订单号/卡号绝不外流至云端模型。"""

    @staticmethod
    def mask_order_no(order_no: str | None) -> str:
        s = (order_no or "").strip()
        if not s:
            return ""
        if len(s) <= 4:
            return "****"
        return f"***{s[-4:]}"

    @classmethod
    def project_transaction(cls, row: dict[str, Any], *, include_links: bool = False) -> dict[str, Any]:
        projected: dict[str, Any] = {
            "id": row.get("id"),
            "tx_time": row.get("tx_time"),
            "platform": row.get("platform"),
            "platform_label": row.get("platform_label"),
            "amount_yuan": row.get("amount_yuan"),
            "direction": row.get("direction"),
            "category": row.get("category"),
            "category_auto": row.get("category_auto"),
            "category_user": row.get("category_user"),
            "summary": row.get("summary") or "",
            "counterparty": row.get("counterparty") or "",
            "item": row.get("item") or "",
            "note": row.get("note") or "",
            "pay_method": row.get("pay_method") or "",
            "status": row.get("status"),
            "confirmed": bool(row.get("confirmed")),
            "duplicate_of": row.get("duplicate_of"),
            "order_no_tail": cls.mask_order_no(row.get("order_no")),
        }
        if include_links and "links" in row:
            projected["links"] = row.get("links") or []
        redacted, _ = OutboundDLPFilter.redact_value(projected)
        return redacted
