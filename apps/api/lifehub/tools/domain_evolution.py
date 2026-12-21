# -*- coding: utf-8 -*-
"""受控自进化与技能渐进披露域工具：skills.list_active、skills.load_content、evolution.record_correction。"""
from __future__ import annotations

from typing import Any

from lifehub.tools.gateway import ToolExecutionError
from lifehub.tools.registry import ToolContext, ToolRegistry, ToolSpec


def _require_engine(ctx: ToolContext) -> Any:
    engine = getattr(ctx, "evolution_engine", None)
    if engine is None:
        raise ToolExecutionError("service_unavailable", "技能与自进化引擎尚未初始化")
    return engine


def _skills_list_active(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    engine = _require_engine(ctx)
    domain_filter = str(args.get("domain") or "").strip()
    skills = engine.list_skills(status="active")
    if domain_filter:
        skills = [s for s in skills if s.get("domain") == domain_filter]
    compact = [
        {
            "skill_key": s["skill_key"],
            "version": s["version"],
            "domain": s["domain"],
            "title": s["title"],
            "trigger_hint": s["trigger_hint"],
            "updated_at": s["updated_at"],
        }
        for s in skills
    ]
    return {
        "count": len(compact),
        "skills": compact,
        "index_markdown": engine.build_skill_index_md(),
    }


def _skills_load_content(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    engine = _require_engine(ctx)
    skill_key = str(args["skill_key"]).strip()
    if not skill_key:
        raise ToolExecutionError("invalid_arguments", "skill_key 不能为空")
    skill = engine.get_active_skill(skill_key)
    if skill is None:
        raise ToolExecutionError("not_found", f"未找到已激活技能：{skill_key}")
    return {
        "skill_key": skill["skill_key"],
        "version": skill["version"],
        "domain": skill["domain"],
        "title": skill["title"],
        "trigger_hint": skill["trigger_hint"],
        "content_md": skill["content_md"],
        "updated_at": skill["updated_at"],
    }


def _evolution_record_correction(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    engine = _require_engine(ctx)
    try:
        trace = engine.record_trace(
            session_id=ctx.session_id,
            domain=str(args["domain"]),
            kind=str(args["kind"]),
            original_output=str(args.get("original_output") or ""),
            user_correction=str(args["user_correction"]),
            context=args.get("context") if isinstance(args.get("context"), dict) else None,
        )
    except ValueError as exc:
        raise ToolExecutionError("invalid_arguments", str(exc)) from exc
    return {
        "recorded": True,
        "trace": trace,
        "hint": "纠偏轨迹已记录，将在后续受控蒸馏中生成待审批技能补丁（绝不自动改写系统提示词）。",
    }


def register_evolution_tools(registry: ToolRegistry) -> None:
    registry.register(
        ToolSpec(
            name="skills.list_active",
            domain="evolution",
            description="列出当前已激活技能的渐进披露目录（仅返回 skill_key、版本、标题与触发提示，不含正文）。",
            tier="T0",
            privacy_level="P1",
            cache_policy="DOMAIN_READ",
            epoch_deps=("skill_index",),
            input_schema={
                "type": "object",
                "properties": {
                    "domain": {
                        "type": "string",
                        "description": "可选：按业务域过滤（如 ledger / car / house / facts）",
                    },
                },
                "additionalProperties": False,
            },
            handler=_skills_list_active,
        )
    )
    registry.register(
        ToolSpec(
            name="skills.load_content",
            domain="evolution",
            description="渐进披露按需加载指定已激活技能的完整 SKILL.md 正文，避免无谓消耗上下文。",
            tier="T0",
            privacy_level="P1",
            cache_policy="DOMAIN_READ",
            epoch_deps=("skill_index",),
            input_schema={
                "type": "object",
                "required": ["skill_key"],
                "properties": {
                    "skill_key": {
                        "type": "string",
                        "description": "已激活技能唯一标识（如 ledger.review_style）",
                    },
                },
                "additionalProperties": False,
            },
            handler=_skills_load_content,
        )
    )
    registry.register(
        ToolSpec(
            name="evolution.record_correction",
            domain="evolution",
            description="记录用户对分类、事实口径、回复风格或工具使用的明确纠偏轨迹，供周期性受控技能蒸馏使用。",
            tier="T1",
            privacy_level="P1",
            cache_policy="MUTATION",
            epoch_deps=("skill_index",),
            ui_invalidate_domains=("evolution",),
            input_schema={
                "type": "object",
                "required": ["domain", "kind", "user_correction"],
                "properties": {
                    "domain": {
                        "type": "string",
                        "description": "纠偏所属领域，如 ledger / car / house / facts / general",
                    },
                    "kind": {
                        "type": "string",
                        "enum": ["category_correction", "fact_correction", "style_preference", "tool_feedback"],
                        "description": "纠偏类型",
                    },
                    "original_output": {
                        "type": "string",
                        "description": "助手原有输出或分类判断",
                    },
                    "user_correction": {
                        "type": "string",
                        "description": "用户给出的明确修正规则或偏好",
                    },
                    "context": {
                        "type": "object",
                        "description": "可选补充上下文",
                    },
                    "idempotency_key": {"type": "string"},
                },
                "additionalProperties": False,
            },
            handler=_evolution_record_correction,
        )
    )
