# -*- coding: utf-8 -*-
"""Agent 对话抽屉、Tier 2 提案审批、缓存与预算观测接口。"""
from __future__ import annotations

import json
import urllib.parse
from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import StreamingResponse

from lifehub.agent.db import AgentStore
from lifehub.agent.runtime import AgentRuntime
from lifehub.api import deps
from lifehub.api.common import ApiError, not_found
from lifehub.api.schemas.agent import (
    AgentMessageCreateIn,
    AgentMessageListOut,
    AgentMessageOut,
    AgentObservabilityOut,
    AgentProposalDecideIn,
    AgentProposalListOut,
    AgentProposalOut,
    AgentSessionCreateIn,
    AgentSessionListOut,
    AgentSessionOut,
    AgentStatusOut,
    AuditEntryOut,
    CacheLayerMetricOut,
    CachePurgeOut,
    EdgeNodeOut,
    EdgeOutboxItemOut,
    EpochStateOut,
    EvolutionDistillOut,
    EvolutionOverviewOut,
    EvolutionProposalDecideIn,
    EvolutionProposalOut,
    EvolutionRollbackIn,
    EvolutionSkillOut,
    EvolutionTraceCreateIn,
    EvolutionTraceOut,
    ProactiveAlertOut,
    ProactiveAlertPatchIn,
    ProactiveConfigOut,
    ProactiveConfigUpdateIn,
    ProactiveOverviewOut,
    ProactiveRunOut,
    ProactiveRunRequestIn,
    VaultDeleteOut,
    VaultDocumentOut,
    VaultOverviewOut,
    VaultSearchHitOut,
    VaultSearchOut,
)
from lifehub.cache.epoch import EpochBus
from lifehub.cache.snapshots import SnapshotManager
from lifehub.cache.spillover import SpilloverManager
from lifehub.cache.store import CacheStore
from lifehub.edge import EdgeManager
from lifehub.evolution import EvalGateError, EvolutionEngine
from lifehub.proactive import ProactiveEngine, ProactiveScheduler, build_weekly_digest, detect_ledger_anomalies
from lifehub.settings import Settings
from lifehub.state import StateStore
from lifehub.tools.registry import ToolContext
from lifehub.vault import ALLOWED_DOMAINS, VaultManager

router = APIRouter(prefix="/agent", tags=["agent"])


def _session_out(row: dict[str, Any]) -> AgentSessionOut:
    return AgentSessionOut(
        id=str(row["id"]),
        channel=str(row["channel"]),
        title=str(row["title"]),
        active_model=str(row.get("active_model") or ""),
        page_context_key=str(row.get("page_context_key") or ""),
        checkpoint_up_to_seq=int(row.get("checkpoint_up_to_seq") or 0),
        total_input_tokens=int(row.get("total_input_tokens") or 0),
        total_cached_tokens=int(row.get("total_cached_tokens") or 0),
        total_output_tokens=int(row.get("total_output_tokens") or 0),
        est_cost_cny=float(row.get("est_cost_cny") or 0.0),
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
    )


def _proposal_out(row: dict[str, Any]) -> AgentProposalOut:
    return AgentProposalOut(
        id=str(row["id"]),
        session_id=str(row.get("session_id") or ""),
        domain=str(row["domain"]),
        target_path=str(row["target_path"]),
        action_type=str(row["action_type"]),
        title=str(row["title"]),
        rationale=str(row.get("rationale") or ""),
        diff=dict(row.get("diff") or {}),
        base_epoch=dict(row.get("base_epoch") or {}),
        status=row["status"],
        decision_note=str(row.get("decision_note") or ""),
        created_at=str(row["created_at"]),
        decided_at=row.get("decided_at"),
        applied_at=row.get("applied_at"),
    )


