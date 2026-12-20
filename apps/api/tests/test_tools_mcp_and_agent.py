# -*- coding: utf-8 -*-
"""M2/M3 综合测试：18 个工具、幂等防重放、红线与 DLP、MCP 双传输、L1 前缀稳定性与 Agent SSE 运行时。"""
from __future__ import annotations

import io
import json
from datetime import date
from typing import Any

from fastapi.testclient import TestClient

from lifehub.agent import AgentRuntime, ModelRouter, ModelTurnResult, PromptPrefixBuilder
from lifehub.api.main import API_PREFIX, create_app
from lifehub.mcp import run_stdio_server
from lifehub.settings import DEMO_ROOT, Settings
from lifehub.tools import OutboundDLPFilter, ToolContext, ToolExecutionError


def _demo_settings(**kwargs: Any) -> Settings:
    defaults = dict(
        data_root=DEMO_ROOT,
        demo=True,
        state_db=None,
        web_dist=None,
        fixed_today=date(2026, 12, 10),
    )
    defaults.update(kwargs)
    return Settings(**defaults)


def _ctx_from_app(app, *, readonly: bool = False) -> ToolContext:
    s = app.state.settings
    from lifehub.sources import get_world

    return ToolContext(
        world_provider=lambda: get_world(s.data_root, s.demo),
        state=app.state.state,
        ledger_provider=lambda: app.state.ledger,
        settings=s,
        today_provider=lambda: s.fixed_today or date.today(),
        epoch_bus=app.state.epoch_bus,
        cache=app.state.cache_store,
        snapshots=app.state.snapshots,
        spillover=app.state.spillover,
        agent_store=app.state.agent_store,
        channel="test",
        session_id="sess_test",
        readonly_mode=readonly,
    )


def test_registry_has_18_sorted_tools_and_deterministic_hash():
    app = create_app(_demo_settings())
    specs = app.state.tool_registry.list_specs()
    names = [s.name for s in specs]
    assert len(specs) == 20
    assert names == sorted(names)
    assert app.state.tool_registry.schema_hash() == app.state.tool_registry.schema_hash()


def test_tool_gateway_idempotency_and_redlines():
    app = create_app(_demo_settings())
    gw = app.state.tool_gateway
    ctx = _ctx_from_app(app)

    # 1. 红线：禁止修改交易金额或日期
    try:
        gw.execute("ledger.apply_manual_edit", {"tx_id": 1, "amount_yuan": -1.0}, ctx=ctx)
        assert False, "应拦截非法金额修改"
    except ToolExecutionError as exc:
        assert exc.code == "redline_violation"

    # 2. 幂等重放：相同 idempotency_key 仅执行一次
    r1 = gw.execute(
        "ledger.apply_manual_edit",
        {"tx_id": 1, "note": "幂等测试备注", "confirmed": True},
        ctx=ctx,
        idempotency_key="idemp_tx1_001",
    )
    assert r1.cache_outcome == "bypass"
    assert r1.data["updated"] is True

    r2 = gw.execute(
        "ledger.apply_manual_edit",
        {"tx_id": 1, "note": "幂等测试备注", "confirmed": True},
        ctx=ctx,
        idempotency_key="idemp_tx1_001",
    )
    assert r2.cache_outcome == "idemp_replay"
    assert r2.data == r1.data

    # 同幂等键不同参数必须冲突报错
    try:
        gw.execute(
            "ledger.apply_manual_edit",
            {"tx_id": 1, "note": "被篡改参数"},
            ctx=ctx,
            idempotency_key="idemp_tx1_001",
        )
        assert False, "应报幂等冲突"
    except ToolExecutionError as exc:
        assert exc.code == "idempotency_conflict"

    # 3. 红线：提案路径逃逸拒绝
    try:
        gw.execute(
            "system.create_change_proposal",
            {"domain": "facts", "target_path": "../secret.yaml", "title": "bad", "diff": {"a": 1}},
            ctx=ctx,
        )
        assert False, "应拦截路径穿越"
    except ToolExecutionError as exc:
        assert exc.code == "redline_violation"

    # 4. 只读模式拒绝 T1/T2
    ro_ctx = _ctx_from_app(app, readonly=True)
    try:
        gw.execute("ledger.apply_manual_edit", {"tx_id": 1, "note": "ro"}, ctx=ro_ctx)
        assert False, "只读模式应拒绝 T1"
    except ToolExecutionError as exc:
        assert exc.code == "readonly_denied"


