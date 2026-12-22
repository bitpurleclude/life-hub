# -*- coding: utf-8 -*-
"""房产与车房联动域工具：house.get_scenarios、house.simulate_plan、linkage.simulate_car_house。"""
from __future__ import annotations

from typing import Any

from lifehub.services.car_service import resolve_car_finance
from lifehub.services.house_service import build_house_baseline, find_house_scenario
from lifehub.core.finance import round_fen
from lifehub.core.house import house_calc, resolve_house_inputs, scenario_inputs
from lifehub.core.plan import car_house_plan, delay_months
from lifehub.tools.gateway import ToolExecutionError
from lifehub.tools.registry import ToolContext, ToolRegistry, ToolSpec


def _house_get_scenarios(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    snap, _ = ctx.snapshots.get(
        "house_decision_baseline",
        world=ctx.world(),
        store=ctx.state,
        ledger=ctx.ledger(),
        today=ctx.today(),
    )
    return {"epoch_digest": snap["epoch_digest"], "house": snap["payload"]}


def _house_simulate_plan(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    w = ctx.world()
    if not (w.house and w.profile and w.housing_policy):
        raise ToolExecutionError("source_invalid", "缺少购房方案、个人画像或公积金政策数据")
    scenario_id = args.get("scenario_id")
    found = find_house_scenario(w, ctx.state, scenario_id)
    if found is None:
        raise ToolExecutionError("not_found", f"购房方案 {scenario_id} 不存在")
    sc, is_custom, sc_auto_cost, _ = found
    basis = str(args.get("cashflow_basis") or "ledger")
    baseline = build_house_baseline(w, ctx.ledger(), ctx.today(), basis)
    base = scenario_inputs(
        sc,
        baseline.start_date,
        baseline.cash_yuan,
        baseline.monthly_save_yuan,
        baseline.fund_balance_yuan,
        baseline.fund_monthly_yuan,
    )
    inp = resolve_house_inputs(
        sc,
        base,
        w.housing_policy,
        down_yuan=args.get("down_yuan"),
        loan_yuan=args.get("loan_yuan"),
        fund_loan_cap_yuan=args.get("fund_loan_cap_yuan"),
        fund_rate=args.get("fund_rate"),
        commercial_rate=args.get("commercial_rate"),
        years=args.get("years"),
        repayment=args.get("repayment"),
        other_costs_yuan=args.get("other_costs_yuan"),
        auto_cost_items=sc_auto_cost if args.get("auto_cost_items") is None else bool(args["auto_cost_items"]),
        fund_direct=args.get("fund_direct"),
        cash_yuan=args.get("cash_yuan"),
        monthly_save_yuan=args.get("monthly_save_yuan"),
        fund_balance_yuan=args.get("fund_balance_yuan"),
        fund_monthly_yuan=args.get("fund_monthly_yuan"),
    )
    r = house_calc(inp)
    fund_used_yuan = round_fen(max(0.0, inp.down_yuan - r.down_cash_yuan)) if inp.fund_direct else 0.0
    return {
        "scenario_id": sc.id,
        "scenario_name": sc.name,
        "custom": is_custom,
        "basis": baseline.basis,
        "cash_needed_yuan": round_fen(r.cash_needed_yuan),
        "down_cash_yuan": round_fen(r.down_cash_yuan),
        "fund_used_yuan": fund_used_yuan,
        "fund_balance_at_ready_yuan": round_fen(r.fund_balance_at_ready_yuan),
        "monthly_payment_yuan": round_fen(r.monthly_payment_yuan),
        "total_interest_yuan": round_fen(r.total_interest_yuan),
        "months_to_ready": r.months_to_ready,
        "ready_month": r.ready_month,
    }


def _linkage_simulate_car_house(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    if not args:
        snap, _ = ctx.snapshots.get(
            "car_house_linkage_summary",
            world=ctx.world(),
            store=ctx.state,
            ledger=ctx.ledger(),
            today=ctx.today(),
        )
        return {"epoch_digest": snap["epoch_digest"], "linkage": snap["payload"]}

    w = ctx.world()
    if not (w.cars and w.car_rules and w.auto_policy and w.profile and w.house and w.housing_policy):
        raise ToolExecutionError("source_invalid", "缺少车房联动所需数据")
    scenario_id = args.get("scenario_id")
    found = find_house_scenario(w, ctx.state, scenario_id)
    if found is None:
        raise ToolExecutionError("not_found", f"购房方案 {scenario_id} 不存在")
    sc, _, sc_auto_cost, _ = found
    dp = float(args.get("down_payment", w.car_rules.display.default_down_payment))
    plan = str(args.get("plan") or w.car_rules.purchase_ladder.scenario.get("plan", "A"))
    basis = str(args.get("cashflow_basis") or "ledger")
    baseline_meta = build_house_baseline(w, ctx.ledger(), ctx.today(), basis)
    base_raw = scenario_inputs(
        sc,
        baseline_meta.start_date,
        baseline_meta.cash_yuan,
        baseline_meta.monthly_save_yuan,
        baseline_meta.fund_balance_yuan,
        baseline_meta.fund_monthly_yuan,
    )
    base = resolve_house_inputs(
        sc,
        base_raw,
        w.housing_policy,
        down_yuan=args.get("down_yuan"),
        cash_yuan=args.get("cash_yuan"),
        monthly_save_yuan=args.get("monthly_save_yuan"),
        fund_direct=args.get("fund_direct"),
        auto_cost_items=sc_auto_cost,
    )
    car_id_filter = args.get("car_id")
    target_cars = [c for c in w.cars if c.id == car_id_filter] if car_id_filter else list(w.cars)
    if not target_cars:
        raise ToolExecutionError("not_found", f"候选车型 {car_id_filter} 不存在")
    brands_by_id = w.brand_map()
    pairs = [
        (c, resolve_car_finance(w, c, brands_by_id, dp, plan, "best", {}, ctx.today())[0].finance)
        for c in target_cars
    ]
    base_res, rows = car_house_plan(pairs, base)
    return {
        "scenario_id": sc.id,
        "scenario_name": sc.name,
        "basis": baseline_meta.basis,
        "down_payment": dp,
        "plan": plan,
        "baseline": {"months_to_ready": base_res.months_to_ready, "ready_month": base_res.ready_month},
        "rows": [
            {
                "car_id": r.car.id,
                "car_name": r.car.name,
                "status": r.car.status,
                "first_payment_yuan": round_fen(r.finance.first_payment_yuan),
                "monthly_total_yuan": round_fen(r.finance.monthly_total_yuan),
                "months_to_ready": r.result.months_to_ready,
                "ready_month": r.result.ready_month,
                "delay_months": delay_months(base_res, r.result),
            }
            for r in rows
        ],
    }


def register_house_tools(registry: ToolRegistry) -> None:
    registry.register(
        ToolSpec(
            name="house.get_scenarios",
            domain="house",
            description="获取预设与自定义购房方案清单、当前现金流与公积金基线及落地月测算（L2 快照）。",
            tier="T0",
            privacy_level="P1",
            cache_policy="DOMAIN_READ",
            epoch_deps=("data_git", "ledger", "house"),
            input_schema={"type": "object", "properties": {}, "additionalProperties": False},
            handler=_house_get_scenarios,
        )
    )
    registry.register(
        ToolSpec(
            name="house.simulate_plan",
            domain="house",
            description="调用确定性购房公式，动态调整首付、贷款、公积金直付、现金或月存，精确试算落地月与月供。",
            tier="T0",
            privacy_level="P1",
            cache_policy="DOMAIN_READ",
            epoch_deps=("data_git", "ledger", "house"),
            input_schema={
                "type": "object",
                "properties": {
                    "scenario_id": {"type": "string"},
                    "cashflow_basis": {"type": "string", "enum": ["ledger", "plan"]},
                    "down_yuan": {"type": "number", "minimum": 0},
                    "loan_yuan": {"type": "number", "minimum": 0},
                    "fund_loan_cap_yuan": {"type": "number", "minimum": 0},
                    "fund_rate": {"type": "number", "minimum": 0},
                    "commercial_rate": {"type": "number", "minimum": 0},
                    "years": {"type": "integer", "minimum": 1, "maximum": 35},
                    "repayment": {"type": "string", "enum": ["equal_installment", "equal_principal"]},
                    "other_costs_yuan": {"type": "number", "minimum": 0},
                    "auto_cost_items": {"type": "boolean"},
                    "fund_direct": {"type": "boolean"},
                    "cash_yuan": {"type": "number", "minimum": 0},
                    "monthly_save_yuan": {"type": "number", "minimum": 0},
                    "fund_balance_yuan": {"type": "number", "minimum": 0},
                    "fund_monthly_yuan": {"type": "number", "minimum": 0},
                },
                "additionalProperties": False,
            },
            handler=_house_simulate_plan,
        )
    )
    registry.register(
        ToolSpec(
            name="linkage.simulate_car_house",
            domain="linkage",
            description="调用确定性车房联动引擎，精确计算先买车后购房分别推迟几个月及安全边际。",
            tier="T0",
            privacy_level="P1",
            cache_policy="DOMAIN_READ",
            epoch_deps=("data_git", "ledger", "car", "house"),
            input_schema={
                "type": "object",
                "properties": {
                    "scenario_id": {"type": "string"},
                    "car_id": {"type": "string", "description": "可选：只测算某一台车"},
                    "down_payment": {"type": "number", "minimum": 0.0, "maximum": 0.9},
                    "plan": {"type": "string"},
                    "cashflow_basis": {"type": "string", "enum": ["ledger", "plan"]},
                    "down_yuan": {"type": "number", "minimum": 0},
                    "cash_yuan": {"type": "number", "minimum": 0},
                    "monthly_save_yuan": {"type": "number", "minimum": 0},
                    "fund_direct": {"type": "boolean"},
                },
                "additionalProperties": False,
            },
            handler=_linkage_simulate_car_house,
        )
    )