@router.get("/status", response_model=AgentStatusOut, summary="Agent 运行态状态、模型配置与预算概览")
def agent_status(
    s: Settings = Depends(deps.settings),
    runtime: AgentRuntime = Depends(deps.agent_runtime),
    agent_store: AgentStore = Depends(deps.agent_store),
    vault_mgr: VaultManager = Depends(deps.vault_manager),
    evo: EvolutionEngine = Depends(deps.evolution_engine),
    today: date = Depends(deps.today),
):
    budget = agent_store.budget_summary(today_iso=today.isoformat())
    pending = len(agent_store.list_proposals(status="pending", limit=200))
    unread_alerts = len(agent_store.list_proactive_alerts(status="unread", limit=200))
    return AgentStatusOut(
        configured=runtime.router.is_configured,
        chat_model=s.agent_model_chat,
        compaction_model=s.agent_model_compaction,
        local_slot_configured=runtime.router.has_local_slot,
        mcp_http_enabled=s.mcp_http_enabled,
        mcp_readonly=s.mcp_readonly,
        tool_count=len(runtime.gateway.registry.list_specs()),
        daily_budget_cny=s.agent_daily_budget_cny,
        monthly_budget_cny=s.agent_monthly_budget_cny,
        today_cost_cny=float(budget["today"]["est_cost_cny"]),
        month_cost_cny=float(budget["month"]["est_cost_cny"]),
        pending_proposal_count=pending,
        feishu_enabled=s.feishu_configured,
        unread_alert_count=unread_alerts,
        vault_doc_count=len(vault_mgr.list_documents(limit=200)),
        active_skill_count=len(evo.list_skills(status="active")),
    )


@router.get("/sessions", response_model=AgentSessionListOut, summary="获取最近 Agent 对话会话列表")
def list_sessions(
    limit: int = Query(default=30, ge=1, le=100),
    agent_store: AgentStore = Depends(deps.agent_store),
):
    return AgentSessionListOut(items=[_session_out(r) for r in agent_store.list_sessions(limit=limit)])


@router.post("/sessions", status_code=201, response_model=AgentSessionOut, summary="创建新的 Agent 对话会话")
def create_session(
    body: AgentSessionCreateIn,
    s: Settings = Depends(deps.settings),
    agent_store: AgentStore = Depends(deps.agent_store),
):
    rec = agent_store.create_session(
        channel="web_drawer",
        title=body.title,
        active_model=s.agent_model_chat,
        page_context_key=body.page_context_key,
    )
    return _session_out(rec)


@router.get("/sessions/{session_id}/messages", response_model=AgentMessageListOut, summary="加载单个会话的对话历史与溯源胶囊")
def list_session_messages(
    session_id: str,
    agent_store: AgentStore = Depends(deps.agent_store),
):
    sess = agent_store.get_session(session_id)
    if sess is None:
        raise not_found(f"会话 {session_id}")
    msgs = [
        AgentMessageOut(
            id=m["id"],
            session_id=m["session_id"],
            seq=m["seq"],
            role=m["role"],
            content=m["content"],
            tool_name=m.get("tool_name") or "",
            token_usage=m.get("token_usage") or {},
            trace=m.get("trace") or {},
            created_at=m["created_at"],
        )
        for m in agent_store.list_messages(session_id)
        if m["role"] in {"user", "assistant"} and (m.get("content") or m["role"] == "user")
    ]
    return AgentMessageListOut(session=_session_out(sess), items=msgs)


