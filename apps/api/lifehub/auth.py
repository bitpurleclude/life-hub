# -*- coding: utf-8 -*-
"""认证原语：scrypt 密码哈希、会话令牌哈希与登录防爆破限流。

仅使用 Python 标准库（hashlib / secrets / threading / time），不引入额外第三方依赖。
"""
from __future__ import annotations

import base64
import hashlib
import os
import secrets
import threading
import time
from collections import deque

SESSION_COOKIE_NAME = "lifehub_session"
SCRYPT_SCHEME = "scrypt"
SCRYPT_N = 16384
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 32


def hash_password(password: str, *, salt: bytes | None = None) -> str:
    """使用 scrypt 对明文密码加盐哈希，返回可写入环境变量的 ASCII 字符串。"""
    if not password:
        raise ValueError("密码不能为空")
    raw_salt = salt if salt is not None else os.urandom(16)
    dk = hashlib.scrypt(
        password.encode("utf-8"),
        salt=raw_salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=SCRYPT_DKLEN,
    )
    salt_b64 = base64.urlsafe_b64encode(raw_salt).decode("ascii")
    dk_b64 = base64.urlsafe_b64encode(dk).decode("ascii")
    return f"{SCRYPT_SCHEME}${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${salt_b64}${dk_b64}"


def verify_password(password: str, stored_hash: str) -> bool:
    """恒定时间校验明文密码与 scrypt 哈希是否匹配。"""
    if not password or not stored_hash:
        return False
    parts = stored_hash.strip().split("$")
    if len(parts) != 6 or parts[0] != SCRYPT_SCHEME:
        return False
    try:
        n = int(parts[1])
        r = int(parts[2])
        p = int(parts[3])
        salt = base64.urlsafe_b64decode(parts[4].encode("ascii"))
        expected = base64.urlsafe_b64decode(parts[5].encode("ascii"))
        actual = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=n,
            r=r,
            p=p,
            dklen=len(expected),
        )
    except Exception:
        return False
    return secrets.compare_digest(actual, expected)


def generate_session_token() -> str:
    """生成 256-bit 随机 URL-safe 会话令牌。"""
    return secrets.token_urlsafe(32)


def hash_session_token(token: str) -> str:
    """对会话令牌做 SHA-256，数据库只存哈希不存明文令牌。"""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def extract_api_token(headers) -> str | None:
    """从请求头中提取 X-API-Token / X-Agent-Token / Authorization Bearer / Basic 密码。"""
    header_tok = headers.get("x-api-token") or headers.get("x-agent-token")
    if header_tok:
        return header_tok.strip()
    auth = headers.get("authorization") or ""
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    if auth.lower().startswith("basic "):
        try:
            decoded = base64.b64decode(auth[6:].strip()).decode("utf-8")
            if ":" in decoded:
                return decoded.split(":", 1)[1]
        except Exception:
            return None
    return None


class LoginRateLimiter:
    """按客户端 IP 的内存滑动窗口防爆破限流器。"""

    def __init__(self, *, max_attempts: int = 5, window_seconds: int = 900, lockout_seconds: int = 900):
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self.lockout_seconds = lockout_seconds
        self._lock = threading.Lock()
        self._failures: dict[str, deque[float]] = {}
        self._locked_until: dict[str, float] = {}

    def _prune(self, key: str, now: float) -> deque[float]:
        dq = self._failures.get(key)
        if dq is None:
            dq = deque()
            self._failures[key] = dq
        cutoff = now - self.window_seconds
        while dq and dq[0] < cutoff:
            dq.popleft()
        return dq

    def retry_after(self, key: str, *, now: float | None = None) -> int:
        ts = time.monotonic() if now is None else now
        with self._lock:
            until = self._locked_until.get(key)
            if until is None:
                return 0
            if ts >= until:
                self._locked_until.pop(key, None)
                return 0
            return max(1, int(until - ts + 0.999))

    def record_failure(self, key: str, *, now: float | None = None) -> int:
        ts = time.monotonic() if now is None else now
        with self._lock:
            dq = self._prune(key, ts)
            dq.append(ts)
            if len(dq) >= self.max_attempts:
                until = ts + self.lockout_seconds
                self._locked_until[key] = until
                dq.clear()
                return self.lockout_seconds
            return 0

    def record_success(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)
            self._locked_until.pop(key, None)
