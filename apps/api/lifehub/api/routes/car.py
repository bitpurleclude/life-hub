# -*- coding: utf-8 -*-
"""买车与车房联动接口。"""
from __future__ import annotations

from datetime import date
import json

from fastapi import APIRouter, Depends

from lifehub.api import deps
from lifehub.api.common import ApiError, q
from lifehub.api.present import affordability_out, brand_out, car_out, finance_option_out, finance_out, tag_rules_out
from lifehub.api.schemas import (
    AxisOut, CarFinanceCalcOut, CarFinanceQuery, CarHousePlanOut, CarHousePlanQuery, CarHouseRowOut, CarOut,
    CarPrefsOut, CarPrefsUpdate, CarQuery, CarRulesOut, CarsOut, LadderStepOut, PlanOptionOut, ReadyOut, RedLinesOut,
    StatusDefOut,
)
from lifehub.api.routes.house import build_house_baseline, find_house_scenario, parse_cost_items_json
from lifehub.core.finance import (
    CarFinanceOption, FinanceMode, MonthlyFlowSample, build_car_finance_options, car_affordability, car_finance,
    evaluate_car_affordability, round_fen, select_car_finance_option,
)
from lifehub.core.house import resolve_house_inputs, scenario_inputs
from lifehub.core.plan import ASSUMPTIONS, car_house_plan, car_policy_warnings, delay_months
from lifehub.core.tags import resolve_finance_policy
from lifehub.ledger import Ledger
from lifehub.sources import World
from lifehub.state import StateStore

router = APIRouter(prefix="/car", tags=["car"])


def _scenario(w: World, down_payment: float, plan: str) -> dict:
    need = w.car_rules.display
    label = next((o.label for o in need.plan_options if o.id == plan), None)
    if label is None:
        raise ApiError(422, "invalid_plan", f"方案 {plan} 不存在，可选：{', '.join(o.id for o in need.plan_options)}")
    return {"down_payment": down_payment, "plan": plan, "plan_label": label, "months": need.months,
            "fee_rate": w.auto_policy.auto_loan.fee_rate, "income_monthly_yuan": w.profile.income.monthly_net_yuan.value}


def parse_finance_overrides(raw: str | None) -> dict[str, str]:
    """解析查询参数中的单车金融方案覆写 JSON（carId -> optionId），非法格式返回 422。"""
    if raw is None or raw == "":
        return {}
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError) as exc:
        raise ApiError(422, "validation_failed", f"financeOverridesJson 不是合法的 JSON：{exc}") from exc
    if not isinstance(parsed, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in parsed.items()):
        raise ApiError(422, "validation_failed", "financeOverridesJson 必须是字符串键值 JSON 对象")
    return parsed


def _resolve_car_finance(
    w: World,
    car,
    brands_by_id: dict,
    dp: float,
    plan: str,
    finance_mode: FinanceMode,
    overrides: dict[str, str],
    today: date,
) -> tuple[CarFinanceOption, list[CarFinanceOption], str]:
    brand = brands_by_id.get(car.brand_id) if car.brand_id else None
    eff_policy, _ = resolve_finance_policy(car, brand)
    options, rec_id = build_car_finance_options(
        price_yuan=car.price_yuan,
        policy=w.auto_policy,
        income_monthly_yuan=w.profile.income.monthly_net_yuan.value,
        upkeep_monthly_yuan=car.upkeep_monthly_yuan,
        down_payment=dp,
        plan=plan,
        interest_free=car.interest_free,
        months=w.car_rules.display.months,
        finance_policy=eff_policy,
        today=today,
    )
    selected = select_car_finance_option(
        options,
        rec_id,
        finance_mode=finance_mode,
        override_option_id=overrides.get(car.id),
    )
    return selected, options, rec_id