@router.post("/sessions/{session_id}/messages", summary="发送对话消息并以 SSE 流式返回回复、工具调用与溯源胶囊")
def send_session_message(
    session_id: str,
    body: AgentMessageCreateIn,
    s: Settings = Depends(deps.settings),
    store: StateStore = Depends(deps.state),
    agent_store: AgentStore = Depends(deps.agent_store),
    cache: CacheStore = Depends(deps.cache_store),
    epoch_bus: EpochBus = Depends(deps.epoch_bus),
    snapshots: SnapshotManager = Depends(deps.snapshots),
    spillover: SpilloverManager = Depends(deps.spillover),
    vault_mgr: VaultManager = Depends(deps.vault_manager),
    evo: EvolutionEngine = Depends(deps.evolution_engine),
    runtime: AgentRuntime = Depends(deps.agent_runtime),
    w=Depends(deps.world),
    led=Depends(deps.ledger_optional),
    today: date = Depends(deps.today),
):
    if agent_store.get_session(session_id) is None:
        raise not_found(f"会话 {session_id}")

    ctx = ToolContext(
        world_provider=lambda: w,
        state=store,
        ledger_provider=lambda: led,
        settings=s,
        today_provider=lambda: today,
        epoch_bus=epoch_bus,
        cache=cache,
        snapshots=snapshots,
        spillover=spillover,
        agent_store=agent_store,
        vault_manager=vault_mgr,
        evolution_engine=evo,
        channel="web_drawer",
        session_id=session_id,
        readonly_mode=False,
    )

    def _event_stream():
        for ev in runtime.run_turn(
            session_id,
            body.content,
            ctx=ctx,
            page_context_key=body.page_context_key,
        ):
            yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        _event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/proposals", response_model=AgentProposalListOut, summary="查询 Tier 2 权威数据变更提案列表")
def list_proposals(
    status: str = Query(default="pending"),
    limit: int = Query(default=50, ge=1, le=200),
    agent_store: AgentStore = Depends(deps.agent_store),
):
    return AgentProposalListOut(items=[_proposal_out(r) for r in agent_store.list_proposals(status=status, limit=limit)])


@router.post("/proposals/{proposal_id}/decide", response_model=AgentProposalOut, summary="审批或驳回 Tier 2 权威数据变更提案")
def decide_proposal(
    proposal_id: str,
    body: AgentProposalDecideIn,
    agent_store: AgentStore = Depends(deps.agent_store),
    epoch_bus: EpochBus = Depends(deps.epoch_bus),
):
    prop = agent_store.get_proposal(proposal_id)
    if prop is None:
        raise not_found(f"提案 {proposal_id}")
    if prop["status"] != "pending":
        raise ApiError(409, "proposal_already_decided", f"提案当前状态为 {prop['status']}，不可重复审批")

    if body.decision == "approved":
        base_epoch = prop.get("base_epoch") or {}
        _, cur_epoch = epoch_bus.digest(("data_git", "ledger", "car", "house"))
        if base_epoch.get("data_git") and cur_epoch.get("data_git") != base_epoch.get("data_git"):
            stale_rec = agent_store.decide_proposal(
                proposal_id,
                decision="stale",
                note="数据仓版本已变更，该提案基于旧版事实，已自动标为过期",
            )
            raise ApiError(
                409,
                "proposal_stale",
                "数据仓在提案创建后已发生变更，为防止基于旧事实误改，已将该提案标为 stale，请重新生成",
                {"proposal": _proposal_out(stale_rec).model_dump(by_alias=True)} if stale_rec else None,
            )

    updated = agent_store.decide_proposal(proposal_id, decision=body.decision, note=body.note)
    assert updated is not None
    return _proposal_out(updated)


