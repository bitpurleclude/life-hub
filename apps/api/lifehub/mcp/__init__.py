# -*- coding: utf-8 -*-
"""life-hub MCP Server（基于统一 ToolGateway 暴露工具与只读 L2 快照资源）。"""
from __future__ import annotations

from lifehub.mcp.server import MCP_RESOURCES, MCPServer
from lifehub.mcp.transport import create_mcp_http_router, run_stdio_server

__all__ = [
    "MCP_RESOURCES",
    "MCPServer",
    "create_mcp_http_router",
    "run_stdio_server",
]
