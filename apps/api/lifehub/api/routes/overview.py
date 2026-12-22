# -*- coding: utf-8 -*-
"""总控台接口：各事项状态、待拍板、截止日、现金流、数据新鲜度，一次拿齐。"""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends

from lifehub.api import deps
from lifehub.api.common import not_found, q
from lifehub.api.present import task_out
from lifehub.api.routes.house import build_house_baseline
from lifehub.api.schemas import (
    CashflowOut, CashflowPointOut, DecisionOut, DeadlineOut, FreshnessOut, LogEntryOut, MatterCardOut, MatterContentOut,
    MetricOut, NoteOut, OverviewOut, TaskListOut, TaskOut, TaskPatch, TaskQuery,
)
from lifehub.checks import freshness, run_checks
from lifehub.core.finance import car_finance, mom_ratio, resolve_cash_savings, round_fen
from lifehub.core.house import house_calc, resolve_house_inputs, scenario_inputs
from lifehub.ledger import Ledger
from lifehub.sources import World

router = APIRouter(tags=["overview", "tasks"])


def _car_metrics(w: World, led: Ledger | None, states: dict[str, dict], today: date | None = None) -> list[MetricOut]:
    if not (w.cars and w.car_rules and w.auto_policy and w.profile):
        return []
    main = [c.name for c in w.cars if c.status == "main"]
    open_decisions = sum(1 for t in w.tasks if t.matter == "car" and t.kind == "decision"
                         and states.get(t.id, {}).get("status", "open") == "open")
    return [MetricOut(label="主推", kind="text", value="、".join(main) or "未定"),
            MetricOut(label="候选", kind="count", value=len(w.cars)),
            MetricOut(label="待拍板", kind="count", value=open_decisions)]


def _house_metrics(w: World, led: Ledger | None, states: dict[str, dict], today: date | None = None) -> list[MetricOut]:
    if not (w.house and w.profile):
        return []
    s = w.scenario(None)
    if s is None:
        return []
    baseline = build_house_baseline(w, led, today or date.today(), "ledger")
    base = scenario_inputs(
        s,
        baseline.start_date,
        baseline.cash_yuan,
        baseline.monthly_save_yuan,
        baseline.fund_balance_yuan,
        baseline.fund_monthly_yuan,
    )
    if w.housing_policy is not None:
        base = resolve_house_inputs(s, base, w.housing_policy, auto_cost_items=True)
    r = house_calc(base)
    return [MetricOut(label="最早落地", kind="month", value=r.ready_month or "600 个月内买不起"),
            MetricOut(label="月供", kind="money", value=round(r.monthly_payment_yuan)),
            MetricOut(label="方案数", kind="count", value=len(w.house.scenarios))]


def _ledger_metrics(w: World, led: Ledger | None, states: dict[str, dict], today: date | None = None) -> list[MetricOut]:
    if led is None:
        return [MetricOut(label="状态", kind="text", value="尚未并入本系统")]
    months = led.months()
    if not months:
        return [MetricOut(label="本月支出", kind="money", value=0), MetricOut(label="待确认", kind="count", value=0)]
    t = led.totals("WHERE t.tx_time LIKE ?", (f"{months[-1]}-%",))
    return [MetricOut(label=f"{months[-1]} 支出", kind="money", value=round_fen(t["spend"])),
            MetricOut(label="待确认", kind="count", value=led.pending_count())]


# 事项指标注册表：新增事项时在此登记 key -> 指标函数
MATTER_METRICS = {
    "car": _car_metrics,
    "house": _house_metrics,
    "ledger": _ledger_metrics,
}


def matter_metrics(
    key: str,
    w: World,
    led: Ledger | None,
    states: dict[str, dict],
    today: date | None = None,
) -> list[MetricOut]:
    """每个事项挑两三个最该看的数。"""
    fn = MATTER_METRICS.get(key)
    return fn(w, led, states, today=today) if fn is not None else []


def ledger_points(led: Ledger | None, last_n: int | None = None) -> list[CashflowPointOut]:
    if led is None:
        return []
    rows = led.complete_monthly_flow(last_n or 6)
    if not rows:
        rows = led.flow("month")
        if last_n:
            rows = rows[-last_n:]
    return [CashflowPointOut(month=r["k"], income_yuan=round(r["income"], 2), expense_yuan=round(r["expense"], 2),
                             net_yuan=round(r["income"] - r["expense"], 2), tx_count=r["n"]) for r in rows]


