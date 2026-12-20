# -*- coding: utf-8 -*-
"""Agent 对话、变更提案与缓存/预算观测接口契约模型。"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from lifehub.api.common import CamelModel


class AgentStatusOut(CamelModel):
    configured: bool
    chat_model: str
    compaction_model: str
    local_slot_configured: bool
    mcp_http_enabled: bool
    mcp_readonly: bool
    tool_count: int
    daily_budget_cny: float
    monthly_budget_cny: float
    today_cost_cny: float
    month_cost_cny: float
    pending_proposal_count: int
    feishu_enabled: bool = False
    unread_alert_count: int = 0


class AgentSessionCreateIn(CamelModel):
    title: str = Field(default="新对话", max_length=80)
    page_context_key: str = Field(default="", max_length=120)


class AgentSessionOut(CamelModel):
    id: str
    channel: str
    title: str
    active_model: str
    page_context_key: str
    checkpoint_up_to_seq: int
    total_input_tokens: int
    total_cached_tokens: int
    total_output_tokens: int
    est_cost_cny: float
    created_at: str
    updated_at: str


class AgentSessionListOut(CamelModel):
    items: list[AgentSessionOut]


class AgentMessageOut(CamelModel):
    id: str
    session_id: str
    seq: int
    role: str
    content: str
    tool_name: str = ""
    token_usage: dict[str, Any] = Field(default_factory=dict)
    trace: dict[str, Any] = Field(default_factory=dict)
    created_at: str


class AgentMessageListOut(CamelModel):
    session: AgentSessionOut
    items: list[AgentMessageOut]


class AgentMessageCreateIn(CamelModel):
    content: str = Field(min_length=1, max_length=8000)
    page_context_key: str = Field(default="", max_length=120)


class AgentProposalOut(CamelModel):
    id: str
    session_id: str
    domain: str
    target_path: str
    action_type: str
    title: str
    rationale: str
    diff: dict[str, Any]
    base_epoch: dict[str, Any]
    status: Literal["pending", "approved", "rejected", "applied", "stale"]
    decision_note: str
    created_at: str
    decided_at: str | None = None
    applied_at: str | None = None


class AgentProposalListOut(CamelModel):
    items: list[AgentProposalOut]


class AgentProposalDecideIn(CamelModel):
    decision: Literal["approved", "rejected"]
    note: str = Field(default="", max_length=500)


class CacheLayerMetricOut(CamelModel):
    layer: str
    hits: int
    misses: int
    stale_hits: int
    hit_rate: float
    saved_tokens_est: int
    saved_latency_ms: int


class EpochStateOut(CamelModel):
    epoch_key: str
    version: int
    fingerprint: str
    updated_at: str


class AuditEntryOut(CamelModel):
    id: int
    session_id: str
    channel: str
    tool_name: str
    tier: str
    privacy_level: str
    cache_outcome: str
    spilled: bool
    dlp_redactions: int
    epoch_digest: str
    latency_ms: int
    status: str
    error: str
    created_at: str


class AgentObservabilityOut(CamelModel):
    cache_layers: list[CacheLayerMetricOut]
    storage: dict[str, Any]
    epochs: list[EpochStateOut]
    budget: dict[str, Any]
    daily_budget_cny: float
    monthly_budget_cny: float
    recent_audit: list[AuditEntryOut]


class CachePurgeOut(CamelModel):
    ok: bool = True
    cleared: dict[str, int]
    warmed: dict[str, str]


class ProactiveConfigOut(CamelModel):
    enabled: bool
    daily_scan_time: str
    weekly_digest_enabled: bool
    weekly_digest_day: int
    weekly_digest_time: str
    anomaly_multiplier: float
    anomaly_min_yuan: float
    deadline_horizon_days: int
    webhook_configured: bool
    webhook_url_masked: str
    scheduler_active: bool
    feishu_enabled: bool
    updated_at: str


class ProactiveConfigUpdateIn(CamelModel):
    enabled: bool | None = None
    daily_scan_time: str | None = Field(default=None, max_length=10)
    weekly_digest_enabled: bool | None = None
    weekly_digest_day: int | None = Field(default=None, ge=0, le=6)
    weekly_digest_time: str | None = Field(default=None, max_length=10)
    anomaly_multiplier: float | None = Field(default=None, ge=1.2, le=10.0)
    anomaly_min_yuan: float | None = Field(default=None, ge=10.0)
    deadline_horizon_days: int | None = Field(default=None, ge=1, le=90)
    webhook_url: str | None = Field(default=None, max_length=500)


class ProactiveAlertOut(CamelModel):
    id: str
    kind: str
    severity: Literal["high", "medium", "low"]
    domain: str
    title: str
    summary: str
    detail: dict[str, Any]
    status: Literal["unread", "read", "resolved", "dismissed"]
    created_at: str
    updated_at: str


class ProactiveAlertPatchIn(CamelModel):
    status: Literal["unread", "read", "resolved", "dismissed"]


class ProactiveRunOut(CamelModel):
    id: str
    mode: str
    trigger: str
    status: str
    alerts_found: int
    alerts_inserted: int
    notified: bool
    summary: str
    started_at: str
    finished_at: str | None = None


class ProactiveRunRequestIn(CamelModel):
    mode: Literal["anomaly_scan", "weekly_digest"] = "anomaly_scan"
    notify: bool = True


class ProactiveOverviewOut(CamelModel):
    config: ProactiveConfigOut
    unread_count: int
    alerts: list[ProactiveAlertOut]
    runs: list[ProactiveRunOut]
    subscriptions: list[dict[str, Any]]
    weekly_digest: dict[str, Any]
