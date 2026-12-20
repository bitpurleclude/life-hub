# -*- coding: utf-8 -*-
"""MCP JSON-RPC 2.0 协议核心处理器（零重型外部依赖，兼容 MCP 2024-11-05 / 2025-03-26）。"""
from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from lifehub import __version__
from lifehub.tools.gateway import ToolExecutionError, ToolGateway
from lifehub.tools.registry import ToolContext

SUPPORTED_PROTOCOL_VERSION = "2025-03-26"

MCP_RESOURCES: list[dict[str, str]] = [
    {
        "uri": "lifehub://snapshots/facts_brief",
        "name": "个人事实基线快照",
        "description": "编译态个人画像、政策口径与全部事项进展摘要（L2 缓存）",
        "mimeType": "text/markdown",
        "view_name": "facts_brief",
    },
    {
        "uri": "lifehub://snapshots/ledger_overview",
        "name": "收支账本滚动概览",
        "description": "近 12 个月收支趋势、分类占比与待确认队列摘要（L2 缓存）",
        "mimeType": "application/json",
        "view_name": "ledger_rolling_overview",
    },
    {
        "uri": "lifehub://snapshots/car_matrix",
        "name": "买车候选决策矩阵",
        "description": "候选车型加权分排名、红线状态与默认金融月供摘要（L2 缓存）",
        "mimeType": "application/json",
        "view_name": "car_decision_matrix",
    },
    {
        "uri": "lifehub://snapshots/house_baseline",
        "name": "购房方案与现金流基线",
        "description": "预设与自定义购房方案及公积金/现金落地月摘要（L2 缓存）",
        "mimeType": "application/json",
        "view_name": "house_decision_baseline",
    },
]


def _jsonrpc_ok(req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _jsonrpc_err(req_id: Any, code: int, message: str, data: Any = None) -> dict[str, Any]:
    err: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": req_id, "error": err}


class MCPServer:
    """将 ToolGateway 与 L2 快照资源包装为标准 MCP Server。"""

    def __init__(
        self,
        *,
        gateway: ToolGateway,
        context_factory: Callable[[str], ToolContext],
    ) -> None:
        self.gateway = gateway
        self.context_factory = context_factory

    def handle_message(self, payload: dict[str, Any], *, channel: str = "mcp_stdio") -> dict[str, Any] | None:
        if not isinstance(payload, dict) or payload.get("jsonrpc") != "2.0":
            return _jsonrpc_err(None, -32600, "Invalid Request: must be a JSON-RPC 2.0 object")

        req_id = payload.get("id")
        method = payload.get("method")
        params = payload.get("params") or {}
        if not isinstance(method, str):
            return _jsonrpc_err(req_id, -32600, "Invalid Request: missing method")

        # Notifications（无 id）不返回响应体
        if method.startswith("notifications/"):
            return None

        if method == "initialize":
            req_ver = params.get("protocolVersion") if isinstance(params, dict) else None
            proto = str(req_ver) if req_ver in {"2024-11-05", "2025-03-26"} else SUPPORTED_PROTOCOL_VERSION
            return _jsonrpc_ok(
                req_id,
                {
                    "protocolVersion": proto,
                    "capabilities": {
                        "tools": {"listChanged": False},
                        "resources": {"subscribe": False, "listChanged": False},
                    },
                    "serverInfo": {"name": "life-hub-mcp", "version": __version__},
                },
            )

        if method == "ping":
            return _jsonrpc_ok(req_id, {})

        if method == "tools/list":
            return _jsonrpc_ok(req_id, {"tools": self.gateway.registry.mcp_tools()})

        if method == "tools/call":
            if not isinstance(params, dict) or not isinstance(params.get("name"), str):
                return _jsonrpc_err(req_id, -32602, "Invalid params: expected {name, arguments}")
            name = params["name"]
            arguments = params.get("arguments") or {}
            if not isinstance(arguments, dict):
                return _jsonrpc_err(req_id, -32602, "Invalid params: arguments must be an object")
            ctx = self.context_factory(channel)
            try:
                res = self.gateway.execute(name, arguments, ctx=ctx)
            except ToolExecutionError as exc:
                return _jsonrpc_ok(
                    req_id,
                    {
                        "isError": True,
                        "content": [
                            {
                                "type": "text",
                                "text": json.dumps(
                                    {"error": {"code": exc.code, "message": exc.message}},
                                    ensure_ascii=False,
                                ),
                            }
                        ],
                    },
                )
            body = {
                "data": res.data,
                "meta": {
                    "tool": res.tool_name,
                    "tier": res.tier,
                    "cacheOutcome": res.cache_outcome,
                    "spilled": res.spilled,
                    "refId": res.ref_id,
                    "epochDigest": res.epoch_digest,
                    "latencyMs": res.latency_ms,
                },
            }
            return _jsonrpc_ok(
                req_id,
                {
                    "isError": False,
                    "content": [{"type": "text", "text": json.dumps(body, ensure_ascii=False)}],
                    "structuredContent": body,
                },
            )

        if method == "resources/list":
            return _jsonrpc_ok(
                req_id,
                {
                    "resources": [
                        {
                            "uri": r["uri"],
                            "name": r["name"],
                            "description": r["description"],
                            "mimeType": r["mimeType"],
                        }
                        for r in MCP_RESOURCES
                    ]
                },
            )

        if method == "resources/read":
            if not isinstance(params, dict) or not isinstance(params.get("uri"), str):
                return _jsonrpc_err(req_id, -32602, "Invalid params: expected {uri}")
            uri = params["uri"]
            spec = next((r for r in MCP_RESOURCES if r["uri"] == uri), None)
            if spec is None:
                return _jsonrpc_err(req_id, -32002, f"Resource not found: {uri}")
            ctx = self.context_factory(channel)
            snap, _ = ctx.snapshots.get(
                spec["view_name"],
                world=ctx.world(),
                store=ctx.state,
                ledger=ctx.ledger(),
                today=ctx.today(),
            )
            text = (
                snap["payload_md"]
                if spec["mimeType"] == "text/markdown"
                else json.dumps(snap["payload"], ensure_ascii=False, indent=2)
            )
            return _jsonrpc_ok(
                req_id,
                {
                    "contents": [
                        {
                            "uri": uri,
                            "mimeType": spec["mimeType"],
                            "text": text,
                        }
                    ]
                },
            )

        return _jsonrpc_err(req_id, -32601, f"Method not found: {method}")
