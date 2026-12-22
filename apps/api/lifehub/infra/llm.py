# -*- coding: utf-8 -*-
"""公共 LLM 客户端（统一 OpenAI 兼容 / DeepSeek / 多模态视觉客户端、真 SSE 流式与稳健 JSON 提取）。"""
from __future__ import annotations

import base64
import json
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Any

import httpx

from lifehub.infra.http import get_http_client


@dataclass(frozen=True)
class LLMCallResult:
    content: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    model: str = ""
    cached_tokens: int = 0
    est_cost_cny: float = 0.0


@dataclass(frozen=True)
class ModelTurnResult:
    content: str
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    model: str = ""
    input_tokens: int = 0
    cached_input_tokens: int = 0
    output_tokens: int = 0
    est_cost_cny: float = 0.0


class LLMClientError(RuntimeError):
    """调用远端 LLM 接口时发生网络、超时或协议异常。"""


def estimate_cost_cny(
    *,
    input_tokens: int,
    cached_input_tokens: int,
    output_tokens: int,
    is_local: bool = False,
) -> float:
    """按主流高性价比模型口径估算人民币费用（本地模型记 0）。"""
    if is_local:
        return 0.0
    uncached = max(0, int(input_tokens) - int(cached_input_tokens))
    # 参考 DeepSeek V3/Chat 阶梯口径：未命中 ~2元/百万，命中 ~0.5元/百万，输出 ~3元/百万
    cost = (uncached * 2.0 + max(0, int(cached_input_tokens)) * 0.5 + max(0, int(output_tokens)) * 3.0) / 1_000_000.0
    return round(cost, 6)


def _extract_content_text(raw_content: Any) -> str:
    if raw_content is None:
        return ""
    if isinstance(raw_content, list):
        return "\n".join(str(part.get("text", "")) for part in raw_content if isinstance(part, dict))
    return str(raw_content)


def _extract_usage(usage: dict[str, Any] | None, *, is_local: bool) -> tuple[int, int, int, float]:
    u = usage or {}
    in_tok = int(u.get("prompt_tokens") or 0)
    out_tok = int(u.get("completion_tokens") or 0)
    # 兼容 DeepSeek prompt_cache_hit_tokens 与 OpenAI/Gemini prompt_tokens_details.cached_tokens
    cached_tok = int(
        u.get("prompt_cache_hit_tokens")
        or (u.get("prompt_tokens_details") or {}).get("cached_tokens")
        or 0
    )
    cost = estimate_cost_cny(
        input_tokens=in_tok,
        cached_input_tokens=cached_tok,
        output_tokens=out_tok,
        is_local=is_local,
    )
    return in_tok, cached_tok, out_tok, cost


