# -*- coding: utf-8 -*-
"""统一主动巡检与定时调度引擎（支持并发防重入、Epoch 失效通知、定时巡检与每周简报）。"""
from __future__ import annotations

import logging
import threading
import uuid
from collections.abc import Callable
from datetime import date, datetime
from typing import Any

from lifehub.agent.db import AgentStore
from lifehub.core.radar import SHANGHAI_TZ
from lifehub.infra.notify import send_webhook
from lifehub.infra.scheduler import IntervalScheduler
from lifehub.ledger import Ledger
from lifehub.proactive.detectors import (
    build_weekly_digest,
    detect_ledger_anomalies,
    detect_upcoming_deadlines,
)
from lifehub.settings import Settings
from lifehub.sources import World
from lifehub.state import StateStore

logger = logging.getLogger("lifehub.proactive")


class ProactiveEngine:
    """编排异常巡检、每周简报、去重入库与按需静默通知（无异常不打扰，并发锁防重发告警）。"""

    def __init__(
        self,
        *,
        settings: Settings,
        state: StateStore,
        agent_store: AgentStore,
        world_provider: Callable[[], World],
        ledger_provider: Callable[[], Ledger | None],
        today_provider: Callable[[], date],
        epoch_bus: Any | None = None,
    ) -> None:
        self.settings = settings
        self.state = state
        self.agent_store = agent_store
        self.world_provider = world_provider
        self.ledger_provider = ledger_provider
        self.today_provider = today_provider
        self.epoch_bus = epoch_bus
        self._run_lock = threading.Lock()

    @property
    def is_running(self) -> bool:
        return self._run_lock.locked()

    def _acquire_run_lock(self, *, trigger: str) -> bool:
        if trigger == "scheduled":
            return self._run_lock.acquire(blocking=False)
        self._run_lock.acquire(blocking=True)
        return True

    def effective_webhook(self) -> str | None:
        cfg = self.agent_store.get_proactive_config()
        return (cfg.get("webhook_url") or "").strip() or self.settings.effective_proactive_webhook_url

    def run_anomaly_scan(self, *, trigger: str = "manual", notify: bool = True) -> dict[str, Any]:
        if not self._acquire_run_lock(trigger=trigger):
            now_iso = datetime.now(SHANGHAI_TZ).isoformat(timespec="seconds")
            logger.info("主动巡检正在执行中，跳过本次定时触发（mode=anomaly_scan）")
            return {
                "id": "",
                "mode": "anomaly_scan",
                "trigger": trigger,
                "status": "skipped",
                "alerts_found": 0,
                "alerts_inserted": 0,
                "notified": False,
                "summary": "已有巡检任务正在执行，跳过本次定时触发。",
                "payload": {},
                "started_at": now_iso,
                "finished_at": now_iso,
            }
        try:
            now = datetime.now(SHANGHAI_TZ)
            now_iso = now.isoformat(timespec="seconds")
            today = self.today_provider()
            cfg = self.agent_store.get_proactive_config()
            run_id = f"pro-{now.strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6]}"

            w = self.world_provider()
            led = self.ledger_provider()
            states = self.state.all()

            ledger_res = detect_ledger_anomalies(
                led,
                today=today,
                anomaly_multiplier=float(cfg.get("anomaly_multiplier") or 2.5),
                anomaly_min_yuan=float(cfg.get("anomaly_min_yuan") or 200.0),
            )
            deadline_alerts = detect_upcoming_deadlines(
                w,
                states,
                today=today,
                horizon_days=int(cfg.get("deadline_horizon_days") or 14),
            )
            # 整合高优未读选车雷达告警
            radar_alerts: list[dict[str, Any]] = []
            rc = self.state.radar_counts()
            if rc.get("unread_high", 0) > 0:
                radar_alerts.append(
                    {
                        "fingerprint": f"radar_high:{today.strftime('%Y-W%W')}:{rc['unread_high']}",
                        "kind": "radar_high",
                        "severity": "medium",
                        "domain": "car",
                        "title": f"车市雷达有 {rc['unread_high']} 条高优未读情报",
                        "summary": "检测到高影响等级的选车情报尚未查看，建议前往汽车台或助手抽屉核对对月供的影响。",
                        "detail": {"unread_high": rc["unread_high"], "unread": rc["unread"]},
                    }
                )

            all_alerts = list(ledger_res["alerts"]) + deadline_alerts + radar_alerts
            inserted_cnt, inserted_items = self.agent_store.upsert_proactive_alerts(
                all_alerts,
                run_id=run_id,
                now_iso=now_iso,
            )
            if self.epoch_bus is not None and inserted_cnt > 0:
                self.epoch_bus.bump("proactive")

            # 仅在有新入库的中/高优告警时推送（无事不打扰）
            notified = False
            pushable = [a for a in inserted_items if a["severity"] in {"high", "medium"}]
            webhook = self.effective_webhook()
            if notify and not self.settings.demo and pushable and webhook:
                lines = [f"• [{a['severity'].upper()}] {a['title']} — {a['summary']}" for a in pushable[:8]]
                notified = send_webhook(
                    webhook,
                    title=f"life-hub 主动巡检提醒（新增 {len(pushable)} 项）",
                    lines=lines,
                    event="proactive_anomaly_scan",
                )

            summary = (
                f"巡检完成：检出 {len(all_alerts)} 条（新增 {inserted_cnt} 条），"
                f"识别周期扣费 {len(ledger_res['subscriptions'])} 项，大额异动 {len(ledger_res['spikes'])} 笔。"
            )
            return self.agent_store.record_proactive_run(
                run_id=run_id,
                mode="anomaly_scan",
                trigger=trigger,
                status="completed",
                alerts_found=len(all_alerts),
                alerts_inserted=inserted_cnt,
                notified=notified,
                summary=summary,
                payload={
                    "subscriptions": ledger_res["subscriptions"],
                    "spikes": ledger_res["spikes"],
                },
                started_at=now_iso,
                finished_at=datetime.now(SHANGHAI_TZ).isoformat(timespec="seconds"),
            )
        finally:
            self._run_lock.release()

    def run_weekly_digest(self, *, trigger: str = "manual", notify: bool = True) -> dict[str, Any]:
        if not self._acquire_run_lock(trigger=trigger):
            now_iso = datetime.now(SHANGHAI_TZ).isoformat(timespec="seconds")
            logger.info("主动巡检正在执行中，跳过本次定时触发（mode=weekly_digest）")
            return {
                "id": "",
                "mode": "weekly_digest",
                "trigger": trigger,
                "status": "skipped",
                "alerts_found": 0,
                "alerts_inserted": 0,
                "notified": False,
                "summary": "已有巡检任务正在执行，跳过本次定时触发。",
                "payload": {},
                "started_at": now_iso,
                "finished_at": now_iso,
            }
        try:
            now = datetime.now(SHANGHAI_TZ)
            now_iso = now.isoformat(timespec="seconds")
            today = self.today_provider()
            run_id = f"dig-{now.strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6]}"

            digest = build_weekly_digest(
                self.world_provider(),
                self.state,
                self.ledger_provider(),
                today=today,
            )
            alert = {
                "fingerprint": f"weekly_digest:{today.strftime('%Y-W%W')}",
                "kind": "weekly_digest",
                "severity": "low",
                "domain": "general",
                "title": f"每周复盘简报（{digest['week_start']} ~ {digest['week_end']}）",
                "summary": "；".join(digest["summary_lines"][:3]),
                "detail": digest,
            }
            inserted_cnt, _ = self.agent_store.upsert_proactive_alerts([alert], run_id=run_id, now_iso=now_iso)
            if self.epoch_bus is not None and inserted_cnt > 0:
                self.epoch_bus.bump("proactive")

            notified = False
            webhook = self.effective_webhook()
            if notify and not self.settings.demo and webhook:
                notified = send_webhook(
                    webhook,
                    title=f"life-hub 每周收支与决策复盘（{digest['week_start']} ~ {digest['week_end']}）",
                    lines=digest["summary_lines"],
                    event="proactive_weekly_digest",
                )

            return self.agent_store.record_proactive_run(
                run_id=run_id,
                mode="weekly_digest",
                trigger=trigger,
                status="completed",
                alerts_found=1,
                alerts_inserted=inserted_cnt,
                notified=notified,
                summary=f"已生成周报（{digest['week_start']} ~ {digest['week_end']}）",
                payload=digest,
                started_at=now_iso,
                finished_at=datetime.now(SHANGHAI_TZ).isoformat(timespec="seconds"),
            )
        finally:
            self._run_lock.release()


