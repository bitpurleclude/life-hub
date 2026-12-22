# -*- coding: utf-8 -*-
"""收支与账本复核域工具（收拢自助理账闭环，严守只写 manual_edits 人工位红线）。"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from lifehub.core.finance import round_fen
from lifehub.ledger import EFF_CATEGORY, EFF_DIRECTION, PENDING_SQL, TX_JOIN
from lifehub.tools.gateway import ToolExecutionError
from lifehub.tools.privacy import PrivacyProjector
from lifehub.tools.registry import ToolContext, ToolRegistry, ToolSpec

_FORBIDDEN_TX_MUTATION_KEYS = {"amount", "amount_yuan", "tx_time", "date", "platform", "order_no", "raw", "balance"}


def _require_ledger(ctx: ToolContext):
    led = ctx.ledger()
    if led is None:
        raise ToolExecutionError("ledger_not_connected", "账本尚未接入（请先配置 LIFEHUB_LEDGER_DB）")
    return led


def _ledger_get_overview(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    snap, _ = ctx.snapshots.get(
        "ledger_rolling_overview",
        world=ctx.world(),
        store=ctx.state,
        ledger=ctx.ledger(),
        today=ctx.today(),
    )
    return {"epoch_digest": snap["epoch_digest"], "overview": snap["payload"]}


def _ledger_query_transactions(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    led = _require_ledger(ctx)
    limit = max(1, min(500, int(args.get("limit") or 200)))
    res = led.transactions(
        month=args.get("month"),
        platform=args.get("platform"),
        category=args.get("category"),
        direction=args.get("direction"),
        status=args.get("status"),
        q=args.get("q"),
        date=args.get("date"),
        page=1,
        page_size=limit,
    )
    raw_items = res.get("items") or []
    min_amt = args.get("min_amount_yuan")
    max_amt = args.get("max_amount_yuan")
    projected: list[dict[str, Any]] = []
    for row in raw_items:
        p = PrivacyProjector.project_transaction(row, include_links=False)
        amt_abs = abs(float(p.get("amount_yuan") or 0.0))
        if min_amt is not None and amt_abs < float(min_amt):
            continue
        if max_amt is not None and amt_abs > float(max_amt):
            continue
        projected.append(p)

    exp_sum = round_fen(sum(-float(r["amount_yuan"]) for r in projected if r.get("direction") == "expense"))
    inc_sum = round_fen(sum(float(r["amount_yuan"]) for r in projected if r.get("direction") == "income"))
    cats: dict[str, dict[str, Any]] = {}
    for r in projected:
        ck = str(r.get("category") or "未分类")
        b = cats.setdefault(ck, {"category": ck, "count": 0, "sum_yuan": 0.0})
        b["count"] += 1
        b["sum_yuan"] = round_fen(b["sum_yuan"] + abs(float(r.get("amount_yuan") or 0.0)))
    top_cats = sorted(cats.values(), key=lambda x: x["sum_yuan"], reverse=True)[:8]
    summary = {
        "matched_in_db": int(res.get("total") or len(projected)),
        "returned_count": len(projected),
        "expense_sum_yuan": exp_sum,
        "income_sum_yuan": inc_sum,
        "top_categories": top_cats,
    }
    envelope, _ = ctx.spillover.maybe_spill(
        tool_name="ledger.query_transactions",
        rows=projected,
        summary=summary,
    )
    return envelope


def _ledger_get_review_queue(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    led = _require_ledger(ctx)
    limit = max(1, min(200, int(args.get("limit") or 100)))
    rows = led.scoped(PENDING_SQL, order="t.tx_time DESC, t.id DESC", limit=limit)
    projected = [PrivacyProjector.project_transaction(r, include_links=False) for r in rows]
    summary = {
        "pending_total": led.pending_count(),
        "returned_count": len(projected),
    }
    envelope, _ = ctx.spillover.maybe_spill(
        tool_name="ledger.get_review_queue",
        rows=projected,
        summary=summary,
    )
    return envelope


def _ledger_get_tx_detail(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    led = _require_ledger(ctx)
    tx_id = int(args["tx_id"])
    row = led.get(tx_id, with_links=True)
    if row is None:
        raise ToolExecutionError("not_found", f"交易 #{tx_id} 不存在")
    return {"transaction": PrivacyProjector.project_transaction(row, include_links=True)}


def _ledger_get_recon_status(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    led = _require_ledger(ctx)
    info = led.imports_info()
    last = info.get("last_recon")
    return {
        "pending_count": led.pending_count(),
        "last_recon": last,
        "recent_imports": (info.get("history") or [])[:10],
    }


def _ledger_apply_manual_edit(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    forbidden_found = sorted(_FORBIDDEN_TX_MUTATION_KEYS.intersection(args.keys()))
    if forbidden_found:
        raise ToolExecutionError(
            "redline_violation",
            f"红线拒绝：禁止修改原始交易核心字段（{', '.join(forbidden_found)}），仅允许写入 manual_edits 人工覆写位",
        )
    led = _require_ledger(ctx)
    tx_id = int(args["tx_id"])
    category = args.get("category")
    note = args.get("note")
    confirmed = None if args.get("confirmed") is None else (1 if args["confirmed"] else 0)
    duplicate_of = None if args.get("duplicate_of") is None else int(args["duplicate_of"])
    clear_dup = bool(args.get("clear_dup", False))
    try:
        updated = led.patch(
            tx_id,
            category=category,
            note=note,
            confirmed=confirmed,
            duplicate_of=duplicate_of,
            clear_dup=clear_dup,
        )
    except ValueError as exc:
        raise ToolExecutionError("invalid_change", str(exc)) from exc
    if updated is None:
        raise ToolExecutionError("not_found", f"交易 #{tx_id} 不存在")
    ctx.epoch_bus.bump("ledger")
    return {
        "updated": True,
        "transaction": PrivacyProjector.project_transaction(updated, include_links=True),
    }


def _ledger_run_recon(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    led = _require_ledger(ctx)
    if ctx.settings.demo:
        last = led.demo_recon()
        ctx.epoch_bus.bump("ledger")
        return {"mode": "demo", "recon": last}
    # 真实模式执行轻量账本勾稽巡检：统计待确认、未分类支出与缺内容键记录，并写入 recon_runs
    pending_cnt = led.pending_count()
    uncat = led.q1(
        f"SELECT COUNT(*) AS n FROM transactions t {TX_JOIN} "
        f"WHERE COALESCE({EFF_CATEGORY}, '') = '' AND {EFF_DIRECTION} = 'expense'"
    )
    uncat_cnt = int(uncat["n"]) if uncat else 0
    findings: list[dict[str, str]] = []
    if pending_cnt > 0:
        findings.append({"level": "warn", "code": "pending_confirm", "message": f"仍有 {pending_cnt} 笔交易待人工确认"})
    if uncat_cnt > 0:
        findings.append({"level": "warn", "code": "uncategorized_expense", "message": f"有 {uncat_cnt} 笔支出缺少类目"})
    ok = 1 if all(f["level"] != "error" for f in findings) else 0
    ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with led.lock:
        cur = led.conn.execute(
            "INSERT INTO recon_runs(ts, ok, summary) VALUES(?,?,?)",
            (ts, ok, f'{{"pending":{pending_cnt},"uncategorized":{uncat_cnt}}}'),
        )
        run_id = int(cur.lastrowid)
        for f in findings:
            led.conn.execute(
                "INSERT INTO recon_findings(run_id, level, code, message, detail) VALUES(?,?,?,?,?)",
                (run_id, f["level"], f["code"], f["message"], ""),
            )
        led.conn.commit()
    ctx.epoch_bus.bump("ledger")
    return {"mode": "real", "recon": {"ts": ts, "ok": bool(ok), "findings": findings}}


def register_ledger_tools(registry: ToolRegistry) -> None:
    registry.register(
        ToolSpec(
            name="ledger.get_overview",
            domain="ledger",
            description="获取账本近 12 个月收支趋势、储蓄率、类目占比、待确认数与最新勾稽状态（L2 快照）。",
            tier="T0",
            privacy_level="P1",
            cache_policy="DOMAIN_READ",
            epoch_deps=("ledger",),
            input_schema={"type": "object", "properties": {}, "additionalProperties": False},
            handler=_ledger_get_overview,
        )
    )
    registry.register(
        ToolSpec(
            name="ledger.query_transactions",
            domain="ledger",
            description="按月份/日期/平台/类目/收支方向/状态/金额区间/关键词检索脱敏交易流水（结果超阈值自动溢出缓存）。",
            tier="T0",
            privacy_level="P1",
            cache_policy="DOMAIN_READ",
            epoch_deps=("ledger",),
            input_schema={
                "type": "object",
                "properties": {
                    "month": {"type": "string", "description": "YYYY-MM"},
                    "date": {"type": "string", "description": "YYYY-MM-DD"},
                    "platform": {"type": "string"},
                    "category": {"type": "string"},
                    "direction": {"type": "string", "enum": ["expense", "income", "transfer", "net0", "excluded"]},
                    "status": {"type": "string", "enum": ["confirmed", "pending", "duplicate"]},
                    "q": {"type": "string", "description": "摘要/对手方关键词"},
                    "min_amount_yuan": {"type": "number"},
                    "max_amount_yuan": {"type": "number"},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 500, "default": 200},
                },
                "additionalProperties": False,
            },
            handler=_ledger_query_transactions,
        )
    )
    registry.register(
        ToolSpec(
            name="ledger.get_review_queue",
            domain="ledger",
            description="获取待人工复核/待确认的交易队列（脱敏投影 + 溢出保护）。",
            tier="T0",
            privacy_level="P1",
            cache_policy="DOMAIN_READ",
            epoch_deps=("ledger",),
            input_schema={
                "type": "object",
                "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 200, "default": 100}},
                "additionalProperties": False,
            },
            handler=_ledger_get_review_queue,
        )
    )
    registry.register(
        ToolSpec(
            name="ledger.get_tx_detail",
            domain="ledger",
            description="查看单笔交易的脱敏详情及其关联关系网（tx_links）。",
            tier="T0",
            privacy_level="P1",
            cache_policy="DOMAIN_READ",
            epoch_deps=("ledger",),
            input_schema={
                "type": "object",
                "required": ["tx_id"],
                "properties": {"tx_id": {"type": "integer", "minimum": 1}},
                "additionalProperties": False,
            },
            handler=_ledger_get_tx_detail,
        )
    )
    registry.register(
        ToolSpec(
            name="ledger.get_recon_status",
            domain="ledger",
            description="查看账本最近一次勾稽报告、异常发现与近期导入记录。",
            tier="T0",
            privacy_level="P1",
            cache_policy="DOMAIN_READ",
            epoch_deps=("ledger",),
            input_schema={"type": "object", "properties": {}, "additionalProperties": False},
            handler=_ledger_get_recon_status,
        )
    )
    registry.register(
        ToolSpec(
            name="ledger.apply_manual_edit",
            domain="ledger",
            description="修改单笔交易的人工覆写位（仅允许类目/备注/确认状态/重复标记，绝不修改原始金额或日期）。",
            tier="T1",
            privacy_level="P1",
            cache_policy="MUTATION",
            epoch_deps=("ledger",),
            ui_invalidate_domains=("ledger",),
            input_schema={
                "type": "object",
                "required": ["tx_id"],
                "properties": {
                    "tx_id": {"type": "integer", "minimum": 1},
                    "category": {"type": "string"},
                    "note": {"type": "string"},
                    "confirmed": {"type": "boolean"},
                    "duplicate_of": {"type": "integer", "minimum": 1},
                    "clear_dup": {"type": "boolean"},
                    "idempotency_key": {"type": "string", "description": "可选幂等键，防止重复提交"},
                },
                "additionalProperties": True,
            },
            handler=_ledger_apply_manual_edit,
        )
    )
    registry.register(
        ToolSpec(
            name="ledger.run_recon",
            domain="ledger",
            description="触发一次账本勾稽核对并刷新账本缓存版本。",
            tier="T1",
            privacy_level="P1",
            cache_policy="MUTATION",
            epoch_deps=("ledger",),
            ui_invalidate_domains=("ledger",),
            input_schema={
                "type": "object",
                "properties": {"idempotency_key": {"type": "string"}},
                "additionalProperties": False,
            },
            handler=_ledger_run_recon,
        )
    )
