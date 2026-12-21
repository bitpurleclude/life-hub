# -*- coding: utf-8 -*-
"""文档资料库域工具：vault.list_documents、vault.search_documents、vault.get_health_trends。"""
from __future__ import annotations

from typing import Any

from lifehub.tools.registry import ToolContext, ToolRegistry, ToolSpec


def _vault_list_documents(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    vm = getattr(ctx, "vault_manager", None)
    if vm is None:
        return {"available": False, "count": 0, "items": [], "message": "文档资料库未初始化"}
    domain = args.get("domain")
    limit = max(1, min(100, int(args.get("limit") or 30)))
    items = vm.list_documents(domain=domain, limit=limit)
    return {"available": True, "count": len(items), "items": items}


def _vault_search_documents(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    query = str(args.get("query") or "").strip()
    vm = getattr(ctx, "vault_manager", None)
    if vm is None:
        return {"available": False, "query": query, "count": 0, "hits": [], "message": "文档资料库未初始化"}
    if not query:
        return {"available": True, "query": "", "count": 0, "hits": []}
    domain = args.get("domain")
    limit = max(1, min(50, int(args.get("limit") or 10)))
    hits = vm.search(query, domain=domain, limit=limit)
    return {"available": True, "query": query, "count": len(hits), "hits": hits}


def _vault_get_health_trends(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    vm = getattr(ctx, "vault_manager", None)
    if vm is None:
        return {
            "available": False,
            "metric_count": 0,
            "report_dates": [],
            "metrics": [],
            "abnormal_alerts": [],
            "message": "文档资料库未初始化",
        }
    metric_key = args.get("metric_key")
    trends = vm.health_trends(metric_key=metric_key)
    return {"available": True, **trends}


def register_vault_tools(registry: ToolRegistry) -> None:
    registry.register(
        ToolSpec(
            name="vault.list_documents",
            domain="vault",
            description="列出个人文档资料库（健康体检、保单、订阅与通用文档）中的已入库文档摘要与结构化元数据。",
            tier="T0",
            privacy_level="P1",
            cache_policy="DOMAIN_READ",
            epoch_deps=("vault",),
            input_schema={
                "type": "object",
                "properties": {
                    "domain": {
                        "type": "string",
                        "description": "可选：按文档域过滤，如 health / insurance / subscription / general",
                    },
                    "limit": {"type": "integer", "minimum": 1, "maximum": 100, "default": 30},
                },
                "additionalProperties": False,
            },
            handler=_vault_list_documents,
        )
    )
    registry.register(
        ToolSpec(
            name="vault.search_documents",
            domain="vault",
            description="在文档资料库中按关键词全文检索体检报告、保单条款或订阅文档片段。",
            tier="T0",
            privacy_level="P1",
            cache_policy="DOMAIN_READ",
            epoch_deps=("vault",),
            input_schema={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "minLength": 1, "description": "检索关键词或短语"},
                    "domain": {
                        "type": "string",
                        "description": "可选：限定检索文档域，如 health / insurance / subscription / general",
                    },
                    "limit": {"type": "integer", "minimum": 1, "maximum": 50, "default": 10},
                },
                "required": ["query"],
                "additionalProperties": False,
            },
            handler=_vault_search_documents,
        )
    )
    registry.register(
        ToolSpec(
            name="vault.get_health_trends",
            domain="vault",
            description="按体检日期汇总历史体检指标趋势、环比变化（up/down/stable）及偏高/偏低异常提醒。",
            tier="T0",
            privacy_level="P1",
            cache_policy="DOMAIN_READ",
            epoch_deps=("vault",),
            input_schema={
                "type": "object",
                "properties": {
                    "metric_key": {
                        "type": "string",
                        "description": "可选：仅查询单项指标，如 fasting_glucose / ldl_c / uric_acid / bmi",
                    },
                },
                "additionalProperties": False,
            },
            handler=_vault_get_health_trends,
        )
    )