@router.get("/overview", response_model=OverviewOut, summary="总控台：事项状态、待拍板、截止日、现金流、新鲜度")
def overview(
    w: World = Depends(deps.world),
    store=Depends(deps.state),
    led: Ledger | None = Depends(deps.ledger_optional),
    today: date = Depends(deps.today),
):
    states = store.all()
    findings = run_checks(w, today, task_states=states)
    fresh = freshness(w, today) if not w.errors else []
    open_tasks = [t for t in w.tasks if states.get(t.id, {}).get("status", "open") == "open"]
    urgent = {t.matter for t in open_tasks if t.deadline and 0 <= (t.deadline - today).days <= 30}
    warned = {x.matter for x in findings if x.level in {"warn", "error"}}

    cards = []
    for key, m in w.matters.items():
        status = "urgent" if key in urgent else "attention" if key in warned else "on_track"
        cards.append(MatterCardOut(key=m.key, name=m.name, type=m.type, route=m.route, stage=m.stage, status=status,
                                   headline=m.headline, next_action=m.next_action,
                                   metrics=matter_metrics(key, w, led, states, today=today), as_of=m.as_of))

    def urgency(t) -> str:
        if t.deadline is None:
            return "low"
        d = (t.deadline - today).days
        return "high" if d <= 14 else "medium" if d <= 30 else "low"

    names = {m.key: m.name for m in w.matters.values()}
    routes = {m.key: m.route for m in w.matters.values()}
    decisions = [DecisionOut(id=t.id, matter=t.matter, matter_name=names.get(t.matter, t.matter), title=t.title,
                             detail=t.detail, proposal=t.proposal, deadline=t.deadline,
                             days_left=None if t.deadline is None else (t.deadline - today).days,
                             urgency=urgency(t), route=routes.get(t.matter, "/"), status="open")
                 for t in open_tasks if t.kind == "decision"]
    deadlines = sorted((t for t in open_tasks if t.deadline), key=lambda t: t.deadline)
    deadline_out = [DeadlineOut(id=t.id, matter=t.matter, matter_name=names.get(t.matter, t.matter), title=t.title,
                                deadline=t.deadline, days_left=(t.deadline - today).days, note=t.detail,
                                route=routes.get(t.matter, "/")) for t in deadlines]

    cash = CashflowOut(as_of=None, income_monthly_yuan=None, living_full_monthly_yuan=None, living_narrow_monthly_yuan=None,
                       free_monthly_yuan=None, savings_yuan=None, savings_confirmed=None, car_committed_monthly_yuan=None,
                       after_car_monthly_yuan=None, current_month=None, month_income_yuan=None, month_expense_yuan=None,
                       month_net_yuan=None, expense_mom_ratio=None, avg_monthly_savings_yuan=None, recent_months=[])
    if w.profile:
        p = w.profile
        committed = None
        if w.car_rules and w.auto_policy:
            main = next((c for c in w.cars if c.status == "main"), None)
            if main:
                dp = w.car_rules.display.default_down_payment
                fin = car_finance(price_yuan=main.price_yuan, policy=w.auto_policy,
                                  income_monthly_yuan=p.income.monthly_net_yuan.value,
                                  upkeep_monthly_yuan=main.upkeep_monthly_yuan, down_payment=dp,
                                  plan=w.car_rules.purchase_ladder.scenario["plan"], interest_free=main.interest_free,
                                  months=w.car_rules.display.months)
                committed = round(fin.monthly_total_yuan, 2)
        free = p.living.cash_save_monthly_yuan.value
        ledger_balance = led.latest_bank_balance() if led is not None else None
        cash_savings = resolve_cash_savings(
            plan_cash_yuan=p.savings.cash_yuan.value,
            plan_cash_as_of=p.savings.cash_yuan.as_of,
            plan_cash_confirmed=p.savings.cash_yuan.confirmed,
            ledger_balance=ledger_balance,
            prefer_ledger=True,
        )
        points = ledger_points(led, 6)
        cur = points[-1] if points else None
        prev = points[-2] if len(points) > 1 else None
        cash = CashflowOut(
            as_of=p.as_of, income_monthly_yuan=p.income.monthly_net_yuan.value,
            living_full_monthly_yuan=p.living.full_monthly_yuan.value, living_narrow_monthly_yuan=p.living.narrow_monthly_yuan.value,
            free_monthly_yuan=free, savings_yuan=cash_savings.yuan, savings_confirmed=cash_savings.confirmed,
            savings_source=cash_savings.source, savings_source_label=cash_savings.source_label,
            savings_as_of=cash_savings.as_of,
            car_committed_monthly_yuan=committed,
            after_car_monthly_yuan=None if committed is None else round(free - committed, 2),
            current_month=cur.month if cur else None, month_income_yuan=cur.income_yuan if cur else None,
            month_expense_yuan=cur.expense_yuan if cur else None, month_net_yuan=cur.net_yuan if cur else None,
            expense_mom_ratio=mom_ratio(cur.expense_yuan if cur else None, prev.expense_yuan if prev else None),
            avg_monthly_savings_yuan=(round_fen(sum(x.net_yuan for x in points) / len(points)) if points else None),
            recent_months=points,
        )

    errors = sum(1 for x in findings if x.level == "error")
    warnings = sum(1 for x in findings if x.level == "warn")
    return OverviewOut(
        as_of=max((m.as_of for m in w.matters.values()), default=None),
        pending_confirm_count=led.pending_count() if led else 0,
        matters=cards, decisions=decisions, deadlines=deadline_out,
        freshness=[FreshnessOut(key=x.key, label=x.label, matter=x.matter, as_of=x.as_of, age_days=x.age_days,
                                threshold_days=x.threshold_days, level=x.level, hint=x.hint) for x in fresh],
        cashflow=cash, check_errors=errors, check_warnings=warnings,
    )


