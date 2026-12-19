# -*- coding: utf-8 -*-
"""支付网关前缀清洗器：把银行账单里的“支付宝-美团外卖”“财付通-星巴克”拆分为 (支付渠道, 净商户名)。"""
from __future__ import annotations

import re

# 按前缀长度与特异度降序匹配，返回 (规范化渠道名, 匹配正则)
CHANNEL_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("支付宝", re.compile(r"^(?:支付宝(?:（中国）|[(]中国[)])?(?:网络技术有限公司)?|ALIPAY)\s*[-—_:/：·\s]+", re.IGNORECASE)),
    ("微信支付", re.compile(r"^(?:财付通(?:支付科技有限公司)?|微信支付|WECHAT(?:\s*PAY)?|TENPAY)\s*[-—_:/：·\s]+", re.IGNORECASE)),
    ("美团支付", re.compile(r"^(?:美团支付|北京钱袋宝|美团)\s*[-—_:/：·\s]+", re.IGNORECASE)),
    ("京东支付", re.compile(r"^(?:京东支付|网银在线|京东)\s*[-—_:/：·\s]+", re.IGNORECASE)),
    ("抖音支付", re.compile(r"^(?:抖音支付|合众易宝|字节跳动)\s*[-—_:/：·\s]+", re.IGNORECASE)),
    ("云闪付", re.compile(r"^(?:云闪付|银联(?:在线|二维码)?|UNIONPAY)\s*[-—_:/：·\s]+", re.IGNORECASE)),
    ("Apple Pay", re.compile(r"^(?:APPLE\s*PAY)\s*[-—_:/：·\s]+", re.IGNORECASE)),
)

# 纯网关名（无后续商户名时的兜底映射）
BARE_CHANNELS: tuple[tuple[str, str], ...] = (
    ("支付宝", "支付宝"),
    ("财付通", "微信支付"),
    ("微信支付", "微信支付"),
    ("美团支付", "美团支付"),
    ("京东支付", "京东支付"),
    ("云闪付", "云闪付"),
)


def clean_merchant(raw_text: str | None) -> tuple[str, str]:
    """清洗银行账单摘要，返回 (pay_channel, merchant)。

    示例：
      "支付宝-美团外卖"        -> ("支付宝", "美团外卖")
      "财付通-星巴克咖啡(广州)" -> ("微信支付", "星巴克咖啡(广州)")
      "山姆会员商店"          -> ("直刷", "山姆会员商店")
    """
    text = re.sub(r"\s+", " ", (raw_text or "").strip())
    if not text:
        return ("直刷", "")

    for channel, pattern in CHANNEL_PATTERNS:
        m = pattern.match(text)
        if m:
            rest = text[m.end():].strip(" -—_:/：·")
            return (channel, rest or text)

    for keyword, channel in BARE_CHANNELS:
        if text == keyword or text.startswith(keyword + "（") or text.startswith(keyword + "("):
            return (channel, text)

    return ("直刷", text)
