# -*- coding: utf-8 -*-
"""Agent 会话运行时：多步 Tool Calling、真 SSE 流式、溯源胶囊、L1 缓存统计与异步 L5 增量压缩。"""
from __future__ import annotations

import json
import logging
import threading
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from lifehub.agent.db import AgentStore
from lifehub.agent.prefix_builder import PromptPrefixBuilder
from lifehub.agent.router import BudgetExceededError, ModelRouter, ModelTurnResult
from lifehub.infra.llm import LLMClientError
from lifehub.tools.gateway import ToolExecutionError, ToolGateway
from lifehub.tools.registry import ToolContext

logger = logging.getLogger("lifehub.agent.runtime")

COMPACTION_MSG_THRESHOLD = 24
COMPACTION_CHARS_THRESHOLD = 24000


class AgentRuntime:
    """编排单轮对话：拉取 L2 facts_brief -> 组装 L1 前缀 -> 多步工具执行 -> 持久化与异步 L5 压缩。"""

    def __init__(
        self,
        *,
        gateway: ToolGateway,
        agent_store: AgentStore,
        router: ModelRouter,
        compaction_msg_threshold: int = COMPACTION_MSG_THRESHOLD,
        sync_compaction: bool = False,
    ) -> None:
        self.gateway = gateway
        self.agent_store = agent_store
        self.router = router
        self.prefix_builder = PromptPrefixBuilder(gateway.registry)
        self.compaction_msg_threshold = max(6, int(compaction_msg_threshold))
        self.sync_compaction = bool(sync_compaction)
        self._compact_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="lifehub-compact")
        self._compact_lock = threading.Lock()
        self._compacting_sessions: set[str] = set()

    def shutdown(self, *, wait: bool = False) -> None:
        """优雅关闭后台会话压缩线程池。"""
        self._compact_executor.shutdown(wait=wait, cancel_futures=not wait)

    def run_turn(
        self,
        session_id: str,
        user_content: str,
        *,
        ctx: ToolContext,
        page_context_key: str = "",
    ) -> Iterator[dict[str, Any]]:
        session = self.agent_store.get_session(session_id)
        if session is None:
            yield {"type": "error", "code": "not_found", "message": f"会话 {session_id} 不存在"}
            return

        cleaned_input = (user_content or "").strip()
        if not cleaned_input:
            yield {"type": "error", "code": "validation_failed", "message": "消息内容不能为空"}
            return

        today = ctx.today()
        today_iso = today.isoformat()

        # 若为首条消息且标题仍为默认，自动用前 24 字作标题
        existing_msgs = self.agent_store.list_messages(session_id)
        if not existing_msgs and session.get("title") in {"", "新对话"}:
            self.agent_store.update_session_meta(
                session_id,
                title=cleaned_input[:24],
                page_context_key=page_context_key,
            )
        elif page_context_key:
            self.agent_store.update_session_meta(session_id, page_context_key=page_context_key)

        # 预算熔断检查
        try:
            self.router.check_budget(today_iso=today_iso)
        except BudgetExceededError as exc:
            yield {"type": "error", "code": "budget_exceeded", "message": str(exc)}
            return

        # 1. 拉取 L2 facts_brief（供 L1 Segment 1）
        snap, _ = ctx.snapshots.get(
            "facts_brief",
            world=ctx.world(),
            store=ctx.state,
            ledger=ctx.ledger(),
            today=today,
        )

        # 2. 持久化用户消息（严格 Append-Only）
        history_before = self.agent_store.list_messages(
            session_id,
            after_seq=int(session.get("checkpoint_up_to_seq") or 0),
        )
        self.agent_store.append_message(session_id, role="user", content=cleaned_input)

        # 3. 构造 L1 四段式确定性前缀（注入紧凑渐进式 Skill 索引目录）
        skill_index_md = (
            ctx.evolution_engine.build_skill_index_md()
            if getattr(ctx, "evolution_engine", None) is not None
            else ""
        )
        built = self.prefix_builder.build(
            facts_brief_md=snap["payload_md"],
            facts_epoch_digest=snap["epoch_digest"],
            today=today,
            checkpoint_summary=str(session.get("checkpoint_summary") or ""),
            history_messages=history_before,
            user_input=cleaned_input,
            skill_index_md=skill_index_md,
            page_context_key=page_context_key,
        )

        # 模型未配置时的友好降级：直接返回配置指引，不崩溃
        if not self.router.is_configured:
            msg_text = (
                "当前尚未配置 Agent 模型 API Key（请设置环境变量 `LIFEHUB_AGENT_API_KEY` 或 `LIFEHUB_DEEPSEEK_API_KEY`）。\n"
                "提示：在未配置云端模型的情况下，你依然可以通过本地 IDE MCP（`python -m lifehub mcp --transport stdio`）"
                "直接调用全部 18 个确定性工具与 L2 缓存快照。"
            )
            saved = self.agent_store.append_message(
                session_id,
                role="assistant",
                content=msg_text,
                trace={"prefix_hash": built.prefix_hash, "facts_epoch": built.facts_epoch_digest, "tools": []},
            )
            yield {"type": "text_delta", "delta": msg_text}
            yield {
                "type": "trace_summary",
                "epochs": snap.get("epoch_detail") or {},
                "prefixHash": built.prefix_hash,
                "tokenUsage": {"input": 0, "cachedInput": 0, "output": 0, "estCostCny": 0.0},
            }
            yield {"type": "done", "messageId": saved["id"]}
            return

        # 4. 多步 Tool Calling 循环（Max Steps + 同参数死循环保护 + 真 SSE 流式透传）
        messages = list(built.messages)
        max_steps = max(1, int(ctx.settings.agent_max_steps))
        seen_calls: set[str] = set()
        tool_traces: list[dict[str, Any]] = []
        invalidate_domains: set[str] = set()
        total_in = 0
        total_cached = 0
        total_out = 0
        total_cost = 0.0
        final_text = ""
        used_model = ""
        streamed_final_text = False

        ctx.session_id = session_id
        for _step in range(max_steps):
            step_streamed = False
            turn_res: ModelTurnResult | None = None
            try:
                provider, model_id = self.router.resolve(task_type="chat", privacy_level="P1")
                stream_fn = getattr(provider, "chat_stream", None)
                if callable(stream_fn):
                    for ev in stream_fn(
                        messages=messages,
                        tools=built.tools,
                        model=model_id,
                    ):
                        ev_type = ev.get("type")
                        if ev_type == "delta":
                            chunk = str(ev.get("content") or "")
                            if chunk:
                                step_streamed = True
                                yield {"type": "text_delta", "delta": chunk}
                        elif ev_type == "result":
                            turn_res = ev.get("result")
                    if turn_res is None:
                        raise LLMClientError("流式模型接口未返回完整结果")
                else:
                    turn_res = provider.chat(
                        messages=messages,
                        tools=built.tools,
                        model=model_id,
                    )
            except (LLMClientError, BudgetExceededError) as exc:
                yield {"type": "error", "code": "llm_error", "message": str(exc)}
                return

            used_model = turn_res.model or model_id
            total_in += turn_res.input_tokens
            total_cached += turn_res.cached_input_tokens
            total_out += turn_res.output_tokens
            total_cost = round(total_cost + turn_res.est_cost_cny, 6)

            # 记录 L1 前缀缓存命中与每日预算
            if turn_res.input_tokens > 0:
                ctx.cache.record_metric(
                    "L1_PREFIX",
                    hit=turn_res.cached_input_tokens > 0,
                    miss=turn_res.cached_input_tokens == 0,
                    saved_tokens_est=turn_res.cached_input_tokens,
                    metric_date=today_iso,
                )
            self.agent_store.record_budget_usage(
                model_id=used_model,
                task_type="chat",
                input_tokens=turn_res.input_tokens,
                cached_input_tokens=turn_res.cached_input_tokens,
                output_tokens=turn_res.output_tokens,
                est_cost_cny=turn_res.est_cost_cny,
                usage_date=today_iso,
            )

            if not turn_res.tool_calls:
                final_text = turn_res.content
                streamed_final_text = step_streamed
                break

            # 记录中间 assistant tool_calls 消息
            messages.append(
                {
                    "role": "assistant",
                    "content": turn_res.content or "",
                    "tool_calls": turn_res.tool_calls,
                }
            )
            self.agent_store.append_message(
                session_id,
                role="assistant",
                content=turn_res.content or "",
                tool_calls=turn_res.tool_calls,
            )

            loop_broken = False
            for tc in turn_res.tool_calls:
                call_id = str(tc.get("id") or f"call_{uuid.uuid4().hex[:8]}")
                fn = tc.get("function") or {}
                tname = str(fn.get("name") or "")
                raw_args_str = fn.get("arguments") or "{}"
                try:
                    targs = json.loads(raw_args_str) if isinstance(raw_args_str, str) else dict(raw_args_str)
                except json.JSONDecodeError:
                    targs = {}

                sig = f"{tname}:{json.dumps(targs, sort_keys=True, ensure_ascii=False)}"
                if sig in seen_calls:
                    tool_payload = {"error": {"code": "duplicate_tool_call", "message": "本轮已调用过完全相同的工具与参数，请直接基于已有结果汇总回答"}}
                    messages.append({"role": "tool", "tool_call_id": call_id, "content": json.dumps(tool_payload, ensure_ascii=False)})
                    self.agent_store.append_message(
                        session_id,
                        role="tool",
                        content=json.dumps(tool_payload, ensure_ascii=False),
                        tool_call_id=call_id,
                        tool_name=tname,
                    )
                    loop_broken = True
                    continue
                seen_calls.add(sig)

                spec = self.gateway.registry.get(tname)
                tier = spec.tier if spec else "T0"
                yield {"type": "tool_start", "callId": call_id, "toolName": tname, "tier": tier}

                try:
                    res = self.gateway.execute(tname, targs, ctx=ctx)
                    tool_payload = res.data
                    cache_outcome = res.cache_outcome
                    spilled = res.spilled
                    latency_ms = res.latency_ms
                    if res.ui_invalidate_domains:
                        invalidate_domains.update(res.ui_invalidate_domains)
                    if tname == "system.create_change_proposal" and isinstance(res.data.get("proposal"), dict):
                        prop = res.data["proposal"]
                        yield {
                            "type": "proposal_created",
                            "proposalId": prop["id"],
                            "title": prop["title"],
                            "targetPath": prop["target_path"],
                        }
                except ToolExecutionError as exc:
                    tool_payload = {"error": {"code": exc.code, "message": exc.message}}
                    cache_outcome = "error"
                    spilled = False
                    latency_ms = 0

                tool_traces.append(
                    {
                        "tool": tname,
                        "tier": tier,
                        "cacheOutcome": cache_outcome,
                        "spilled": spilled,
                        "latencyMs": latency_ms,
                    }
                )
                yield {
                    "type": "tool_end",
                    "callId": call_id,
                    "toolName": tname,
                    "cacheOutcome": cache_outcome,
                    "spilled": spilled,
                    "latencyMs": latency_ms,
                }
                serialized = json.dumps(tool_payload, ensure_ascii=False)
                messages.append({"role": "tool", "tool_call_id": call_id, "content": serialized})
                self.agent_store.append_message(
                    session_id,
                    role="tool",
                    content=serialized,
                    tool_call_id=call_id,
                    tool_name=tname,
                )

            if loop_broken and _step == max_steps - 1:
                final_text = "本轮工具调用已达步数保护上限，请根据以上信息继续追问。"
                streamed_final_text = False
        else:
            if not final_text:
                final_text = "已达到单轮工具调用步数上限，请缩小问题范围后重试。"
                streamed_final_text = False

        # 5. 非流式 Provider 或兜底文案补发 text_delta（真流式已完成时不再重复输出）
        if final_text and not streamed_final_text:
            chunk_size = 120
            for i in range(0, len(final_text), chunk_size):
                yield {"type": "text_delta", "delta": final_text[i : i + chunk_size]}

        if invalidate_domains:
            yield {"type": "ui_invalidate", "domains": sorted(invalidate_domains)}

        _, current_epochs = ctx.epoch_bus.digest(("data_git", "ledger", "car", "house", "tasks", "radar"))
        token_usage = {
            "input": total_in,
            "cachedInput": total_cached,
            "output": total_out,
            "estCostCny": total_cost,
        }
        trace = {
            "model": used_model,
            "prefixHash": built.prefix_hash,
            "factsEpochDigest": built.facts_epoch_digest,
            "epochs": current_epochs,
            "tools": tool_traces,
            "dlpRedactions": built.dlp_redactions,
        }
        saved_msg = self.agent_store.append_message(
            session_id,
            role="assistant",
            content=final_text,
            token_usage=token_usage,
            trace=trace,
        )
        self.agent_store.add_session_usage(
            session_id,
            input_tokens=total_in,
            cached_tokens=total_cached,
            output_tokens=total_out,
            est_cost_cny=total_cost,
        )
        if used_model:
            self.agent_store.update_session_meta(session_id, active_model=used_model)

        # 6. L5 会话增量压缩检查点（默认异步后台执行，不阻塞 trace_summary 与 done 事件）
        if self.sync_compaction:
            self._maybe_compact_session(session_id, today_iso=today_iso)
        else:
            self._schedule_compaction(session_id, today_iso=today_iso)

        yield {
            "type": "trace_summary",
            "epochs": current_epochs,
            "prefixHash": built.prefix_hash,
            "tokenUsage": token_usage,
            "tools": tool_traces,
        }
        yield {"type": "done", "messageId": saved_msg["id"]}

    def _needs_compaction(self, session_id: str) -> bool:
        session = self.agent_store.get_session(session_id)
        if session is None:
            return False
        cur_seq = int(session.get("checkpoint_up_to_seq") or 0)
        uncompacted = self.agent_store.list_messages(session_id, after_seq=cur_seq)
        total_chars = sum(len(m.get("content") or "") for m in uncompacted)
        return len(uncompacted) >= self.compaction_msg_threshold or total_chars >= COMPACTION_CHARS_THRESHOLD

    def _schedule_compaction(self, session_id: str, *, today_iso: str) -> None:
        if not self._needs_compaction(session_id):
            return
        with self._compact_lock:
            if session_id in self._compacting_sessions:
                return
            self._compacting_sessions.add(session_id)

        def _worker() -> None:
            try:
                self._maybe_compact_session(session_id, today_iso=today_iso)
            except Exception as exc:  # pragma: no cover - 后台线程兜底
                logger.warning("后台 L5 会话压缩异常 [session_id=%s]: %s", session_id, exc)
            finally:
                with self._compact_lock:
                    self._compacting_sessions.discard(session_id)

        try:
            self._compact_executor.submit(_worker)
        except RuntimeError:
            with self._compact_lock:
                self._compacting_sessions.discard(session_id)

    def _maybe_compact_session(self, session_id: str, *, today_iso: str) -> None:
        session = self.agent_store.get_session(session_id)
        if session is None:
            return
        cur_seq = int(session.get("checkpoint_up_to_seq") or 0)
        uncompacted = self.agent_store.list_messages(session_id, after_seq=cur_seq)
        total_chars = sum(len(m.get("content") or "") for m in uncompacted)
        if len(uncompacted) < self.compaction_msg_threshold and total_chars < COMPACTION_CHARS_THRESHOLD:
            return
        cut = max(2, int(len(uncompacted) * 0.6))
        # 确保不要把 assistant(tool_calls) 与紧随其后的 tool 消息拆散
        while cut < len(uncompacted) and uncompacted[cut].get("role") == "tool":
            cut += 1
        if cut >= len(uncompacted):
            return
        to_compact = uncompacted[:cut]
        new_up_to_seq = int(to_compact[-1]["seq"])
        prev_cp = str(session.get("checkpoint_summary") or "").strip()

        digest_lines: list[str] = []
        if prev_cp:
            digest_lines.append(f"【既有摘要】\n{prev_cp}")
        digest_lines.append("【待增量压缩对话】")
        for m in to_compact:
            role = m["role"]
            text = (m.get("content") or "").strip()
            if role == "tool":
                text = text[:240]
            else:
                text = text[:600]
            if text:
                digest_lines.append(f"- {role}: {text}")
        raw_transcript = "\n".join(digest_lines)

        summary_text = ""
        try:
            provider, model_id = self.router.resolve(task_type="compaction", privacy_level="P1")
            res = provider.chat(
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "将对话历史压缩为紧凑结构化检查点（400字以内），保留四项："
                            "1) 已确认事实/数据引用 2) 已达成决策倾向 3) 未完待办 4) 涉及的实体ID。不要编造任何数字。"
                        ),
                    },
                    {"role": "user", "content": raw_transcript},
                ],
                model=model_id,
                temperature=0.1,
                timeout_seconds=45,
            )
            summary_text = res.content.strip()
            self.agent_store.record_budget_usage(
                model_id=res.model or model_id,
                task_type="compaction",
                input_tokens=res.input_tokens,
                cached_input_tokens=res.cached_input_tokens,
                output_tokens=res.output_tokens,
                est_cost_cny=res.est_cost_cny,
                usage_date=today_iso,
            )
        except Exception:
            # 确定性兜底摘要（无网络或离线时仍可安全截断）
            user_qs = [m["content"][:80] for m in to_compact if m["role"] == "user"][-5:]
            summary_text = (prev_cp + "\n" if prev_cp else "") + "近期讨论要点：" + "；".join(user_qs)

        if summary_text:
            self.agent_store.update_session_checkpoint(
                session_id,
                summary=summary_text[:2000],
                up_to_seq=new_up_to_seq,
            )
