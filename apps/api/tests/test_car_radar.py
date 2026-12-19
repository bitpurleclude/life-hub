# -*- coding: utf-8 -*-
"""选车情报雷达：隐私脱敏、调度推算、财务影响测算、DeepSeek 双模式编排与接口契约测试。"""
from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from lifehub.api.main import API_PREFIX, create_app
from lifehub.core.radar import (
    SHANGHAI_TZ,
    build_sanitized_context,
    compute_fingerprint,
    compute_next_run,
    estimate_item_impact,
)
from lifehub.radar import CarRadarRunner, CarRadarScheduler, LLMCallResult, RadarError, extract_json_object, normalize_radar_items
from lifehub.settings import DEMO_ROOT, Settings
from lifehub.sources import load_world
from lifehub.state import StateStore


def test_sanitized_context_never_contains_personal_profile_numbers():
    """隐私硬隔离：传给外部 AI 的检索上下文绝不包含 profile 里的个人存款、收入、公积金数字。"""
    w = load_world(DEMO_ROOT, demo=True)
    # 写入高辨识度哨兵值，验证 build_sanitized_context 彻底不读取 profile
    w.profile.income.monthly_net_yuan.value = 19876
    w.profile.savings.cash_yuan.value = 876543
    w.profile.housing_fund.balance_yuan.value = 765432
    w.profile.living.full_monthly_yuan.value = 6543

    ctx = build_sanitized_context(w, custom_focus="关注五座纯电", today=date(2026, 12, 16))
    dumped = json.dumps(ctx, ensure_ascii=False)
    assert "profile" not in ctx
    assert "savings" not in dumped
    assert "housing_fund" not in dumped
    for sentinel in ("19876", "876543", "765432", "6543"):
        assert sentinel not in dumped
    assert ctx["custom_focus"] == "关注五座纯电"
    assert len(ctx["cars"]) == len(w.cars)
    assert len(ctx["brands"]) == len(w.brands)


def test_compute_next_run_routine_and_monthly():
    # 上次常规巡检在 12-10 08:30，间隔 3 天 → 12-13 08:30 到期
    now_before = datetime(2026, 12, 12, 10, 0, tzinfo=SHANGHAI_TZ)
    s1 = compute_next_run(
        enabled=True,
        routine_interval_days=3,
        routine_run_time="08:30",
        monthly_enabled=True,
        monthly_day=12,
        monthly_run_time="09:00",
        last_routine_at="2026-12-10T08:30:00+08:00",
        last_monthly_at="2026-11-12T09:00:00+08:00",
        now=now_before,
    )
    assert s1.routine_due is False
    assert s1.next_routine_at == "2026-12-13T08:30:00+08:00"
    assert s1.monthly_due is True
    assert s1.next_monthly_at == "2026-12-12T09:00:00+08:00"

    # 本月大更新已跑过 + 常规间隔调整为 1 天 → 常规已到期，月度推到次月 12 日
    now_after = datetime(2026, 12, 12, 11, 0, tzinfo=SHANGHAI_TZ)
    s2 = compute_next_run(
        enabled=True,
        routine_interval_days=1,
        routine_run_time="08:30",
        monthly_enabled=True,
        monthly_day=12,
        monthly_run_time="09:00",
        last_routine_at="2026-12-10T08:30:00+08:00",
        last_monthly_at="2026-12-12T09:05:00+08:00",
        now=now_after,
    )
    assert s2.routine_due is True
    assert s2.monthly_due is False
    assert s2.next_monthly_at == "2027-01-12T09:00:00+08:00"

    # 关闭常规与月度开关 → 均返回 None 且不到期
    s3 = compute_next_run(
        enabled=False,
        routine_interval_days=3,
        routine_run_time="08:30",
        monthly_enabled=False,
        monthly_day=12,
        monthly_run_time="09:00",
        last_routine_at=None,
        last_monthly_at=None,
        now=now_after,
    )
    assert s3.next_routine_at is None and s3.next_monthly_at is None
    assert not s3.routine_due and not s3.monthly_due


