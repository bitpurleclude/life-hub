# -*- coding: utf-8 -*-
"""MCP 传输层：本地 stdio 模式与 FastAPI Streamable HTTP (/mcp) 挂载。"""
from __future__ import annotations

import hmac
import json
import sys
from typing import TextIO

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from lifehub.mcp.server import MCPServer
from lifehub.settings import Settings


def run_stdio_server(
    server: MCPServer,
    *,
    stdin: TextIO | None = None,
    stdout: TextIO | None = None,
) -> int:
    """运行换行分隔 JSON-RPC 2.0 MCP stdio 服务（日志仅写 stderr，绝不污染 stdout）。"""
    inp = stdin or sys.stdin
    out = stdout or sys.stdout
    for raw_line in inp:
        line = raw_line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError as exc:
            resp = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"Parse error: {exc}"},
            }
            out.write(json.dumps(resp, ensure_ascii=False) + "\n")
            out.flush()
            continue
        resp = server.handle_message(msg, channel="mcp_stdio")
        if resp is not None:
            out.write(json.dumps(resp, ensure_ascii=False) + "\n")
            out.flush()
    return 0


def _verify_mcp_bearer(request: Request, settings: Settings) -> bool:
    expected = (settings.mcp_token or "").strip()
    if not expected:
        return False
    auth = (request.headers.get("authorization") or "").strip()
    if not auth.lower().startswith("bearer "):
        return False
    provided = auth[7:].strip()
    return hmac.compare_digest(provided, expected)


def create_mcp_http_router() -> APIRouter:
    """创建独立于 /api/v1 的 /mcp Streamable HTTP 路由（受 LIFEHUB_MCP_HTTP_ENABLED 与 LIFEHUB_MCP_TOKEN 控制）。"""
    router = APIRouter(include_in_schema=False)

    @router.post("/mcp")
    async def mcp_http_endpoint(request: Request):
        settings: Settings = request.app.state.settings
        if not settings.mcp_http_enabled:
            return JSONResponse(
                status_code=404,
                content={"error": {"code": "mcp_disabled", "message": "远程 MCP HTTP 端点未开启"}},
            )
        if not _verify_mcp_bearer(request, settings):
            return JSONResponse(
                status_code=401,
                content={"error": {"code": "unauthorized", "message": "无效或缺失 LIFEHUB_MCP_TOKEN Bearer 令牌"}},
            )
        try:
            body = await request.json()
        except Exception as exc:
            return JSONResponse(
                status_code=400,
                content={"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"Parse error: {exc}"}},
            )
        mcp_server: MCPServer = request.app.state.mcp_server
        if isinstance(body, list):
            responses = []
            for item in body:
                r = await run_in_threadpool(mcp_server.handle_message, item, channel="mcp_http")
                if r is not None:
                    responses.append(r)
            if not responses:
                return Response(status_code=202)
            return JSONResponse(status_code=200, content=responses)

        resp = await run_in_threadpool(mcp_server.handle_message, body, channel="mcp_http")
        if resp is None:
            return Response(status_code=202)
        return JSONResponse(status_code=200, content=resp)

    return router