# ================================================================ 待办
@router.get("/tasks", response_model=TaskListOut, summary="待办：待核实、待拍板、待执行")
def list_tasks(
    query: q(TaskQuery),
    w: World = Depends(deps.world),
    store=Depends(deps.state),
    today: date = Depends(deps.today),
):
    states = store.all()
    items = [t for t in w.tasks
             if (query.matter is None or t.matter == query.matter) and (query.kind is None or t.kind == query.kind)]
    if query.status != "all":
        items = [t for t in items if states.get(t.id, {}).get("status", "open") == query.status]
    return TaskListOut(items=[task_out(t, states, today) for t in items])


@router.patch("/tasks/{task_id}", response_model=TaskOut, summary="更新待办状态：勾掉、撤销或记录拍板结论")
def patch_task(
    task_id: str,
    body: TaskPatch,
    w: World = Depends(deps.world),
    store=Depends(deps.state),
    today: date = Depends(deps.today),
):
    t = next((t for t in w.tasks if t.id == task_id), None)
    if t is None:
        raise not_found(f"待办 {task_id}")
    if body.status is None and body.resolution is None:
        return task_out(t, store.all(), today)
    current = store.all().get(task_id, {})
    status = body.status or current.get("status", "open")
    resolution = body.resolution if body.resolution is not None else current.get("resolution")
    store.set(task_id, status, resolution)
    return task_out(t, store.all(), today)


# ================================================================ 事项内容
@router.get("/matters/{matter}/content", response_model=MatterContentOut, summary="事项的长文内容：当前结论、资料、更新日志")
def matter_content(matter: str, w: World = Depends(deps.world)):
    m = w.matters.get(matter)
    if m is None:
        raise not_found(f"事项 {matter}")
    conclusion = w.conclusion.get(matter)
    return MatterContentOut(
        matter=matter, as_of=m.as_of,
        conclusion_as_of=conclusion[0] if conclusion else None,
        conclusion_markdown=conclusion[1] if conclusion else None,
        notes=[NoteOut(key=n.key, title=n.title, markdown=n.markdown) for n in w.notes.get(matter, [])],
        changelog=[LogEntryOut(date=e.date, version=e.version, title=e.title, text=e.text) for e in w.changelog.get(matter, [])],
    )