@router.get("/cars", response_model=CarsOut, summary="买车候选清单：按首付比例与方案算好首期、月供、加权分及存款流水可负担月供")
def cars(
    query: q(CarQuery),
    w: World = Depends(deps.world),
    led: Ledger | None = Depends(deps.ledger_optional),
    today: date = Depends(deps.today),
):
    deps.need(w, "car_rules", "auto_policy", "profile", matter="car")
    sc = _scenario(w, query.down_payment, query.plan)
    rules = w.car_rules
    p = w.profile
    aff_cfg = rules.affordability
    active_cars = [c for c in w.cars if c.status != "out"] or list(w.cars)
    avg_upkeep = (
        round(sum(c.upkeep_monthly_yuan for c in active_cars) / len(active_cars))
        if active_cars
        else aff_cfg.fallback_upkeep_monthly_yuan
    )
    samples = [
        MonthlyFlowSample(month=r["k"], income_yuan=float(r["income"]), expense_yuan=float(r["expense"]))
        for r in (
            led.complete_monthly_flow(
                limit=aff_cfg.ledger_sample_months,
                min_complete_day=aff_cfg.complete_month_min_day,
            )
            if led
            else []
        )
    ]
    ledger_balance = led.latest_bank_balance() if led is not None else None
    aff = car_affordability(
        cash_savings_yuan=p.savings.cash_yuan.value,
        cash_savings_confirmed=p.savings.cash_yuan.confirmed,
        plan_cash_as_of=p.savings.cash_yuan.as_of,
        ledger_balance=ledger_balance,
        plan_income_yuan=p.income.monthly_net_yuan.value,
        plan_expense_yuan=p.living.full_monthly_yuan.value,
        plan_net_yuan=p.living.cash_save_monthly_yuan.value,
        ledger_samples=samples,
        avg_upkeep_yuan=avg_upkeep,
        red_line_payment_yuan=rules.red_lines.monthly_payment_yuan,
        red_line_total_yuan=rules.red_lines.monthly_total_yuan,
        prefer_basis=query.cashflow_basis,
        emergency_months=aff_cfg.emergency_months,
        reserve_savings_ratio=aff_cfg.reserve_savings_ratio,
    )
    order = {s.key: s.order for s in rules.status_definitions}
    brands_by_id = w.brand_map()
    cash_cap = p.savings.cap_yuan.value if p.savings.cap_yuan else None
    overrides = parse_finance_overrides(query.finance_overrides_json)
    resolved = {
        c.id: _resolve_car_finance(w, c, brands_by_id, query.down_payment, query.plan, query.finance_mode, overrides, today)
        for c in w.cars
    }
    active_totals = [resolved[c.id][0].finance.monthly_total_yuan for c in active_cars]
    lowest_total = min(active_totals) if active_totals else None
    rows = []
    for c in w.cars:
        selected, options, rec_id = resolved[c.id]
        fin = selected.finance
        rows.append(
            car_out(
                c,
                rules,
                fin,
                evaluate_car_affordability(fin, aff),
                brand=brands_by_id.get(c.brand_id) if c.brand_id else None,
                base_fee_rate=w.auto_policy.auto_loan.fee_rate,
                cash_cap_yuan=cash_cap,
                lowest_active_monthly_total_yuan=lowest_total,
                today=today,
                finance_options=options,
                active_option_id=selected.id,
                recommended_option_id=rec_id,
            )
        )
    rows.sort(key=lambda r: (order.get(r.status, 99), -r.weighted, r.name))
    # 默认决赛圈对比清单：优先在售主推与高分备选（2-6 台），替代前端硬编码车型 ID
    default_compare = [r.id for r in rows if r.status == "main"]
    for r in rows:
        if len(default_compare) >= 4:
            break
        if r.status == "alt" and r.id not in default_compare:
            default_compare.append(r.id)
    if len(default_compare) < 2:
        for r in rows:
            if len(default_compare) >= 4:
                break
            if r.status != "out" and r.id not in default_compare:
                default_compare.append(r.id)
    return CarsOut(
        as_of=rules.as_of, scenario=sc, finance_mode=query.finance_mode, affordability=affordability_out(aff),
        axes=[AxisOut(key=a.key, name=a.name, weight=a.weight, rubric=a.rubric) for a in rules.axes],
        down_payment_options=rules.display.down_payment_options,
        plan_options=[PlanOptionOut(id=o.id, label=o.label, description=o.description) for o in rules.display.plan_options],
        status_definitions=[StatusDefOut(key=s.key, label=s.label, order=s.order) for s in rules.status_definitions],
        body_types=rules.body_types,
        default_compare_ids=default_compare[:6],
        brands=[brand_out(b, today=today) for b in w.brands],
        cars=rows,
    )


