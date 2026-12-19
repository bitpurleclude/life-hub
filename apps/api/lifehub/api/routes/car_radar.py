# -*- coding: utf-8 -*-
"""选车情报雷达接口：查询情报与影响测算、动态调整巡检周期、手动触发巡检、标记状态与外部推送入库。"""
from __future__ import annotations

import urllib.parse
import uuid
from datetime import date, datetime, time
from typing import Any

from fastapi import APIRouter, Depends

from lifehub.api import deps
from lifehub.api.common import ApiError, q
from lifehub.api.schemas import (
    CarRadarConfigOut,
    CarRadarConfigUpdate,
    CarRadarCountsOut,
    CarRadarImpactOut,
    CarRadarIngestIn,
    CarRadarIngestOut,
    CarRadarItemOut,
    CarRadarItemPatch,
    CarRadarOut,
    CarRadarPatchOut,
    CarRadarQuery,
    CarRadarRunOut,
    CarRadarRunRequest,
    CarRadarRunTriggerOut,
    CarRadarSourceOut,
    CarRadarStatusOut,
)
from lifehub.core.radar import (
    CATEGORY_LABELS,
    SHANGHAI_TZ,
    build_adopt_prompt,
    compute_next_run,
    estimate_item_impact,
)
from lifehub.radar import CarRadarRunner, CarRadarScheduler, RadarError, normalize_radar_items
from lifehub.settings import Settings
from lifehub.sources import CarRadarDefaults, World
from lifehub.state import StateStore

router = APIRouter(prefix="/car/radar", tags=["car-radar"])


def _mask_webhook(url: str) -> str:
    u = (url or "").strip()
    if not u:
        return ""
    parsed = urllib.parse.urlsplit(u)
    host = parsed.netloc
    tail = u[-6:] if len(u) > 12 else "***"
    return f"{parsed.scheme}://{host}/...{tail}" if host else "***"


def _present_config(cfg: dict[str, Any], world: World, settings: Settings) -> CarRadarConfigOut:
    defaults = world.car_radar_config or CarRadarDefaults()
    eff_webhook = str(cfg.get("webhook_url") or "").strip() or (settings.radar_webhook_url or "")
    return CarRadarConfigOut(
        enabled=bool(cfg.get("enabled", True)),
        routine_interval_days=int(cfg.get("routine_interval_days") or defaults.routine_interval_days),
        routine_run_time=str(cfg.get("routine_run_time") or defaults.routine_run_time),
        monthly_enabled=bool(cfg.get("monthly_enabled", True)),
        monthly_day=int(cfg.get("monthly_day") or defaults.monthly_day),
        monthly_run_time=str(cfg.get("monthly_run_time") or defaults.monthly_run_time),
        custom_focus=str(cfg.get("custom_focus") or ""),
        webhook_configured=bool(eff_webhook),
        webhook_url_masked=_mask_webhook(eff_webhook),
        region=defaults.region,
        price_min_yuan=defaults.price_min_yuan,
        price_max_yuan=defaults.price_max_yuan,
        target_profile=defaults.target_profile,
        updated_at=cfg.get("updated_at"),
    )


def _present_run(row: dict[str, Any]) -> CarRadarRunOut:
    return CarRadarRunOut(
        id=str(row["id"]),
        mode="monthly" if row.get("mode") == "monthly" else "routine",
        trigger=str(row.get("trigger") or "manual"),
        status=row.get("status") if row.get("status") in {"running", "completed", "failed"} else "completed",
        model=str(row.get("model") or ""),
        started_at=str(row["started_at"]),
        finished_at=row.get("finished_at"),
        fetched_count=int(row.get("fetched_count") or 0),
        inserted_count=int(row.get("inserted_count") or 0),
        deduped_count=int(row.get("deduped_count") or 0),
        prompt_tokens=int(row.get("prompt_tokens") or 0),
        completion_tokens=int(row.get("completion_tokens") or 0),
        summary=str(row.get("summary") or ""),
        error=str(row.get("error") or ""),
    )


