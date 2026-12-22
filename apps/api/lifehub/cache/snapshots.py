# -*- coding: utf-8 -*-
"""L2 确定性领域物化快照生成器（按精确 Epoch 依赖键控，复用 core 确定性公式）。"""
from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any

from lifehub.api.routes.car import _resolve_car_finance
from lifehub.api.routes.house import build_house_baseline, record_to_scenario
from lifehub.cache.epoch import EpochBus
from lifehub.cache.singleflight import Singleflight
from lifehub.cache.store import CacheStore
from lifehub.core.finance import resolve_cash_savings, round_fen, savings_rate
from lifehub.core.house import house_calc, resolve_house_inputs, scenario_inputs
from lifehub.core.plan import car_house_plan, delay_months
from lifehub.core.scoring import weighted_score
from lifehub.ledger import Ledger
from lifehub.sources import World
from lifehub.state import StateStore


@dataclass(frozen=True)
class SnapshotSpec:
    view_name: str
    domain: str
    epoch_deps: tuple[str, ...]
    ttl_seconds: int = 86400


SNAPSHOT_SPECS: dict[str, SnapshotSpec] = {
    "facts_brief": SnapshotSpec(
        view_name="facts_brief",
        domain="facts",
        epoch_deps=("data_git", "tasks", "ledger"),
    ),
    "ledger_rolling_overview": SnapshotSpec(
        view_name="ledger_rolling_overview",
        domain="ledger",
        epoch_deps=("ledger",),
    ),
    "car_decision_matrix": SnapshotSpec(
        view_name="car_decision_matrix",
        domain="car",
        epoch_deps=("data_git", "car", "radar", "workspace"),
    ),
    "house_decision_baseline": SnapshotSpec(
        view_name="house_decision_baseline",
        domain="house",
        epoch_deps=("data_git", "ledger", "house", "workspace"),
    ),
    "car_house_linkage_summary": SnapshotSpec(
        view_name="car_house_linkage_summary",
        domain="linkage",
        epoch_deps=("data_git", "ledger", "car", "house"),
    ),
}