def test_estimate_item_impact_for_existing_new_and_sales(demo_world):
    car = next(c for c in demo_world.cars if c.id == "beichen-l7")
    brand = demo_world.brand_map()[car.brand_id]
    income = demo_world.profile.income.monthly_net_yuan.value

    # 1. 已有车真现金直降 + 60期0息
    est1 = estimate_item_impact(
        category="promo",
        patch={"new_price_yuan": 149800, "zero_interest_months": 60},
        car=car,
        brand=brand,
        policy=demo_world.auto_policy,
        rules=demo_world.car_rules,
        income_monthly_yuan=income,
    )
    assert est1 is not None
    assert est1.simulated_price_yuan == 149800
    assert est1.simulated_interest_free is True
    assert est1.delta_first_payment_yuan < 0
    assert est1.delta_monthly_payment_yuan < 0

    # 2. 全新待上市车型按预估价试算
    est2 = estimate_item_impact(
        category="new_model",
        patch={"new_price_yuan": 165000},
        car=None,
        brand=brand,
        policy=demo_world.auto_policy,
        rules=demo_world.car_rules,
        income_monthly_yuan=income,
    )
    assert est2 is not None
    assert est2.after_first_payment_yuan is not None and est2.after_first_payment_yuan > 0
    assert est2.red_line_change in {"within_limit", "over_limit"}

    # 3. 销量踩红线判定
    est3 = estimate_item_impact(
        category="sales",
        patch={"model_monthly_sales": 980, "brand_monthly_sales": 2200},
        car=car,
        brand=brand,
        policy=demo_world.auto_policy,
        rules=demo_world.car_rules,
        income_monthly_yuan=income,
    )
    assert est3 is not None
    assert est3.red_line_change == "worsened"
    assert "低于高危红线" in est3.summary


def test_extract_json_and_normalize_items(demo_world):
    raw = """下面是本轮检索结果：
```json
{
  "summary": "发现1条有效金融政策",
  "items": [
    {
      "category": "finance",
      "impact": "high",
      "confidence": "high",
      "car_id": "beichen-l7",
      "title": "示例北辰 L7 新增 5 年 0 息",
      "summary": "官方公布限时 5 年 0 息方案，最高限额 15 万元。",
      "patch": {"zero_interest_months": 60, "zero_interest_cap_yuan": 150000, "bad_key": 123},
      "sources": [
        {"title": "官网", "url": "https://example.com/ok", "tier": "official"},
        {"title": "非法链接", "url": "javascript:alert(1)", "tier": "media"}
      ]
    }
  ]
}
```"""
    parsed = extract_json_object(raw)
    assert parsed["summary"] == "发现1条有效金融政策"
    norm = normalize_radar_items(parsed["items"], world=demo_world, mode="routine")
    assert len(norm) == 1
    item = norm[0]
    assert item["car_id"] == "beichen-l7"
    assert item["brand_id"] == "beichen"
    assert "bad_key" not in item["patch"]
    assert item["patch"]["zero_interest_months"] == 60
    assert len(item["sources"]) == 1 and item["sources"][0]["url"] == "https://example.com/ok"


class _FakeDeepSeekClient:
    def __init__(self, responses: list[str]):
        self.responses = list(responses)
        self.calls: list[dict] = []

    def complete(self, *, system_prompt: str, user_prompt: str, model: str, thinking: bool = False, timeout_seconds: int = 120):
        self.calls.append({"model": model, "thinking": thinking, "prompt": user_prompt})
        content = self.responses.pop(0) if self.responses else '{"summary":"无新变化","items":[]}'
        return LLMCallResult(content=content, prompt_tokens=100, completion_tokens=50, model=model)


def test_runner_dual_mode_and_dedup(demo_world, tmp_path: Path):
    store = StateStore(tmp_path / "state.db")
    settings = Settings(
        data_root=DEMO_ROOT,
        demo=False,
        state_db=tmp_path / "state.db",
        web_dist=None,
        deepseek_api_key="sk-test-fake",
        radar_scheduler_enabled=False,
    )
    payload_one = json.dumps({
        "summary": "命中优惠",
        "items": [
            {
                "category": "promo",
                "impact": "high",
                "confidence": "high",
                "car_id": "beichen-l7",
                "title": "示例北辰 L7 限时降价 8000",
                "summary": "官方现金直降 8000 元。",
                "patch": {"cash_discount_yuan": 8000},
                "sources": [{"title": "公告", "url": "https://example.com/p1", "tier": "official"}],
            }
        ],
    }, ensure_ascii=False)
    fake_routine = _FakeDeepSeekClient([payload_one, '{"summary":"无新车","items":[]}'])
    runner = CarRadarRunner(settings=settings, store=store, client_factory=lambda _s: fake_routine)

    run1 = runner.run_sync(demo_world, mode="routine", trigger="manual")
    assert run1["status"] == "completed"
    assert len(fake_routine.calls) == 2
    assert all(c["thinking"] is False for c in fake_routine.calls)
    assert run1["inserted_count"] == 1 and run1["deduped_count"] == 0

    # 跑一次 monthly（4 路深度思考），包含 1 条重复 + 1 条全新销量
    payload_sales = json.dumps({
        "summary": "销量盘点完成",
        "items": [
            {
                "category": "sales",
                "impact": "medium",
                "confidence": "high",
                "car_id": "qingyun-a3-max",
                "title": "示例青云 A3 Max 月销突破 9000",
                "summary": "上月上险数 9100 台。",
                "patch": {"model_monthly_sales": 9100, "sales_month": "2026-12"},
                "sources": [{"title": "销量榜", "url": "https://example.com/s1", "tier": "authority"}],
            }
        ],
    }, ensure_ascii=False)
    fake_monthly = _FakeDeepSeekClient([payload_sales, '{"summary":"无新车","items":[]}', payload_one, '{"summary":"无政策变动","items":[]}'])
    runner_m = CarRadarRunner(settings=settings, store=store, client_factory=lambda _s: fake_monthly)
    run2 = runner_m.run_sync(demo_world, mode="monthly", trigger="scheduled")
    assert len(fake_monthly.calls) == 4
    assert all(c["thinking"] is True for c in fake_monthly.calls)
    assert run2["inserted_count"] == 1 and run2["deduped_count"] == 1
    assert store.radar_counts()["total"] == 2
    store.conn.close()