def _present_item(
    row: dict[str, Any],
    *,
    world: World,
    down_payment: float,
    plan: str,
) -> CarRadarItemOut:
    cars_by_id = {c.id: c for c in world.cars}
    brands_by_id = world.brand_map()
    car = cars_by_id.get(row["car_id"]) if row.get("car_id") else None
    brand = brands_by_id.get(row["brand_id"]) if row.get("brand_id") else (
        brands_by_id.get(car.brand_id) if (car and car.brand_id) else None
    )
    patch_raw = row.get("patch") if isinstance(row.get("patch"), dict) else {}
    patch_out = CarRadarPatchOut(
        new_price_yuan=patch_raw.get("new_price_yuan"),
        guide_price_yuan=patch_raw.get("guide_price_yuan"),
        cash_discount_yuan=patch_raw.get("cash_discount_yuan"),
        trade_in_bonus_yuan=patch_raw.get("trade_in_bonus_yuan"),
        adas_voucher_yuan=patch_raw.get("adas_voucher_yuan"),
        zero_interest_months=patch_raw.get("zero_interest_months"),
        zero_interest_cap_yuan=patch_raw.get("zero_interest_cap_yuan"),
        promo_fee_rate=patch_raw.get("promo_fee_rate"),
        min_down_payment_yuan=patch_raw.get("min_down_payment_yuan"),
        valid_until=patch_raw.get("valid_until"),
        model_monthly_sales=patch_raw.get("model_monthly_sales"),
        brand_monthly_sales=patch_raw.get("brand_monthly_sales"),
        sales_month=patch_raw.get("sales_month"),
        suggested_status=patch_raw.get("suggested_status"),
        powertrain_kind=patch_raw.get("powertrain_kind"),
        adas_desc=patch_raw.get("adas_desc"),
        launch_window=patch_raw.get("launch_window"),
    )

    impact_out: CarRadarImpactOut | None = None
    if world.auto_policy and world.car_rules and world.profile:
        est = estimate_item_impact(
            category=str(row["category"]),
            patch=patch_raw,
            car=car,
            brand=brand,
            policy=world.auto_policy,
            rules=world.car_rules,
            income_monthly_yuan=world.profile.income.monthly_net_yuan.value,
            down_payment=down_payment,
            plan=plan,
        )
        if est is not None:
            impact_out = CarRadarImpactOut(
                simulated_price_yuan=est.simulated_price_yuan,
                simulated_interest_free=est.simulated_interest_free,
                before_first_payment_yuan=est.before_first_payment_yuan,
                after_first_payment_yuan=est.after_first_payment_yuan,
                delta_first_payment_yuan=est.delta_first_payment_yuan,
                before_monthly_payment_yuan=est.before_monthly_payment_yuan,
                after_monthly_payment_yuan=est.after_monthly_payment_yuan,
                delta_monthly_payment_yuan=est.delta_monthly_payment_yuan,
                before_monthly_total_yuan=est.before_monthly_total_yuan,
                after_monthly_total_yuan=est.after_monthly_total_yuan,
                delta_monthly_total_yuan=est.delta_monthly_total_yuan,
                red_line_change=est.red_line_change,
                summary=est.summary,
            )

    sources_out = []
    for s in row.get("sources") or []:
        if isinstance(s, dict) and s.get("url"):
            sources_out.append(
                CarRadarSourceOut(
                    title=str(s.get("title") or "来源链接"),
                    url=str(s["url"]),
                    tier=s.get("tier") if s.get("tier") in {"official", "authority", "media", "community"} else "media",
                    published_at=s.get("publishedAt") or s.get("published_at"),
                )
            )

    cat = str(row["category"])
    return CarRadarItemOut(
        id=str(row["id"]),
        run_id=row.get("run_id"),
        mode="monthly" if row.get("mode") == "monthly" else "routine",
        category=cat,  # type: ignore[arg-type]
        category_label=CATEGORY_LABELS.get(cat, cat),
        impact=row["impact"],  # type: ignore[arg-type]
        confidence=row["confidence"],  # type: ignore[arg-type]
        car_id=row.get("car_id"),
        car_name=car.name if car else None,
        brand_id=row.get("brand_id"),
        brand_name=brand.name if brand else None,
        entity_name=str(row.get("entity_name") or (car.name if car else (brand.name if brand else ""))),
        title=str(row["title"]),
        summary=str(row["summary"]),
        action_hint=str(row.get("action_hint") or ""),
        patch=patch_out,
        sources=sources_out,
        published_at=row.get("published_at"),
        discovered_at=str(row["discovered_at"]),
        status=row["status"],  # type: ignore[arg-type]
        user_note=str(row.get("user_note") or ""),
        updated_at=str(row["updated_at"]),
        impact_estimate=impact_out,
        adopt_prompt=build_adopt_prompt(row, car_name=car.name if car else None, brand_name=brand.name if brand else None),
    )


