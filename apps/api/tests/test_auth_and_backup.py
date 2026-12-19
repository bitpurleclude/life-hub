# -*- coding: utf-8 -*-
"""第 27 & 28 项回归测试：启动 SQLite 在线备份轮转、非本机鉴权与 CSRF Origin/Referer 防护。"""
from __future__ import annotations

import base64
import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from lifehub.api.main import API_PREFIX, create_app
from lifehub.auth import SESSION_COOKIE_NAME, hash_password, verify_password
from lifehub.backup import backup_sqlite_db
from lifehub.settings import DEMO_ROOT, Settings
from lifehub.state import StateStore


def test_sqlite_online_backup_rotates_and_runs_on_real_startup(tmp_path: Path):
    state_db = tmp_path / "state.db"
    st = StateStore(state_db)
    st.set("t1", "done", "已确认")
    st.conn.close()

    bdir = tmp_path / "backup"
    for _ in range(4):
        backup_sqlite_db(state_db, bdir, keep=2)
    files = sorted(bdir.glob("state_*.db"))
    assert len(files) == 2

    # 验证备份出来的库完整可读
    conn = sqlite3.connect(files[-1])
    row = conn.execute("SELECT status, resolution FROM task_state WHERE task_id='t1'").fetchone()
    conn.close()
    assert row == ("done", "已确认")

    # 真实模式启动 create_app 时自动备份 state.db
    create_app(Settings(data_root=DEMO_ROOT, demo=False, state_db=state_db, web_dist=None))
    assert len(list(bdir.glob("state_*.db"))) >= 2


def test_lan_auth_requires_token_and_allows_bearer_header_basic():
    token = "test-secret-token-xyz"
    app_with_tok = create_app(Settings(data_root=DEMO_ROOT, demo=True, state_db=None, web_dist=None, api_token=token))
    lan = TestClient(app_with_tok, client=("192.168.3.50", 54321))

    # 非回环无 token -> 401
    r_unauth = lan.get(f"{API_PREFIX}/meta")
    assert r_unauth.status_code == 401 and r_unauth.json()["error"]["code"] == "unauthorized"

    # 错误 token -> 401
    assert lan.get(f"{API_PREFIX}/meta", headers={"Authorization": "Bearer wrong"}).status_code == 401

    # Bearer / X-API-Token / Basic 三种方式均放行
    assert lan.get(f"{API_PREFIX}/meta", headers={"Authorization": f"Bearer {token}"}).status_code == 200
    assert lan.get(f"{API_PREFIX}/meta", headers={"X-API-Token": token}).status_code == 200
    basic = base64.b64encode(f"user:{token}".encode("utf-8")).decode("ascii")
    assert lan.get(f"{API_PREFIX}/meta", headers={"Authorization": f"Basic {basic}"}).status_code == 200

    # 未配置 LIFEHUB_API_TOKEN 时，非回环一律 401
    app_no_tok = create_app(Settings(data_root=DEMO_ROOT, demo=True, state_db=None, web_dist=None, api_token=None))
    lan_no_tok = TestClient(app_no_tok, client=("192.168.3.50", 54321))
    assert lan_no_tok.get(f"{API_PREFIX}/meta").status_code == 401

    # 本机回环免鉴权
    loopback = TestClient(app_no_tok, client=("127.0.0.1", 54321))
    assert loopback.get(f"{API_PREFIX}/meta").status_code == 200


def test_csrf_origin_and_referer_guard_on_write_requests():
    app = create_app(Settings(data_root=DEMO_ROOT, demo=True, state_db=None, web_dist=None))
    c = TestClient(app, base_url="http://127.0.0.1:8787")
    tid = c.get(f"{API_PREFIX}/tasks").json()["items"][0]["id"]

    # 跨站 Origin 写请求 -> 403
    r_bad_origin = c.patch(
        f"{API_PREFIX}/tasks/{tid}",
        json={"status": "done"},
        headers={"Origin": "http://evil.example"},
    )
    assert r_bad_origin.status_code == 403 and r_bad_origin.json()["error"]["code"] == "forbidden_origin"

    # 跨站 Referer 写请求 -> 403
    r_bad_ref = c.patch(
        f"{API_PREFIX}/tasks/{tid}",
        json={"status": "done"},
        headers={"Referer": "http://evil.example/page"},
    )
    assert r_bad_ref.status_code == 403

    # 同源 Origin 或无 Origin（如 curl）允许
    r_ok = c.patch(
        f"{API_PREFIX}/tasks/{tid}",
        json={"status": "done"},
        headers={"Origin": "http://127.0.0.1:8787"},
    )
    assert r_ok.status_code == 200


def test_scrypt_password_hash_and_verify():
    h = hash_password("MyStrongPass!2026")
    assert h.startswith("scrypt$")
    assert verify_password("MyStrongPass!2026", h) is True
    assert verify_password("wrong-pass", h) is False
    assert verify_password("MyStrongPass!2026", "invalid-format") is False


