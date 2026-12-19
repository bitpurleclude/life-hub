# -*- coding: utf-8 -*-
"""选车情报雷达演示数据播种（全部编造，不含任何真实品牌、车型、地名与财务数字）。"""
from __future__ import annotations

from datetime import date

from lifehub.core.radar import compute_fingerprint
from lifehub.state import StateStore


def seed_demo_radar(store: StateStore, *, fixed_today: date | None = None) -> None:
    """在演示模式下写入确定性的编造雷达配置、巡检记录与情报条目，供界面预览与契约导出。"""
    base = fixed_today or date(2026, 12, 10)
    day_iso = base.isoformat()
    prev_day_iso = date.fromordinal(base.toordinal() - 3).isoformat()
    monthly_day_iso = date.fromordinal(base.toordinal() - 15).isoformat()

    if store.get_radar_config() is None:
        store.save_radar_config(
            enabled=True,
            routine_interval_days=3,
            routine_run_time="08:30",
            monthly_enabled=True,
            monthly_day=12,
            monthly_run_time="09:00",
            custom_focus="示例关注：跟踪示例青云与示例北辰的年末免息延期及新纯电五座变种",
            webhook_url="",
            updated_at=f"{day_iso}T08:00:00",
        )

    if store.list_radar_runs(limit=1):
        return

    run_monthly_id = "demo-run-monthly-01"
    store.create_radar_run(
        run_id=run_monthly_id,
        mode="monthly",
        trigger="scheduled",
        model="deepseek-flash (thinking)",
        started_at=f"{monthly_day_iso}T09:00:00",
    )
    store.finish_radar_run(
        run_monthly_id,
        status="completed",
        finished_at=f"{monthly_day_iso}T09:02:18",
        fetched_count=8,
        inserted_count=3,
        deduped_count=5,
        prompt_tokens=6400,
        completion_tokens=2150,
        summary="示例月度大更新：完成 5 个示例品牌月销核验，发现 1 款待上市五座纯电新车与 1 条销量回暖信号。",
    )

    run_routine_id = "demo-run-routine-01"
    store.create_radar_run(
        run_id=run_routine_id,
        mode="routine",
        trigger="scheduled",
        model="deepseek-flash",
        started_at=f"{prev_day_iso}T08:30:00",
    )
    store.finish_radar_run(
        run_routine_id,
        status="completed",
        finished_at=f"{prev_day_iso}T08:30:32",
        fetched_count=5,
        inserted_count=3,
        deduped_count=2,
        prompt_tokens=2850,
        completion_tokens=980,
        summary="示例常规巡检：捕获示例北辰 L7 限时真现金直降、示例星野 5 年 0 息延期及示例地方消费券新窗口。",
    )

    demo_items = [
        {
            "id": "demo-radar-01",
            "run_id": run_routine_id,
            "mode": "routine",
            "category": "promo",
            "impact": "high",
            "confidence": "high",
            "car_id": "beichen-l7",
            "brand_id": "beichen",
            "entity_name": "示例北辰 L7",
            "title": "示例北辰 L7 推出限时现金直降 10,000 元，可叠加前 3 年 0 息",
            "summary": "示例情报：官网公布 12 月限时直减 1 万元现金（非选配券），终端模拟裸车价可下探至 14.98 万，且不与 3 年 0 息互斥。",
            "action_hint": "建议核实本地门店落地价后，更新车选.yaml 的 price_yuan 与 finance_offer。",
            "patch": {
                "new_price_yuan": 149800,
                "cash_discount_yuan": 10000,
                "zero_interest_months": 36,
                "valid_until": "2026-12-31",
            },
            "sources": [
                {
                    "title": "示例北辰汽车官网 12 月权益公告",
                    "url": "https://example.com/demo/beichen-l7-promo",
                    "tier": "official",
                    "publishedAt": prev_day_iso,
                }
            ],
            "published_at": prev_day_iso,
            "discovered_at": f"{prev_day_iso}T08:30:32",
            "status": "unread",
        },
        {
            "id": "demo-radar-02",
            "run_id": run_routine_id,
            "mode": "routine",
            "category": "finance",
            "impact": "high",
            "confidence": "high",
            "car_id": None,
            "brand_id": "xingye",
            "entity_name": "示例星野汽车",
            "title": "示例星野全系 5 年 0 息（16 万限额）确认延期至次年 1 月底",
            "summary": "示例情报：品牌金融贴息窗口由 12-31 顺延至次年 1-31，免息上限维持 16 万元，同步保留 5 年免费基础保养。",
            "action_hint": "可更新品牌.yaml 中示例星野的 valid_until，缓解年底仓促下单压力。",
            "patch": {
                "zero_interest_months": 60,
                "zero_interest_cap_yuan": 160000,
                "promo_fee_rate": 0.0,
                "valid_until": "2027-01-31",
            },
            "sources": [
                {
                    "title": "示例星野金融政策延期说明",
                    "url": "https://example.com/demo/xingye-finance",
                    "tier": "official",
                    "publishedAt": prev_day_iso,
                }
            ],
            "published_at": prev_day_iso,
            "discovered_at": f"{prev_day_iso}T08:30:32",
            "status": "starred",
        },
        {
            "id": "demo-radar-03",
            "run_id": run_monthly_id,
            "mode": "monthly",
            "category": "new_model",
            "impact": "high",
            "confidence": "medium",
            "car_id": None,
            "brand_id": "qingyun",
            "entity_name": "示例青云 A5 纯电激光版",
            "title": "示例新车申报：示例青云 A5 五座纯电掀背轿跑，预计 16.5 万起配激光雷达",
            "summary": "示例情报：申报目录曝光五座纯电新车型，800V 平台 + 700km 续航 + 单颗高线激光雷达，计划明年二季度上市。",
            "action_hint": "高度契合五座纯电+高阶智驾画像，建议先收入车选.yaml 的 watch（待上市）组持续跟踪。",
            "patch": {
                "new_price_yuan": 165000,
                "powertrain_kind": "bev",
                "launch_window": "2027 Q2",
                "suggested_status": "watch",
            },
            "sources": [
                {
                    "title": "示例新车申报公示（演示）",
                    "url": "https://example.com/demo/qingyun-a5-filing",
                    "tier": "authority",
                    "publishedAt": monthly_day_iso,
                }
            ],
            "published_at": monthly_day_iso,
            "discovered_at": f"{monthly_day_iso}T09:02:18",
            "status": "unread",
        },
        {
            "id": "demo-radar-04",
            "run_id": run_routine_id,
            "mode": "routine",
            "category": "policy",
            "impact": "medium",
            "confidence": "high",
            "car_id": None,
            "brand_id": None,
            "entity_name": "示例华东市购车补贴",
            "title": "示例华东市开放年末新能源购车消费券第二轮，15 万以上档补 3,000 元",
            "summary": "示例情报：地方消费券先到先得，须与国家报废更新补贴核对是否互斥，申领窗口截至月底。",
            "action_hint": "若走方案 B（无国补），可叠算地方消费券降低签约现金支出。",
            "patch": {
                "cash_discount_yuan": 3000,
                "valid_until": "2026-12-31",
            },
            "sources": [
                {
                    "title": "示例华东市商务局通知（演示）",
                    "url": "https://example.com/demo/local-voucher",
                    "tier": "authority",
                    "publishedAt": prev_day_iso,
                }
            ],
            "published_at": prev_day_iso,
            "discovered_at": f"{prev_day_iso}T08:30:32",
            "status": "unread",
        },
        {
            "id": "demo-radar-05",
            "run_id": run_monthly_id,
            "mode": "monthly",
            "category": "sales",
            "impact": "medium",
            "confidence": "medium",
            "car_id": "qingyun-a3-max",
            "brand_id": "qingyun",
            "entity_name": "示例青云 A3 Max",
            "title": "示例月销跟踪：示例青云 A3 Max 11 月交付增至 8,600 台，稳居安全线之上",
            "summary": "示例情报：第三方上险口径显示该车型连续两月站稳 7,000 台以上，品牌月销 1.95 万台，存续风险显著下降。",
            "action_hint": "月度更新时可刷新车选.yaml 的 model_monthly_sales 与品牌月销。",
            "patch": {
                "model_monthly_sales": 8600,
                "brand_monthly_sales": 19500,
                "sales_month": "2026-11",
            },
            "sources": [
                {
                    "title": "示例行业月度上险统计（演示）",
                    "url": "https://example.com/demo/sales-nov",
                    "tier": "media",
                    "publishedAt": monthly_day_iso,
                }
            ],
            "published_at": monthly_day_iso,
            "discovered_at": f"{monthly_day_iso}T09:02:18",
            "status": "read",
        },
        {
            "id": "demo-radar-06",
            "run_id": run_monthly_id,
            "mode": "monthly",
            "category": "risk",
            "impact": "low",
            "confidence": "medium",
            "car_id": "qingyun-a3-max",
            "brand_id": "qingyun",
            "entity_name": "示例青云 A3 Max",
            "title": "示例避坑提醒：老批次库存车部分不含新版快充热管理模块",
            "summary": "示例情报：社区车主反馈早期生产批次快充峰值略低，提车前建议核对车辆铭牌生产日期。",
            "action_hint": "列入试驾/提车核验清单。",
            "patch": {},
            "sources": [
                {
                    "title": "示例车主论坛实测汇总（演示）",
                    "url": "https://example.com/demo/a3-batch-note",
                    "tier": "community",
                    "publishedAt": monthly_day_iso,
                }
            ],
            "published_at": monthly_day_iso,
            "discovered_at": f"{monthly_day_iso}T09:02:18",
            "status": "adopted",
        },
    ]

    prepared = []
    for item in demo_items:
        first_url = item["sources"][0]["url"] if item["sources"] else None
        prepared.append({
            **item,
            "fingerprint": compute_fingerprint(
                category=item["category"],
                car_id=item["car_id"],
                brand_id=item["brand_id"],
                title=item["title"],
                primary_url=first_url,
                published_at=item["published_at"],
            ),
        })
    store.upsert_radar_items(prepared, discovered_at=f"{prev_day_iso}T08:30:32")