class ProactiveScheduler(IntervalScheduler):
    """每分钟检查一次是否到达每日异动巡检时刻或每周简报时刻（遵循 Asia/Shanghai 时区）。"""

    def __init__(self, *, settings: Settings, engine: ProactiveEngine) -> None:
        super().__init__(name="proactive-scheduler", tick_seconds=60, logger=logger)
        self.settings = settings
        self.engine = engine

    def _should_start(self) -> bool:
        return bool(not self.settings.demo and self.settings.proactive_scheduler_enabled)

    def tick_once(self) -> None:
        cfg = self.engine.agent_store.get_proactive_config()
        if not cfg.get("enabled", True):
            return
        now = datetime.now(SHANGHAI_TZ)
        today_str = now.date().isoformat()
        hhmm = now.strftime("%H:%M")

        # 1. 每日异常巡检
        daily_target = str(cfg.get("daily_scan_time") or "09:30")
        if hhmm >= daily_target:
            recent = self.engine.agent_store.list_proactive_runs(mode="anomaly_scan", limit=1)
            last_day = (recent[0]["started_at"][:10] if recent else "")
            if last_day != today_str:
                logger.info("触发每日主动巡检（%s）", today_str)
                self.engine.run_anomaly_scan(trigger="scheduled", notify=True)

        # 2. 每周复盘简报
        if cfg.get("weekly_digest_enabled", True):
            target_weekday = int(cfg.get("weekly_digest_day", 6))
            target_time = str(cfg.get("weekly_digest_time") or "20:00")
            if now.weekday() == target_weekday and hhmm >= target_time:
                recent_dig = self.engine.agent_store.list_proactive_runs(mode="weekly_digest", limit=1)
                last_dig_day = (recent_dig[0]["started_at"][:10] if recent_dig else "")
                if last_dig_day != today_str:
                    logger.info("触发每周复盘简报（%s）", today_str)
                    self.engine.run_weekly_digest(trigger="scheduled", notify=True)
