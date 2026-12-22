# -*- coding: utf-8 -*-
"""事实与待办域工具：facts.get_brief、tasks.list_open。"""
from __future__ import annotations

from typing import Any

from lifehub.tools.registry import ToolContext, ToolRegistry, ToolSpec


def _facts_get_brief(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    snap, _ = ctx.snapshots.get(
        "facts_brief",
        world=ctx.world(),
        store=ctx.state,
        ledger=ctx.ledger(),
        today=ctx.today(),
    )
    return {
        "epoch_digest": snap["epoch_digest"],
        "brief": snap["payload"],
        "markdown": snap["payload_md"],
    }


def _tasks_list_open(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    w = ctx.world()
    states = ctx.state.all()
    today = ctx.today()
    matter_filter = args.get("matter")
    kind_filter = args.get("kind")
    status_filter = args.get("status") or "open"

    items = []
    for t in w.tasks:
        if matter_filter and t.matter != matter_filter:
            continue
        if kind_filter and t.kind != kind_filter:
            continue
        st = states.get(t.id, {})
        cur_status = st.get("status", "open")
        if status_filter != "all" and cur_status != status_filter:
            continue
        days_left = None if t.deadline is None else (t.deadline - today).days
        items.append(
            {
                "id": t.id,
                "matter": t.matter,
                "kind": t.kind,
                "title": t.title,
                "detail": t.detail,
                "proposal": t.proposal,
                "deadline": t.deadline.isoformat() if t.deadline else None,
                "days_left": days_left,
                "status": cur_status,
                "resolution": st.get("resolution", ""),
            }
        )
    return {"count": len(items), "items": items}


def register_facts_tools(registry: ToolRegistry) -> None:
    registry.register(
        ToolSpec(
            name="facts.get_brief",
            domain="facts",
            description="获取编译后的个人事实基线、政策口径与全部事项当前进展摘要（L2 快照）。",
            tier="T0",
            privacy_level="P1",
            cache_policy="DOMAIN_READ",
            epoch_deps=("data_git", "tasks", "ledger"),
            input_schema={"type": "object", "properties": {}, "additionalProperties": False},
            handler=_facts_get_brief,
        )
    )
    registry.register(
        ToolSpec(
            name="tasks.list_open",
            domain="tasks",
            description="按事项/类型/状态列出待核实、待拍板与待执行清单。",
            tier="T0",
            privacy_level="P1",
            cache_policy="DOMAIN_READ",
            epoch_deps=("data_git", "tasks"),
            input_schema={
                "type": "object",
                "properties": {
                    "matter": {"type": "string", "description": "可选：按事项过滤，如 car / house / ledger"},
                    "kind": {"type": "string", "enum": ["decision", "verify", "action"]},
                    "status": {"type": "string", "enum": ["open", "done", "dismissed", "all"], "default": "open"},
                },
                "additionalProperties": False,
            },
            handler=_tasks_list_open,
        )
    )
