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