def test_require_auth_blocks_loopback_proxy_and_supports_cookie_session_lifecycle(tmp_path: Path):
    pwd_hash = hash_password("SecurePass#123")
    state_db = tmp_path / "state.db"
    settings = Settings(
        data_root=DEMO_ROOT,
        demo=True,
        state_db=state_db,
        web_dist=None,
        require_auth=True,
        auth_username="owner",
        auth_password_hash=pwd_hash,
        cookie_secure=False,
        disable_docs=True,
        trust_proxy_headers=True,
    )
    app = create_app(settings)
    # 模拟本机 Nginx 反代：peer 为 127.0.0.1，Host 为公网 IP 非标端口
    c = TestClient(app, client=("127.0.0.1", 43210), base_url="http://203.0.113.10:8443")

    # 1. 健康检查可用；未登录时 /api/docs 与 openapi.json 均被鉴权拦截（401）
    assert c.get("/healthz").status_code == 200
    assert c.get("/api/docs").status_code == 401
    assert c.get(f"{API_PREFIX}/openapi.json").status_code == 401

    # 2. 即使 peer=127.0.0.1，未登录访问业务接口一律 401
    st0 = c.get(f"{API_PREFIX}/auth/status")
    assert st0.status_code == 200
    assert st0.json() == {"authRequired": True, "authenticated": False, "username": None}
    assert c.get(f"{API_PREFIX}/meta").status_code == 401
    assert c.get(f"{API_PREFIX}/overview").status_code == 401

    # 3. 错误密码返回 401
    r_bad = c.post(
        f"{API_PREFIX}/auth/login",
        json={"username": "owner", "password": "wrong"},
        headers={"Origin": "http://203.0.113.10:8443", "X-Real-IP": "1.2.3.4"},
    )
    assert r_bad.status_code == 401 and r_bad.json()["error"]["code"] == "invalid_credentials"

    # 4. 正确登录下发 HttpOnly Cookie，随后可读写（含非标端口 CSRF 校验）
    r_ok = c.post(
        f"{API_PREFIX}/auth/login",
        json={"username": "owner", "password": "SecurePass#123"},
        headers={"Origin": "http://203.0.113.10:8443", "X-Real-IP": "1.2.3.4"},
    )
    assert r_ok.status_code == 200
    assert r_ok.json() == {"authRequired": True, "authenticated": True, "username": "owner"}
    assert SESSION_COOKIE_NAME in r_ok.cookies
    assert "httponly" in r_ok.headers.get("set-cookie", "").lower()

    assert c.get(f"{API_PREFIX}/auth/status").json()["authenticated"] is True
    assert c.get(f"{API_PREFIX}/meta").status_code == 200
    # 登录后确认接口文档确实已关闭（404）
    assert c.get("/api/docs").status_code == 404
    assert c.get(f"{API_PREFIX}/openapi.json").status_code == 404

    tid = c.get(f"{API_PREFIX}/tasks").json()["items"][0]["id"]
    assert c.patch(
        f"{API_PREFIX}/tasks/{tid}",
        json={"status": "done"},
        headers={"Origin": "http://203.0.113.10:8443"},
    ).status_code == 200

    # 5. 服务重启后，持久化在 state.db 里的会话依然有效
    saved_cookie = c.cookies.get(SESSION_COOKIE_NAME)
    app2 = create_app(settings)
    c2 = TestClient(app2, client=("127.0.0.1", 43211), base_url="http://203.0.113.10:8443")
    c2.cookies.set(SESSION_COOKIE_NAME, saved_cookie)
    assert c2.get(f"{API_PREFIX}/meta").status_code == 200

    # 6. 退出登录后服务端会话立即作废
    r_out = c2.post(f"{API_PREFIX}/auth/logout", headers={"Origin": "http://203.0.113.10:8443"})
    assert r_out.status_code == 200 and r_out.json() == {"ok": True}
    c2.cookies.set(SESSION_COOKIE_NAME, saved_cookie)
    assert c2.get(f"{API_PREFIX}/meta").status_code == 401


def test_login_rate_limiter_locks_after_repeated_failures():
    pwd_hash = hash_password("RealPass#999")
    app = create_app(
        Settings(
            data_root=DEMO_ROOT,
            demo=True,
            state_db=None,
            web_dist=None,
            require_auth=True,
            auth_username="admin",
            auth_password_hash=pwd_hash,
            trust_proxy_headers=True,
        )
    )
    c = TestClient(app, client=("127.0.0.1", 50000))
    for _ in range(4):
        r = c.post(f"{API_PREFIX}/auth/login", json={"username": "admin", "password": "bad"}, headers={"X-Real-IP": "9.9.9.9"})
        assert r.status_code == 401
    # 第 5 次触发锁定 429
    r5 = c.post(f"{API_PREFIX}/auth/login", json={"username": "admin", "password": "bad"}, headers={"X-Real-IP": "9.9.9.9"})
    assert r5.status_code == 429 and r5.json()["error"]["code"] == "too_many_attempts"
    # 锁定期间即使输入正确密码也被拒绝，而另一 IP 不受影响
    assert c.post(f"{API_PREFIX}/auth/login", json={"username": "admin", "password": "RealPass#999"}, headers={"X-Real-IP": "9.9.9.9"}).status_code == 429
    assert c.post(f"{API_PREFIX}/auth/login", json={"username": "admin", "password": "RealPass#999"}, headers={"X-Real-IP": "8.8.8.8"}).status_code == 200
