# -*- coding: utf-8 -*-
"""SQLite 公共连接配置：统一 WAL 模式、忙等待超时与外键约束。"""
from __future__ import annotations

import sqlite3
from pathlib import Path

DEFAULT_BUSY_TIMEOUT_MS = 5000


def configure_sqlite(
    conn: sqlite3.Connection,
    *,
    is_memory: bool = False,
    busy_timeout_ms: int = DEFAULT_BUSY_TIMEOUT_MS,
) -> sqlite3.Connection:
    """为 SQLite 连接设置行工厂、忙等待超时与 WAL 模式（仅磁盘库）。"""
    conn.row_factory = sqlite3.Row
    conn.execute(f"PRAGMA busy_timeout = {max(0, int(busy_timeout_ms))}")
    if not is_memory:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = NORMAL")
    return conn


def open_sqlite(
    path: Path | str | None,
    *,
    check_same_thread: bool = False,
    busy_timeout_ms: int = DEFAULT_BUSY_TIMEOUT_MS,
) -> sqlite3.Connection:
    """打开并按统一策略初始化 SQLite 连接；path 为 None 或 ':memory:' 时使用内存库。"""
    is_memory = path is None or str(path) == ":memory:"
    if not is_memory:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        target = str(p)
    else:
        target = ":memory:"
    conn = sqlite3.connect(target, check_same_thread=check_same_thread)
    return configure_sqlite(conn, is_memory=is_memory, busy_timeout_ms=busy_timeout_ms)