@router.get("/observability", response_model=AgentObservabilityOut, summary="观测面板：L1/L2/L3 缓存命中率、Epoch 版本、费用预算与最近审计")
def agent_observability(
    days: int = Query(default=7, ge=1, le=30),
    s: Settings = Depends(deps.settings),
    cache: CacheStore = Depends(deps.cache_store),
    epoch_bus: EpochBus = Depends(deps.epoch_bus),
    agent_store: AgentStore = Depends(deps.agent_store),
    today: date = Depends(deps.today),
):
    raw_metrics = cache.get_metrics(days=days, today_iso=today.isoformat())
    agg: dict[str, dict[str, int]] = {}
    for layer_name in ("L1_PREFIX", "L2_SNAP", "L3_TOOL", "L3_SPILL", "L3_IDEMP", "L4_DOC_CAS", "L7_EDGE"):
        agg[layer_name] = {"hits": 0, "misses": 0, "stale_hits": 0, "saved_tokens_est": 0, "saved_latency_ms": 0}
    for row in raw_metrics:
        b = agg.setdefault(
            str(row["layer"]),
            {"hits": 0, "misses": 0, "stale_hits": 0, "saved_tokens_est": 0, "saved_latency_ms": 0},
        )
        b["hits"] += int(row["hits"])
        b["misses"] += int(row["misses"])
        b["stale_hits"] += int(row["stale_hits"])
        b["saved_tokens_est"] += int(row["saved_tokens_est"])
        b["saved_latency_ms"] += int(row["saved_latency_ms"])

    layers: list[CacheLayerMetricOut] = []
    for layer_name, b in agg.items():
        total = b["hits"] + b["stale_hits"] + b["misses"]
        rate = round((b["hits"] + b["stale_hits"]) / total, 4) if total > 0 else 0.0
        layers.append(
            CacheLayerMetricOut(
                layer=layer_name,
                hits=b["hits"],
                misses=b["misses"],
                stale_hits=b["stale_hits"],
                hit_rate=rate,
                saved_tokens_est=b["saved_tokens_est"],
                saved_latency_ms=b["saved_latency_ms"],
            )
        )

    epochs_raw = epoch_bus.snapshot_all()
    epochs_out = [
        EpochStateOut(
            epoch_key=k,
            version=int(v["version"]),
            fingerprint=str(v.get("fingerprint") or ""),
            updated_at=str(v.get("updated_at") or ""),
        )
        for k, v in sorted(epochs_raw.items())
    ]
    recent = [
        AuditEntryOut(
            id=int(a["id"]),
            session_id=str(a.get("session_id") or ""),
            channel=str(a["channel"]),
            tool_name=str(a["tool_name"]),
            tier=str(a["tier"]),
            privacy_level=str(a["privacy_level"]),
            cache_outcome=str(a["cache_outcome"]),
            spilled=bool(a["spilled"]),
            dlp_redactions=int(a["dlp_redactions"]),
            epoch_digest=str(a.get("epoch_digest") or ""),
            latency_ms=int(a["latency_ms"]),
            status=str(a["status"]),
            error=str(a.get("error") or ""),
            created_at=str(a["created_at"]),
        )
        for a in agent_store.list_recent_audit(limit=25)
    ]
    return AgentObservabilityOut(
        cache_layers=layers,
        storage=cache.storage_stats(),
        epochs=epochs_out,
        budget=agent_store.budget_summary(today_iso=today.isoformat()),
        daily_budget_cny=s.agent_daily_budget_cny,
        monthly_budget_cny=s.agent_monthly_budget_cny,
        recent_audit=recent,
    )


@router.post("/cache/purge", response_model=CachePurgeOut, summary="手动清空 cache.db 并重新预热 L2 领域快照")
def purge_cache(
    cache: CacheStore = Depends(deps.cache_store),
    snapshots: SnapshotManager = Depends(deps.snapshots),
    store: StateStore = Depends(deps.state),
    w=Depends(deps.world),
    led=Depends(deps.ledger_optional),
    today: date = Depends(deps.today),
):
    cleared = cache.purge()
    warmed = snapshots.warm_all(
        world_provider=lambda: w,
        store=store,
        ledger_provider=lambda: led,
        today=today,
    )
    return CachePurgeOut(ok=True, cleared=cleared, warmed=warmed)


# ================================================================ Phase 2: 主动巡检与每周简报
def _mask_url(url: str | None) -> str:
    u = (url or "").strip()
    if not u:
        return ""
    parsed = urllib.parse.urlsplit(u)
    tail = u[-6:] if len(u) > 12 else "***"
    return f"{parsed.scheme}://{parsed.netloc}/...{tail}" if parsed.netloc else "***"