class OpenAICompatibleClient:
    """统一 OpenAI-compatible /chat/completions 客户端（原生兼容 DeepSeek / OpenAI / Ollama / vLLM）。"""

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str,
        is_local: bool = False,
        error_prefix: str = "模型接口",
    ) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.is_local = is_local
        self._error_prefix = error_prefix

    def _build_headers(self, *, stream: bool = False) -> dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "Accept": "text/event-stream, application/json" if stream else "application/json",
        }
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def _build_payload(
        self,
        *,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        model: str,
        temperature: float = 0.2,
        thinking: bool = False,
        web_tools: bool = False,
        stream: bool = False,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        elif web_tools:
            payload["tools"] = [
                {"type": "deepseek_web_search"},
                {"type": "deepseek_read_url"},
            ]
        if thinking:
            payload["thinking"] = {"type": "enabled"}
        if stream:
            payload["stream"] = True
            payload["stream_options"] = {"include_usage": True}
        return payload

    def _parse_completion_json(self, data: dict[str, Any], *, default_model: str) -> ModelTurnResult:
        choices = data.get("choices") or []
        if not choices:
            raise LLMClientError(f"{self._error_prefix}返回空 choices")
        msg = choices[0].get("message") or {}
        content = _extract_content_text(msg.get("content"))
        raw_tcalls = msg.get("tool_calls") or []
        tool_calls: list[dict[str, Any]] = []
        for idx, tc in enumerate(raw_tcalls):
            if not isinstance(tc, dict):
                continue
            fn = tc.get("function") or {}
            tool_calls.append(
                {
                    "id": str(tc.get("id") or f"call_{idx}"),
                    "type": "function",
                    "function": {
                        "name": str(fn.get("name") or ""),
                        "arguments": fn.get("arguments")
                        if isinstance(fn.get("arguments"), str)
                        else json.dumps(fn.get("arguments") or {}, ensure_ascii=False),
                    },
                }
            )
        in_tok, cached_tok, out_tok, cost = _extract_usage(data.get("usage"), is_local=self.is_local)
        return ModelTurnResult(
            content=content,
            tool_calls=tool_calls,
            model=str(data.get("model") or default_model),
            input_tokens=in_tok,
            cached_input_tokens=cached_tok,
            output_tokens=out_tok,
            est_cost_cny=cost,
        )

    def chat(
        self,
        *,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        model: str,
        temperature: float = 0.2,
        thinking: bool = False,
        web_tools: bool = False,
        timeout_seconds: int = 90,
    ) -> ModelTurnResult:
        url = f"{self.base_url}/chat/completions"
        payload = self._build_payload(
            messages=messages,
            tools=tools,
            model=model,
            temperature=temperature,
            thinking=thinking,
            web_tools=web_tools,
            stream=False,
        )
        body = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        try:
            resp = get_http_client().post(
                url,
                content=body,
                headers=self._build_headers(stream=False),
                timeout=timeout_seconds,
            )
        except httpx.TimeoutException as exc:
            raise LLMClientError(f"{self._error_prefix}请求超时（>{timeout_seconds}s）") from exc
        except httpx.RequestError as exc:
            raise LLMClientError(f"无法连接{self._error_prefix}：{exc}") from exc

        if resp.status_code >= 400:
            raise LLMClientError(f"{self._error_prefix}返回 HTTP {resp.status_code}：{resp.text[:400]}")

        raw = resp.text
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise LLMClientError(f"{self._error_prefix}返回非 JSON 响应：{raw[:200]}") from exc
        if not isinstance(data, dict):
            raise LLMClientError(f"{self._error_prefix}返回非法 JSON 结构")
        return self._parse_completion_json(data, default_model=model)

    def chat_stream(
        self,
        *,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        model: str,
        temperature: float = 0.2,
        timeout_seconds: int = 90,
    ) -> Iterator[dict[str, Any]]:
        """真流式调用 /chat/completions：实时产出 {"type":"delta","content":...}，结束时产出 {"type":"result","result":ModelTurnResult}。"""
        url = f"{self.base_url}/chat/completions"
        payload = self._build_payload(
            messages=messages,
            tools=tools,
            model=model,
            temperature=temperature,
            stream=True,
        )
        body = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        headers = self._build_headers(stream=True)

        content_parts: list[str] = []
        tc_acc: dict[int, dict[str, Any]] = {}
        usage: dict[str, Any] = {}
        resp_model = model
        saw_sse = False
        raw_fallback_lines: list[str] = []

        try:
            with get_http_client().stream(
                "POST",
                url,
                content=body,
                headers=headers,
                timeout=timeout_seconds,
            ) as resp:
                if resp.status_code >= 400:
                    err_body = resp.read().decode("utf-8", errors="replace")[:400]
                    raise LLMClientError(f"{self._error_prefix}返回 HTTP {resp.status_code}：{err_body}")

                ctype = (resp.headers.get("content-type") or "").lower()
                if "application/json" in ctype:
                    raw = resp.read().decode("utf-8", errors="replace")
                    try:
                        data = json.loads(raw)
                    except json.JSONDecodeError as exc:
                        raise LLMClientError(f"{self._error_prefix}返回非 JSON 响应：{raw[:200]}") from exc
                    if not isinstance(data, dict):
                        raise LLMClientError(f"{self._error_prefix}返回非法 JSON 结构")
                    res = self._parse_completion_json(data, default_model=model)
                    if res.content and not res.tool_calls:
                        yield {"type": "delta", "content": res.content}
                    yield {"type": "result", "result": res}
                    return

                for line in resp.iter_lines():
                    stripped = line.strip()
                    if not stripped:
                        continue
                    if not saw_sse and not stripped.startswith("data:") and not stripped.startswith(":"):
                        raw_fallback_lines.append(stripped)
                        continue
                    if not stripped.startswith("data:"):
                        continue
                    saw_sse = True
                    data_str = stripped[5:].strip()
                    if not data_str:
                        continue
                    if data_str == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data_str)
                    except json.JSONDecodeError:
                        continue
                    if not isinstance(chunk, dict):
                        continue

                    if chunk.get("model"):
                        resp_model = str(chunk["model"])
                    if isinstance(chunk.get("usage"), dict):
                        usage = chunk["usage"]

                    choices = chunk.get("choices") or []
                    if not choices:
                        continue
                    choice0 = choices[0] if isinstance(choices[0], dict) else {}
                    delta = choice0.get("delta")
                    if not isinstance(delta, dict):
                        # 兼容部分代理在流末尾返回完整 message 的行为
                        msg_obj = choice0.get("message")
                        if isinstance(msg_obj, dict) and not content_parts and not tc_acc:
                            res = self._parse_completion_json(chunk, default_model=model)
                            if res.content and not res.tool_calls:
                                yield {"type": "delta", "content": res.content}
                            yield {"type": "result", "result": res}
                            return
                        continue

                    raw_tcalls = delta.get("tool_calls") or []
                    for pos, tc in enumerate(raw_tcalls):
                        if not isinstance(tc, dict):
                            continue
                        idx = int(tc.get("index", pos))
                        entry = tc_acc.setdefault(
                            idx,
                            {"id": f"call_{idx}", "name": "", "arguments": []},
                        )
                        if tc.get("id"):
                            entry["id"] = str(tc["id"])
                        fn = tc.get("function") or {}
                        if isinstance(fn, dict):
                            if fn.get("name"):
                                entry["name"] += str(fn["name"])
                            if fn.get("arguments") is not None:
                                arg_piece = fn["arguments"]
                                entry["arguments"].append(
                                    arg_piece
                                    if isinstance(arg_piece, str)
                                    else json.dumps(arg_piece, ensure_ascii=False)
                                )

                    delta_content = _extract_content_text(delta.get("content"))
                    if delta_content:
                        content_parts.append(delta_content)
                        if not tc_acc:
                            yield {"type": "delta", "content": delta_content}
        except httpx.TimeoutException as exc:
            raise LLMClientError(f"{self._error_prefix}请求超时（>{timeout_seconds}s）") from exc
        except httpx.RequestError as exc:
            raise LLMClientError(f"无法连接{self._error_prefix}：{exc}") from exc

        # 兼容未携带 application/json 响应头但直接返回整段 JSON 的上游代理
        if not saw_sse and raw_fallback_lines:
            raw_json = "\n".join(raw_fallback_lines)
            try:
                data = json.loads(raw_json)
            except json.JSONDecodeError as exc:
                raise LLMClientError(f"{self._error_prefix}返回非 JSON 响应：{raw_json[:200]}") from exc
            if not isinstance(data, dict):
                raise LLMClientError(f"{self._error_prefix}返回非法 JSON 结构")
            res = self._parse_completion_json(data, default_model=model)
            if res.content and not res.tool_calls:
                yield {"type": "delta", "content": res.content}
            yield {"type": "result", "result": res}
            return

        tool_calls = [
            {
                "id": tc_acc[k]["id"],
                "type": "function",
                "function": {
                    "name": tc_acc[k]["name"],
                    "arguments": "".join(tc_acc[k]["arguments"]),
                },
            }
            for k in sorted(tc_acc.keys())
        ]
        in_tok, cached_tok, out_tok, cost = _extract_usage(usage, is_local=self.is_local)
        yield {
            "type": "result",
            "result": ModelTurnResult(
                content="".join(content_parts),
                tool_calls=tool_calls,
                model=resp_model or model,
                input_tokens=in_tok,
                cached_input_tokens=cached_tok,
                output_tokens=out_tok,
                est_cost_cny=cost,
            ),
        }


