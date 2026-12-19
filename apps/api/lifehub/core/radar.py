# -*- coding: utf-8 -*-
"""选车情报雷达纯逻辑内核：去重指纹、调度推算、隐私脱敏上下文、财务与红线影响测算。

所有公式均复用 core/finance.py，不直接访问网络或数据库。
"""
from __future__ import annotations

import calendar
import hashlib
import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any

from lifehub.core.finance import car_finance, check_red_lines, round_yuan
from lifehub.infra.time import SHANGHAI_TZ
from lifehub.sources import AutoPolicy, Car, CarBrand, CarRadarDefaults, CarRules, World

RADAR_CATEGORIES = ("new_model", "finance", "promo", "policy", "sales", "risk", "revival")
RADAR_IMPACTS = ("high", "medium", "low")
RADAR_CONFIDENCES = ("high", "medium", "low")
RADAR_STATUSES = ("unread", "read", "starred", "adopted", "dismissed")

CATEGORY_LABELS: dict[str, str] = {
    "new_model": "新车/新变种",
    "finance": "金融政策",
    "promo": "价格/优惠",
    "policy": "国补/地方政策",
    "sales": "销量/红线",
    "risk": "OTA/避坑",
    "revival": "出局复活",
}


@dataclass(frozen=True)
class RadarImpactEstimate:
    """根据情报里的价格/免息/销量补丁，用本地计算内核测算对购车账面的影响。"""

    simulated_price_yuan: int | None
    simulated_interest_free: bool | None
    before_first_payment_yuan: int | None
    after_first_payment_yuan: int | None
    delta_first_payment_yuan: int | None
    before_monthly_payment_yuan: float | None
    after_monthly_payment_yuan: float | None
    delta_monthly_payment_yuan: float | None
    before_monthly_total_yuan: float | None
    after_monthly_total_yuan: float | None
    delta_monthly_total_yuan: float | None
    red_line_change: str | None     # improved | worsened | unchanged | over_limit | within_limit
    summary: str


@dataclass(frozen=True)
class NextSchedule:
    next_routine_at: str | None
    next_monthly_at: str | None
    routine_due: bool
    monthly_due: bool


def _norm_text(text: str) -> str:
    return re.sub(r"[\s\-_/·•,，。.:：;；!！?？()（）\[\]【】\"'“”‘’]+", "", (text or "").lower())


def compute_fingerprint(
    *,
    category: str,
    car_id: str | None,
    brand_id: str | None,
    title: str,
    primary_url: str | None = None,
    published_at: str | None = None,
) -> str:
    """生成稳定去重指纹，避免多次定时巡检重复入库同一条情报。"""
    entity = (car_id or brand_id or "").strip().lower()
    norm_title = _norm_text(title)[:48]
    url_part = (primary_url or "").strip().lower().split("#")[0].rstrip("/")
    # 同实体 + 同类别 + 高度相似标题，或者同一信源 URL + 同类别，都会命中同一指纹策略；
    # 这里以 (category, entity, norm_title) 为主锚，标题为空时退回 URL
    key = f"{category.strip().lower()}|{entity}|{norm_title or url_part}"
    if not norm_title and published_at:
        key = f"{key}|{published_at}"
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:24]


def parse_hhmm(value: str, fallback: tuple[int, int] = (8, 30)) -> tuple[int, int]:
    m = re.match(r"^(\d{1,2}):(\d{2})$", (value or "").strip())
    if not m:
        return fallback
    hh, mm = int(m.group(1)), int(m.group(2))
    if 0 <= hh <= 23 and 0 <= mm <= 59:
        return hh, mm
    return fallback


def _to_shanghai(dt_or_iso: datetime | str | None) -> datetime | None:
    if dt_or_iso is None:
        return None
    if isinstance(dt_or_iso, str):
        raw = dt_or_iso.strip()
        if not raw:
            return None
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        dt = dt_or_iso
    if dt.tzinfo is None:
        return dt.replace(tzinfo=SHANGHAI_TZ)
    return dt.astimezone(SHANGHAI_TZ)


def _month_run_dt(year: int, month: int, day: int, hh: int, mm: int) -> datetime:
    max_day = calendar.monthrange(year, month)[1]
    actual_day = min(max(1, day), max_day)
    return datetime(year, month, actual_day, hh, mm, tzinfo=SHANGHAI_TZ)


