# -*- coding: utf-8 -*-
"""Phase 2 综合测试：重复订阅识别、异常大额扣款检测、每周简报、飞书验签/白名单/去重/对话与交互卡片审批。"""
from __future__ import annotations

import hashlib
import json
from datetime import date

from fastapi.testclient import TestClient

from lifehub.agent import AgentRuntime, ModelRouter, ModelTurnResult
from lifehub.api.main import API_PREFIX, create_app
from lifehub.im import FeishuAdapter
from lifehub.ledger import connect
from lifehub.ledger_demo import seed_demo
from lifehub.proactive import detect_ledger_anomalies
from lifehub.settings import DEMO_ROOT, Settings


def _demo_settings(**kwargs):
    defaults = dict(
        data_root=DEMO_ROOT,
        demo=True,
        state_db=None,
        web_dist=None,
        fixed_today=date(2026, 12, 10),
    )
    defaults.update(kwargs)
    return Settings(**defaults)


def test_proactive_detects_recurring_subscriptions_and_spending_spikes():
    led = seed_demo(connect())
    try:
        # 注入 3 个月周期性云盘订阅扣费（每月 10 号 38 元）+ 跨平台重复扣费 + 1 笔大额异常餐饮支出
        with led.lock:
            led.conn.execute(
                "INSERT INTO transactions(platform, dedup_key, tx_time, amount, summary, counterparty, direction, category_auto, confirmed) "
                "VALUES(?,?,?,?,?,?,?,?,1)",
                ("alipay", "sub_1", "2026-10-10 08:00:00", -38.0, "示例云存储会员", "云盘服务商", "expense", "订阅",),
            )
            led.conn.execute(
                "INSERT INTO transactions(platform, dedup_key, tx_time, amount, summary, counterparty, direction, category_auto, confirmed) "
                "VALUES(?,?,?,?,?,?,?,?,1)",
                ("alipay", "sub_2", "2026-11-10 08:00:00", -38.0, "示例云存储会员", "云盘服务商", "expense", "订阅",),
            )
            led.conn.execute(
                "INSERT INTO transactions(platform, dedup_key, tx_time, amount, summary, counterparty, direction, category_auto, confirmed) "
                "VALUES(?,?,?,?,?,?,?,?,1)",
                ("wechat", "sub_2_dup", "2026-11-12 08:00:00", -38.0, "示例云存储会员", "云盘服务商", "expense", "订阅",),
            )
            led.conn.execute(
                "INSERT INTO transactions(platform, dedup_key, tx_time, amount, summary, counterparty, direction, category_auto, confirmed) "
                "VALUES(?,?,?,?,?,?,?,?,1)",
                ("alipay", "sub_3", "2026-12-09 08:00:00", -38.0, "示例云存储会员", "云盘服务商", "expense", "订阅",),
            )
            # 几笔正常餐饮基线 + 1 笔大额异常餐饮支出
            for idx, day_s in enumerate(("2026-11-01", "2026-11-15", "2026-11-28", "2026-12-03"), start=1):
                led.conn.execute(
                    "INSERT INTO transactions(platform, dedup_key, tx_time, amount, summary, counterparty, direction, category_auto, confirmed) "
                    "VALUES(?,?,?,?,?,?,?,?,1)",
                    ("alipay", f"food_base_{idx}", f"{day_s} 12:00:00", -45.0, "日常工作餐", "快餐店", "expense", "餐饮",),
                )
            led.conn.execute(
                "INSERT INTO transactions(platform, dedup_key, tx_time, amount, summary, counterparty, direction, category_auto, confirmed) "
                "VALUES(?,?,?,?,?,?,?,?,1)",
                ("alipay", "spike_1", "2026-12-08 19:30:00", -1800.0, "聚餐宴请示例", "示例大酒楼", "expense", "餐饮",),
            )
            led.conn.commit()

        res = detect_ledger_anomalies(led, today=date(2026, 12, 10))
        assert res["connected"] is True
        subs = [s for s in res["subscriptions"] if "云盘服务商" in s["label"]]
        assert len(subs) == 1
        assert subs[0]["avg_monthly_yuan"] == 38.0
        assert subs[0]["possible_duplicate"] is True

        spikes = [s for s in res["spikes"] if s["amount_yuan"] == 1800.0]
        assert len(spikes) == 1
        assert spikes[0]["ratio"] >= 2.5
    finally:
        led.conn.close()