def _now_for_schedule(settings: Settings, today: date) -> datetime:
    if settings.fixed_today is not None:
        return datetime.combine(today, time(10, 0), tzinfo=SHANGHAI_TZ)
    return datetime.now(SHANGHAI_TZ)


@router.get("", response_model=CarRadarOut, summary="选车情报雷达：最新车市情报、实时影响测算、巡检记录与可调调度配置")
def get_radar(
    query: q(CarRadarQuery),
    w: World = Depends(deps.world),
    store: StateStore = Depends(deps.state),
    runner: CarRadarRunner = Depends(deps.radar_runner),
    settings: Settings = Depends(deps.settings),
    today: date = Depends(deps.today),
):
    deps.need(w, "car_rules", "auto_policy", "profile", matter="car")
    cfg = runner.effective_config(w)
    last_r = store.latest_radar_run(mode="routine", status="completed")
    last_m = store.latest_radar_run(mode="monthly", status="completed")
    sched = compute_next_run(
        enabled=bool(cfg["enabled"]),
        routine_interval_days=int(cfg["routine_interval_days"]),
        routine_run_time=str(cfg["routine_run_time"]),
        monthly_enabled=bool(cfg["monthly_enabled"]),
        monthly_day=int(cfg["monthly_day"]),
        monthly_run_time=str(cfg["monthly_run_time"]),
        last_routine_at=last_r["started_at"] if last_r else None,
        last_monthly_at=last_m["started_at"] if last_m else None,
        now=_now_for_schedule(settings, today),
    )
    status_out = CarRadarStatusOut(
        api_configured=runner.api_configured,
        scheduler_active=(not settings.demo and settings.radar_scheduler_enabled and runner.api_configured),
        is_running=runner.is_running,
        active_run_id=runner.active_run_id,
        active_mode=runner.active_mode,
        model_routine=settings.deepseek_model_routine,
        model_monthly=settings.deepseek_model_monthly,
        next_routine_at=sched.next_routine_at,
        next_monthly_at=sched.next_monthly_at,
    )
    counts_raw = store.radar_counts()
    counts_out = CarRadarCountsOut(
        total=counts_raw["total"],
        unread=counts_raw["unread"],
        unread_high=counts_raw["unread_high"],
        starred=counts_raw["starred"],
        adopted=counts_raw["adopted"],
        by_category=counts_raw["by_category"],
        by_car_active=counts_raw["by_car_active"],
    )
    runs = [_present_run(r) for r in store.list_radar_runs(limit=20)]
    items_raw = store.list_radar_items(
        category=query.category,
        impact=query.impact,
        status=query.status,
        car_id=query.car_id,
        brand_id=query.brand_id,
        limit=query.limit,
    )
    items = [_present_item(r, world=w, down_payment=query.down_payment, plan=query.plan) for r in items_raw]
    return CarRadarOut(
        status=status_out,
        config=_present_config(cfg, w, settings),
        counts=counts_out,
        runs=runs,
        items=items,
    )


@router.put("/config", response_model=CarRadarConfigOut, summary="动态调整选车情报雷达的常规巡检周期、每月大更新日期与临时关注词")
def update_radar_config(
    body: CarRadarConfigUpdate,
    w: World = Depends(deps.world),
    store: StateStore = Depends(deps.state),
    runner: CarRadarRunner = Depends(deps.radar_runner),
    scheduler: CarRadarScheduler = Depends(deps.radar_scheduler),
    settings: Settings = Depends(deps.settings),
):
    cur = runner.effective_config(w)
    saved = store.save_radar_config(
        enabled=cur["enabled"] if body.enabled is None else body.enabled,
        routine_interval_days=(
            cur["routine_interval_days"] if body.routine_interval_days is None else body.routine_interval_days
        ),
        routine_run_time=cur["routine_run_time"] if body.routine_run_time is None else body.routine_run_time,
        monthly_enabled=cur["monthly_enabled"] if body.monthly_enabled is None else body.monthly_enabled,
        monthly_day=cur["monthly_day"] if body.monthly_day is None else body.monthly_day,
        monthly_run_time=cur["monthly_run_time"] if body.monthly_run_time is None else body.monthly_run_time,
        custom_focus=cur.get("custom_focus", "") if body.custom_focus is None else body.custom_focus,
        webhook_url=cur.get("webhook_url", "") if body.webhook_url is None else body.webhook_url,
    )
    scheduler.wake()
    return _present_config(saved, w, settings)