def test_outbound_dlp_filter_redacts_sensitive_patterns():
    # 全部为公开文档/测试标准伪造格式，不含任何真实信息
    sample = (
        "测试卡号 4111111111111111，证件 110101199001011234，"
        "令牌 sk-test1234567890abcdef，内网 192.168.10.20:8787，手机 13800138000"
    )
    redacted, count = OutboundDLPFilter.redact_text(sample)
    assert count == 5
    assert "[REDACTED_CARD]" in redacted
    assert "[REDACTED_ID]" in redacted
    assert "[REDACTED_SECRET]" in redacted
    assert "[REDACTED_HOST]" in redacted
    assert "[REDACTED_PHONE]" in redacted


def test_l1_prompt_prefix_byte_level_stability():
    app = create_app(_demo_settings())
    ctx = _ctx_from_app(app)
    snap, _ = app.state.snapshots.get(
        "facts_brief",
        world=ctx.world(),
        store=ctx.state,
        ledger=ctx.ledger(),
        today=ctx.today(),
    )
    builder = PromptPrefixBuilder(app.state.tool_registry)

    p1 = builder.build(
        facts_brief_md=snap["payload_md"],
        facts_epoch_digest=snap["epoch_digest"],
        today=date(2026, 12, 10),
        checkpoint_summary="",
        history_messages=[],
        user_input="先看买车方案",
        page_context_key="/car/select",
        now_hhmm="10:01",
    )
    p2 = builder.build(
        facts_brief_md=snap["payload_md"],
        facts_epoch_digest=snap["epoch_digest"],
        today=date(2026, 12, 10),
        checkpoint_summary="",
        history_messages=[{"role": "user", "content": "先看买车方案"}, {"role": "assistant", "content": "好的"}],
        user_input="再看买房推迟几个月",
        page_context_key="/house/plan",
        now_hhmm="10:45",
    )
    assert p1.prefix_hash == p2.prefix_hash
    assert p1.messages[0]["content"] == p2.messages[0]["content"]
    assert p1.messages[1]["content"] == p2.messages[1]["content"]