def test_proactive_api_scan_dedup_config_and_weekly_digest():
    app = create_app(_demo_settings())
    client = TestClient(app)

    r_get = client.get(f"{API_PREFIX}/agent/proactive")
    assert r_get.status_code == 200
    body = r_get.json()
    assert "weeklyDigest" in body
    assert body["config"]["dailyScanTime"] == "09:30"

    # 更新巡检配置
    r_put = client.put(
        f"{API_PREFIX}/agent/proactive/config",
        json={"dailyScanTime": "08:45", "weeklyDigestDay": 5, "anomalyMultiplier": 3.0},
    )
    assert r_put.status_code == 200
    assert r_put.json()["dailyScanTime"] == "08:45"
    assert r_put.json()["weeklyDigestDay"] == 5

    # 连续执行两次异常巡检，第二次必须按 fingerprint 去重，alertsInserted == 0
    r_run1 = client.post(f"{API_PREFIX}/agent/proactive/run", json={"mode": "anomaly_scan", "notify": False})
    assert r_run1.status_code == 200
    r_run2 = client.post(f"{API_PREFIX}/agent/proactive/run", json={"mode": "anomaly_scan", "notify": False})
    assert r_run2.status_code == 200
    assert r_run2.json()["alertsInserted"] == 0

    # 手动生成每周简报
    r_dig = client.post(f"{API_PREFIX}/agent/proactive/run", json={"mode": "weekly_digest", "notify": False})
    assert r_dig.status_code == 200
    assert r_dig.json()["mode"] == "weekly_digest"

    # 标记告警已读
    alerts = client.get(f"{API_PREFIX}/agent/proactive").json()["alerts"]
    assert len(alerts) >= 1
    aid = alerts[0]["id"]
    r_patch = client.patch(f"{API_PREFIX}/agent/proactive/alerts/{aid}", json={"status": "resolved"})
    assert r_patch.status_code == 200
    assert r_patch.json()["status"] == "resolved"


class _FakeFeishuLLM:
    def __init__(self) -> None:
        self._step = 0

    def chat(self, *, messages, tools=None, model="fake", temperature=0.2, timeout_seconds=90) -> ModelTurnResult:
        self._step += 1
        if self._step == 1:
            return ModelTurnResult(
                content="",
                tool_calls=[
                    {
                        "id": "fc_1",
                        "type": "function",
                        "function": {
                            "name": "system.create_change_proposal",
                            "arguments": json.dumps(
                                {
                                    "domain": "facts",
                                    "target_path": "事实/个人画像.yaml",
                                    "title": "飞书测试提案",
                                    "diff": {"before": 1000, "after": 1200},
                                }
                            ),
                        },
                    }
                ],
                model=model,
                input_tokens=500,
                cached_input_tokens=400,
                output_tokens=60,
                est_cost_cny=0.0005,
            )
        return ModelTurnResult(
            content="已收到你的飞书指令，并生成待审批提案卡片。",
            tool_calls=[],
            model=model,
            input_tokens=600,
            cached_input_tokens=500,
            output_tokens=40,
            est_cost_cny=0.0005,
        )