def _present_proactive_cfg(cfg: dict[str, Any], s: Settings) -> ProactiveConfigOut:
    eff_hook = (cfg.get("webhook_url") or "").strip() or (s.effective_proactive_webhook_url or "")
    return ProactiveConfigOut(
        enabled=bool(cfg.get("enabled", True)),
        daily_scan_time=str(cfg.get("daily_scan_time") or "09:30"),
        weekly_digest_enabled=bool(cfg.get("weekly_digest_enabled", True)),
        weekly_digest_day=int(cfg.get("weekly_digest_day", 6)),
        weekly_digest_time=str(cfg.get("weekly_digest_time") or "20:00"),
        anomaly_multiplier=float(cfg.get("anomaly_multiplier") or 2.5),
        anomaly_min_yuan=float(cfg.get("anomaly_min_yuan") or 200.0),
        deadline_horizon_days=int(cfg.get("deadline_horizon_days") or 14),
        webhook_configured=bool(eff_hook),
        webhook_url_masked=_mask_url(eff_hook),
        scheduler_active=bool(not s.demo and s.proactive_scheduler_enabled),
        feishu_enabled=s.feishu_configured,
        updated_at=str(cfg.get("updated_at") or ""),
    )


def _present_alert(row: dict[str, Any]) -> ProactiveAlertOut:
    return ProactiveAlertOut(
        id=str(row["id"]),
        kind=str(row["kind"]),
        severity=row["severity"],
        domain=str(row["domain"]),
        title=str(row["title"]),
        summary=str(row["summary"]),
        detail=dict(row.get("detail") or {}),
        status=row["status"],
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
    )


def _present_run(row: dict[str, Any]) -> ProactiveRunOut:
    return ProactiveRunOut(
        id=str(row["id"]),
        mode=str(row["mode"]),
        trigger=str(row["trigger"]),
        status=str(row["status"]),
        alerts_found=int(row["alerts_found"]),
        alerts_inserted=int(row["alerts_inserted"]),
        notified=bool(row["notified"]),
        summary=str(row.get("summary") or ""),
        started_at=str(row["started_at"]),
        finished_at=row.get("finished_at"),
    )


@router.get("/proactive", response_model=ProactiveOverviewOut, summary="主动巡检全景：调度配置、未读告警、重复订阅识别与本周简报预览")
def get_proactive_overview(
    status: str = Query(default="active"),
    s: Settings = Depends(deps.settings),
    store: StateStore = Depends(deps.state),
    agent_store: AgentStore = Depends(deps.agent_store),
    w=Depends(deps.world),
    led=Depends(deps.ledger_optional),
    today: date = Depends(deps.today),
):
    cfg = agent_store.get_proactive_config()
    alerts = [_present_alert(a) for a in agent_store.list_proactive_alerts(status=status, limit=50)]
    unread_count = len(agent_store.list_proactive_alerts(status="unread", limit=200))
    runs = [_present_run(r) for r in agent_store.list_proactive_runs(limit=15)]
    live_ledger = detect_ledger_anomalies(
        led,
        today=today,
        anomaly_multiplier=float(cfg.get("anomaly_multiplier") or 2.5),
        anomaly_min_yuan=float(cfg.get("anomaly_min_yuan") or 200.0),
    )
    digest = build_weekly_digest(w, store, led, today=today)
    return ProactiveOverviewOut(
        config=_present_proactive_cfg(cfg, s),
        unread_count=unread_count,
        alerts=alerts,
        runs=runs,
        subscriptions=live_ledger["subscriptions"],
        weekly_digest=digest,
    )