def test_mcp_stdio_and_http_transports():
    app = create_app(_demo_settings(mcp_http_enabled=True, mcp_token="demo_mcp_secret_token"))

    # 1. stdio 传输测试
    req_lines = "\n".join(
        [
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}}),
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}),
            json.dumps({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "facts.get_brief", "arguments": {}}}),
            json.dumps({"jsonrpc": "2.0", "id": 4, "method": "resources/list"}),
            json.dumps({"jsonrpc": "2.0", "id": 5, "method": "resources/read", "params": {"uri": "lifehub://snapshots/facts_brief"}}),
        ]
    ) + "\n"
    out = io.StringIO()
    rc = run_stdio_server(app.state.mcp_server, stdin=io.StringIO(req_lines), stdout=out)
    assert rc == 0
    resps = [json.loads(line) for line in out.getvalue().strip().splitlines()]
    assert len(resps) == 5
    assert resps[0]["result"]["serverInfo"]["name"] == "life-hub-mcp"
    assert len(resps[1]["result"]["tools"]) == 20
    assert resps[2]["result"]["isError"] is False
    assert len(resps[3]["result"]["resources"]) == 4
    assert "编译态个人事实基线" in resps[4]["result"]["contents"][0]["text"]

    # 2. Streamable HTTP /mcp 鉴权与调用测试
    client = TestClient(app)
    r_unauth = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"})
    assert r_unauth.status_code == 401

    r_ok = client.post(
        "/mcp",
        headers={"Authorization": "Bearer demo_mcp_secret_token"},
        json={"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "car.get_candidates_summary", "arguments": {}}},
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["result"]["isError"] is False


class _FakeProvider:
    def __init__(self, turns: list[ModelTurnResult]) -> None:
        self._turns = list(turns)
        self.calls = 0

    def chat(self, *, messages, tools=None, model="fake", temperature=0.2, timeout_seconds=90) -> ModelTurnResult:
        self.calls += 1
        if self._turns:
            return self._turns.pop(0)
        return ModelTurnResult(content="压缩摘要：已完成收支与买车复盘。", model=model, input_tokens=200, cached_input_tokens=100, output_tokens=50, est_cost_cny=0.0005)


def test_agent_runtime_sse_tool_calling_proposals_and_observability():
    app = create_app(_demo_settings())
    fake = _FakeProvider(
        [
            ModelTurnResult(
                content="",
                tool_calls=[
                    {
                        "id": "call_1",
                        "type": "function",
                        "function": {"name": "ledger.apply_manual_edit", "arguments": json.dumps({"tx_id": 1, "confirmed": True})},
                    },
                    {
                        "id": "call_2",
                        "type": "function",
                        "function": {
                            "name": "system.create_change_proposal",
                            "arguments": json.dumps(
                                {
                                    "domain": "facts",
                                    "target_path": "事实/个人画像.yaml",
                                    "title": "更新现金口径示例提案",
                                    "diff": {"before": 100, "after": 200},
                                }
                            ),
                        },
                    },
                ],
                model="fake-chat",
                input_tokens=1000,
                cached_input_tokens=800,
                output_tokens=100,
                est_cost_cny=0.001,
            ),
            ModelTurnResult(
                content="已确认交易 #1，并为您创建了待审批的事实更新提案。",
                tool_calls=[],
                model="fake-chat",
                input_tokens=1200,
                cached_input_tokens=1000,
                output_tokens=60,
                est_cost_cny=0.001,
            ),
        ]
    )
    app.state.model_router = ModelRouter(
        settings=app.state.settings,
        agent_store=app.state.agent_store,
        provider_override=fake,
    )
    app.state.agent_runtime = AgentRuntime(
        gateway=app.state.tool_gateway,
        agent_store=app.state.agent_store,
        router=app.state.model_router,
    )

    client = TestClient(app)
    r_sess = client.post(f"{API_PREFIX}/agent/sessions", json={"title": "联调会话", "pageContextKey": "/ledger/overview"})
    assert r_sess.status_code == 201
    sid = r_sess.json()["id"]

    r_sse = client.post(
        f"{API_PREFIX}/agent/sessions/{sid}/messages",
        json={"content": "确认第一笔交易并提议更新现金口径", "pageContextKey": "/ledger/overview"},
    )
    assert r_sse.status_code == 200
    events = [
        json.loads(line[6:])
        for line in r_sse.text.splitlines()
        if line.startswith("data: ")
    ]
    types = [e["type"] for e in events]
    assert "tool_start" in types
    assert "tool_end" in types
    assert "proposal_created" in types
    assert "ui_invalidate" in types
    assert "text_delta" in types
    assert "trace_summary" in types
    assert types[-1] == "done"

    inv_ev = next(e for e in events if e["type"] == "ui_invalidate")
    assert "ledger" in inv_ev["domains"]

    # 审批提案
    r_props = client.get(f"{API_PREFIX}/agent/proposals?status=pending")
    assert r_props.status_code == 200
    pid = r_props.json()["items"][0]["id"]
    r_dec = client.post(f"{API_PREFIX}/agent/proposals/{pid}/decide", json={"decision": "approved", "note": "同意"})
    assert r_dec.status_code == 200
    assert r_dec.json()["status"] == "approved"

    # 观测与清缓存
    r_obs = client.get(f"{API_PREFIX}/agent/observability")
    assert r_obs.status_code == 200
    obs = r_obs.json()
    l1 = next(x for x in obs["cacheLayers"] if x["layer"] == "L1_PREFIX")
    assert l1["hits"] >= 1
    assert l1["savedTokensEst"] >= 800

    r_purge = client.post(f"{API_PREFIX}/agent/cache/purge")
    assert r_purge.status_code == 200
    assert r_purge.json()["ok"] is True
    assert "facts_brief" in r_purge.json()["warmed"]


def test_agent_budget_circuit_breaker():
    app = create_app(_demo_settings(agent_daily_budget_cny=0.001))
    app.state.agent_store.record_budget_usage(
        model_id="fake",
        task_type="chat",
        input_tokens=1000,
        cached_input_tokens=0,
        output_tokens=100,
        est_cost_cny=0.005,
        usage_date="2026-12-10",
    )
    client = TestClient(app)
    r_sse = client.post(
        f"{API_PREFIX}/agent/sessions/sess_demo_welcome/messages",
        json={"content": "测试预算熔断"},
    )
    events = [json.loads(line[6:]) for line in r_sse.text.splitlines() if line.startswith("data: ")]
    assert events[0]["type"] == "error"
    assert events[0]["code"] == "budget_exceeded"