def test_feishu_webhook_security_chat_dedup_and_card_approval():
    app = create_app(
        _demo_settings(
            feishu_enabled=True,
            feishu_verification_token="verify_tok_demo",
            feishu_encrypt_key="enc_key_demo",
            feishu_allowed_open_ids=("ou_allowed_owner",),
        )
    )
    app.state.model_router = ModelRouter(
        settings=app.state.settings,
        agent_store=app.state.agent_store,
        provider_override=_FakeFeishuLLM(),
    )
    app.state.agent_runtime = AgentRuntime(
        gateway=app.state.tool_gateway,
        agent_store=app.state.agent_store,
        router=app.state.model_router,
    )
    sent_replies: list[tuple[str, str, dict]] = []
    app.state.feishu_adapter = FeishuAdapter(
        settings=app.state.settings,
        agent_store=app.state.agent_store,
        cache_store=app.state.cache_store,
        epoch_bus=app.state.epoch_bus,
        runtime=app.state.agent_runtime,
        context_factory=app.state.feishu_adapter.context_factory,
        sender=lambda mid, mtype, content: sent_replies.append((mid, mtype, content)) or True,
        async_dispatch=False,
    )
    client = TestClient(app)

    def _signed_post(path: str, payload: dict):
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        ts = "1700000000"
        nonce = "nonce123"
        sig = hashlib.sha256((ts + nonce + "enc_key_demo").encode("utf-8") + raw).hexdigest()
        return client.post(
            path,
            content=raw,
            headers={
                "Content-Type": "application/json",
                "X-Lark-Request-Timestamp": ts,
                "X-Lark-Request-Nonce": nonce,
                "X-Lark-Signature": sig,
            },
        )

    # 1. 错误签名拒绝 (401)
    r_badsig = client.post(
        f"{API_PREFIX}/im/feishu/webhook",
        json={"type": "url_verification", "token": "verify_tok_demo", "challenge": "abc"},
        headers={"X-Lark-Request-Timestamp": "1", "X-Lark-Request-Nonce": "2", "X-Lark-Signature": "bad"},
    )
    assert r_badsig.status_code == 401

    # 2. URL Verification 握手通过
    r_chal = _signed_post(
        f"{API_PREFIX}/im/feishu/webhook",
        {"type": "url_verification", "token": "verify_tok_demo", "challenge": "hello_feishu"},
    )
    assert r_chal.status_code == 200
    assert r_chal.json()["challenge"] == "hello_feishu"

    # 3. 非白名单用户拒绝 (403)
    r_forbid = _signed_post(
        f"{API_PREFIX}/im/feishu/webhook",
        {
            "header": {"event_id": "ev_forbid", "event_type": "im.message.receive_v1", "token": "verify_tok_demo"},
            "event": {
                "sender": {"sender_id": {"open_id": "ou_stranger"}},
                "message": {"message_id": "om_1", "message_type": "text", "content": json.dumps({"text": "你好"})},
            },
        },
    )
    assert r_forbid.status_code == 403

    # 4. 合法白名单用户私信 -> 触发 Agent + 发出文本回复与交互审批卡片
    ev_payload = {
        "header": {"event_id": "ev_chat_001", "event_type": "im.message.receive_v1", "token": "verify_tok_demo"},
        "event": {
            "sender": {"sender_id": {"open_id": "ou_allowed_owner"}},
            "message": {
                "message_id": "om_100",
                "message_type": "text",
                "content": json.dumps({"text": "@_user_1 帮我提议更新个人画像现金口径"}),
            },
        },
    }
    r_chat = _signed_post(f"{API_PREFIX}/im/feishu/webhook", ev_payload)
    assert r_chat.status_code == 200
    assert len(sent_replies) == 2
    assert sent_replies[0][1] == "text"
    assert sent_replies[1][1] == "interactive"

    # 5. 同 event_id 重试投递必须 24h 幂等去重
    r_dup = _signed_post(f"{API_PREFIX}/im/feishu/webhook", ev_payload)
    assert r_dup.status_code == 200
    assert r_dup.json().get("deduped") is True
    assert len(sent_replies) == 2

    # 6. 点击飞书交互卡片「批准提案」按钮 -> 状态更新为 approved
    pending = app.state.agent_store.list_proposals(status="pending")
    assert len(pending) == 1
    pid = pending[0]["id"]
    r_card = _signed_post(
        f"{API_PREFIX}/im/feishu/card-action",
        {
            "token": "verify_tok_demo",
            "open_id": "ou_allowed_owner",
            "action": {"value": {"proposal_id": pid, "decision": "approved"}},
        },
    )
    assert r_card.status_code == 200
    assert "card" in r_card.json()
    assert app.state.agent_store.get_proposal(pid)["status"] == "approved"
