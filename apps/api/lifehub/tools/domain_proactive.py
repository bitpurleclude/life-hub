# -*- coding: utf-8 -*-
"""主动巡检域工具：proactive.get_alerts、proactive.get_weekly_digest。"""
from __future__ import annotations

from typing import Any

from lifehub.proactive.detectors import build_weekly_digest, detect_ledger_anomalies
from lifehub.tools.registry import ToolContext, ToolRegistry, ToolSpec


def _proactive_get_alerts(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    status = str(args.get("status") or "active")
    limit = max(1, min(100, int(args.get("limit") or 30)))
    alerts = ctx.agent_store.list_proactive_alerts(status=status, limit=limit)
    live = detect_ledger_anomalies(ctx.ledger(), today=ctx.today())
    return {
        "stored_alerts": alerts,
        "live_subscriptions": live["subscriptions"],
        "live_spikes": live["spikes"],
    }


def _proactive_get_weekly_digest(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    digest = build_weekly_digest(
        ctx.world(),
        ctx.state,
        ctx.ledger(),
        today=ctx.today(),
    )
    return {"digest": digest}


def register_proactive_tools(registry: ToolRegistry) -> None:
    registry.register(
        ToolSpec(
            name="proactive.get_alerts",
            domain="proactive",
            description="获取主动巡检告警、识别出的周期性固定订阅/重复扣费与近期大额异动支出。",
            tier="T0",
            privacy_level="P1",
            cache_policy="DOMAIN_READ",
            epoch_deps=("proactive", "ledger", "tasks", "radar"),
            input_schema={
                "type": "object",
                "properties": {
                    "status": {"type": "string", "enum": ["active", "unread", "read", "resolved", "dismissed", "all"], "default": "active"},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 100, "default": 30},
                },
                "additionalProperties": False,
            },
            handler=_proactive_get_alerts,
        )
    )
    registry.register(
        ToolSpec(
            name="proactive.get_weekly_digest",
            domain="proactive",
            description="生成确定性每周收支与决策复盘简报（近 7 天收支、待确认、雷达高优、购房落地月与截止待办）。",
            tier="T0",
            privacy_level="P1",
            cache_policy="DOMAIN_READ",
            epoch_deps=("data_git", "ledger", "tasks", "radar", "house"),
            input_schema={"type": "object", "properties": {}, "additionalProperties": False},
            handler=_proactive_get_weekly_digest,
        )
    )
