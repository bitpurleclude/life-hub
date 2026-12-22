# -*- coding: utf-8 -*-
"""买房接口：方案清单、自定义方案管理与自由测算。"""
from __future__ import annotations

from datetime import date
import uuid

from fastapi import APIRouter, Depends

from lifehub.api import deps
from lifehub.api.common import ApiError, not_found, q
from lifehub.api.present import cost_item_out, house_baseline_out, house_policy_out, house_result_out, loan_out
from lifehub.api.schemas import (
    HouseCalcQuery, HouseResultOut, HouseScenarioOut, HouseScenariosOut, HouseScenariosQuery,
    HouseScenarioUpsertIn,
)
from lifehub.core.finance import loan_summary
from lifehub.core.house import (
    HouseBaseline, HouseInputs, build_custom_scenario_loans, house_calc, resolve_house_inputs,
    scenario_inputs,
)
from lifehub.ledger import Ledger
from lifehub.services.house_service import (
    build_house_baseline,
    find_house_scenario,
    parse_cost_items_json,
    record_to_scenario,
)
from lifehub.sources import HouseScenario, HousingPolicy, World
from lifehub.state import StateStore

router = APIRouter(prefix="/house", tags=["house"])


def _baseline_inputs(s: HouseScenario, baseline: HouseBaseline) -> HouseInputs:
    return scenario_inputs(
        s,
        baseline.start_date,
        baseline.cash_yuan,
        baseline.monthly_save_yuan,
        baseline.fund_balance_yuan,
        baseline.fund_monthly_yuan,
    )


def _pick(
    w: World,
    store: StateStore,
    scenario_id: str | None,
) -> tuple[HouseScenario, bool, bool, str | None]:
    found = find_house_scenario(w, store, scenario_id)
    if found is not None:
        return found
    if scenario_id:
        raise not_found(f"购房方案 {scenario_id}")
    raise ApiError(500, "source_invalid", "没有购房方案")


def _build_custom_payload(body: HouseScenarioUpsertIn) -> tuple[str, dict]:
    name = body.name.strip()
    if not name:
        raise ApiError(422, "validation_failed", "方案名称不能为空")
    cost_items_payload = []
    for c in body.cost_items:
        key = c.key.strip()
        label = c.label.strip()
        if not key or not label:
            raise ApiError(422, "validation_failed", "费用项的 key 与 label 不能为空")
        cost_items_payload.append({
            "key": key,
            "label": label,
            "amount_yuan": c.amount_yuan,
            "enabled": c.enabled,
            "auto_rule": c.auto_rule,
        })
    loans = build_custom_scenario_loans(
        loan_yuan=body.loan_yuan,
        fund_loan_cap_yuan=body.fund_loan_cap_yuan,
        fund_rate=body.fund_rate,
        commercial_rate=body.commercial_rate,
        years=body.years,
        repayment=body.repayment,
    )
    payload = {
        "note": body.note.strip(),
        "price_yuan": body.price_yuan,
        "down_yuan": body.down_yuan,
        "fund_direct": body.fund_direct,
        "loan_yuan": body.loan_yuan,
        "fund_loan_cap_yuan": body.fund_loan_cap_yuan,
        "fund_rate": body.fund_rate,
        "commercial_rate": body.commercial_rate,
        "years": body.years,
        "repayment": body.repayment,
        "auto_cost_items": body.auto_cost_items,
        "cost_items": cost_items_payload,
        "loans": [l.model_dump() for l in loans],
    }
    return name, payload


def _scenario_out(
    s: HouseScenario,
    *,
    is_custom: bool,
    auto_cost_items: bool,
    updated_at: str | None,
    baseline: HouseBaseline,
    policy: HousingPolicy,
) -> HouseScenarioOut:
    inp = resolve_house_inputs(s, _baseline_inputs(s, baseline), policy, auto_cost_items=auto_cost_items)
    r = house_calc(inp)
    return HouseScenarioOut(
        id=s.id,
        name=s.name,
        recommended=s.recommended,
        custom=is_custom,
        updated_at=updated_at,
        auto_cost_items=auto_cost_items,
        price_yuan=s.price_yuan,
        down_yuan=s.down_yuan,
        fund_direct=s.fund_direct,
        cost_items=[cost_item_out(c) for c in s.cost_items],
        loans=[loan_out(l, loan_summary(l.principal_yuan, l.annual_rate, l.years * 12, l.method)) for l in s.loans],
        note=s.note,
        result=house_result_out(r, s, baseline=baseline, policy=policy),
    )