def test_api_radar_read_config_patch_and_ingest():
    app = create_app(Settings(data_root=DEMO_ROOT, demo=True, state_db=None, web_dist=None, fixed_today=date(2026, 12, 10)))
    c = TestClient(app)

    # 1. GET /car/radar 返回演示数据 + 影响测算 + 采纳指令
    r = c.get(f"{API_PREFIX}/car/radar?downPayment=0.3&plan=A")
    assert r.status_code == 200
    data = r.json()
    assert data["counts"]["total"] == 6
    assert data["counts"]["unread"] >= 1
    assert data["status"]["nextRoutineAt"] is not None
    promo_item = next(i for i in data["items"] if i["id"] == "demo-radar-01")
    assert promo_item["impactEstimate"]["deltaFirstPaymentYuan"] < 0
    assert "python -m lifehub check" in promo_item["adoptPrompt"]

    # 2. PUT /car/radar/config 动态改周期与自定义关注词 + Webhook 脱敏
    r_cfg = c.put(
        f"{API_PREFIX}/car/radar/config",
        json={
            "routineIntervalDays": 5,
            "routineRunTime": "07:45",
            "monthlyDay": 15,
            "customFocus": "重点盯防 2027 补贴续期",
            "webhookUrl": "https://open.feishu.cn/open-apis/bot/v2/hook/secret123456",
        },
    )
    assert r_cfg.status_code == 200
    cfg = r_cfg.json()
    assert cfg["routineIntervalDays"] == 5
    assert cfg["monthlyDay"] == 15
    assert cfg["customFocus"] == "重点盯防 2027 补贴续期"
    assert cfg["webhookConfigured"] is True
    assert "secret123456" not in cfg["webhookUrlMasked"]

    # 3. PATCH /car/radar/items/{id} 状态流转与备注
    r_patch = c.patch(
        f"{API_PREFIX}/car/radar/items/demo-radar-01",
        json={"status": "adopted", "userNote": "已合入车选"},
    )
    assert r_patch.status_code == 200
    assert r_patch.json()["status"] == "adopted"
    assert r_patch.json()["userNote"] == "已合入车选"
    assert c.patch(f"{API_PREFIX}/car/radar/items/not-exist", json={"status": "read"}).status_code == 404

    # 4. POST /car/radar/ingest 外部推送入库与自动去重
    ingest_body = {
        "mode": "routine",
        "summary": "本地 Agent 推送",
        "items": [
            {
                "category": "revival",
                "impact": "high",
                "confidence": "high",
                "carId": "qingyun-a3-max",
                "title": "示例推送：清库大促触发复活复核",
                "summary": "终端现金减免 12000 元。",
                "patch": {"cashDiscountYuan": 12000},
                "sources": [{"title": "示例来源", "url": "https://example.com/ingest-1", "tier": "media"}],
            }
        ],
    }
    r_in1 = c.post(f"{API_PREFIX}/car/radar/ingest", json=ingest_body)
    assert r_in1.status_code == 200 and r_in1.json()["insertedCount"] == 1
    r_in2 = c.post(f"{API_PREFIX}/car/radar/ingest", json=ingest_body)
    assert r_in2.status_code == 200 and r_in2.json()["insertedCount"] == 0 and r_in2.json()["dedupedCount"] == 1

    # 5. 演示模式不允许真实联网 POST /car/radar/run
    r_run = c.post(f"{API_PREFIX}/car/radar/run", json={"mode": "routine"})
    assert r_run.status_code == 400 and r_run.json()["error"]["code"] == "demo_mode_readonly"
