# -*- coding: utf-8 -*-
"""公共 LLM 客户端（DeepSeek OpenAI 兼容接口）与稳健 JSON 提取。"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class LLMCallResult:
    content: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    model: str = ""


class LLMClientError(RuntimeError):
    """调用远端 LLM 接口时发生网络、超时或协议异常。"""


class DeepSeekClient:
    """调用 DeepSeek 官方 API（原生支持 deepseek_web_search / deepseek_read_url 与深度思考）。"""

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str = "https://api.deepseek.com",
        web_tools: bool = True,
    ):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.web_tools = web_tools

    def complete(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        model: str,
        thinking: bool = False,
        timeout_seconds: int = 120,
    ) -> LLMCallResult:
        url = f"{self.base_url}/chat/completions"
        payload: dict[str, Any] = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.2 if not thinking else 1.0,
        }
        if self.web_tools:
            payload["tools"] = [
                {"type": "deepseek_web_search"},
                {"type": "deepseek_read_url"},
            ]
        if thinking:
            payload["thinking"] = {"type": "enabled"}

        req = urllib.request.Request(
            url,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")[:400]
            raise LLMClientError(f"DeepSeek API 返回 HTTP {exc.code}：{body}") from exc
        except urllib.error.URLError as exc:
            raise LLMClientError(f"无法连接 DeepSeek API：{exc.reason}") from exc
        except TimeoutError as exc:
            raise LLMClientError(f"DeepSeek API 请求超时（>{timeout_seconds}s）") from exc

        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise LLMClientError(f"DeepSeek API 返回非 JSON 响应：{raw[:200]}") from exc

        choices = data.get("choices") or []
        if not choices:
            raise LLMClientError("DeepSeek API 返回空 choices")
        msg = choices[0].get("message") or {}
        content = msg.get("content") or ""
        if isinstance(content, list):
            content = "\n".join(
                str(part.get("text", "")) for part in content if isinstance(part, dict)
            )
        usage = data.get("usage") or {}
        return LLMCallResult(
            content=str(content),
            prompt_tokens=int(usage.get("prompt_tokens") or 0),
            completion_tokens=int(usage.get("completion_tokens") or 0),
            model=str(data.get("model") or model),
        )


class VisionClient:
    """纯标准库 OpenAI 兼容多模态视觉客户端：用于从一次性密码截图中提取账单解压/打开密码。"""

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str,
        model: str,
    ):
        self.api_key = api_key.strip()
        self.base_url = base_url.strip().rstrip("/")
        self.model = model.strip()

    def extract_bill_passwords(
        self,
        image_bytes: bytes,
        *,
        mime_type: str = "image/png",
        filename: str = "",
        timeout_seconds: int = 45,
    ) -> list[dict[str, Any]]:
        """从手机银行/微信/支付宝导出密码截图中提取结构化密码候选，绝不落盘图片。"""
        import base64

        if not image_bytes:
            return []
        safe_mime = mime_type if mime_type.startswith("image/") else "image/png"
        b64 = base64.b64encode(image_bytes).decode("ascii")
        url = f"{self.base_url}/chat/completions"

        sys_prompt = (
            "你是账单解压密码提取助手。请从用户提供的截图（如微信支付服务通知、支付宝账单导出弹窗、"
            "银行流水导出短信或 App 提示页）中识别所有可能用于打开/解压账单 PDF 或 ZIP 的密码。\n"
            "严格返回 JSON 对象，不要输出多余说明：\n"
            '{"passwords":[{"value":"6位或多位密码原文","source_hint":"wechat|alipay|bank|unknown",'
            '"bank_hint":"银行关键词如招商/工商/农商/建行，未知留空","reason":"简短来源说明","confidence":0.98}]}\n'
            "规则：\n"
            "1. 只提取明确的文件打开密码/解压密码/提取码，不要把日期、金额、手机号、订单号当成密码；\n"
            "2. value 保持原始字符，去除首尾空格；\n"
            "3. 若图中没有密码，返回 {\"passwords\":[]}。"
        )
        payload: dict[str, Any] = {
            "model": self.model,
            "temperature": 0.0,
            "messages": [
                {"role": "system", "content": sys_prompt},
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": f"请提取这张截图中的账单解压/打开密码（文件名：{filename or 'screenshot'}）。",
                        },
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:{safe_mime};base64,{b64}"},
                        },
                    ],
                },
            ],
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")[:400]
            raise LLMClientError(f"Vision API 返回 HTTP {exc.code}：{body}") from exc
        except urllib.error.URLError as exc:
            raise LLMClientError(f"无法连接 Vision API：{exc.reason}") from exc
        except TimeoutError as exc:
            raise LLMClientError(f"Vision API 请求超时（>{timeout_seconds}s）") from exc

        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise LLMClientError(f"Vision API 返回非 JSON 响应：{raw[:200]}") from exc

        choices = data.get("choices") or []
        if not choices:
            raise LLMClientError("Vision API 返回空 choices")
        msg = choices[0].get("message") or {}
        content = msg.get("content") or ""
        if isinstance(content, list):
            content = "\n".join(str(p.get("text", "")) for p in content if isinstance(p, dict))

        obj = extract_json_object(str(content))
        raw_list = obj.get("passwords") or obj.get("items") or []
        out: list[dict[str, Any]] = []
        seen: set[str] = set()
        for item in raw_list:
            if not isinstance(item, dict):
                continue
            val = str(item.get("value") or "").strip()
            if not val or len(val) > 32 or val in seen:
                continue
            seen.add(val)
            src = str(item.get("source_hint") or "unknown").strip().lower()
            if src not in {"wechat", "alipay", "bank", "unknown"}:
                src = "unknown"
            try:
                conf = max(0.0, min(1.0, float(item.get("confidence", 0.8))))
            except (TypeError, ValueError):
                conf = 0.8
            out.append(
                {
                    "value": val,
                    "source_hint": src,
                    "bank_hint": str(item.get("bank_hint") or "").strip()[:32],
                    "reason": str(item.get("reason") or "").strip()[:80],
                    "confidence": conf,
                }
            )
        out.sort(key=lambda x: x["confidence"], reverse=True)
        return out[:8]


def _slice_braces(text: str) -> str:
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        return text[start : end + 1]
    return ""


def extract_json_object(text: str) -> dict[str, Any]:
    """从模型自由文本中稳健提取 JSON 对象（兼容 ```json 代码块与前后说明文字）。"""
    s = (text or "").strip()
    if not s:
        return {"summary": "", "items": []}

    for m in re.finditer(r"```(?:json)?\s*([\s\S]*?)\s*```", s, flags=re.IGNORECASE):
        candidate = m.group(1).strip()
        try:
            parsed = json.loads(candidate)
            if isinstance(parsed, dict):
                return parsed
            if isinstance(parsed, list):
                return {"summary": "", "items": parsed}
        except json.JSONDecodeError:
            continue

    for candidate in (s, _slice_braces(s)):
        if not candidate:
            continue
        try:
            parsed = json.loads(candidate)
            if isinstance(parsed, dict):
                return parsed
            if isinstance(parsed, list):
                return {"summary": "", "items": parsed}
        except json.JSONDecodeError:
            continue
    return {"summary": s[:240], "items": []}
