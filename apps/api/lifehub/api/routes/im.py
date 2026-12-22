# -*- coding: utf-8 -*-
"""IM 通道回调路由：飞书事件订阅 Webhook 与交互式审批卡片回调。"""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from lifehub.api import deps
from lifehub.im.feishu import FeishuAdapter

router = APIRouter(prefix="/im/feishu", tags=["im"])


@router.post("/webhook", summary="飞书事件订阅回调（URL 校验与私信对话）")
async def feishu_webhook(
    request: Request,
    adapter: FeishuAdapter = Depends(deps.feishu_adapter),
):
    raw = await request.body()
    if not adapter.verify_signature(
        timestamp=request.headers.get("x-lark-request-timestamp") or "",
        nonce=request.headers.get("x-lark-request-nonce") or "",
        raw_body=raw,
        signature=request.headers.get("x-lark-signature") or "",
    ):
        return JSONResponse(status_code=401, content={"error": {"code": "invalid_signature", "message": "飞书请求签名校验失败"}})
    try:
        payload = json.loads(raw.decode("utf-8"))
    except Exception:
        return JSONResponse(status_code=400, content={"error": {"code": "invalid_json", "message": "请求体非合法 JSON"}})
    status_code, body = await run_in_threadpool(adapter.handle_webhook, payload)
    return JSONResponse(status_code=status_code, content=body)


@router.post("/card-action", summary="飞书交互式审批卡片点击回调（Tier 2 提案批准/驳回）")
async def feishu_card_action(
    request: Request,
    adapter: FeishuAdapter = Depends(deps.feishu_adapter),
):
    raw = await request.body()
    if not adapter.verify_signature(
        timestamp=request.headers.get("x-lark-request-timestamp") or "",
        nonce=request.headers.get("x-lark-request-nonce") or "",
        raw_body=raw,
        signature=request.headers.get("x-lark-signature") or "",
    ):
        return JSONResponse(status_code=401, content={"error": {"code": "invalid_signature", "message": "飞书卡片签名校验失败"}})
    try:
        payload = json.loads(raw.decode("utf-8"))
    except Exception:
        return JSONResponse(status_code=400, content={"error": {"code": "invalid_json", "message": "请求体非合法 JSON"}})
    status_code, body = await run_in_threadpool(adapter.handle_card_action, payload)
    return JSONResponse(status_code=status_code, content=body)
