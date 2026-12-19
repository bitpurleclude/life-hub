# -*- coding: utf-8 -*-
"""统一 Webhook 推送：自动适配飞书 / 企微 / 钉钉 / Bark / 通用 JSON。"""
from __future__ import annotations

import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

logger = logging.getLogger("lifehub.notify")


def sanitize_http_url(url: Any, *, max_len: int = 500) -> str | None:
    if not isinstance(url, str):
        return None
    u = url.strip()
    if not u:
        return None
    parsed = urllib.parse.urlsplit(u)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return None
    return u[:max_len]


def send_webhook(
    webhook_url: str | None,
    *,
    title: str,
    lines: list[str],
    event: str | None = None,
    timeout_seconds: int = 10,
) -> bool:
    """向常见 Webhook 通道推送脱敏通知，失败只记日志不抛错。"""
    url = sanitize_http_url(webhook_url)
    if not url:
        return False
    body_text = "\n".join(lines).strip()
    parsed = urllib.parse.urlsplit(url)
    host = parsed.netloc.lower()
    low = url.lower()

    if "feishu.cn" in host or "larksuite.com" in host:
        payload: dict[str, Any] = {
            "msg_type": "text",
            "content": {"text": f"{title}\n\n{body_text}"},
        }
    elif "qyapi.weixin.qq.com" in host:
        payload = {
            "msgtype": "markdown",
            "markdown": {"content": f"### {title}\n{body_text}"},
        }
    elif "oapi.dingtalk.com" in host:
        payload = {
            "msgtype": "markdown",
            "markdown": {"title": title, "text": f"### {title}\n\n{body_text}"},
        }
    elif "day.app" in host or "/push" in low:
        payload = {"title": title, "body": body_text, "group": "life-hub"}
    else:
        payload = {"title": title, "text": body_text, "lines": lines}
        if event:
            payload["event"] = event

    req = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
            status = getattr(resp, "status", 200)
            return 200 <= int(status) < 300
    except (urllib.error.URLError, TimeoutError, OSError, Exception) as exc:  # pragma: no cover - 网络通知降级
        logger.warning("Webhook 推送失败（%s）：%s", event or "generic", exc)
        return False
