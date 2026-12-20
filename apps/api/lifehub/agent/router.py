# -*- coding: utf-8 -*-
"""多模型隐私路由与 OpenAI 兼容客户端（支持 Prompt Cache 命中统计、预算熔断与本地模型槽位）。"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Protocol

from lifehub.agent.db import AgentStore
from lifehub.infra.llm import LLMClientError
from lifehub.settings import Settings


class BudgetExceededError(RuntimeError):
    """超出每日或每月费用熔断上限。"""


@dataclass(frozen=True)
class ModelTurnResult:
    content: str
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    model: str = ""
    input_tokens: int = 0
    cached_input_tokens: int = 0
    output_tokens: int = 0
    est_cost_cny: float = 0.0


class ModelProvider(Protocol):
    def chat(
        self,
        *,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        model: str,
        temperature: float = 0.2,
        timeout_seconds: int = 90,
    ) -> ModelTurnResult: ...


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


class OpenAICompatibleProvider:
    """标准 OpenAI-compatible /chat/completions 客户端（原生兼容 DeepSeek / OpenAI / Ollama / vLLM）。"""

    def __init__(self, *, api_key: str, base_url: str, is_local: bool = False) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.is_local = is_local

    def chat(
        self,
        *,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        model: str,
        temperature: float = 0.2,
        timeout_seconds: int = 90,
    ) -> ModelTurnResult:
        url = f"{self.base_url}/chat/completions"
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        req = urllib.request.Request(
            url,
            data=json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")[:400]
            raise LLMClientError(f"模型接口返回 HTTP {exc.code}：{body}") from exc
        except urllib.error.URLError as exc:
            raise LLMClientError(f"无法连接模型接口：{exc.reason}") from exc
        except TimeoutError as exc:
            raise LLMClientError(f"模型请求超时（>{timeout_seconds}s）") from exc

        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise LLMClientError(f"模型返回非 JSON 响应：{raw[:200]}") from exc

        choices = data.get("choices") or []
        if not choices:
            raise LLMClientError("模型返回空 choices")
        msg = choices[0].get("message") or {}
        content = msg.get("content") or ""
        if isinstance(content, list):
            content = "\n".join(str(p.get("text", "")) for p in content if isinstance(p, dict))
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

        usage = data.get("usage") or {}
        in_tok = int(usage.get("prompt_tokens") or 0)
        out_tok = int(usage.get("completion_tokens") or 0)
        # 兼容 DeepSeek prompt_cache_hit_tokens 与 OpenAI/Gemini prompt_tokens_details.cached_tokens
        cached_tok = int(
            usage.get("prompt_cache_hit_tokens")
            or (usage.get("prompt_tokens_details") or {}).get("cached_tokens")
            or 0
        )
        cost = estimate_cost_cny(
            input_tokens=in_tok,
            cached_input_tokens=cached_tok,
            output_tokens=out_tok,
            is_local=self.is_local,
        )
        return ModelTurnResult(
            content=str(content),
            tool_calls=tool_calls,
            model=str(data.get("model") or model),
            input_tokens=in_tok,
            cached_input_tokens=cached_tok,
            output_tokens=out_tok,
            est_cost_cny=cost,
        )


class ModelRouter:
    """按隐私等级、任务类型与费用预算选择模型供应商，预留 P0 本地模型槽位。"""

    def __init__(
        self,
        *,
        settings: Settings,
        agent_store: AgentStore,
        provider_override: ModelProvider | None = None,
    ) -> None:
        self.settings = settings
        self.agent_store = agent_store
        self._provider_override = provider_override

    @property
    def is_configured(self) -> bool:
        return bool(self._provider_override or self.settings.agent_configured or self.has_local_slot)

    @property
    def has_local_slot(self) -> bool:
        return bool(self.settings.agent_local_base_url and self.settings.agent_local_model)

    def check_budget(self, *, today_iso: str | None = None) -> dict[str, Any]:
        summary = self.agent_store.budget_summary(today_iso=today_iso)
        day_cost = float(summary["today"]["est_cost_cny"])
        mon_cost = float(summary["month"]["est_cost_cny"])
        if self.settings.agent_daily_budget_cny > 0 and day_cost >= self.settings.agent_daily_budget_cny:
            raise BudgetExceededError(
                f"已触发每日预算熔断（当日估算 {day_cost:.4f} 元 >= 上限 {self.settings.agent_daily_budget_cny:.2f} 元）"
            )
        if self.settings.agent_monthly_budget_cny > 0 and mon_cost >= self.settings.agent_monthly_budget_cny:
            raise BudgetExceededError(
                f"已触发每月预算熔断（当月估算 {mon_cost:.4f} 元 >= 上限 {self.settings.agent_monthly_budget_cny:.2f} 元）"
            )
        return summary

    def resolve(self, *, task_type: str = "chat", privacy_level: str = "P1") -> tuple[ModelProvider, str]:
        if self._provider_override is not None:
            model = (
                self.settings.agent_model_compaction
                if task_type == "compaction"
                else self.settings.agent_model_chat
            )
            return self._provider_override, model

        if privacy_level == "P0":
            if self.has_local_slot:
                return (
                    OpenAICompatibleProvider(
                        api_key="",
                        base_url=self.settings.agent_local_base_url or "",
                        is_local=True,
                    ),
                    self.settings.agent_local_model or "",
                )
            raise LLMClientError("P0 绝密级任务仅允许路由至本地模型，当前未配置 LIFEHUB_AGENT_LOCAL_BASE_URL")

        api_key = self.settings.effective_agent_api_key
        if not api_key:
            raise LLMClientError(
                "尚未配置模型 API Key（请设置 LIFEHUB_AGENT_API_KEY 或 LIFEHUB_DEEPSEEK_API_KEY）"
            )
        model = (
            self.settings.agent_model_compaction
            if task_type == "compaction"
            else self.settings.agent_model_chat
        )
        return (
            OpenAICompatibleProvider(
                api_key=api_key,
                base_url=self.settings.effective_agent_base_url,
                is_local=False,
            ),
            model,
        )
