# -*- coding: utf-8 -*-
"""买车与车市雷达域工具：car.get_candidates_summary、car.simulate_finance、car.get_radar_feed、car.mark_radar_item。"""
from __future__ import annotations

from typing import Any

from lifehub.api.routes.car import _resolve_car_finance
from lifehub.core.finance import car_finance, round_fen
from lifehub.tools.gateway import ToolExecutionError
from lifehub.tools.registry import ToolContext, ToolRegistry, ToolSpec


def _car_get_candidates_summary(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    snap, _ = ctx.snapshots.get(
        "car_decision_matrix",
        world=ctx.world(),
        store=ctx.state,
        ledger=ctx.ledger(),
        today=ctx.today(),
    )
    return {"epoch_digest": snap["epoch_digest"], "matrix": snap["payload"]}


def _car_simulate_finance(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    w = ctx.world()
    if not (w.auto_policy and w.car_rules and w.profile):
        raise ToolExecutionError("source_invalid", "缺少购车政策、评分规则或个人画像数据")
    down_payment = float(args.get("down_payment", w.car_rules.display.default_down_payment))
    plan = str(args.get("plan") or w.car_rules.purchase_ladder.scenario.get("plan", "A"))
    valid_plans = {o.id for o in w.car_rules.display.plan_options}
    if plan not in valid_plans:
        raise ToolExecutionError("invalid_plan", f"方案 {plan} 不存在，可选：{', '.join(sorted(valid_plans))}")
    months = int(args.get("months") or w.car_rules.display.months)
    car_id = args.get("car_id")

    if car_id:
        car = next((c for c in w.cars if c.id == car_id), None)
        if car is None:
            raise ToolExecutionError("not_found", f"候选车型 {car_id} 不存在")
        selected, options, rec_id = _resolve_car_finance(
            w,
            car,
            w.brand_map(),
            down_payment,
            plan,
            str(args.get("finance_mode") or "best"),
            {car.id: str(args["option_id"])} if args.get("option_id") else {},
            ctx.today(),
        )
        fin = selected.finance
        return {
            "car_id": car.id,
            "car_name": car.name,
            "price_yuan": car.price_yuan,
            "down_payment": down_payment,
            "plan": plan,
            "active_option_id": selected.id,
            "recommended_option_id": rec_id,
            "upfront_cash_yuan": round_fen(fin.upfront_cash_yuan),
            "first_payment_yuan": round_fen(fin.first_payment_yuan),
            "net_first_payment_yuan": round_fen(fin.net_first_payment_yuan),
            "monthly_payment_yuan": round_fen(fin.monthly_payment_yuan),
            "monthly_total_yuan": round_fen(fin.monthly_total_yuan),
            "total_interest_yuan": round_fen(fin.total_interest_yuan),
            "available_options": [
                {
                    "id": o.id,
                    "label": o.label,
                    "first_payment_yuan": round_fen(o.finance.first_payment_yuan),
                    "monthly_payment_yuan": round_fen(o.finance.monthly_payment_yuan),
                    "monthly_total_yuan": round_fen(o.finance.monthly_total_yuan),
                }
                for o in options
            ],
        }

    price_yuan = args.get("price_yuan")
    if price_yuan is None:
        raise ToolExecutionError("invalid_arguments", "请至少提供 car_id 或 price_yuan 之一")
    upkeep = float(args.get("upkeep_monthly_yuan", 450.0))
    interest_free = bool(args.get("interest_free", False))
    fin = car_finance(
        price_yuan=float(price_yuan),
        policy=w.auto_policy,
        income_monthly_yuan=w.profile.income.monthly_net_yuan.value,
        upkeep_monthly_yuan=upkeep,
        down_payment=down_payment,
        plan=plan,
        interest_free=interest_free,
        months=months,
    )
    return {
        "price_yuan": float(price_yuan),
        "down_payment": down_payment,
        "plan": plan,
        "months": months,
        "interest_free": interest_free,
        "upfront_cash_yuan": round_fen(fin.upfront_cash_yuan),
        "first_payment_yuan": round_fen(fin.first_payment_yuan),
        "net_first_payment_yuan": round_fen(fin.net_first_payment_yuan),
        "monthly_payment_yuan": round_fen(fin.monthly_payment_yuan),
        "monthly_total_yuan": round_fen(fin.monthly_total_yuan),
        "total_interest_yuan": round_fen(fin.total_interest_yuan),
    }


def _car_get_radar_feed(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    items = ctx.state.list_radar_items(
        category=args.get("category"),
        impact=args.get("impact"),
        status=args.get("status") or "active",
        car_id=args.get("car_id"),
        brand_id=args.get("brand_id"),
        limit=max(1, min(50, int(args.get("limit") or 20))),
    )
    counts = ctx.state.radar_counts()
    slim = [
        {
            "id": it["id"],
            "category": it["category"],
            "impact": it["impact"],
            "confidence": it["confidence"],
            "car_id": it.get("car_id"),
            "brand_id": it.get("brand_id"),
            "entity_name": it.get("entity_name", ""),
            "title": it["title"],
            "summary": it["summary"],
            "action_hint": it.get("action_hint", ""),
            "status": it["status"],
            "user_note": it.get("user_note", ""),
            "discovered_at": it["discovered_at"],
        }
        for it in items
    ]
    return {"counts": counts, "items": slim}


def _car_mark_radar_item(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    item_id = str(args["item_id"])
    status = args.get("status")
    if status is not None and status not in {"unread", "read", "starred", "adopted", "dismissed"}:
        raise ToolExecutionError("invalid_arguments", f"非法情报状态：{status}")
    updated = ctx.state.patch_radar_item(
        item_id,
        status=status,
        user_note=args.get("user_note"),
    )
    if updated is None:
        raise ToolExecutionError("not_found", f"雷达情报 {item_id} 不存在")
    return {
        "updated": True,
        "item": {
            "id": updated["id"],
            "title": updated["title"],
            "status": updated["status"],
            "user_note": updated["user_note"],
            "updated_at": updated["updated_at"],
        },
    }


def register_car_tools(registry: ToolRegistry) -> None:
    registry.register(
        ToolSpec(
            name="car.get_candidates_summary",
            domain="car",
            description="获取买车候选清单的六维评分排名、红线状态、默认首期/月供与雷达未读计数（L2 快照）。",
            tier="T0",
            privacy_level="P1",
            cache_policy="DOMAIN_READ",
            epoch_deps=("data_git", "car", "radar", "workspace"),
            input_schema={"type": "object", "properties": {}, "additionalProperties": False},
            handler=_car_get_candidates_summary,
        )
    )
    registry.register(
        ToolSpec(
            name="car.simulate_finance",
            domain="car",
            description="调用确定性车贷公式，按指定候选车 ID 或任意车价精确测算首期、月供、月总支出与总利息。",
            tier="T0",
            privacy_level="P1",
            cache_policy="DOMAIN_READ",
            epoch_deps=("data_git", "car"),
            input_schema={
                "type": "object",
                "properties": {
                    "car_id": {"type": "string", "description": "候选车型 ID"},
                    "price_yuan": {"type": "number", "minimum": 10000, "description": "自定义车价（元）"},
                    "down_payment": {"type": "number", "minimum": 0.0, "maximum": 0.9},
                    "plan": {"type": "string", "description": "补贴方案 A/B"},
                    "months": {"type": "integer", "minimum": 12, "maximum": 84},
                    "interest_free": {"type": "boolean"},
                    "upkeep_monthly_yuan": {"type": "number", "minimum": 0},
                    "finance_mode": {"type": "string", "enum": ["best", "standard"]},
                    "option_id": {"type": "string"},
                },
                "additionalProperties": False,
            },
            handler=_car_simulate_finance,
        )
    )
    registry.register(
        ToolSpec(
            name="car.get_radar_feed",
            domain="car",
            description="查询选车情报雷达条目（支持按分类、影响等级、状态、车型与品牌筛选）。",
            tier="T0",
            privacy_level="P2",
            cache_policy="DOMAIN_READ",
            epoch_deps=("radar",),
            input_schema={
                "type": "object",
                "properties": {
                    "category": {"type": "string"},
                    "impact": {"type": "string", "enum": ["high", "medium", "low"]},
                    "status": {"type": "string", "enum": ["active", "unread", "read", "starred", "adopted", "dismissed", "all"]},
                    "car_id": {"type": "string"},
                    "brand_id": {"type": "string"},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 50, "default": 20},
                },
                "additionalProperties": False,
            },
            handler=_car_get_radar_feed,
        )
    )
    registry.register(
        ToolSpec(
            name="car.mark_radar_item",
            domain="car",
            description="更新单条选车雷达情报状态（已读/星标/已采纳/忽略）与个人备注。",
            tier="T1",
            privacy_level="P1",
            cache_policy="MUTATION",
            epoch_deps=("radar",),
            ui_invalidate_domains=("car",),
            input_schema={
                "type": "object",
                "required": ["item_id"],
                "properties": {
                    "item_id": {"type": "string"},
                    "status": {"type": "string", "enum": ["unread", "read", "starred", "adopted", "dismissed"]},
                    "user_note": {"type": "string"},
                    "idempotency_key": {"type": "string"},
                },
                "additionalProperties": False,
            },
            handler=_car_mark_radar_item,
        )
    )
