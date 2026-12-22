# -*- coding: utf-8 -*-
"""进程级共享 httpx 连接池（线程安全，支持 HTTP Keep-Alive 与优雅关闭）。"""
from __future__ import annotations

import atexit
import threading

import httpx

_LOCK = threading.Lock()
_CLIENT: httpx.Client | None = None


def get_http_client() -> httpx.Client:
    """获取进程级复用的线程安全 httpx.Client（连接池上限 40，长连接保活 20）。"""
    global _CLIENT
    if _CLIENT is not None and not _CLIENT.is_closed:
        return _CLIENT
    with _LOCK:
        if _CLIENT is None or _CLIENT.is_closed:
            _CLIENT = httpx.Client(
                limits=httpx.Limits(max_keepalive_connections=20, max_connections=40),
                follow_redirects=True,
                timeout=httpx.Timeout(30.0, connect=10.0),
            )
        return _CLIENT


def close_http_client() -> None:
    """关闭共享 httpx.Client 并释放底层连接池（幂等，可重复调用）。"""
    global _CLIENT
    with _LOCK:
        client = _CLIENT
        _CLIENT = None
    if client is not None and not client.is_closed:
        client.close()


atexit.register(close_http_client)