def _prefs_out(d: dict, updated_at: str | None) -> CarPrefsOut:
    raw_ov = d.get("finance_overrides")
    overrides = (
        {str(k): str(v) for k, v in raw_ov.items()}
        if isinstance(raw_ov, dict)
        else None
    )
    return CarPrefsOut(
        selected_car_ids=list(d.get("selected_car_ids") or []),
        down_payment=d.get("down_payment"),
        plan=d.get("plan"),
        cashflow_basis=d.get("cashflow_basis"),
        finance_mode=d.get("finance_mode"),
        finance_overrides=overrides,
        active_group_filter=d.get("active_group_filter"),
        active_body_filter=d.get("active_body_filter"),
        active_brand_filter=d.get("active_brand_filter"),
        active_stage_filter=d.get("active_stage_filter"),
        updated_at=updated_at,
    )


@router.get("/prefs", response_model=CarPrefsOut, summary="读取买车决策台保存的决赛圈勾选与筛选偏好")
def get_prefs(store=Depends(deps.state)):
    rec = store.get_pref("car_decision")
    if not rec:
        return CarPrefsOut()
    return _prefs_out(rec["data"] or {}, rec["updated_at"])


@router.put("/prefs", response_model=CarPrefsOut, summary="持久化保存买车决策台的决赛圈勾选与筛选偏好（存状态库，重启/换设备不丢）")
def save_prefs(body: CarPrefsUpdate, store=Depends(deps.state)):
    cur = (store.get_pref("car_decision") or {}).get("data") or {}
    patch = body.model_dump(exclude_none=True, by_alias=False)
    if "selected_car_ids" in patch:
        patch["selected_car_ids"] = list(dict.fromkeys(patch["selected_car_ids"]))[:6]
    merged = {**cur, **patch}
    rec = store.set_pref("car_decision", merged)
    return _prefs_out(rec["data"] or {}, rec["updated_at"])


@router.get("/rules", response_model=CarRulesOut, summary="买车的判断标准：权重、评分阶梯、红线与自动标签规则")
def rules(w: World = Depends(deps.world)):
    deps.need(w, "car_rules", matter="car")
    r = w.car_rules
    return CarRulesOut(
        as_of=r.as_of, axes=[AxisOut(key=a.key, name=a.name, weight=a.weight, rubric=a.rubric) for a in r.axes],
        purchase_ladder=[LadderStepOut(max_first_payment_yuan=s.max_first_payment_yuan, score=s.score) for s in r.purchase_ladder.steps],
        ladder_scenario=r.purchase_ladder.scenario,
        red_lines=RedLinesOut(status=r.red_lines.status, monthly_payment_yuan=r.red_lines.monthly_payment_yuan,
                              monthly_total_yuan=r.red_lines.monthly_total_yuan),
        tag_rules=tag_rules_out(r.tag_rules),
        status_definitions=[StatusDefOut(key=s.key, label=s.label, order=s.order) for s in r.status_definitions],
        body_types=r.body_types,
    )


@router.get("/finance", response_model=CarFinanceCalcOut, summary="自由测算：任意价格的首期与月供")
def finance(query: q(CarFinanceQuery), w: World = Depends(deps.world)):
    deps.need(w, "auto_policy", "profile", matter="car")
    _scenario(w, query.down_payment, query.plan)
    fin = car_finance(price_yuan=query.price_yuan, policy=w.auto_policy,
                      income_monthly_yuan=w.profile.income.monthly_net_yuan.value,
                      upkeep_monthly_yuan=query.upkeep_monthly_yuan, down_payment=query.down_payment, plan=query.plan,
                      interest_free=query.interest_free, months=query.months)
    return CarFinanceCalcOut(price_yuan=query.price_yuan, down_payment=query.down_payment, plan=query.plan,
                             interest_free=query.interest_free, upkeep_monthly_yuan=query.upkeep_monthly_yuan,
                             finance=finance_out(fin, w.car_rules))


# ---------------------------------------------------------------- 车房联动
plan_router = APIRouter(prefix="/plan", tags=["plan"])