@router.put("/proactive/config", response_model=ProactiveConfigOut, summary="更新主动巡检与每周简报的定时周期、阈值与 Webhook")
def update_proactive_config(
    body: ProactiveConfigUpdateIn,
    s: Settings = Depends(deps.settings),
    agent_store: AgentStore = Depends(deps.agent_store),
    sched: ProactiveScheduler = Depends(deps.proactive_scheduler),
):
    cur = agent_store.get_proactive_config()
    saved = agent_store.save_proactive_config(
        enabled=cur["enabled"] if body.enabled is None else body.enabled,
        daily_scan_time=cur["daily_scan_time"] if body.daily_scan_time is None else body.daily_scan_time,
        weekly_digest_enabled=(
            cur["weekly_digest_enabled"] if body.weekly_digest_enabled is None else body.weekly_digest_enabled
        ),
        weekly_digest_day=cur["weekly_digest_day"] if body.weekly_digest_day is None else body.weekly_digest_day,
        weekly_digest_time=cur["weekly_digest_time"] if body.weekly_digest_time is None else body.weekly_digest_time,
        anomaly_multiplier=cur["anomaly_multiplier"] if body.anomaly_multiplier is None else body.anomaly_multiplier,
        anomaly_min_yuan=cur["anomaly_min_yuan"] if body.anomaly_min_yuan is None else body.anomaly_min_yuan,
        deadline_horizon_days=(
            cur["deadline_horizon_days"] if body.deadline_horizon_days is None else body.deadline_horizon_days
        ),
        webhook_url=cur.get("webhook_url", "") if body.webhook_url is None else body.webhook_url,
    )
    sched.wake()
    return _present_proactive_cfg(saved, s)


@router.post("/proactive/run", response_model=ProactiveRunOut, summary="手动触发一次异常巡检或每周复盘简报")
def trigger_proactive_run(
    body: ProactiveRunRequestIn,
    engine: ProactiveEngine = Depends(deps.proactive_engine),
):
    if body.mode == "weekly_digest":
        run = engine.run_weekly_digest(trigger="manual", notify=body.notify)
    else:
        run = engine.run_anomaly_scan(trigger="manual", notify=body.notify)
    return _present_run(run)


@router.patch("/proactive/alerts/{alert_id}", response_model=ProactiveAlertOut, summary="更新单条主动巡检告警状态（已读/已处理/忽略）")
def patch_proactive_alert(
    alert_id: str,
    body: ProactiveAlertPatchIn,
    agent_store: AgentStore = Depends(deps.agent_store),
):
    updated = agent_store.patch_proactive_alert(alert_id, status=body.status)
    if updated is None:
        raise not_found(f"告警 {alert_id}")
    return _present_alert(updated)


# ================================================================ Phase 3: 轻量文档域 Vault & L4 CAS
def _present_vault_doc(row: dict[str, Any]) -> VaultDocumentOut:
    return VaultDocumentOut(
        id=str(row["id"]),
        domain=str(row["domain"]),
        filename=str(row["filename"]),
        sha256=str(row["sha256"]),
        size_bytes=int(row["size_bytes"]),
        doc_date=row.get("doc_date"),
        tags=list(row.get("tags") or []),
        parser_version=str(row["parser_version"]),
        summary=str(row.get("summary") or ""),
        structured=dict(row.get("structured") or {}),
        cas_hit=bool(row.get("cas_hit")),
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
    )


@router.get("/vault", response_model=VaultOverviewOut, summary="轻量文档库全景：原件列表、健康跨年指标趋势与 L4 CAS 统计")
def get_vault_overview(
    domain: str | None = Query(default=None),
    vault_mgr: VaultManager = Depends(deps.vault_manager),
):
    docs = [_present_vault_doc(d) for d in vault_mgr.list_documents(domain=domain, limit=100)]
    return VaultOverviewOut(
        domains=list(ALLOWED_DOMAINS),
        documents=docs,
        health_trends=vault_mgr.health_trends(),
        cas_stats=vault_mgr.cas.stats(),
    )


@router.post("/vault/upload", status_code=201, response_model=VaultDocumentOut, summary="上传体检报告/保单/文档并走 L4 内容寻址解析入库")
async def upload_vault_document(
    file: Annotated[UploadFile, File()],
    domain: Annotated[str, Form()] = "health",
    doc_date: Annotated[str | None, Form()] = None,
    tags: Annotated[str, Form()] = "",
    vault_mgr: VaultManager = Depends(deps.vault_manager),
):
    data = await file.read(20 * 1024 * 1024 + 1)
    if len(data) > 20 * 1024 * 1024:
        raise ApiError(413, "file_too_large", "单个文档不能超过 20MB")
    tag_list = [x.strip() for x in tags.split(",") if x.strip()]
    try:
        doc = vault_mgr.ingest_bytes(
            domain=domain.strip(),
            filename=file.filename or "document.txt",
            data=data,
            doc_date=doc_date.strip() if doc_date else None,
            tags=tag_list,
        )
    except ValueError as exc:
        raise ApiError(422, "validation_failed", str(exc)) from exc
    return _present_vault_doc(doc)