def compute_next_run(
    *,
    enabled: bool,
    routine_interval_days: int,
    routine_run_time: str,
    monthly_enabled: bool,
    monthly_day: int,
    monthly_run_time: str,
    last_routine_at: str | None,
    last_monthly_at: str | None,
    now: datetime | None = None,
) -> NextSchedule:
    """推算下一次常规巡检与每月大更新的精确时间（Asia/Shanghai），并判断当前是否到期。"""
    now_dt = _to_shanghai(now) or datetime.now(SHANGHAI_TZ)
    interval = max(1, min(30, int(routine_interval_days)))
    r_hh, r_mm = parse_hhmm(routine_run_time, (8, 30))
    m_hh, m_mm = parse_hhmm(monthly_run_time, (9, 0))

    # 1. 常规巡检
    next_routine: datetime | None = None
    routine_due = False
    if enabled:
        last_r = _to_shanghai(last_routine_at)
        if last_r is None:
            today_slot = datetime.combine(now_dt.date(), time(r_hh, r_mm), tzinfo=SHANGHAI_TZ)
            if today_slot <= now_dt <= today_slot + timedelta(minutes=30):
                routine_due = True
                next_routine = today_slot
            elif today_slot > now_dt:
                next_routine = today_slot
            else:
                next_routine = today_slot + timedelta(days=1)
        else:
            target_date = last_r.date() + timedelta(days=interval)
            candidate = datetime.combine(target_date, time(r_hh, r_mm), tzinfo=SHANGHAI_TZ)
            if candidate <= now_dt:
                routine_due = True
                next_routine = candidate
            else:
                next_routine = candidate

    # 2. 每月大更新
    next_monthly: datetime | None = None
    monthly_due = False
    if monthly_enabled:
        last_m = _to_shanghai(last_monthly_at)
        this_month_slot = _month_run_dt(now_dt.year, now_dt.month, monthly_day, m_hh, m_mm)
        already_ran_this_month = (
            last_m is not None
            and last_m.year == now_dt.year
            and last_m.month == now_dt.month
        )
        if already_ran_this_month:
            ny, nm = (now_dt.year + 1, 1) if now_dt.month == 12 else (now_dt.year, now_dt.month + 1)
            next_monthly = _month_run_dt(ny, nm, monthly_day, m_hh, m_mm)
        elif now_dt >= this_month_slot:
            if last_m is not None or now_dt <= this_month_slot + timedelta(hours=12):
                monthly_due = True
                next_monthly = this_month_slot
            else:
                ny, nm = (now_dt.year + 1, 1) if now_dt.month == 12 else (now_dt.year, now_dt.month + 1)
                next_monthly = _month_run_dt(ny, nm, monthly_day, m_hh, m_mm)
        else:
            next_monthly = this_month_slot

    return NextSchedule(
        next_routine_at=next_routine.isoformat(timespec="seconds") if next_routine else None,
        next_monthly_at=next_monthly.isoformat(timespec="seconds") if next_monthly else None,
        routine_due=routine_due,
        monthly_due=monthly_due,
    )