def _estimate_tokens(text: str) -> int:
    # 中英文混合经验估算：约 2.5 UTF-8 字节 / token
    return max(1, len(text.encode("utf-8")) // 3)


def _build_facts_brief(w: World, store: StateStore, led: Ledger | None, today: date) -> tuple[dict[str, Any], str]:
    states = store.all()
    open_tasks = [t for t in w.tasks if states.get(t.id, {}).get("status", "open") == "open"]
    open_decisions = [
        {
            "id": t.id,
            "matter": t.matter,
            "title": t.title,
            "deadline": t.deadline.isoformat() if t.deadline else None,
        }
        for t in open_tasks
        if t.kind == "decision"
    ]
    matters = [
        {
            "key": m.key,
            "name": m.name,
            "stage": m.stage,
            "as_of": m.as_of.isoformat(),
            "headline": m.headline,
            "next_action": m.next_action,
        }
        for _, m in sorted(w.matters.items(), key=lambda kv: kv[0])
    ]
    profile_data: dict[str, Any] = {}
    if w.profile is not None:
        p = w.profile
        ledger_balance = led.latest_bank_balance() if led is not None else None
        cash_savings = resolve_cash_savings(
            plan_cash_yuan=p.savings.cash_yuan.value,
            plan_cash_as_of=p.savings.cash_yuan.as_of,
            plan_cash_confirmed=p.savings.cash_yuan.confirmed,
            ledger_balance=ledger_balance,
            prefer_ledger=True,
        )
        profile_data = {
            "as_of": p.as_of.isoformat(),
            "monthly_net_income_yuan": p.income.monthly_net_yuan.value,
            "living_narrow_monthly_yuan": p.living.narrow_monthly_yuan.value,
            "living_full_monthly_yuan": p.living.full_monthly_yuan.value,
            "cash_save_monthly_yuan": p.living.cash_save_monthly_yuan.value,
            "cash_savings_yuan": cash_savings.yuan,
            "cash_savings_confirmed": cash_savings.confirmed,
            "cash_savings_source": cash_savings.source,
            "cash_savings_source_label": cash_savings.source_label,
            "cash_savings_as_of": cash_savings.as_of,
            "plan_cash_savings_yuan": p.savings.cash_yuan.value,
            "cash_cap_yuan": p.savings.cap_yuan.value if p.savings.cap_yuan else None,
            "housing_fund_balance_yuan": p.housing_fund.balance_yuan.value,
            "housing_fund_monthly_yuan": p.housing_fund.monthly_deposit_yuan.value,
        }

    policy_data: dict[str, Any] = {}
    if w.auto_policy is not None:
        ap = w.auto_policy
        policy_data["auto"] = {
            "as_of": ap.as_of.isoformat(),
            "loan_fee_rate": ap.auto_loan.fee_rate,
            "insurance_rate_of_price": ap.insurance_first_year.rate_of_price,
            "registration_fee_yuan": ap.registration_fee_yuan,
            "scrappage_subsidy_cap_yuan": ap.scrappage_subsidy.cap_yuan,
            "trade_in_subsidy_cap_yuan": ap.trade_in_subsidy.cap_yuan,
        }
    if w.housing_policy is not None:
        hp = w.housing_policy
        policy_data["housing"] = {
            "as_of": hp.as_of.isoformat(),
            "fund_rate": hp.housing_fund_loan.annual_rate,
            "commercial_rate": hp.commercial_loan.annual_rate,
            "min_down_ratio": hp.first_home.min_down_ratio,
            "deed_tax_rate": hp.first_home.deed_tax_rate,
            "fund_direct_new_home": hp.housing_fund_loan.direct_down_payment_new_home,
        }

    payload = {
        "as_of": max((m.as_of.isoformat() for m in w.matters.values()), default=None),
        "profile": profile_data,
        "policies": policy_data,
        "matters": matters,
        "open_task_count": len(open_tasks),
        "open_decisions": open_decisions[:12],
    }

    lines = ["## 编译态个人事实基线（唯一权威源摘要）"]
    if profile_data:
        lines.append(
            f"- 个人财务（口径日 {profile_data['as_of']}）：月到手 {profile_data['monthly_net_income_yuan']} 元｜"
            f"全口径月支出 {profile_data['living_full_monthly_yuan']} 元｜窄口径 {profile_data['living_narrow_monthly_yuan']} 元｜"
            f"月结余 {profile_data['cash_save_monthly_yuan']} 元"
        )
        cap_txt = f"｜策略现金上限 {profile_data['cash_cap_yuan']} 元" if profile_data["cash_cap_yuan"] is not None else ""
        if profile_data["cash_savings_source"] == "ledger" and profile_data["cash_savings_as_of"]:
            cash_meta = f"{profile_data['cash_savings_source_label']}，截至 {profile_data['cash_savings_as_of']}"
        else:
            cash_meta = "已确认" if profile_data["cash_savings_confirmed"] else "待确认"
        lines.append(
            f"- 资产与公积金：当前现金 {profile_data['cash_savings_yuan']} 元（{cash_meta}）"
            f"{cap_txt}｜公积金余额 {profile_data['housing_fund_balance_yuan']} 元（月缴 {profile_data['housing_fund_monthly_yuan']} 元）"
        )
    if policy_data.get("auto"):
        a = policy_data["auto"]
        lines.append(
            f"- 购车政策（{a['as_of']}）：标准车贷费率 {a['loan_fee_rate']}｜首年保险比 {a['insurance_rate_of_price']}｜"
            f"上牌 {a['registration_fee_yuan']} 元｜报废/置换补贴上限 {a['scrappage_subsidy_cap_yuan']}/{a['trade_in_subsidy_cap_yuan']} 元"
        )
    if policy_data.get("housing"):
        h = policy_data["housing"]
        lines.append(
            f"- 购房政策（{h['as_of']}）：公积金利率 {h['fund_rate']}｜商贷利率 {h['commercial_rate']}｜"
            f"首套最低首付比 {h['min_down_ratio']}｜契税 {h['deed_tax_rate']}"
        )
    lines.append("### 事项进展")
    for m in matters:
        lines.append(f"- [{m['name']}]（{m['stage']}，{m['as_of']}）：{m['headline']}；下一步：{m['next_action']}")
    if open_decisions:
        lines.append(f"### 待拍板决策（共 {len(open_decisions)} 项）")
        for d in open_decisions[:8]:
            dl = f"（截止 {d['deadline']}）" if d["deadline"] else ""
            lines.append(f"- [{d['matter']}] {d['title']}{dl}")
    md = "\n".join(lines)
    return payload, md


def _build_ledger_rolling_overview(led: Ledger | None) -> tuple[dict[str, Any], str]:
    if led is None:
        payload = {"connected": False, "message": "账本尚未接入"}
        return payload, "账本尚未接入。"
    months = led.months()
    totals = led.totals()
    spend = float(totals["spend"])
    income = float(totals["income"])
    aligned = led.aligned_monthly_flow(limit=12, drop_incomplete_tail=False, trim_before_first_salary=False)
    monthly = [
        {
            "month": r["k"],
            "income_yuan": round_fen(r["income"]),
            "expense_yuan": round_fen(r["expense"]),
            "net_yuan": round_fen(r["income"] - r["expense"]),
            "savings_rate": savings_rate(float(r["income"]), float(r["expense"])),
            "tx_count": int(r["n"]),
        }
        for r in aligned[-12:]
    ]
    by_cat = [
        {"category": r["k"] or "未分类", "count": int(r["n"]), "amount_yuan": round_fen(r["amt"])}
        for r in led.by("category")[:12]
    ]
    by_plat = [
        {"platform": r["k"] or "unknown", "count": int(r["n"]), "amount_yuan": round_fen(r["amt"])}
        for r in led.by("platform")
    ]
    info = led.imports_info()
    last_recon = info.get("last_recon")
    payload = {
        "connected": True,
        "from_month": months[0] if months else None,
        "to_month": months[-1] if months else None,
        "pending_count": led.pending_count(),
        "totals": {
            "income_yuan": round_fen(income),
            "expense_yuan": round_fen(spend),
            "net_yuan": round_fen(income - spend),
            "savings_rate": savings_rate(income, spend),
        },
        "monthly_recent": monthly,
        "top_categories": by_cat,
        "by_platform": by_plat,
        "last_recon": {
            "ts": last_recon["ts"],
            "ok": bool(last_recon["ok"]),
            "findings_count": len(last_recon.get("findings") or []),
        }
        if last_recon
        else None,
    }
    md = (
        f"账本区间 {payload['from_month']} ~ {payload['to_month']}："
        f"累计收入 {payload['totals']['income_yuan']} 元，累计支出 {payload['totals']['expense_yuan']} 元，"
        f"净结余 {payload['totals']['net_yuan']} 元，待确认 {payload['pending_count']} 笔。"
    )
    return payload, md


def _build_car_decision_matrix(w: World, store: StateStore, today: date) -> tuple[dict[str, Any], str]:
    if not (w.cars and w.car_rules and w.auto_policy and w.profile):
        return {"available": False, "cars": []}, "暂无买车决策数据。"
    rules = w.car_rules
    dp = rules.display.default_down_payment
    plan = rules.purchase_ladder.scenario.get("plan", "A")
    brands_by_id = w.brand_map()
    order = {s.key: s.order for s in rules.status_definitions}
    items = []
    for c in w.cars:
        selected, _, rec_id = _resolve_car_finance(w, c, brands_by_id, dp, plan, "best", {}, today)
        fin = selected.finance
        wscore = weighted_score(c.scores, rules.axes)
        red_pay = fin.monthly_payment_yuan > rules.red_lines.monthly_payment_yuan
        red_tot = fin.monthly_total_yuan > rules.red_lines.monthly_total_yuan
        items.append(
            {
                "id": c.id,
                "name": c.name,
                "brand_id": c.brand_id,
                "status": c.status,
                "price_yuan": c.price_yuan,
                "weighted_score": wscore,
                "active_option_id": selected.id,
                "recommended_option_id": rec_id,
                "first_payment_yuan": round_fen(fin.first_payment_yuan),
                "net_first_payment_yuan": round_fen(fin.net_first_payment_yuan),
                "monthly_payment_yuan": round_fen(fin.monthly_payment_yuan),
                "monthly_total_yuan": round_fen(fin.monthly_total_yuan),
                "exceeds_red_line": bool(red_pay or red_tot),
            }
        )
    items.sort(key=lambda r: (order.get(r["status"], 99), -r["weighted_score"], r["name"]))
    radar_counts = store.radar_counts()
    payload = {
        "available": True,
        "as_of": rules.as_of.isoformat(),
        "scenario": {"down_payment": dp, "plan": plan, "months": rules.display.months},
        "red_lines": {
            "monthly_payment_yuan": rules.red_lines.monthly_payment_yuan,
            "monthly_total_yuan": rules.red_lines.monthly_total_yuan,
        },
        "radar_counts": {
            "unread": radar_counts["unread"],
            "unread_high": radar_counts["unread_high"],
            "starred": radar_counts["starred"],
        },
        "cars": items,
    }
    top = items[:5]
    md = "买车候选前 5：" + "；".join(
        f"{x['name']}({x['status']}, {x['weighted_score']}分, 首期{x['first_payment_yuan']}元, 月供{x['monthly_payment_yuan']}元)"
        for x in top
    )
    return payload, md


def _build_house_decision_baseline(w: World, store: StateStore, led: Ledger | None, today: date) -> tuple[dict[str, Any], str]:
    if not (w.house and w.profile and w.housing_policy):
        return {"available": False, "scenarios": []}, "暂无房产测算数据。"
    baseline = build_house_baseline(w, led, today, "ledger")
    all_scenarios: list[tuple[Any, bool, bool]] = [(s, False, True) for s in w.house.scenarios]
    for rec in store.list_house_scenarios():
        sc, auto_cost, _ = record_to_scenario(rec)
        all_scenarios.append((sc, True, auto_cost))
    out = []
    for s, is_custom, auto_cost in all_scenarios:
        base = scenario_inputs(
            s,
            baseline.start_date,
            baseline.cash_yuan,
            baseline.monthly_save_yuan,
            baseline.fund_balance_yuan,
            baseline.fund_monthly_yuan,
        )
        inp = resolve_house_inputs(s, base, w.housing_policy, auto_cost_items=auto_cost)
        r = house_calc(inp)
        out.append(
            {
                "id": s.id,
                "name": s.name,
                "recommended": bool(s.recommended),
                "custom": is_custom,
                "price_yuan": s.price_yuan,
                "down_yuan": s.down_yuan,
                "fund_direct": bool(s.fund_direct),
                "cash_needed_yuan": round_fen(r.cash_needed_yuan),
                "monthly_payment_yuan": round_fen(r.monthly_payment_yuan),
                "months_to_ready": r.months_to_ready,
                "ready_month": r.ready_month,
            }
        )
    payload = {
        "available": True,
        "as_of": w.house.as_of.isoformat(),
        "baseline": {
            "basis": baseline.basis,
            "start_date": baseline.start_date.isoformat(),
            "cash_yuan": round_fen(baseline.cash_yuan),
            "monthly_save_yuan": round_fen(baseline.monthly_save_yuan),
            "fund_balance_yuan": round_fen(baseline.fund_balance_yuan),
            "fund_monthly_yuan": round_fen(baseline.fund_monthly_yuan),
        },
        "scenarios": out,
    }
    md = "购房方案：" + "；".join(
        f"{x['name']}(现金需{x['cash_needed_yuan']}元, 月供{x['monthly_payment_yuan']}元, 最早{x['ready_month']})"
        for x in out[:5]
    )
    return payload, md


def _build_car_house_linkage_summary(w: World, store: StateStore, led: Ledger | None, today: date) -> tuple[dict[str, Any], str]:
    if not (w.cars and w.car_rules and w.auto_policy and w.profile and w.house and w.housing_policy):
        return {"available": False, "rows": []}, "暂无车房联动数据。"
    sc = w.scenario(None)
    if sc is None:
        return {"available": False, "rows": []}, "缺少默认购房方案。"
    dp = w.car_rules.display.default_down_payment
    plan = w.car_rules.purchase_ladder.scenario.get("plan", "A")
    baseline_meta = build_house_baseline(w, led, today, "ledger")
    base_raw = scenario_inputs(
        sc,
        baseline_meta.start_date,
        baseline_meta.cash_yuan,
        baseline_meta.monthly_save_yuan,
        baseline_meta.fund_balance_yuan,
        baseline_meta.fund_monthly_yuan,
    )
    base = resolve_house_inputs(sc, base_raw, w.housing_policy, auto_cost_items=True)
    brands_by_id = w.brand_map()
    pairs = [
        (c, _resolve_car_finance(w, c, brands_by_id, dp, plan, "best", {}, today)[0].finance)
        for c in w.cars
    ]
    base_res, rows = car_house_plan(pairs, base)
    items = [
        {
            "car_id": r.car.id,
            "car_name": r.car.name,
            "status": r.car.status,
            "first_payment_yuan": round_fen(r.finance.first_payment_yuan),
            "monthly_total_yuan": round_fen(r.finance.monthly_total_yuan),
            "ready_month": r.result.ready_month,
            "months_to_ready": r.result.months_to_ready,
            "delay_months": delay_months(base_res, r.result),
        }
        for r in rows
    ]
    payload = {
        "available": True,
        "scenario_id": sc.id,
        "scenario_name": sc.name,
        "basis": baseline_meta.basis,
        "down_payment": dp,
        "plan": plan,
        "baseline": {"months_to_ready": base_res.months_to_ready, "ready_month": base_res.ready_month},
        "rows": items,
    }
    md = (
        f"车房联动（基准方案 {sc.name}，不买车最早 {base_res.ready_month}）："
        + "；".join(f"{x['car_name']}推迟{x['delay_months']}月({x['ready_month']})" for x in items[:5])
    )
    return payload, md


class SnapshotManager:
    """管理 5 个 L2 确定性物化快照：带 Singleflight 防击穿与精确 Epoch 失效。"""

    def __init__(
        self,
        *,
        cache: CacheStore,
        epoch_bus: EpochBus,
        singleflight: Singleflight | None = None,
    ) -> None:
        self.cache = cache
        self.epoch_bus = epoch_bus
        self.sf = singleflight or Singleflight()

    def get(
        self,
        view_name: str,
        *,
        world: World,
        store: StateStore,
        ledger: Ledger | None,
        today: date,
        force_probe: bool = False,
    ) -> tuple[dict[str, Any], str]:
        """返回 (snapshot_record, cache_outcome['l2_hit' | 'miss'])。"""
        spec = SNAPSHOT_SPECS.get(view_name)
        if spec is None:
            raise KeyError(f"未知快照视图：{view_name}")

        t0 = time.perf_counter()
        epoch_digest, epoch_detail = self.epoch_bus.digest(spec.epoch_deps, force_probe=force_probe)
        # 含 today 日期键：保证同一天内严格命中，跨天自动刷新时效计算
        cache_key = f"snap:{spec.domain}:{spec.view_name}:{today.isoformat()}:{epoch_digest}"

        cached = self.cache.get_snapshot(cache_key)
        if cached is not None:
            self.cache.record_metric(
                "L2_SNAP",
                hit=True,
                saved_tokens_est=cached.get("token_est", 0),
                saved_latency_ms=max(1, int((time.perf_counter() - t0) * 1000)),
            )
            return cached, "l2_hit"

        def _compute() -> dict[str, Any]:
            again = self.cache.get_snapshot(cache_key)
            if again is not None:
                return again
            if view_name == "facts_brief":
                payload, md = _build_facts_brief(world, store, ledger, today)
            elif view_name == "ledger_rolling_overview":
                payload, md = _build_ledger_rolling_overview(ledger)
            elif view_name == "car_decision_matrix":
                payload, md = _build_car_decision_matrix(world, store, today)
            elif view_name == "house_decision_baseline":
                payload, md = _build_house_decision_baseline(world, store, ledger, today)
            elif view_name == "car_house_linkage_summary":
                payload, md = _build_car_house_linkage_summary(world, store, ledger, today)
            else:
                raise KeyError(view_name)
            tok = _estimate_tokens(md or json.dumps(payload, ensure_ascii=False))
            return self.cache.put_snapshot(
                cache_key=cache_key,
                domain=spec.domain,
                view_name=spec.view_name,
                epoch_digest=epoch_digest,
                epoch_detail=epoch_detail,
                payload=payload,
                payload_md=md,
                token_est=tok,
                ttl_seconds=spec.ttl_seconds,
            )

        rec, shared = self.sf.do(cache_key, _compute)
        self.cache.record_metric("L2_SNAP", hit=shared, miss=not shared)
        return rec, ("l2_hit" if shared else "miss")

    def warm_all(
        self,
        *,
        world_provider: Callable[[], World],
        store: StateStore,
        ledger_provider: Callable[[], Ledger | None],
        today: date,
    ) -> dict[str, str]:
        w = world_provider()
        led = ledger_provider()
        outcomes: dict[str, str] = {}
        for name in SNAPSHOT_SPECS:
            try:
                _, outcome = self.get(name, world=w, store=store, ledger=led, today=today)
                outcomes[name] = outcome
            except Exception as exc:
                outcomes[name] = f"error:{exc}"
        return outcomes