@router.post("/run", response_model=CarRadarRunTriggerOut, summary="手动触发一次常规巡检或每月大更新（后台异步执行）")
def trigger_radar_run(
    body: CarRadarRunRequest,
    w: World = Depends(deps.world),
    runner: CarRadarRunner = Depends(deps.radar_runner),
    settings: Settings = Depends(deps.settings),
):
    deps.need(w, "car_rules", "auto_policy", "profile", matter="car")
    if settings.demo:
        raise ApiError(400, "demo_mode_readonly", "演示模式使用编造情报样本，暂不发起真实联网检索；请在真实模式配置 LIFEHUB_DEEPSEEK_API_KEY 后使用")
    try:
        rec = runner.start_background(w, mode=body.mode, trigger="manual")
    except RadarError as exc:
        code = "radar_already_running" if runner.is_running else "radar_unavailable"
        status = 409 if runner.is_running else 503
        raise ApiError(status, code, str(exc)) from exc
    label = "每月大更新（深度思考搜索）" if body.mode == "monthly" else "常规巡检（联网快扫）"
    return CarRadarRunTriggerOut(
        run=_present_run(rec),
        accepted=True,
        message=f"已启动{label}，结果将自动入库并刷新列表",
    )


@router.patch("/items/{item_id}", response_model=CarRadarItemOut, summary="更新单条雷达情报的状态（已读/星标/已采纳/忽略）与个人备注")
def patch_radar_item(
    item_id: str,
    body: CarRadarItemPatch,
    w: World = Depends(deps.world),
    store: StateStore = Depends(deps.state),
):
    deps.need(w, "car_rules", "auto_policy", "profile", matter="car")
    updated = store.patch_radar_item(item_id, status=body.status, user_note=body.user_note)
    if updated is None:
        raise ApiError(404, "not_found", f"情报条目 {item_id} 不存在")
    return _present_item(updated, world=w, down_payment=w.car_rules.display.default_down_payment, plan="A")


@router.post("/ingest", response_model=CarRadarIngestOut, summary="标准化情报入库接口（供本地 AI 会话或外部脚本推送结构化车市情报）")
def ingest_radar_items(
    body: CarRadarIngestIn,
    w: World = Depends(deps.world),
    store: StateStore = Depends(deps.state),
):
    deps.need(w, "car_rules", "auto_policy", matter="car")
    now_iso = datetime.now(SHANGHAI_TZ).isoformat(timespec="seconds")
    run_id = f"ingest-{datetime.now(SHANGHAI_TZ).strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6]}"
    store.create_radar_run(
        run_id=run_id,
        mode=body.mode,
        trigger="ingest",
        model=body.model,
        started_at=now_iso,
    )
    raw_dicts = [item.model_dump(by_alias=False) for item in body.items]
    normalized = normalize_radar_items(raw_dicts, world=w, mode=body.mode, run_id=run_id, discovered_at=now_iso)
    inserted, deduped, inserted_ids = store.upsert_radar_items(normalized, run_id=run_id, discovered_at=now_iso)
    store.finish_radar_run(
        run_id,
        status="completed",
        finished_at=now_iso,
        fetched_count=len(normalized),
        inserted_count=inserted,
        deduped_count=deduped,
        summary=body.summary or f"外部推送入库 {inserted} 条（去重 {deduped} 条）",
    )
    return CarRadarIngestOut(
        run_id=run_id,
        fetched_count=len(normalized),
        inserted_count=inserted,
        deduped_count=deduped,
        inserted_ids=inserted_ids,
    )