@router.get("/vault/search", response_model=VaultSearchOut, summary="全文混合检索轻量文档库（L4 FTS5 + 关键词）")
def search_vault_documents(
    q: str = Query(default="", max_length=200),
    domain: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=50),
    vault_mgr: VaultManager = Depends(deps.vault_manager),
):
    hits = [
        VaultSearchHitOut(
            doc_id=str(h["doc_id"]),
            domain=str(h["domain"]),
            title=str(h["title"]),
            snippet=str(h["snippet"]),
            score=float(h.get("score") or 0.0),
        )
        for h in vault_mgr.search(q, domain=domain, limit=limit)
    ]
    return VaultSearchOut(query=q, hits=hits)


@router.delete("/vault/{doc_id}", response_model=VaultDeleteOut, summary="删除轻量文档库中的指定文档及索引")
def delete_vault_document(
    doc_id: str,
    vault_mgr: VaultManager = Depends(deps.vault_manager),
):
    if not vault_mgr.delete_document(doc_id):
        raise not_found(f"文档 {doc_id}")
    return VaultDeleteOut(ok=True, doc_id=doc_id)


# ================================================================ Phase 4: 受控自进化 & L7 边缘节点
def _present_skill(row: dict[str, Any]) -> EvolutionSkillOut:
    return EvolutionSkillOut(
        id=str(row["id"]),
        skill_key=str(row["skill_key"]),
        version=int(row["version"]),
        domain=str(row["domain"]),
        title=str(row["title"]),
        trigger_hint=str(row["trigger_hint"]),
        content_md=str(row["content_md"]),
        status=str(row["status"]),
        parent_version=int(row.get("parent_version") or 0),
        proposal_id=str(row.get("proposal_id") or ""),
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
    )


def _present_evo_proposal(row: dict[str, Any]) -> EvolutionProposalOut:
    return EvolutionProposalOut(
        id=str(row["id"]),
        skill_key=str(row["skill_key"]),
        domain=str(row["domain"]),
        proposal_kind=str(row["proposal_kind"]),
        title=str(row["title"]),
        rationale=str(row.get("rationale") or ""),
        current_md=str(row.get("current_md") or ""),
        proposed_md=str(row.get("proposed_md") or ""),
        trace_ids=list(row.get("trace_ids") or []),
        eval_report=dict(row.get("eval_report") or {}),
        status=str(row["status"]),
        decision_note=str(row.get("decision_note") or ""),
        created_at=str(row["created_at"]),
        decided_at=row.get("decided_at"),
    )


def _present_trace(row: dict[str, Any]) -> EvolutionTraceOut:
    return EvolutionTraceOut(
        id=str(row["id"]),
        session_id=str(row.get("session_id") or ""),
        domain=str(row["domain"]),
        kind=str(row["kind"]),
        original_output=str(row.get("original_output") or ""),
        user_correction=str(row["user_correction"]),
        distilled=bool(row.get("distilled")),
        created_at=str(row["created_at"]),
    )


def _present_edge_node(row: dict[str, Any]) -> EdgeNodeOut:
    return EdgeNodeOut(
        node_id=str(row["node_id"]),
        name=str(row["name"]),
        role=str(row["role"]),
        base_url=str(row.get("base_url") or ""),
        status=str(row["status"]),
        last_seen_at=row.get("last_seen_at"),
        latency_ms=row.get("latency_ms"),
        meta=dict(row.get("meta") or {}),
    )