def _float_or_none(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        n = float(val)
        return n if n >= 0 else None
    except (TypeError, ValueError):
        return None


def _int_or_none(val: Any) -> int | None:
    n = _float_or_none(val)
    return int(round(n)) if n is not None else None


def estimate_item_impact(
    *,
    category: str,
    patch: dict[str, Any],
    car: Car | None,
    brand: CarBrand | None,
    policy: AutoPolicy,
    rules: CarRules,
    income_monthly_yuan: float,
    down_payment: float = 0.3,
    plan: str = "A",
) -> RadarImpactEstimate | None:
    """用本地 finance 内核测算一条情报对首期、月供、月总支出及红线的实际影响。"""
    if not isinstance(patch, dict) or not patch:
        return None

    new_price = _float_or_none(patch.get("new_price_yuan"))
    cash_discount = _float_or_none(patch.get("cash_discount_yuan"))
    zero_months = _int_or_none(patch.get("zero_interest_months"))
    model_sales = _int_or_none(patch.get("model_monthly_sales"))
    brand_sales = _int_or_none(patch.get("brand_monthly_sales"))
    months = rules.display.months
    fallback_upkeep = rules.affordability.fallback_upkeep_monthly_yuan

    # 情况 A：关联了已有候选车，且包含价格/现金优惠/免息变更
    if car is not None and (new_price is not None or (cash_discount is not None and cash_discount > 0) or zero_months is not None):
        before = car_finance(
            price_yuan=car.price_yuan,
            policy=policy,
            income_monthly_yuan=income_monthly_yuan,
            upkeep_monthly_yuan=car.upkeep_monthly_yuan,
            down_payment=down_payment,
            plan=plan,
            interest_free=car.interest_free,
            months=months,
        )
        sim_price = new_price if new_price is not None else max(30000.0, car.price_yuan - (cash_discount or 0.0))
        sim_zero = car.interest_free
        if zero_months is not None:
            sim_zero = zero_months >= months
        after = car_finance(
            price_yuan=sim_price,
            policy=policy,
            income_monthly_yuan=income_monthly_yuan,
            upkeep_monthly_yuan=car.upkeep_monthly_yuan,
            down_payment=down_payment,
            plan=plan,
            interest_free=sim_zero,
            months=months,
        )
        b_over = any(check_red_lines(before, rules.red_lines))
        a_over = any(check_red_lines(after, rules.red_lines))
        if b_over and not a_over:
            rl = "improved"
        elif not b_over and a_over:
            rl = "worsened"
        else:
            rl = "unchanged"

        dfp = round_yuan(after.first_payment_yuan) - round_yuan(before.first_payment_yuan)
        dmp = round(after.monthly_payment_yuan - before.monthly_payment_yuan, 2)
        dmt = round(after.monthly_total_yuan - before.monthly_total_yuan, 2)
        parts: list[str] = [f"模拟裸车价 ¥{sim_price / 10000:.2f}万"]
        if sim_zero != car.interest_free:
            parts.append("切换为60期0息" if sim_zero else "取消全期0息")
        elif zero_months and 0 < zero_months < months:
            parts.append(f"阶段性前{zero_months}期0息（下述按常规全期口径保守估算）")
        if dfp != 0:
            parts.append(f"方案{plan}首期 {'+' if dfp > 0 else '-'}¥{abs(dfp):,}")
        if abs(dmp) >= 1:
            parts.append(f"月供 {'+' if dmp > 0 else '-'}¥{abs(dmp):,.0f}")
        if rl == "improved":
            parts.append("月供/月总支出进入红线内")
        elif rl == "worsened":
            parts.append("触发月供/月总支出红线")
        return RadarImpactEstimate(
            simulated_price_yuan=round_yuan(sim_price),
            simulated_interest_free=sim_zero,
            before_first_payment_yuan=round_yuan(before.first_payment_yuan),
            after_first_payment_yuan=round_yuan(after.first_payment_yuan),
            delta_first_payment_yuan=dfp,
            before_monthly_payment_yuan=round(before.monthly_payment_yuan, 2),
            after_monthly_payment_yuan=round(after.monthly_payment_yuan, 2),
            delta_monthly_payment_yuan=dmp,
            before_monthly_total_yuan=round(before.monthly_total_yuan, 2),
            after_monthly_total_yuan=round(after.monthly_total_yuan, 2),
            delta_monthly_total_yuan=dmt,
            red_line_change=rl,
            summary="；".join(parts),
        )

    # 情况 B：新车 / 新变种带有预估或官宣售价
    if car is None and new_price is not None and new_price >= 30000:
        sim_zero = bool(zero_months is not None and zero_months >= months)
        after = car_finance(
            price_yuan=new_price,
            policy=policy,
            income_monthly_yuan=income_monthly_yuan,
            upkeep_monthly_yuan=fallback_upkeep,
            down_payment=down_payment,
            plan=plan,
            interest_free=sim_zero,
            months=months,
        )
        over_p, over_t = check_red_lines(after, rules.red_lines)
        rl = "over_limit" if (over_p or over_t) else "within_limit"
        summary = (
            f"按 ¥{new_price / 10000:.2f}万 · {int(down_payment * 100)}%首付 · 方案{plan} 估算："
            f"首期约 ¥{after.first_payment_yuan / 10000:.2f}万，月供约 ¥{after.monthly_payment_yuan:,.0f}，"
            f"月总支出约 ¥{after.monthly_total_yuan:,.0f}"
            + ("（超出红线）" if (over_p or over_t) else "（在红线内）")
        )
        return RadarImpactEstimate(
            simulated_price_yuan=round_yuan(new_price),
            simulated_interest_free=sim_zero,
            before_first_payment_yuan=None,
            after_first_payment_yuan=round_yuan(after.first_payment_yuan),
            delta_first_payment_yuan=None,
            before_monthly_payment_yuan=None,
            after_monthly_payment_yuan=round(after.monthly_payment_yuan, 2),
            delta_monthly_payment_yuan=None,
            before_monthly_total_yuan=None,
            after_monthly_total_yuan=round(after.monthly_total_yuan, 2),
            delta_monthly_total_yuan=None,
            red_line_change=rl,
            summary=summary,
        )

    # 情况 C：销量与存续红线对照
    if model_sales is not None or brand_sales is not None:
        tr = rules.tag_rules
        notes: list[str] = []
        rl_change: str | None = None
        if model_sales is not None:
            if model_sales < tr.model_sales_danger:
                notes.append(f"单车月销 {model_sales:,} 台，低于高危红线（{tr.model_sales_danger:,} 台）")
                rl_change = "worsened"
            elif model_sales >= tr.model_sales_safe:
                notes.append(f"单车月销 {model_sales:,} 台，达到安全线（≥{tr.model_sales_safe:,} 台）")
                rl_change = "improved"
            else:
                notes.append(f"单车月销 {model_sales:,} 台，处于观察带（{tr.model_sales_danger:,}~{tr.model_sales_safe:,} 台）")
                rl_change = "unchanged"
            if car and car.model_monthly_sales is not None:
                diff = model_sales - car.model_monthly_sales
                notes.append(f"较库内口径（{car.model_monthly_sales:,} 台）{'+' if diff >= 0 else ''}{diff:,} 台")
        if brand_sales is not None:
            if brand_sales < tr.brand_sales_warn:
                notes.append(f"品牌月销 {brand_sales:,} 台，低于品牌预警线（{tr.brand_sales_warn:,} 台）")
                rl_change = rl_change or "worsened"
            else:
                notes.append(f"品牌月销 {brand_sales:,} 台（高于 {tr.brand_sales_warn:,} 台预警线）")
                if brand and brand.monthly_sales is not None:
                    diff_b = brand_sales - brand.monthly_sales
                    notes.append(f"较库内 {'+' if diff_b >= 0 else ''}{diff_b:,} 台")
        return RadarImpactEstimate(
            simulated_price_yuan=None,
            simulated_interest_free=None,
            before_first_payment_yuan=None,
            after_first_payment_yuan=None,
            delta_first_payment_yuan=None,
            before_monthly_payment_yuan=None,
            after_monthly_payment_yuan=None,
            delta_monthly_payment_yuan=None,
            before_monthly_total_yuan=None,
            after_monthly_total_yuan=None,
            delta_monthly_total_yuan=None,
            red_line_change=rl_change,
            summary="；".join(notes),
        )

    return None


def build_sanitized_context(w: World, *, custom_focus: str = "", today: date | None = None) -> dict[str, Any]:
    """构造严格脱敏的检索上下文：绝不包含个人存款、月收入、公积金等 profile 字段。"""
    cfg = w.car_radar_config or CarRadarDefaults()
    now_date = (today or date.today()).isoformat()

    cars_brief = []
    for c in w.cars:
        fo = c.finance_offer
        cars_brief.append({
            "id": c.id,
            "brand_id": c.brand_id,
            "name": c.name,
            "status": c.status,
            "market_stage": c.market_stage,
            "launch_window": c.launch_window,
            "body_type": c.body_type,
            "seats": c.seats,
            "powertrain_kind": c.powertrain_kind,
            "adas_tier": c.adas_tier,
            "adas_desc": c.adas_desc,
            "price_yuan": c.price_yuan,
            "guide_price_yuan": c.guide_price_yuan,
            "interest_free": c.interest_free,
            "model_monthly_sales": c.model_monthly_sales,
            "sales_month": c.sales_month,
            "finance_valid_until": fo.valid_until.isoformat() if (fo and fo.valid_until) else None,
            "finance_summary": fo.summary if fo else "",
        })

    brands_brief = []
    for b in w.brands:
        fp = b.finance_policy
        brands_brief.append({
            "id": b.id,
            "name": b.name,
            "huawei_relation": b.huawei_relation,
            "monthly_sales": b.monthly_sales,
            "sales_month": b.sales_month,
            "finance_summary": fp.summary if fp else "",
            "zero_interest_months": fp.zero_interest_months if fp else 0,
            "finance_valid_until": fp.valid_until.isoformat() if (fp and fp.valid_until) else None,
        })

    policy_brief: dict[str, Any] = {}
    if w.auto_policy:
        ap = w.auto_policy
        policy_brief = {
            "as_of": ap.as_of.isoformat(),
            "purchase_tax_rate": ap.purchase_tax.rate,
            "purchase_tax_valid_until": ap.purchase_tax.valid_until.isoformat() if ap.purchase_tax.valid_until else None,
            "scrappage_rate": ap.scrappage_subsidy.rate,
            "scrappage_cap_yuan": ap.scrappage_subsidy.cap_yuan,
            "scrappage_deadline": ap.scrappage_subsidy.deadline.isoformat() if ap.scrappage_subsidy.deadline else None,
            "scrappage_region": ap.scrappage_subsidy.region,
            "trade_in_rate": ap.trade_in_subsidy.rate,
            "trade_in_cap_yuan": ap.trade_in_subsidy.cap_yuan,
            "default_loan_fee_rate": ap.auto_loan.fee_rate,
        }

    thresholds: dict[str, Any] = {}
    if w.car_rules:
        tr = w.car_rules.tag_rules
        thresholds = {
            "preferred_powertrain": tr.preferred_powertrain,
            "preferred_seats": tr.preferred_seats,
            "prefer_huawei_adas": tr.prefer_huawei_adas,
            "require_city_nca": tr.require_city_nca,
            "latest_huawei_gen": tr.latest_huawei_gen,
            "brand_sales_warn": tr.brand_sales_warn,
            "model_sales_danger": tr.model_sales_danger,
            "model_sales_safe": tr.model_sales_safe,
            "monthly_payment_red_line_yuan": w.car_rules.red_lines.monthly_payment_yuan,
            "monthly_total_red_line_yuan": w.car_rules.red_lines.monthly_total_yuan,
        }

    return {
        "today": now_date,
        "region": cfg.region,
        "price_range_yuan": [cfg.price_min_yuan, cfg.price_max_yuan],
        "target_profile": cfg.target_profile,
        "focus_topics": list(cfg.focus_topics),
        "watch_keywords": list(cfg.watch_keywords),
        "exclude_keywords": list(cfg.exclude_keywords),
        "trusted_sources": list(cfg.trusted_sources),
        "custom_focus": custom_focus.strip(),
        "policy": policy_brief,
        "thresholds": thresholds,
        "brands": brands_brief,
        "cars": cars_brief,
    }


def build_adopt_prompt(item: dict[str, Any], *, car_name: str | None = None, brand_name: str | None = None) -> str:
    """生成给本地 AI 会话的标准化采纳指令，确保按 life-hub 规矩改 YAML + 更新锚点 + 跑 check。"""
    cat_label = CATEGORY_LABELS.get(str(item.get("category") or ""), str(item.get("category") or ""))
    target_files: list[str] = []
    cat = item.get("category")
    if cat == "policy":
        target_files.append("事实/政策/购车.yaml")
    if item.get("brand_id") and cat in {"finance", "sales"}:
        target_files.append("买车/数据/品牌.yaml")
    if item.get("car_id") or cat in {"new_model", "promo", "finance", "sales", "revival", "risk"}:
        target_files.append("买车/数据/车选.yaml")
    target_files.extend(["买车/锚点.yaml", "买车/日志.yaml"])
    dedup_files = list(dict.fromkeys(target_files))

    lines = [
        f"请帮我将这条【{cat_label}】车市雷达情报核实并合入 life-hub 权威源：",
        f"- 情报标题：{item.get('title', '')}",
    ]
    if car_name or item.get("car_id"):
        lines.append(f"- 关联车型：{car_name or ''} ({item.get('car_id') or ''})".strip())
    if brand_name or item.get("brand_id"):
        lines.append(f"- 关联品牌：{brand_name or ''} ({item.get('brand_id') or ''})".strip())
    if item.get("published_at"):
        lines.append(f"- 情报日期：{item['published_at']}")
    lines.append(f"- 核心摘要：{item.get('summary', '')}")
    if item.get("action_hint"):
        lines.append(f"- 建议动作：{item['action_hint']}")
    patch = item.get("patch") or {}
    if patch:
        lines.append(f"- 结构化字段建议：{patch}")
    sources = item.get("sources") or []
    if sources:
        src_lines = [f"  - {s.get('title') or '信源'}：{s.get('url') or ''}" for s in sources[:4]]
        lines.append("- 参考信源：\n" + "\n".join(src_lines))
    lines.append(f"- 涉及文件：{'、'.join(dedup_files)}")
    lines.append(
        "- 执行要求：先核实价格/免息/动力版本口径是否无水分，再更新对应 YAML 与 `as_of`，"
        "同步校准 `买车/锚点.yaml` 并在 `apps/api` 运行 `python -m lifehub check` 与 `pytest` 通过后再提交。"
    )
    return "\n".join(lines)
