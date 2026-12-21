# -*- coding: utf-8 -*-
"""Unified Tool Registry：统一工具契约声明（同时服务 Web Agent 与 MCP Server）。"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal

from lifehub.agent.db import AgentStore
from lifehub.cache.epoch import EpochBus
from lifehub.cache.snapshots import SnapshotManager
from lifehub.cache.spillover import SpilloverManager
from lifehub.cache.store import CacheStore
from lifehub.ledger import Ledger
from lifehub.settings import Settings
from lifehub.sources import World
from lifehub.state import StateStore

ToolTier = Literal["T0", "T1", "T2"]
PrivacyLevel = Literal["P0", "P1", "P2"]
CachePolicy = Literal["DOMAIN_READ", "EXTERNAL_FETCH", "MUTATION", "NONE"]


@dataclass
class ToolContext:
    world_provider: Callable[[], World]
    state: StateStore
    ledger_provider: Callable[[], Ledger | None]
    settings: Settings
    today_provider: Callable[[], date]
    epoch_bus: EpochBus
    cache: CacheStore
    snapshots: SnapshotManager
    spillover: SpilloverManager
    agent_store: AgentStore
    vault_manager: Any = None
    evolution_engine: Any = None
    channel: str = "internal"
    session_id: str = ""
    readonly_mode: bool = False

    def world(self) -> World:
        return self.world_provider()

    def ledger(self) -> Ledger | None:
        return self.ledger_provider()

    def today(self) -> date:
        return self.today_provider()


@dataclass(frozen=True)
class ToolSpec:
    name: str
    domain: str
    description: str
    tier: ToolTier
    privacy_level: PrivacyLevel
    cache_policy: CachePolicy
    epoch_deps: tuple[str, ...]
    input_schema: dict[str, Any]
    handler: Callable[[ToolContext, dict[str, Any]], dict[str, Any]]
    ttl_seconds: int = 3600
    swr_seconds: int | None = None
    ui_invalidate_domains: tuple[str, ...] = field(default_factory=tuple)

    def openai_function_def(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": f"[{self.tier}/{self.privacy_level}] {self.description}",
                "parameters": self.input_schema,
            },
        }

    def mcp_tool_def(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": f"[{self.tier}/{self.privacy_level}] {self.description}",
            "inputSchema": self.input_schema,
            "annotations": {
                "readOnlyHint": self.tier == "T0",
                "idempotentHint": self.tier in {"T0", "T1"},
                "destructiveHint": False,
            },
        }


class ToolRegistry:
    """确定性工具注册中心：按名称升序输出 Schema，保证 L1 Prompt Prefix 字节稳定。"""

    def __init__(self) -> None:
        self._specs: dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> None:
        if spec.name in self._specs:
            raise ValueError(f"重复注册工具：{spec.name}")
        self._specs[spec.name] = spec

    def get(self, name: str) -> ToolSpec | None:
        return self._specs.get(name)

    def list_specs(self) -> list[ToolSpec]:
        return [self._specs[k] for k in sorted(self._specs)]

    def openai_tools(self) -> list[dict[str, Any]]:
        return [s.openai_function_def() for s in self.list_specs()]

    def mcp_tools(self) -> list[dict[str, Any]]:
        return [s.mcp_tool_def() for s in self.list_specs()]

    def schema_hash(self) -> str:
        raw = json.dumps(self.openai_tools(), sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
