# -*- coding: utf-8 -*-
"""房产领域服务：买房基准解析、自定义方案还原/查找与费用明细 JSON 校验。"""
from __future__ import annotations

from datetime import date
import json

from pydantic import TypeAdapter, ValidationError

from lifehub.api.common import ApiError
from lifehub.api.schemas import CostItemIn
from lifehub.core.finance import MonthlyFlowSample
from lifehub.core.house import (
    HouseBaseline,
    build_custom_scenario_loans,
    resolve_house_baseline,
)
from lifehub.ledger import Ledger
from lifehub.sources import CostItem, HouseScenario, Loan, World
from lifehub.state import StateStore

_COST_ITEMS_IN_ADAPTER = TypeAdapter(list[CostItemIn])
_MAX_COST_ITEMS = 30


def build_house_baseline(
    w: World,
    led: Ledger | None,
    today: date,
    prefer_basis: str = "ledger",
) -> HouseBaseline:
    """结合账本银行卡最新余额、近完整月均净结余与个人画像，解析买房测算基准。"""
    p = w.profile
    plan_start = (w.house.start_date or w.house.as_of) if w.house else date(today.year, today.month, 1)
    aff_cfg = w.car_rules.affordability if w.car_rules else None
    sample_limit = aff_cfg.ledger_sample_months if aff_cfg else 6
    min_day = aff_cfg.complete_month_min_day if aff_cfg else 25
    ledger_balance = led.latest_bank_balance() if led is not None else None
    samples = [
        MonthlyFlowSample(month=r["k"], income_yuan=float(r["income"]), expense_yuan=float(r["expense"]))
        for r in (
            led.complete_monthly_flow(limit=sample_limit, min_complete_day=min_day)
            if led is not None
            else []
        )
    ]
    return resolve_house_baseline(
        plan_cash_yuan=p.savings.cash_yuan.value,
        plan_cash_as_of=p.savings.cash_yuan.as_of,
        plan_monthly_save_yuan=p.living.cash_save_monthly_yuan.value,
        plan_start_date=plan_start,
        fund_balance_yuan=p.housing_fund.balance_yuan.value,
        fund_monthly_yuan=p.housing_fund.monthly_deposit_yuan.value,
        fund_balance_as_of=p.housing_fund.balance_yuan.as_of,
        fund_balance_confirmed=p.housing_fund.balance_yuan.confirmed,
        fund_balance_note=p.housing_fund.balance_yuan.basis,
        ledger_balance=ledger_balance,
        ledger_samples=samples,
        today=today,
        prefer_basis=prefer_basis,
    )


def parse_cost_items_json(raw: str | None) -> list[CostItem] | None:
    """解析查询参数中的 JSON 费用明细数组，非法格式返回 422。"""
    if raw is None:
        return None
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError) as exc:
        raise ApiError(422, "validation_failed", f"costItemsJson 不是合法的 JSON：{exc}") from exc
    try:
        items = _COST_ITEMS_IN_ADAPTER.validate_python(parsed)
    except ValidationError as exc:
        details = [{"field": ".".join(str(x) for x in e["loc"]), "message": e["msg"]} for e in exc.errors()]
        raise ApiError(422, "validation_failed", "costItemsJson 参数校验失败", details) from exc
    if len(items) > _MAX_COST_ITEMS:
        raise ApiError(422, "validation_failed", f"费用明细最多支持 {_MAX_COST_ITEMS} 项")
    out: list[CostItem] = []
    for it in items:
        key = it.key.strip()
        label = it.label.strip()
        if not key or not label:
            raise ApiError(422, "validation_failed", "费用项的 key 与 label 不能为空")
        out.append(
            CostItem(
                key=key,
                label=label,
                amount_yuan=it.amount_yuan,
                enabled=it.enabled,
                auto_rule=it.auto_rule,
            )
        )
    return out


def record_to_scenario(rec: dict) -> tuple[HouseScenario, bool, str | None]:
    """把状态库中的自定义方案记录还原为 HouseScenario + auto_cost_items + updated_at。"""
    p = rec.get("payload") or {}
    raw_items = p.get("cost_items") or []
    cost_items = [CostItem.model_validate(c) for c in raw_items]
    if "loans" in p and isinstance(p["loans"], list):
        loans = [Loan.model_validate(l) for l in p["loans"]]
    else:
        loans = build_custom_scenario_loans(
            loan_yuan=float(p.get("loan_yuan", 0.0)),
            fund_loan_cap_yuan=float(p.get("fund_loan_cap_yuan", 0.0)),
            fund_rate=float(p.get("fund_rate", 0.026)),
            commercial_rate=float(p.get("commercial_rate", 0.03)),
            years=int(p.get("years", 30)),
            repayment=p.get("repayment", "equal_installment"),
        )
    sc = HouseScenario(
        id=str(rec["id"]),
        name=str(rec["name"]),
        recommended=False,
        price_yuan=float(p.get("price_yuan", 0.0)),
        down_yuan=float(p.get("down_yuan", 0.0)),
        fund_direct=bool(p.get("fund_direct", True)),
        cost_items=cost_items,
        loans=loans,
        note=str(p.get("note", "")),
    )
    auto_cost_items = bool(p.get("auto_cost_items", True))
    updated_at = rec.get("updated_at")
    return sc, auto_cost_items, updated_at


def find_house_scenario(
    w: World,
    store: StateStore,
    scenario_id: str | None,
) -> tuple[HouseScenario, bool, bool, str | None] | None:
    """按 ID 查找内置或自定义购房方案，返回 (scenario, is_custom, auto_cost_items, updated_at)。"""
    s = w.scenario(scenario_id)
    if s is not None:
        return s, False, True, None
    if scenario_id is not None:
        rec = store.get_house_scenario(scenario_id)
        if rec is not None:
            sc, auto_cost, updated_at = record_to_scenario(rec)
            return sc, True, auto_cost, updated_at
    return None
