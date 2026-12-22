# -*- coding: utf-8 -*-
"""飞书机器人适配层：事件验签、24h 幂等去重、有界线程池、单会话串行锁与 Tier 2 交互审批卡片。"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import re
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from lifehub.agent.db import AgentStore
from lifehub.agent.runtime import AgentRuntime
from lifehub.cache.epoch import EpochBus
from lifehub.cache.store import CacheStore
from lifehub.infra.http import get_http_client
from lifehub.services.proposal_service import decide_tier2_proposal
from lifehub.settings import Settings
from lifehub.tools.registry import ToolContext

logger = logging.getLogger("lifehub.im.feishu")
_MENTION_RE = re.compile(r"@_user_\d+\s*")


def build_proposal_card(
    proposal: dict[str, Any],
    *,
    status_override: str | None = None,
    note: str = "",
) -> dict[str, Any]:
    """构造飞书交互式卡片（用于 Tier 2 权威数据变更提案的一键批准/驳回）。"""
    st = status_override or str(proposal.get("status") or "pending")
    header_color = {"pending": "orange", "approved": "green", "rejected": "grey", "stale": "red"}.get(st, "blue")
    status_label = {"pending": "待你审批", "approved": "已批准", "rejected": "已驳回", "stale": "已过期（事实已变更）"}.get(st, st)
    diff_preview = json.dumps(proposal.get("diff") or {}, ensure_ascii=False, indent=2)[:800]

    elements: list[dict[str, Any]] = [
        {
            "tag": "div",
            "text": {
                "tag": "lark_md",
                "content": (
                    f"**目标路径**：`{proposal.get('target_path', '')}`\n"
                    f"**所属域**：`{proposal.get('domain', '')}` · **状态**：{status_label}\n"
                    f"**原因**：{proposal.get('rationale') or '由智能体对话提议'}\n"
                    f"```json\n{diff_preview}\n```"
                ),
            },
        }
    ]
    if note:
        elements.append({"tag": "note", "elements": [{"tag": "plain_text", "content": note}]})

    if st == "pending":
        elements.append(
            {
                "tag": "action",
                "actions": [
                    {
                        "tag": "button",
                        "text": {"tag": "plain_text", "content": "批准提案"},
                        "type": "primary",
                        "value": {"proposal_id": proposal["id"], "decision": "approved"},
                    },
                    {
                        "tag": "button",
                        "text": {"tag": "plain_text", "content": "驳回"},
                        "type": "danger",
                        "value": {"proposal_id": proposal["id"], "decision": "rejected"},
                    },
                ],
            }
        )

    return {
        "config": {"wide_screen_mode": True},
        "header": {
            "template": header_color,
            "title": {"tag": "plain_text", "content": f"life-hub 变更提案 · {proposal.get('title', '')}"},
        },
        "elements": elements,
    }


class FeishuClient:
    """轻量飞书 Open API 客户端（复用共享 httpx 连接池 + tenant_access_token 内存缓存）。"""

    BASE_URL = "https://open.feishu.cn/open-apis"

    def __init__(self, *, app_id: str, app_secret: str) -> None:
        self.app_id = app_id
        self.app_secret = app_secret
        self._lock = threading.Lock()
        self._token: str = ""
        self._token_expires_at: float = 0.0

    def _get_tenant_token(self) -> str:
        with self._lock:
            if self._token and time.monotonic() < self._token_expires_at - 120:
                return self._token
            url = f"{self.BASE_URL}/auth/v3/tenant_access_token/internal"
            resp = get_http_client().post(
                url,
                json={"app_id": self.app_id, "app_secret": self.app_secret},
                headers={"Content-Type": "application/json"},
                timeout=10,
            )
            resp.raise_for_status()
            data = resp.json()
            if int(data.get("code", -1)) != 0 or not data.get("tenant_access_token"):
                raise RuntimeError(f"获取飞书 tenant_access_token 失败：{data.get('msg')}")
            self._token = str(data["tenant_access_token"])
            self._token_expires_at = time.monotonic() + int(data.get("expire") or 5400)
            return self._token

    def reply_message(self, message_id: str, *, msg_type: str, content: dict[str, Any]) -> bool:
        if not (self.app_id and self.app_secret and message_id):
            return False
        try:
            token = self._get_tenant_token()
            url = f"{self.BASE_URL}/im/v1/messages/{message_id}/reply"
            payload = {
                "msg_type": msg_type,
                "content": json.dumps(content, ensure_ascii=False),
            }
            resp = get_http_client().post(
                url,
                json=payload,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {token}",
                },
                timeout=15,
            )
            return 200 <= int(resp.status_code) < 300
        except Exception as exc:  # pragma: no cover - 外网降级
            logger.warning("飞书消息回复失败：%s", exc)
            return False


class FeishuAdapter:
    """飞书事件订阅与卡片交互回调处理器。"""

    def __init__(
        self,
        *,
        settings: Settings,
        agent_store: AgentStore,
        cache_store: CacheStore,
        epoch_bus: EpochBus,
        runtime: AgentRuntime,
        context_factory: Callable[[str], ToolContext],
        sender: Callable[[str, str, dict[str, Any]], bool] | None = None,
        async_dispatch: bool = True,
    ) -> None:
        self.settings = settings
        self.agent_store = agent_store
        self.cache_store = cache_store
        self.epoch_bus = epoch_bus
        self.runtime = runtime
        self.context_factory = context_factory
        self.async_dispatch = async_dispatch
        self._executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="lifehub-feishu")
        self._session_locks_guard = threading.Lock()
        self._session_locks: dict[str, threading.Lock] = {}
        if sender is not None:
            self._sender = sender
        elif settings.feishu_app_id and settings.feishu_app_secret:
            client = FeishuClient(app_id=settings.feishu_app_id, app_secret=settings.feishu_app_secret)
            self._sender = lambda mid, mtype, content: client.reply_message(mid, msg_type=mtype, content=content)
        else:
            self._sender = lambda _mid, _mtype, _content: False

    def shutdown(self, *, wait: bool = False) -> None:
        """优雅关闭飞书消息处理线程池。"""
        self._executor.shutdown(wait=wait, cancel_futures=not wait)

    def _get_session_lock(self, key: str) -> threading.Lock:
        with self._session_locks_guard:
            lock = self._session_locks.get(key)
            if lock is None:
                lock = threading.Lock()
                self._session_locks[key] = lock
            return lock

    def verify_token(self, payload: dict[str, Any]) -> bool:
        expected = (self.settings.feishu_verification_token or "").strip()
        if not expected:
            return False
        provided = str(payload.get("token") or (payload.get("header") or {}).get("token") or "").strip()
        return bool(provided) and hmac.compare_digest(provided, expected)

    def verify_signature(self, *, timestamp: str, nonce: str, raw_body: bytes, signature: str) -> bool:
        key = (self.settings.feishu_encrypt_key or "").strip()
        if not key:
            return True
        if not (timestamp and nonce and signature):
            return False
        expected = hashlib.sha256((timestamp + nonce + key).encode("utf-8") + raw_body).hexdigest()
        return hmac.compare_digest(expected, signature.strip())

    def is_user_allowed(self, open_id: str) -> bool:
        allowlist = self.settings.feishu_allowed_open_ids
        if not allowlist:
            return True
        return open_id in allowlist

    def handle_webhook(self, payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        if not self.settings.feishu_enabled:
            return 404, {"error": {"code": "feishu_disabled", "message": "飞书通道未启用"}}
        if not self.verify_token(payload):
            return 401, {"error": {"code": "unauthorized", "message": "飞书 Verification Token 校验失败"}}

        # 1. URL Verification 握手
        if payload.get("type") == "url_verification" and "challenge" in payload:
            return 200, {"challenge": payload["challenge"]}

        header = payload.get("header") or {}
        event_id = str(header.get("event_id") or "").strip()
        event_type = str(header.get("event_type") or "")
        event = payload.get("event") or {}

        # 2. 24h 事件幂等去重（防飞书超时重试触发重复对话）
        if event_id:
            idemp_key = f"feishu:ev:{event_id}"
            if self.cache_store.get_idempotency(idemp_key) is not None:
                return 200, {"ok": True, "deduped": True}
            self.cache_store.put_idempotency(
                idempotency_key=idemp_key,
                tool_name="im.feishu.webhook",
                args_hash=event_id,
                status="succeeded",
                response={"event_id": event_id},
            )

        if event_type != "im.message.receive_v1":
            return 200, {"ok": True, "ignored": event_type}

        sender_info = event.get("sender") or {}
        open_id = str((sender_info.get("sender_id") or {}).get("open_id") or "").strip()
        if not open_id:
            return 200, {"ok": True, "ignored": "missing_open_id"}
        if not self.is_user_allowed(open_id):
            logger.warning("拦截未授权飞书用户访问：%s", open_id[:8])
            return 403, {"error": {"code": "forbidden_user", "message": "当前飞书用户不在允许白名单内"}}

        msg = event.get("message") or {}
        message_id = str(msg.get("message_id") or "").strip()
        msg_type = str(msg.get("message_type") or "text")
        if msg_type != "text":
            self._sender(message_id, "text", {"text": "目前仅支持文本指令，后续阶段将支持 PDF 与图片归档。"})
            return 200, {"ok": True, "unsupported_type": msg_type}

        raw_content = str(msg.get("content") or "{}")
        try:
            text = str(json.loads(raw_content).get("text") or "")
        except json.JSONDecodeError:
            text = raw_content
        cleaned = _MENTION_RE.sub("", text).strip()
        if not cleaned:
            return 200, {"ok": True, "ignored": "empty_text"}

        def _process() -> None:
            try:
                self._run_user_turn(open_id=open_id, message_id=message_id, text=cleaned)
            except Exception as exc:  # pragma: no cover - 后台线程兜底
                logger.exception("处理飞书私信异常：%s", exc)

        if self.async_dispatch:
            self._executor.submit(_process)
        else:
            _process()
        return 200, {"ok": True, "accepted": True}

    def _run_user_turn(self, *, open_id: str, message_id: str, text: str) -> None:
        with self._get_session_lock(open_id):
            sess = self.agent_store.get_or_create_im_session(
                channel="feishu",
                external_user_id=open_id,
                active_model=self.settings.agent_model_chat,
            )
            ctx = self.context_factory("feishu")
            ctx.session_id = sess["id"]

            chunks: list[str] = []
            created_proposals: list[str] = []
            error_text = ""

            for ev in self.runtime.run_turn(sess["id"], text, ctx=ctx, page_context_key="im:feishu"):
                et = ev.get("type")
                if et == "text_delta":
                    chunks.append(str(ev.get("delta") or ""))
                elif et == "proposal_created" and ev.get("proposalId"):
                    created_proposals.append(str(ev["proposalId"]))
                elif et == "error":
                    error_text = str(ev.get("message") or "处理失败")

            reply_text = "".join(chunks).strip() or error_text or "已完成处理。"
            self._sender(message_id, "text", {"text": reply_text[:3500]})

            for pid in created_proposals:
                prop = self.agent_store.get_proposal(pid)
                if prop is not None:
                    self._sender(message_id, "interactive", build_proposal_card(prop))

    def handle_card_action(self, payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        if not self.settings.feishu_enabled:
            return 404, {"error": {"code": "feishu_disabled", "message": "飞书通道未启用"}}
        if not self.verify_token(payload):
            return 401, {"error": {"code": "unauthorized", "message": "飞书 Verification Token 校验失败"}}
        if payload.get("type") == "url_verification" and "challenge" in payload:
            return 200, {"challenge": payload["challenge"]}

        open_id = str(payload.get("open_id") or (payload.get("operator") or {}).get("open_id") or "").strip()
        if open_id and not self.is_user_allowed(open_id):
            return 403, {"error": {"code": "forbidden_user", "message": "当前飞书用户无审批权限"}}

        action = payload.get("action") or {}
        val = action.get("value") or {}
        if isinstance(val, str):
            try:
                val = json.loads(val)
            except json.JSONDecodeError:
                val = {}
        proposal_id = str(val.get("proposal_id") or "").strip()
        decision = str(val.get("decision") or "").strip()
        if not proposal_id or decision not in {"approved", "rejected"}:
            return 400, {"error": {"code": "invalid_card_action", "message": "无效的审批卡片载荷"}}

        result = decide_tier2_proposal(
            self.agent_store,
            self.epoch_bus,
            proposal_id,
            decision=decision,
            note=f"通过飞书交互卡片审批（{open_id[-6:] if open_id else 'user'}）",
            stale_note="飞书审批拦截：数据仓版本已变化，请重新生成提案",
        )
        if result.status == "not_found":
            return 404, {"error": {"code": "not_found", "message": f"提案 {proposal_id} 不存在"}}
        prop = result.proposal or {"id": proposal_id}
        if result.status == "already_decided":
            return 200, {"card": build_proposal_card(prop, note=f"该提案已处于 {prop['status']} 状态，未重复处理。")}
        if result.status == "stale":
            return 200, {
                "card": build_proposal_card(
                    prop,
                    status_override="stale",
                    note="数据仓已更新，为防覆盖旧事实已自动标为过期。",
                )
            }
        return 200, {
            "card": build_proposal_card(
                prop,
                status_override=decision,
                note="已记录审批决定（只读数据仓仍受保护，待提交流水线过 lifehub check 后落地）。",
            )
        }