@plan_router.get("/car-house", response_model=CarHousePlanOut, summary="买了每台车以后，买房各推后几个月")
def car_house(
    query: q(CarHousePlanQuery),
    w: World = Depends(deps.world),
    store: StateStore = Depends(deps.state),
    led: Ledger | None = Depends(deps.ledger_optional),
    today: date = Depends(deps.today),
):
    deps.need(w, "car_rules", "auto_policy", "profile", "house", "housing_policy", matter=("car", "house"))
    found = find_house_scenario(w, store, query.scenario_id)
    if found is None:
        if query.scenario_id:
            raise ApiError(404, "not_found", f"购房方案 {query.scenario_id} 不存在")
        raise ApiError(500, "source_invalid", "没有购房方案")
    sc, _is_custom, sc_auto_cost, _updated_at = found
    custom_cost_items = parse_cost_items_json(query.cost_items_json)
    eff_auto_cost = sc_auto_cost if query.auto_cost_items is None else query.auto_cost_items
    _scenario(w, query.down_payment, query.plan)
    baseline_meta = build_house_baseline(w, led, today, query.cashflow_basis)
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
        down_yuan=query.down_yuan,
        loan_yuan=query.loan_yuan,
        fund_loan_cap_yuan=query.fund_loan_cap_yuan,
        fund_rate=query.fund_rate,
        commercial_rate=query.commercial_rate,
        years=query.years,
        repayment=query.repayment,
        other_costs_yuan=query.other_costs_yuan,
        auto_cost_items=eff_auto_cost,
        custom_cost_items=custom_cost_items,
        fund_direct=query.fund_direct,
        cash_yuan=query.cash_yuan,
        monthly_save_yuan=query.monthly_save_yuan,
        fund_balance_yuan=query.fund_balance_yuan,
        fund_monthly_yuan=query.fund_monthly_yuan,
        start_date=query.start_date,
    )
    overrides = parse_finance_overrides(query.finance_overrides_json)
    brands_by_id = w.brand_map()
    resolved = {
        c.id: _resolve_car_finance(w, c, brands_by_id, query.down_payment, query.plan, query.finance_mode, overrides, today)
        for c in w.cars
    }
    pairs = [(c, resolved[c.id][0].finance) for c in w.cars]
    baseline, rows = car_house_plan(pairs, base)
    row_outs: list[CarHouseRowOut] = []
    for r in rows:
        selected, options, rec_id = resolved[r.car.id]
        row_outs.append(
            CarHouseRowOut(
                car_id=r.car.id,
                car_name=r.car.name,
                status=r.car.status,
                price_yuan=r.car.price_yuan,
                upfront_cash_yuan=r.finance.upfront_cash_yuan,
                first_payment_yuan=r.finance.first_payment_yuan,
                net_first_payment_yuan=r.finance.net_first_payment_yuan,
                subsidy_surplus_yuan=r.finance.subsidy_surplus_yuan,
                monthly_payment_yuan=round_fen(r.finance.monthly_payment_yuan),
                monthly_total_yuan=round_fen(r.finance.monthly_total_yuan),
                total_interest_yuan=round_fen(r.finance.total_interest_yuan),
                below_min_down=r.finance.below_min_down,
                min_down_payment_yuan=r.finance.min_down_payment_yuan,
                down_payment_yuan=r.finance.down_payment_yuan,
                down_payment_ratio=r.finance.down_payment_ratio,
                policy_down_applied=r.finance.policy_down_applied,
                active_finance_option_id=selected.id,
                recommended_finance_option_id=rec_id,
                finance_options=[finance_option_out(o) for o in options],
                months_to_ready=r.result.months_to_ready,
                ready_month=r.result.ready_month,
                delay_months=delay_months(baseline, r.result),
            )
        )
    return CarHousePlanOut(
        scenario_id=sc.id, scenario_name=sc.name,
        basis=baseline_meta.basis,
        down_payment=query.down_payment,
        plan=query.plan,
        finance_mode=query.finance_mode,
        down_payment_options=w.car_rules.display.down_payment_options,
        plan_options=[PlanOptionOut(id=o.id, label=o.label, description=o.description) for o in w.car_rules.display.plan_options],
        policy_warnings=car_policy_warnings(w.auto_policy, query.plan, today),
        baseline=ReadyOut(months_to_ready=baseline.months_to_ready, ready_month=baseline.ready_month),
        rows=row_outs,
        assumptions=list(ASSUMPTIONS),
    )
