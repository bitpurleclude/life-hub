# -*- coding: utf-8 -*-
"""认证接口：登录态查询、密码登录、退出注销。"""
from __future__ import annotations

import secrets

from fastapi import APIRouter, Depends, Request, Response

from lifehub.api import deps
from lifehub.api.common import ApiError
from lifehub.api.schemas import AuthLoginIn, AuthLogoutOut, AuthStatusOut
from lifehub.auth import (
    SESSION_COOKIE_NAME,
    extract_api_token,
    generate_session_token,
    hash_session_token,
    verify_password,
)
from lifehub.settings import Settings
from lifehub.state import StateStore

LOOPBACK_HOSTS = {"127.0.0.1", "::1", "localhost", "testclient"}

router = APIRouter(prefix="/auth", tags=["auth"])


def _client_ip(request: Request, s: Settings) -> str:
    peer = (request.client.host if request.client else "") or "unknown"
    if s.trust_proxy_headers and peer in LOOPBACK_HOSTS:
        real_ip = (request.headers.get("x-real-ip") or "").strip()
        if real_ip:
            return real_ip
        xff = (request.headers.get("x-forwarded-for") or "").strip()
        if xff:
            first = xff.split(",", 1)[0].strip()
            if first:
                return first
    return peer


def authenticate_request(request: Request, s: Settings, store: StateStore) -> str | None:
    """校验当前请求是否携带有效会话 Cookie 或 API 令牌，通过则返回用户名。"""
    raw_cookie = (request.cookies.get(SESSION_COOKIE_NAME) or "").strip()
    if raw_cookie:
        sess = store.get_session(hash_session_token(raw_cookie))
        if sess is not None:
            return sess["username"]
    if s.api_token:
        got = extract_api_token(request.headers)
        if got and secrets.compare_digest(got, s.api_token):
            return s.auth_username
    return None


@router.get("/status", response_model=AuthStatusOut, summary="查询当前是否需要登录及登录态")
def auth_status(request: Request, s: Settings = Depends(deps.settings), store: StateStore = Depends(deps.state)):
    peer = (request.client.host if request.client else "") or ""
    is_loopback = peer in LOOPBACK_HOSTS
    auth_required = bool(s.require_auth or not is_loopback)
    if not auth_required:
        return AuthStatusOut(auth_required=False, authenticated=True, username=None)
    user = authenticate_request(request, s, store)
    return AuthStatusOut(auth_required=True, authenticated=user is not None, username=user)


@router.post("/login", response_model=AuthStatusOut, summary="用户名密码登录并下发 HttpOnly 会话 Cookie")
def auth_login(
    body: AuthLoginIn,
    request: Request,
    response: Response,
    s: Settings = Depends(deps.settings),
    store: StateStore = Depends(deps.state),
):
    limiter = request.app.state.login_limiter
    ip = _client_ip(request, s)
    wait = limiter.retry_after(ip)
    if wait > 0:
        raise ApiError(
            429,
            "too_many_attempts",
            f"密码错误次数过多，请 {wait} 秒后再试",
            {"retryAfterSeconds": wait},
        )
    if not s.auth_password_hash:
        raise ApiError(503, "auth_not_configured", "服务端尚未配置登录密码（LIFEHUB_AUTH_PASSWORD_HASH）")

    # 无论用户名是否匹配都执行一次 scrypt 校验，避免通过耗时推断用户名是否存在
    user_ok = secrets.compare_digest(body.username.strip(), s.auth_username)
    pass_ok = verify_password(body.password, s.auth_password_hash)
    if not (user_ok and pass_ok):
        lock_secs = limiter.record_failure(ip)
        if lock_secs > 0:
            raise ApiError(
                429,
                "too_many_attempts",
                f"密码错误次数过多，已锁定 {lock_secs // 60} 分钟",
                {"retryAfterSeconds": lock_secs},
            )
        raise ApiError(401, "invalid_credentials", "用户名或密码错误")

    limiter.record_success(ip)
    raw_token = generate_session_token()
    ttl_seconds = s.session_days * 86400
    store.create_session(
        hash_session_token(raw_token),
        s.auth_username,
        ttl_seconds=ttl_seconds,
        user_agent=request.headers.get("user-agent") or "",
    )
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=raw_token,
        max_age=ttl_seconds,
        path="/",
        httponly=True,
        secure=s.cookie_secure,
        samesite="lax",
    )
    return AuthStatusOut(auth_required=True, authenticated=True, username=s.auth_username)


@router.post("/logout", response_model=AuthLogoutOut, summary="退出登录并作废服务端会话")
def auth_logout(
    request: Request,
    response: Response,
    s: Settings = Depends(deps.settings),
    store: StateStore = Depends(deps.state),
):
    raw_cookie = (request.cookies.get(SESSION_COOKIE_NAME) or "").strip()
    if raw_cookie:
        store.delete_session(hash_session_token(raw_cookie))
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        httponly=True,
        secure=s.cookie_secure,
        samesite="lax",
    )
    return AuthLogoutOut(ok=True)
