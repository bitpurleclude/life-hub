# -*- coding: utf-8 -*-
"""L1 四段式确定性 Prompt 前缀组装器（最大化云端与本地模型 KV Prefix Cache 命中率）。"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from lifehub.tools.privacy import OutboundDLPFilter
from lifehub.tools.registry import ToolRegistry

SYSTEM_CHARTER = """你是 life-hub 个人事务与财务系统的常驻智能助手。必须严格遵守以下运行宪章：
1. 计算归代码，推理归模型：任何涉及账本汇总、买车月供/首期、买房落地月、车房联动的精确数值，必须调用对应确定性工具获取，严禁自行估算或编造数字。
2. 权威事实优先：Segment 1 的「编译态个人事实基线」与工具返回的实时数据是唯一权威真相，若历史对话与最新数据不一致，一律以最新工具数据为准。
3. 写入红线：
   - T0 工具可自由只读查询；
   - T1 工具仅修改可逆运行态（如账本 manual_edits 人工覆写位、雷达已读/星标），严禁试图篡改交易原始金额、日期或原始记录；
   - 如用户希望修改权威源 YAML（事实/买车/房产/收支），只能调用 system.create_change_proposal 生成待审批提案，严禁声称已直接修改文件。
4. 大结果下钻：当查询返回 spilled=true 时，先基于摘要作答；如需精准过滤或聚合，使用 system.inspect_spillover_ref 针对 ref_id 二次下钻。
5. 表达规范：直接给结论、关键数字和依据，结构清晰简洁，注明数据口径或版本来源。"""


@dataclass(frozen=True)
class BuiltPrompt:
    messages: list[dict[str, Any]]
    tools: list[dict[str, Any]]
    prefix_hash: str
    segment0_hash: str
    segment1_hash: str
    facts_epoch_digest: str
    dlp_redactions: int


class PromptPrefixBuilder:
    """严格按 Segment 0 -> Segment 1 -> Segment 2 -> Segment 3 顺序构造确定性消息流。"""

    def __init__(self, registry: ToolRegistry) -> None:
        self.registry = registry

    def build(
        self,
        *,
        facts_brief_md: str,
        facts_epoch_digest: str,
        today: date,
        checkpoint_summary: str,
        history_messages: list[dict[str, Any]],
        user_input: str,
        skill_index_md: str = "",
        page_context_key: str = "",
        now_hhmm: str | None = None,
    ) -> BuiltPrompt:
        # Segment 0: 极稳内核 + 按名称升序确定性序列化工具表
        tools = self.registry.openai_tools()
        tools_canonical = json.dumps(tools, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        seg0_content = SYSTEM_CHARTER
        seg0_hash = hashlib.sha256((seg0_content + "\n" + tools_canonical).encode("utf-8")).hexdigest()[:16]

        # Segment 1: 按天 + data_git/tasks/skill_index Epoch 稳定的个人事实基线与渐进式 Skill 目录（不含时分秒）
        seg1_parts = [f"基准日期：{today.isoformat()}", facts_brief_md.strip()]
        if skill_index_md.strip():
            seg1_parts.append(skill_index_md.strip())
        seg1_raw = "\n\n".join(seg1_parts)
        seg1_content, dlp1 = OutboundDLPFilter.redact_text(seg1_raw)
        seg1_hash = hashlib.sha256(seg1_content.encode("utf-8")).hexdigest()[:16]
        prefix_hash = hashlib.sha256((seg0_hash + ":" + seg1_hash).encode("utf-8")).hexdigest()[:16]

        messages: list[dict[str, Any]] = [
            {"role": "system", "content": seg0_content},
            {"role": "system", "content": seg1_content},
        ]

        total_dlp = dlp1

        # Segment 2: 仅尾部追加的会话历史（含 L5 压缩检查点）
        if checkpoint_summary.strip():
            cp_text, dlp_cp = OutboundDLPFilter.redact_text(checkpoint_summary.strip())
            total_dlp += dlp_cp
            messages.append(
                {
                    "role": "system",
                    "content": f"[早期会话压缩检查点]\n{cp_text}",
                }
            )

        for m in history_messages:
            role = m.get("role")
            if role == "user":
                txt, d = OutboundDLPFilter.redact_text(str(m.get("content") or ""))
                total_dlp += d
                messages.append({"role": "user", "content": txt})
            elif role == "assistant":
                msg_obj: dict[str, Any] = {"role": "assistant", "content": str(m.get("content") or "")}
                tcalls = m.get("tool_calls") or []
                if tcalls:
                    msg_obj["tool_calls"] = tcalls
                messages.append(msg_obj)
            elif role == "tool":
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": str(m.get("tool_call_id") or ""),
                        "content": str(m.get("content") or "{}"),
                    }
                )

        # Segment 3: 每轮动态易变尾部（精确时刻、当前浏览页面提示、用户最新输入）
        eff_hhmm = now_hhmm or datetime.now().strftime("%H:%M")
        tail_parts: list[str] = []
        meta_bits = [f"当前时刻 {eff_hhmm}"]
        if page_context_key.strip():
            meta_bits.append(f"用户当前位于页面 {page_context_key.strip()}")
        tail_parts.append(f"[上下文提示：{'；'.join(meta_bits)}]")
        redacted_user, dlp_u = OutboundDLPFilter.redact_text(user_input.strip())
        total_dlp += dlp_u
        tail_parts.append(redacted_user)
        messages.append({"role": "user", "content": "\n".join(tail_parts)})

        return BuiltPrompt(
            messages=messages,
            tools=tools,
            prefix_hash=prefix_hash,
            segment0_hash=seg0_hash,
            segment1_hash=seg1_hash,
            facts_epoch_digest=facts_epoch_digest,
            dlp_redactions=total_dlp,
        )
