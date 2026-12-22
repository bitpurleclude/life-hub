# -*- coding: utf-8 -*-
"""银行对账单同步编排器与定时调度器：拉取 → 原件留档 → 解析核平 → 入账 → Webhook 提醒。"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable

from lifehub.core.statements import (
    StatementParseError,
    detect_bank,
    parse_eml_bytes,
    parse_html_bytes,
    parse_statement_document,
)
from lifehub.infra.llm import DeepSeekClient, LLMClientError, ModelTurnResult, extract_json_object
from lifehub.infra.notify import send_webhook
from lifehub.infra.scheduler import IntervalScheduler
from lifehub.infra.time import SHANGHAI_TZ
from lifehub.ledger import PLATFORM_LABELS, Ledger
from lifehub.mail_fetcher import ImapMailFetcher, MailFetchError
from lifehub.settings import Settings

logger = logging.getLogger("lifehub.statement_sync")
HHMM_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


class StatementSyncError(RuntimeError):
    """对账单同步或解析编排异常。"""


def send_statement_webhook(webhook_url: str | None, *, title: str, lines: list[str]) -> bool:
    """推送脱敏账单摘要或异常告警至飞书 / 企微 / 钉钉 / Bark / 通用 JSON Webhook。"""
    return send_webhook(webhook_url, title=title, lines=lines, event="life_hub.statement_sync")


def _suggest_categories_via_deepseek(
    settings: Settings,
    unmatched: list[tuple[int, dict[str, Any]]],
    categories: list[str],
    *,
    agent_store: Any | None = None,
    today_iso: str | None = None,
) -> dict[int, tuple[str, str]]:
    """可选：调用 DeepSeek 对未命中规则的脱敏商户给出低侵扰分类建议（绝不传卡号与个人身份信息）。"""
    if not settings.statement_ai_classify or not settings.deepseek_api_key or not unmatched or not categories:
        return {}

    usage_day = today_iso or datetime.now(SHANGHAI_TZ).date().isoformat()

    def _check_budget() -> None:
        if agent_store is None:
            return
        summary = agent_store.budget_summary(today_iso=usage_day)
        day_cost = float(summary["today"]["est_cost_cny"])
        mon_cost = float(summary["month"]["est_cost_cny"])
        if settings.agent_daily_budget_cny > 0 and day_cost >= settings.agent_daily_budget_cny:
            raise LLMClientError("已达每日模型预算上限，跳过账单 AI 分类建议")
        if settings.agent_monthly_budget_cny > 0 and mon_cost >= settings.agent_monthly_budget_cny:
            raise LLMClientError("已达每月模型预算上限，跳过账单 AI 分类建议")

    def _record_usage(turn: ModelTurnResult) -> None:
        if agent_store is not None:
            agent_store.record_budget_usage(
                model_id=turn.model or settings.deepseek_model_routine,
                task_type="statement_classify",
                input_tokens=turn.input_tokens,
                cached_input_tokens=turn.cached_input_tokens,
                output_tokens=turn.output_tokens,
                est_cost_cny=turn.est_cost_cny,
                usage_date=usage_day,
            )

    client = DeepSeekClient(
        api_key=settings.deepseek_api_key,
        base_url=settings.deepseek_base_url,
        web_tools=False,
        usage_recorder=_record_usage if agent_store is not None else None,
        budget_checker=_check_budget if agent_store is not None else None,
    )
    compact_items = [
        {
            "idx": idx,
            "date": tx["tx_date"],
            "amount": tx["amount_yuan"],
            "merchant": tx["merchant"],
            "channel": tx["pay_channel"],
        }
        for idx, tx in unmatched[:40]
    ]
    sys_prompt = (
        "你是个人记账分类助手。只能从给定的合法类目列表中为每笔交易选一个最合适的类目，"
        '严格返回 JSON 对象：{"items":[{"idx":0,"category":"类目名","reason":"简短理由"}]}。'
    )
    user_prompt = json.dumps(
        {"allowed_categories": categories, "transactions": compact_items},
        ensure_ascii=False,
    )
    try:
        res = client.complete(
            system_prompt=sys_prompt,
            user_prompt=user_prompt,
            model=settings.deepseek_model_routine,
            thinking=False,
            timeout_seconds=45,
        )
        obj = extract_json_object(res.content)
        allowed = set(categories)
        out: dict[int, tuple[str, str]] = {}
        for item in obj.get("items") or []:
            if not isinstance(item, dict):
                continue
            idx = item.get("idx")
            cat = str(item.get("category") or "").strip()
            reason = str(item.get("reason") or "").strip()[:60]
            if isinstance(idx, int) and cat in allowed:
                out[idx] = (cat, f"AI建议：{reason}" if reason else "AI建议")
        return out
    except Exception as exc:
        logger.warning("账单 DeepSeek 辅助分类建议跳过：%s", exc)
        return {}


class StatementSyncRunner:
    """银行对账单同步编排器：支持 IMAP 自动拉取、手工上传 .eml/.html 与本地原件一键重解析。"""

    def __init__(
        self,
        *,
        settings: Settings,
        ledger_provider: Callable[[], Ledger | None],
        fetcher_factory: Callable[[], ImapMailFetcher] | None = None,
        agent_store: Any | None = None,
        epoch_bus: Any | None = None,
    ):
        self.settings = settings
        self._ledger_provider = ledger_provider
        self._fetcher_factory = fetcher_factory
        self.agent_store = agent_store
        self.epoch_bus = epoch_bus
        self._run_lock = threading.Lock()

    @property
    def is_running(self) -> bool:
        return self._run_lock.locked()

    @property
    def mail_configured(self) -> bool:
        return self.settings.mail_configured or self._fetcher_factory is not None

    @property
    def mailbox_key(self) -> str:
        host = self.settings.mail_imap_host or "custom"
        user = self.settings.mail_imap_user or "default"
        folder = self.settings.mail_imap_folder or "INBOX"
        return f"{host}:{user}:{folder}"

    @property
    def webhook_url(self) -> str | None:
        return self.settings.statement_webhook_url or self.settings.radar_webhook_url

    def _build_fetcher(self) -> ImapMailFetcher:
        if self._fetcher_factory is not None:
            return self._fetcher_factory()
        if not self.settings.mail_configured:
            raise StatementSyncError("服务端尚未配置邮箱 IMAP 参数（LIFEHUB_MAIL_IMAP_HOST / USER / PASSWORD）")
        return ImapMailFetcher(
            host=self.settings.mail_imap_host or "",
            port=self.settings.mail_imap_port,
            username=self.settings.mail_imap_user or "",
            password=self.settings.mail_imap_password or "",
            folder=self.settings.mail_imap_folder,
        )

    def _store_raw_eml(self, raw_bytes: bytes, *, bank_code: str, bill_period: str, sha256: str, ext: str = ".eml") -> Path:
        root = self.settings.effective_statement_dir
        safe_bank = re.sub(r"[^a-zA-Z0-9_-]+", "_", bank_code or "unknown")
        safe_period = re.sub(r"[^0-9-]+", "_", bill_period or "unknown")
        target_dir = root / safe_bank / safe_period
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / f"{sha256[:16]}{ext}"
        if not target.exists():
            target.write_bytes(raw_bytes)
        return target

    def ingest_bytes(
        self,
        raw_bytes: bytes,
        *,
        filename: str = "",
        trigger: str = "upload",
        dry_run: bool = False,
        existing_statement_id: int | None = None,
        existing_eml_path: str | None = None,
        require_bank: bool = False,
    ) -> dict[str, Any]:
        """解析并入账单封 .eml 或 .html 对账单。"""
        sha256 = hashlib.sha256(raw_bytes).hexdigest()
        ext = ".html" if filename.lower().endswith((".html", ".htm")) else ".eml"
        doc = parse_html_bytes(raw_bytes, filename=filename) if ext == ".html" else parse_eml_bytes(raw_bytes)

        bank = detect_bank(doc)
        if bank is None:
            if require_bank:
                raise StatementSyncError(f"未识别为招商或工商银行信用卡对账单（文件：{filename or doc.normalized_subject or '未命名'}）")
            return {"status": "ignored", "message": f"非银行对账单邮件：{doc.normalized_subject or '无主题'}"}

        led = self._ledger_provider()
        if led is None and not dry_run:
            raise StatementSyncError("本地账本未连接（未配置 LIFEHUB_LEDGER_DB）")

        if not dry_run and existing_statement_id is None and led is not None:
            dup = led.find_statement_by_sha256(sha256)
            if dup is not None and dup.get("status") == "imported":
                return {
                    "status": "duplicate",
                    "statement_id": int(dup["id"]),
                    "bank_code": dup["bank_code"],
                    "bill_period": dup["bill_period"],
                    "rows_inserted": 0,
                    "rows_deduped": 0,
                    "message": f"跳过已导入账单（{PLATFORM_LABELS.get(dup['bank_code'], dup['bank_code'])} {dup['bill_period']}）",
                }

        try:
            stmt, recon = parse_statement_document(doc)
        except StatementParseError as exc:
            if dry_run:
                return {
                    "status": "parse_failed",
                    "bank_code": exc.bank_code or bank,
                    "bill_period": exc.bill_period,
                    "message": str(exc),
                }
            saved_path = existing_eml_path or str(
                self._store_raw_eml(
                    raw_bytes,
                    bank_code=exc.bank_code or bank,
                    bill_period=exc.bill_period,
                    sha256=sha256,
                    ext=ext,
                )
            )
            assert led is not None
            rec = led.save_failed_statement(
                bank_code=exc.bank_code or bank,
                bill_period=exc.bill_period,
                status="parse_failed",
                parser_version=exc.parser_version,
                eml_sha256=sha256,
                eml_path=saved_path,
                error_message=str(exc),
                email_message_id=doc.message_id or None,
                email_subject=doc.normalized_subject or doc.subject,
                email_from=doc.sender,
                email_date=doc.date_header or None,
                existing_statement_id=existing_statement_id,
            )
            send_statement_webhook(
                self.webhook_url,
                title="life-hub 银行账单解析异常",
                lines=[
                    f"银行：{PLATFORM_LABELS.get(rec['bank_code'], rec['bank_code'])}",
                    f"账期：{rec['bill_period']}",
                    f"原因：{exc}",
                    "处理：原件已安全留档，未写入脏数据；适配解析器后可一键重解析。",
                ],
            )
            return {
                "status": "parse_failed",
                "statement_id": int(rec["id"]),
                "bank_code": rec["bank_code"],
                "bill_period": rec["bill_period"],
                "rows_inserted": 0,
                "rows_deduped": 0,
                "message": str(exc),
            }

        if not recon.ok:
            if dry_run:
                return {
                    "status": "reconcile_mismatch",
                    "bank_code": stmt.bank_code,
                    "bill_period": stmt.bill_period,
                    "statement_total_yuan": stmt.statement_total_yuan,
                    "parsed_net_yuan": recon.parsed_net_yuan,
                    "reconcile_diff_yuan": recon.diff_yuan,
                    "tx_count": len(stmt.transactions),
                    "message": recon.message,
                }
            saved_path = existing_eml_path or str(
                self._store_raw_eml(
                    raw_bytes,
                    bank_code=stmt.bank_code,
                    bill_period=stmt.bill_period,
                    sha256=sha256,
                    ext=ext,
                )
            )
            assert led is not None
            rec = led.save_failed_statement(
                bank_code=stmt.bank_code,
                bill_period=stmt.bill_period,
                status="reconcile_mismatch",
                parser_version=stmt.parser_version,
                eml_sha256=sha256,
                eml_path=saved_path,
                error_message=recon.message,
                email_message_id=doc.message_id or None,
                email_subject=doc.normalized_subject or doc.subject,
                email_from=doc.sender,
                email_date=doc.date_header or None,
                cycle_start=stmt.cycle_start,
                cycle_end=stmt.cycle_end,
                due_date=stmt.due_date,
                currency=stmt.currency,
                prev_balance_yuan=stmt.prev_balance_yuan,
                new_charges_yuan=stmt.new_charges_yuan,
                payments_credits_yuan=stmt.payments_credits_yuan,
                statement_total_yuan=stmt.statement_total_yuan,
                parsed_net_yuan=recon.parsed_net_yuan,
                reconcile_diff_yuan=recon.diff_yuan,
                tx_count=len(stmt.transactions),
                existing_statement_id=existing_statement_id,
            )
            send_statement_webhook(
                self.webhook_url,
                title="life-hub 银行账单金额未核平（已拦截）",
                lines=[
                    f"银行：{PLATFORM_LABELS.get(stmt.bank_code, stmt.bank_code)} · {stmt.bill_period}",
                    f"详情：{recon.message}",
                    "处理：已拦截未入账，原件已留档，请检查解析规则后重解析。",
                ],
            )
            return {
                "status": "reconcile_mismatch",
                "statement_id": int(rec["id"]),
                "bank_code": stmt.bank_code,
                "bill_period": stmt.bill_period,
                "reconcile_diff_yuan": recon.diff_yuan,
                "rows_inserted": 0,
                "rows_deduped": 0,
                "message": recon.message,
            }

        if dry_run:
            return {
                "status": "ok",
                "dry_run": True,
                "bank_code": stmt.bank_code,
                "bill_period": stmt.bill_period,
                "cycle_start": stmt.cycle_start,
                "cycle_end": stmt.cycle_end,
                "due_date": stmt.due_date,
                "statement_total_yuan": stmt.statement_total_yuan,
                "parsed_net_yuan": recon.parsed_net_yuan,
                "reconcile_diff_yuan": recon.diff_yuan,
                "tx_count": len(stmt.transactions),
                "message": recon.message,
                "transactions": [
                    {
                        "tx_date": t.tx_date,
                        "posted_date": t.posted_date,
                        "amount_yuan": t.amount_yuan,
                        "tx_kind": t.tx_kind,
                        "pay_channel": t.pay_channel,
                        "merchant": t.merchant,
                        "card_last4": t.card_last4,
                    }
                    for t in stmt.transactions
                ],
            }

        assert led is not None
        # 可选：若开启 AI 建议，提前找出规则未命中的消费交易请求脱敏分类建议
        ai_suggestions: dict[int, tuple[str, str]] = {}
        if self.settings.statement_ai_classify and self.settings.deepseek_api_key:
            from lifehub.core.classify import classify_transaction

            active_rules = [r for r in led.rules() if r.get("enabled")]
            cat_names = [c["name"] for c in led.categories() if c.get("kind") == "expense"]
            unmatched: list[tuple[int, dict[str, Any]]] = []
            for idx, tx in enumerate(stmt.transactions):
                if tx.tx_kind in {"repayment", "deposit", "fee"}:
                    continue
                probe = {
                    "platform": stmt.bank_code,
                    "tx_time": f"{tx.tx_date} 12:00:00",
                    "amount": tx.amount_yuan,
                    "summary": tx.summary,
                    "counterparty": tx.merchant,
                    "item": tx.raw_merchant,
                    "pay_method": tx.pay_channel,
                }
                if classify_transaction(probe, active_rules) is None:
                    unmatched.append(
                        (
                            idx,
                            {
                                "tx_date": tx.tx_date,
                                "amount_yuan": tx.amount_yuan,
                                "merchant": tx.merchant,
                                "pay_channel": tx.pay_channel,
                            },
                        )
                    )
            ai_suggestions = _suggest_categories_via_deepseek(
                self.settings,
                unmatched,
                cat_names,
                agent_store=self.agent_store,
            )

        saved_path = existing_eml_path or str(
            self._store_raw_eml(
                raw_bytes,
                bank_code=stmt.bank_code,
                bill_period=stmt.bill_period,
                sha256=sha256,
                ext=ext,
            )
        )
        res = led.ingest_parsed_statement(
            stmt,
            eml_sha256=sha256,
            eml_path=saved_path,
            parsed_net_yuan=recon.parsed_net_yuan,
            reconcile_diff_yuan=recon.diff_yuan,
            email_message_id=doc.message_id or None,
            email_subject=doc.normalized_subject or doc.subject,
            email_from=doc.sender,
            email_date=doc.date_header or None,
            existing_statement_id=existing_statement_id,
            ai_suggestions=ai_suggestions,
        )
        if self.epoch_bus is not None and (
            res.get("status") == "imported" or int(res.get("rows_inserted") or 0) > 0
        ):
            self.epoch_bus.bump("ledger")
        bank_label = PLATFORM_LABELS.get(stmt.bank_code, stmt.bank_code)
        msg = (
            f"已入账 {bank_label} {stmt.bill_period} 账单（{res['rows_inserted']} 笔，"
            f"核平差额 {recon.diff_yuan:.2f} 元，待确认 {res['pending_count']} 笔）"
        )
        if res["status"] == "imported" and trigger != "reparse":
            lines = [
                f"银行：{bank_label} · {stmt.bill_period}",
                f"本期应还：¥{stmt.statement_total_yuan:,.2f}（核平差额 {recon.diff_yuan:.2f} 元）",
                f"入账流水：{res['rows_inserted']} 笔（跨源去重 {res['rows_deduped']} 笔，待确认分类 {res['pending_count']} 笔）",
            ]
            if stmt.due_date:
                lines.append(f"最后还款日：{stmt.due_date}")
            send_statement_webhook(self.webhook_url, title="life-hub 新银行对账单已入账", lines=lines)

        return {
            **res,
            "bank_code": stmt.bank_code,
            "bill_period": stmt.bill_period,
            "reconcile_diff_yuan": recon.diff_yuan,
            "message": msg,
        }

    def reparse_statement(self, statement_id: int) -> dict[str, Any]:
        """从本地原件库无损重新解析已留档的某期账单。"""
        led = self._ledger_provider()
        if led is None:
            raise StatementSyncError("本地账本未连接")
        row = led.get_statement(statement_id)
        if row is None:
            raise StatementSyncError(f"账单 #{statement_id} 不存在")
        eml_path = Path(str(row["eml_path"] or ""))
        if not eml_path.is_file():
            raise StatementSyncError(f"账单 #{statement_id} 原件文件缺失：{eml_path}")
        raw_bytes = eml_path.read_bytes()
        return self.ingest_bytes(
            raw_bytes,
            filename=eml_path.name,
            trigger="reparse",
            existing_statement_id=int(statement_id),
            existing_eml_path=str(eml_path),
            require_bank=False,
        )

    def sync_imap(self, *, trigger: str = "manual", dry_run: bool = False) -> dict[str, Any]:
        """执行一次 IMAP 增量拉取与解析入账。"""
        if not self._run_lock.acquire(blocking=False):
            raise StatementSyncError("当前已有账单同步任务正在运行，请稍候")

        started_at = datetime.now(SHANGHAI_TZ).isoformat(timespec="seconds")
        led = self._ledger_provider()
        if led is None and not dry_run:
            self._run_lock.release()
            raise StatementSyncError("本地账本未连接（未配置 LIFEHUB_LEDGER_DB）")

        try:
            fetcher = self._build_fetcher()
            prev_state = led.get_sync_state(self.mailbox_key) if led is not None else None
            last_uid = int(prev_state["last_uid"]) if prev_state and prev_state.get("last_uid") else 0
            known_uv = prev_state.get("uidvalidity") if prev_state else None

            batch = fetcher.fetch_new(last_uid=last_uid, known_uidvalidity=known_uv)

            statements_new = 0
            statements_failed = 0
            tx_inserted = 0
            tx_deduped = 0
            details: list[dict[str, Any]] = []

            for item in batch.emails:
                r = self.ingest_bytes(item.raw_bytes, trigger=trigger, dry_run=dry_run, require_bank=False)
                details.append({"uid": item.uid, **r})
                st = r.get("status")
                if st in {"imported", "ok"}:
                    statements_new += 1
                    tx_inserted += int(r.get("rows_inserted") or r.get("tx_count") or 0)
                    tx_deduped += int(r.get("rows_deduped") or 0)
                elif st in {"parse_failed", "reconcile_mismatch"}:
                    statements_failed += 1

            finished_at = datetime.now(SHANGHAI_TZ).isoformat(timespec="seconds")
            run_status = "ok" if statements_failed == 0 else ("partial" if statements_new > 0 else "error")
            summary = (
                f"扫描 {len(batch.emails)} 封新邮件：入账 {statements_new} 份账单（{tx_inserted} 笔流水，去重 {tx_deduped} 笔），"
                f"异常 {statements_failed} 份"
            )
            if batch.skipped_oversize:
                summary += f"，跳过超大邮件 {batch.skipped_oversize} 封"

            if not dry_run and led is not None:
                led.upsert_sync_state(
                    self.mailbox_key,
                    uidvalidity=batch.uidvalidity,
                    last_uid=batch.last_uid,
                    last_sync_at=finished_at,
                    last_status=run_status,
                    last_error="",
                )
                led.record_sync_run(
                    started_at=started_at,
                    finished_at=finished_at,
                    trigger=trigger,
                    emails_scanned=len(batch.emails),
                    statements_new=statements_new,
                    statements_failed=statements_failed,
                    tx_inserted=tx_inserted,
                    tx_deduped=tx_deduped,
                    status=run_status,
                    summary=summary,
                )
                if self.epoch_bus is not None and (statements_new > 0 or tx_inserted > 0):
                    self.epoch_bus.bump("ledger")
            return {
                "status": run_status,
                "dry_run": dry_run,
                "emails_scanned": len(batch.emails),
                "statements_new": statements_new,
                "statements_failed": statements_failed,
                "tx_inserted": tx_inserted,
                "tx_deduped": tx_deduped,
                "summary": summary,
                "details": details,
            }
        except (MailFetchError, StatementSyncError) as exc:
            finished_at = datetime.now(SHANGHAI_TZ).isoformat(timespec="seconds")
            if not dry_run and led is not None:
                prev_state = led.get_sync_state(self.mailbox_key)
                led.upsert_sync_state(
                    self.mailbox_key,
                    uidvalidity=prev_state.get("uidvalidity") if prev_state else None,
                    last_uid=int(prev_state["last_uid"]) if prev_state and prev_state.get("last_uid") else 0,
                    last_sync_at=finished_at,
                    last_status="error",
                    last_error=str(exc)[:500],
                )
                led.record_sync_run(
                    started_at=started_at,
                    finished_at=finished_at,
                    trigger=trigger,
                    status="error",
                    summary=str(exc)[:500],
                )
            raise StatementSyncError(str(exc)) from exc
        finally:
            self._run_lock.release()


def parse_sync_slots(raw_hours: str) -> list[tuple[int, int]]:
    slots: list[tuple[int, int]] = []
    for part in (raw_hours or "").split(","):
        m = HHMM_RE.match(part.strip())
        if m:
            slots.append((int(m.group(1)), int(m.group(2))))
    return sorted(set(slots)) or [(9, 0), (21, 0)]


class StatementSyncScheduler(IntervalScheduler):
    """进程内轻量定时巡检器：按 LIFEHUB_STATEMENT_SYNC_HOURS（如 09:00,21:00）静默拉取专用邮箱新账单。"""

    def __init__(
        self,
        *,
        settings: Settings,
        runner: StatementSyncRunner,
        tick_seconds: int = 30,
    ):
        super().__init__(name="statement-sync-scheduler", tick_seconds=tick_seconds, logger=logger)
        self.settings = settings
        self.runner = runner

    def _should_start(self) -> bool:
        if self.settings.demo or not self.settings.statement_sync_scheduler_enabled:
            return False
        if not self.runner.mail_configured:
            logger.info("未配置邮箱 IMAP 参数，跳过启动银行对账单定时拉取器")
            return False
        return True

    def _on_started(self) -> None:
        logger.info("银行对账单定时同步调度器已启动（时段=%s）", self.settings.statement_sync_hours)

    def tick_once(self, *, now: datetime | None = None) -> bool:
        if not self.runner.mail_configured or self.runner.is_running:
            return False
        led = self.runner._ledger_provider()
        if led is None:
            return False

        now_dt = now or datetime.now(SHANGHAI_TZ)
        if now_dt.tzinfo is None:
            now_dt = now_dt.replace(tzinfo=SHANGHAI_TZ)

        slots = parse_sync_slots(self.settings.statement_sync_hours)
        due_slots = [
            now_dt.replace(hour=h, minute=mi, second=0, microsecond=0)
            for h, mi in slots
            if now_dt >= now_dt.replace(hour=h, minute=mi, second=0, microsecond=0)
        ]
        if not due_slots:
            return False
        latest_due = due_slots[-1]

        runs = led.list_sync_runs(limit=1)
        if runs:
            last_run = runs[0]
            try:
                last_dt = datetime.fromisoformat(str(last_run["started_at"]))
                if last_dt.tzinfo is None:
                    last_dt = last_dt.replace(tzinfo=SHANGHAI_TZ)
                # 若最近一次失败，冷却 60 分钟避免反复打邮箱接口
                if last_run.get("status") == "error" and now_dt - last_dt < timedelta(minutes=60):
                    return False
                if last_dt >= latest_due:
                    return False
            except ValueError:
                pass

        self.runner.sync_imap(trigger="scheduled")
        return True