@router.get("/evolution", response_model=EvolutionOverviewOut, summary="受控自进化与边缘节点全景：已激活 Skill、待审进化提案、纠错轨迹与 L7 边缘节点")
def get_evolution_overview(
    evo: EvolutionEngine = Depends(deps.evolution_engine),
    edge: EdgeManager = Depends(deps.edge_manager),
):
    skills = [_present_skill(s) for s in evo.list_skills(status="active")]
    proposals = [_present_evo_proposal(p) for p in evo.list_proposals(status="all", limit=50)]
    traces = [_present_trace(t) for t in evo.list_traces(limit=30)]
    nodes = [_present_edge_node(n) for n in edge.list_nodes()]
    outbox = [
        EdgeOutboxItemOut(
            id=str(o["id"]),
            node_id=str(o["node_id"]),
            idempotency_key=str(o["idempotency_key"]),
            action_type=str(o["action_type"]),
            status=str(o["status"]),
            attempts=int(o["attempts"]),
            last_error=str(o.get("last_error") or ""),
            created_at=str(o["created_at"]),
            dispatched_at=o.get("dispatched_at"),
        )
        for o in edge.list_outbox(status="all", limit=30)
    ]
    return EvolutionOverviewOut(
        skills=skills,
        proposals=proposals,
        traces=traces,
        edge_nodes=nodes,
        edge_outbox=outbox,
    )


@router.post("/evolution/traces", status_code=201, response_model=EvolutionTraceOut, summary="记录一条人工纠错轨迹，供周度 Skill 蒸馏")
def create_evolution_trace(
    body: EvolutionTraceCreateIn,
    evo: EvolutionEngine = Depends(deps.evolution_engine),
):
    rec = evo.record_trace(
        domain=body.domain.strip(),
        kind=body.kind,
        original_output=body.original_output,
        user_correction=body.user_correction,
    )
    return _present_trace(rec)


@router.post("/evolution/distill", response_model=EvolutionDistillOut, summary="立即触发一次纠错轨迹蒸馏并执行 Eval 安全门禁")
def distill_evolution_proposals(
    evo: EvolutionEngine = Depends(deps.evolution_engine),
):
    created = evo.distill_proposals(min_traces=1)
    return EvolutionDistillOut(
        created_count=len(created),
        proposals=[_present_evo_proposal(p) for p in created],
    )


@router.post("/evolution/proposals/{proposal_id}/decide", response_model=EvolutionProposalOut, summary="审批或驳回 Skill 进化提案（通过后自动晋升版本并刷新 skill_index Epoch）")
def decide_evolution_proposal(
    proposal_id: str,
    body: EvolutionProposalDecideIn,
    evo: EvolutionEngine = Depends(deps.evolution_engine),
):
    try:
        updated = evo.decide_proposal(proposal_id, decision=body.decision, note=body.note)
    except KeyError as exc:
        raise not_found(str(exc)) from exc
    except EvalGateError as exc:
        raise ApiError(422, "eval_gate_failed", str(exc)) from exc
    except ValueError as exc:
        raise ApiError(409, "invalid_state", str(exc)) from exc
    return _present_evo_proposal(updated)


@router.post("/evolution/skills/{skill_key}/rollback", response_model=EvolutionSkillOut, summary="一键回滚指定 Skill 到上一版本或指定历史版本")
def rollback_evolution_skill(
    skill_key: str,
    body: EvolutionRollbackIn,
    evo: EvolutionEngine = Depends(deps.evolution_engine),
):
    try:
        restored = evo.rollback_skill(skill_key, target_version=body.target_version)
    except (KeyError, ValueError) as exc:
        raise ApiError(400, "rollback_failed", str(exc)) from exc
    return _present_skill(restored)


@router.post("/edge/nodes/{node_id}/probe", response_model=EdgeNodeOut, summary="探测边缘节点（如本地 P0 模型推理机）健康状态与延迟")
def probe_edge_node(
    node_id: str,
    edge: EdgeManager = Depends(deps.edge_manager),
):
    try:
        res = edge.probe_node(node_id)
    except KeyError as exc:
        raise not_found(str(exc)) from exc
    return _present_edge_node(res)
