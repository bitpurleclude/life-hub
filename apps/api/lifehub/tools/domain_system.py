# -*- coding: utf-8 -*-
"""通用系统工具：system.inspect_spillover_ref（溢出下钻）与 system.create_change_proposal（Tier 2 提案）。"""
from __future__ import annotations

from pathlib import PurePosixPath
from typing import Any

from lifehub.tools.gateway import ToolExecutionError
from lifehub.tools.registry import ToolContext, ToolRegistry, ToolSpec

_ALLOWED_PROPOSAL_ROOTS = ("事实/", "买车/", "房产/", "收支/")


def _inspect_spillover_ref(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    ref_id = str(args["ref_id"])
    try:
        return ctx.spillover.inspect(
            ref_id,
            equals=args.get("equals"),
            contains=args.get("contains"),
            min_value=args.get("min_value"),
            max_value=args.get("max_value"),
            sort_by=args.get("sort_by"),
            descending=bool(args.get("descending", False)),
            group_by=args.get("group_by"),
            sum_field=args.get("sum_field"),
            page=int(args.get("page") or 1),
            page_size=int(args.get("page_size") or 20),
        )
    except KeyError as exc:
        raise ToolExecutionError("not_found", str(exc)) from exc


def _create_change_proposal(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    target_path = str(args["target_path"]).strip().replace("\\", "/")
    posix = PurePosixPath(target_path)
    if posix.is_absolute() or ".." in posix.parts or not any(target_path.startswith(p) for p in _ALLOWED_PROPOSAL_ROOTS):
        raise ToolExecutionError(
            "redline_violation",
            f"红线拒绝：提案目标路径必须是数据仓内允许目录的相对路径（{', '.join(_ALLOWED_PROPOSAL_ROOTS)}）",
        )
    domain = str(args["domain"]).strip()
    if domain not in {"facts", "car", "house", "ledger"}:
        raise ToolExecutionError("invalid_arguments", f"不支持的提案领域：{domain}")
    action_type = str(args.get("action_type") or "yaml_patch").strip()
    if action_type not in {"yaml_patch", "rule_add", "scenario_update"}:
        raise ToolExecutionError("invalid_arguments", f"不支持的提案动作：{action_type}")
    diff = args.get("diff")
    if not isinstance(diff, dict) or not diff:
        raise ToolExecutionError("invalid_arguments", "diff 必须为非空 JSON 对象，明确前后变更内容")

    _, epoch_detail = ctx.epoch_bus.digest(("data_git", "ledger", "car", "house"))
    rec = ctx.agent_store.create_proposal(
        session_id=ctx.session_id,
        domain=domain,
        target_path=target_path,
        action_type=action_type,
        title=str(args["title"]).strip(),
        rationale=str(args.get("rationale") or "").strip(),
        diff=diff,
        base_epoch=epoch_detail,
    )
    return {
        "created": True,
        "readonly_git_preserved": True,
        "proposal": rec,
        "hint": "提案已写入待审批队列，绝不直接改写只读数据仓；请用户在 Web 抽屉审批后再过 lifehub check 落地。",
    }


def register_system_tools(registry: ToolRegistry) -> None:
    registry.register(
        ToolSpec(
            name="system.inspect_spillover_ref",
            domain="system",
            description="对溢出缓存（ref_id）中的大数据集执行精确过滤、排序、分组汇总或分页下钻，无需重复查库。",
            tier="T0",
            privacy_level="P1",
            cache_policy="NONE",
            epoch_deps=(),
            input_schema={
                "type": "object",
                "required": ["ref_id"],
                "properties": {
                    "ref_id": {"type": "string"},
                    "equals": {"type": "object", "description": "精确键值过滤，如 {\"category\": \"餐饮\"}"},
                    "contains": {"type": "string", "description": "全文关键词包含过滤"},
                    "min_value": {"type": "object", "description": "数值下限过滤，如 {\"amount_yuan\": -500}"},
                    "max_value": {"type": "object", "description": "数值上限过滤"},
                    "sort_by": {"type": "string"},
                    "descending": {"type": "boolean", "default": False},
                    "group_by": {"type": "string", "description": "按字段分组统计"},
                    "sum_field": {"type": "string", "description": "配合 group_by 求和的数值字段"},
                    "page": {"type": "integer", "minimum": 1, "default": 1},
                    "page_size": {"type": "integer", "minimum": 1, "maximum": 50, "default": 20},
                },
                "additionalProperties": False,
            },
            handler=_inspect_spillover_ref,
        )
    )
    registry.register(
        ToolSpec(
            name="system.create_change_proposal",
            domain="system",
            description="为修改只读权威数据仓（事实/买车/房产/收支 YAML）创建 Tier 2 结构化变更提案，等待人工审批。",
            tier="T2",
            privacy_level="P1",
            cache_policy="MUTATION",
            epoch_deps=("data_git",),
            input_schema={
                "type": "object",
                "required": ["domain", "target_path", "title", "diff"],
                "properties": {
                    "domain": {"type": "string", "enum": ["facts", "car", "house", "ledger"]},
                    "target_path": {"type": "string", "description": "数据仓内相对路径，如 事实/个人画像.yaml"},
                    "action_type": {"type": "string", "enum": ["yaml_patch", "rule_add", "scenario_update"], "default": "yaml_patch"},
                    "title": {"type": "string"},
                    "rationale": {"type": "string"},
                    "diff": {"type": "object", "description": "包含 before / after 或 patch 说明的结构化对象"},
                    "idempotency_key": {"type": "string"},
                },
                "additionalProperties": False,
            },
            handler=_create_change_proposal,
        )
    )