@router.get("/scenarios", response_model=HouseScenariosOut, summary="购房方案清单，每个方案带按当前基准口径算出的默认结果")
def scenarios(
    query: q(HouseScenariosQuery),
    w: World = Depends(deps.world),
    store: StateStore = Depends(deps.state),
    led: Ledger | None = Depends(deps.ledger_optional),
    today: date = Depends(deps.today),
):
    deps.need(w, "house", "profile", "housing_policy", matter="house")
    baseline = build_house_baseline(w, led, today, query.cashflow_basis)
    out = [
        _scenario_out(
            s,
            is_custom=False,
            auto_cost_items=True,
            updated_at=None,
            baseline=baseline,
            policy=w.housing_policy,
        )
        for s in w.house.scenarios
    ]
    for rec in store.list_house_scenarios():
        sc, auto_cost, updated_at = record_to_scenario(rec)
        out.append(
            _scenario_out(
                sc,
                is_custom=True,
                auto_cost_items=auto_cost,
                updated_at=updated_at,
                baseline=baseline,
                policy=w.housing_policy,
            )
        )
    return HouseScenariosOut(
        as_of=w.house.as_of,
        baseline=house_baseline_out(baseline),
        policy=house_policy_out(w.housing_policy),
        scenarios=out,
    )


@router.post("/scenarios", status_code=201, response_model=HouseScenarioOut, summary="新建自定义购房方案（持久化到状态库）")
def create_scenario(
    body: HouseScenarioUpsertIn,
    w: World = Depends(deps.world),
    store: StateStore = Depends(deps.state),
    led: Ledger | None = Depends(deps.ledger_optional),
    today: date = Depends(deps.today),
):
    deps.need(w, "house", "profile", "housing_policy", matter="house")
    name, payload = _build_custom_payload(body)
    scenario_id = f"custom-{uuid.uuid4().hex[:8]}"
    rec = store.save_house_scenario(scenario_id, name, payload)
    sc, auto_cost, updated_at = record_to_scenario(rec)
    baseline = build_house_baseline(w, led, today, "ledger")
    return _scenario_out(
        sc,
        is_custom=True,
        auto_cost_items=auto_cost,
        updated_at=updated_at,
        baseline=baseline,
        policy=w.housing_policy,
    )


@router.put("/scenarios/{scenario_id}", response_model=HouseScenarioOut, summary="更新自定义购房方案（内置预设方案只读）")
def update_scenario(
    scenario_id: str,
    body: HouseScenarioUpsertIn,
    w: World = Depends(deps.world),
    store: StateStore = Depends(deps.state),
    led: Ledger | None = Depends(deps.ledger_optional),
    today: date = Depends(deps.today),
):
    deps.need(w, "house", "profile", "housing_policy", matter="house")
    if any(s.id == scenario_id for s in w.house.scenarios):
        raise ApiError(400, "builtin_scenario_readonly", "内置预设方案不可覆盖，请另存为自定义方案")
    if store.get_house_scenario(scenario_id) is None:
        raise not_found(f"购房方案 {scenario_id}")
    name, payload = _build_custom_payload(body)
    rec = store.save_house_scenario(scenario_id, name, payload)
    sc, auto_cost, updated_at = record_to_scenario(rec)
    baseline = build_house_baseline(w, led, today, "ledger")
    return _scenario_out(
        sc,
        is_custom=True,
        auto_cost_items=auto_cost,
        updated_at=updated_at,
        baseline=baseline,
        policy=w.housing_policy,
    )


@router.delete("/scenarios/{scenario_id}", status_code=204, summary="删除自定义购房方案（内置预设方案不可删除）")
def delete_scenario(
    scenario_id: str,
    w: World = Depends(deps.world),
    store: StateStore = Depends(deps.state),
):
    deps.need(w, "house", matter="house")
    if any(s.id == scenario_id for s in w.house.scenarios):
        raise ApiError(400, "builtin_scenario_readonly", "内置预设方案不可删除")
    if not store.delete_house_scenario(scenario_id):
        raise not_found(f"购房方案 {scenario_id}")


@router.get("/calc", response_model=HouseResultOut, summary="自由测算：改存款、月存、首付、贷款、费用明细，看几个月后买得起")
def calc(
    query: q(HouseCalcQuery),
    w: World = Depends(deps.world),
    store: StateStore = Depends(deps.state),
    led: Ledger | None = Depends(deps.ledger_optional),
    today: date = Depends(deps.today),
):
    deps.need(w, "house", "profile", "housing_policy", matter="house")
    s, _is_custom, sc_auto_cost, _updated_at = _pick(w, store, query.scenario_id)
    custom_cost_items = parse_cost_items_json(query.cost_items_json)
    eff_auto_cost = sc_auto_cost if query.auto_cost_items is None else query.auto_cost_items
    baseline = build_house_baseline(w, led, today, query.cashflow_basis)
    base = _baseline_inputs(s, baseline)
    inp = resolve_house_inputs(
        s,
        base,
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
    return house_result_out(house_calc(inp), s, baseline=baseline, policy=w.housing_policy)