class DeepSeekClient:
    """调用 DeepSeek 官方 API（OpenAICompatibleClient 薄封装，支持联网检索、深度思考与预算计费回调）。"""

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str = "https://api.deepseek.com",
        web_tools: bool = True,
        usage_recorder: Callable[[ModelTurnResult], None] | None = None,
        budget_checker: Callable[[], None] | None = None,
    ):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.web_tools = web_tools
        self._usage_recorder = usage_recorder
        self._budget_checker = budget_checker
        self._client = OpenAICompatibleClient(
            api_key=api_key,
            base_url=self.base_url,
            is_local=False,
            error_prefix="DeepSeek API ",
        )

    def complete(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        model: str,
        thinking: bool = False,
        timeout_seconds: int = 120,
    ) -> LLMCallResult:
        if self._budget_checker is not None:
            self._budget_checker()
        turn = self._client.chat(
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            model=model,
            temperature=0.2 if not thinking else 1.0,
            thinking=thinking,
            web_tools=self.web_tools,
            timeout_seconds=timeout_seconds,
        )
        if self._usage_recorder is not None:
            self._usage_recorder(turn)
        return LLMCallResult(
            content=turn.content,
            prompt_tokens=turn.input_tokens,
            completion_tokens=turn.output_tokens,
            model=turn.model,
            cached_tokens=turn.cached_input_tokens,
            est_cost_cny=turn.est_cost_cny,
        )


