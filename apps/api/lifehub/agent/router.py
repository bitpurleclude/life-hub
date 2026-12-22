# -*- coding: utf-8 -*-
"""多模型隐私路由与 OpenAI 兼容客户端（支持 Prompt Cache 命中统计、真流式 SSE、预算熔断与本地模型槽位）。"""
from __future__ import annotations

from collections.abc import Iterator
from typing import Any, Protocol

from lifehub.agent.db import AgentStore
from lifehub.infra.llm import (
    LLMClientError,
    ModelTurnResult,
    OpenAICompatibleClient,
    estimate_cost_cny,
)
from lifehub.settings import Settings

__all__ = [
    "BudgetExceededError",
    "ModelProvider",
    "ModelRouter",
    "ModelTurnResult",
    "OpenAICompatibleProvider",
    "estimate_cost_cny",
]


class BudgetExceededError(RuntimeError):
    """超出每日或每月费用熔断上限。"""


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


class OpenAICompatibleProvider:
    """标准 OpenAI-compatible /chat/completions 客户端（委托统一 OpenAICompatibleClient，支持同步与真 SSE 流式）。"""

    def __init__(self, *, api_key: str, base_url: str, is_local: bool = False) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.is_local = is_local
        self._client = OpenAICompatibleClient(
            api_key=api_key,
            base_url=self.base_url,
            is_local=is_local,
            error_prefix="模型接口",
        )

    def chat(
        self,
        *,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        model: str,
        temperature: float = 0.2,
        timeout_seconds: int = 90,
    ) -> ModelTurnResult:
        return self._client.chat(
            messages=messages,
            tools=tools,
            model=model,
            temperature=temperature,
            timeout_seconds=timeout_seconds,
        )

    def chat_stream(
        self,
        *,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        model: str,
        temperature: float = 0.2,
        timeout_seconds: int = 90,
    ) -> Iterator[dict[str, Any]]:
        return self._client.chat_stream(
            messages=messages,
            tools=tools,
            model=model,
            temperature=temperature,
            timeout_seconds=timeout_seconds,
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