class VisionClient:
    """OpenAI 兼容多模态视觉客户端：用于从一次性密码截图中提取账单解压/打开密码。"""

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
        self._client = OpenAICompatibleClient(
            api_key=self.api_key,
            base_url=self.base_url,
            is_local=False,
            error_prefix="Vision API ",
        )

    def extract_bill_passwords(
        self,
        image_bytes: bytes,
        *,
        mime_type: str = "image/png",
        filename: str = "",
        timeout_seconds: int = 45,
    ) -> list[dict[str, Any]]:
        """从手机银行/微信/支付宝导出密码截图中提取结构化密码候选，绝不落盘图片。"""
        if not image_bytes:
            return []
        safe_mime = mime_type if mime_type.startswith("image/") else "image/png"
        b64 = base64.b64encode(image_bytes).decode("ascii")

        sys_prompt = (
            "你是账单解压密码提取助手。请从用户提供的截图（如微信支付服务通知、支付宝账单导出弹窗、"
            "银行流水导出短信或 App 提示页）中识别所有可能用于打开/解压账单 PDF 或 ZIP 的密码。\n"
            "严格返回 JSON 对象，不要输出多余说明：\n"
            '{"passwords":[{"value":"6位或多位密码原文","source_hint":"wechat|alipay|bank|unknown",'
            '"bank_hint":"银行关键词如招商/工商/农商/建行，未知留空","reason":"简短来源说明","confidence":0.98}]}\n'
            "规则：\n"
            "1. 只提取明确的文件打开密码/解压密码/提取码，不要把日期、金额、手机号、订单号当成密码；\n"
            "2. value 保持原始字符，去除首尾空格；\n"
            '3. 若图中没有密码，返回 {"passwords":[]}。'
        )
        turn = self._client.chat(
            model=self.model,
            temperature=0.0,
            timeout_seconds=timeout_seconds,
            messages=[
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
        )

        obj = extract_json_object(turn.content)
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
