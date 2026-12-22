# -*- coding: utf-8 -*-
"""SQLite 公共连接配置、JSON 安全编解码与统一持久化基类 BaseSQLiteStore。"""
from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

DEFAULT_BUSY_TIMEOUT_MS = 5000


def json_loads(raw: Any, default: Any = None) -> Any:
    """安全反序列化 JSON；空值、非法 JSON 或与容器类 default 类型不匹配时返回 default。"""
    if raw is None or raw == "":
        return default
    try:
        val = json.loads(raw)
    except (TypeError, ValueError):
        return default
    if isinstance(default, (dict, list)) and not isinstance(val, type(default)):
        return default
    return val


def json_dumps(obj: Any, *, sort_keys: bool = False, compact: bool = False) -> str:
    """统一 JSON 序列化（保留中文非 ASCII 字符）。"""
    if compact:
        return json.dumps(obj, ensure_ascii=False, sort_keys=sort_keys, separators=(",", ":"))
    return json.dumps(obj, ensure_ascii=False, sort_keys=sort_keys)


def configure_sqlite(
    conn: sqlite3.Connection,
    *,
    is_memory: bool = False,
    busy_timeout_ms: int = DEFAULT_BUSY_TIMEOUT_MS,
) -> sqlite3.Connection:
    """为 SQLite 连接设置行工厂、外键约束、忙等待超时与 WAL 模式（仅磁盘库）。"""
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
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


class BaseSQLiteStore:
    """SQLite 存储统一基类：提供 RLock、只读上下文、可重入自动回滚事务、版本迁移与安全关闭。"""

    def __init__(
        self,
        path: Path | str | None = None,
        *,
        conn: sqlite3.Connection | None = None,
        check_same_thread: bool = False,
        busy_timeout_ms: int = DEFAULT_BUSY_TIMEOUT_MS,
    ) -> None:
        self.path: Path | None = (
            Path(path) if (path is not None and str(path) != ":memory:") else None
        )
        self._lock = threading.RLock()
        self.lock = self._lock  # 兼容使用 .lock 的调用方
        self._tx_depth = 0
        if conn is not None:
            self.conn = conn
        else:
            self.conn = open_sqlite(
                path,
                check_same_thread=check_same_thread,
                busy_timeout_ms=busy_timeout_ms,
            )

    @contextmanager
    def read(self) -> Iterator[sqlite3.Connection]:
        """获取 RLock 后返回只读连接。"""
        with self._lock:
            yield self.conn

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """获取 RLock 并开启可重入事务：仅最外层退出时 commit，任何异常必 rollback 后重新抛出。"""
        with self._lock:
            self._tx_depth += 1
            is_outer = self._tx_depth == 1
            try:
                yield self.conn
                if is_outer:
                    self.conn.commit()
            except BaseException:
                if is_outer:
                    try:
                        self.conn.rollback()
                    except Exception:
                        pass
                raise
            finally:
                self._tx_depth -= 1

    def run_migrations(
        self,
        target_version: int,
        migrations: dict[int, Callable[[sqlite3.Connection], None]] | None = None,
        *,
        base_schema: str | None = None,
    ) -> int:
        """按 PRAGMA user_version 有序执行增量迁移；已达目标版本时跳过冗余头页写入。"""
        with self._lock:
            if base_schema:
                self.conn.executescript(base_schema)
            cur_ver = int(self.conn.execute("PRAGMA user_version").fetchone()[0])
            if cur_ver < target_version:
                if migrations:
                    for ver in sorted(v for v in migrations if cur_ver < v <= target_version):
                        with self.transaction() as conn:
                            migrations[ver](conn)
                            conn.execute(f"PRAGMA user_version = {int(ver)}")
                final_ver = int(self.conn.execute("PRAGMA user_version").fetchone()[0])
                if final_ver < target_version:
                    self.conn.execute(f"PRAGMA user_version = {int(target_version)}")
                    self.conn.commit()
                return int(target_version)
            return cur_ver

    def close(self) -> None:
        """加锁安全关闭底层 SQLite 连接。"""
        with self._lock:
            try:
                self.conn.close()
            except Exception:
                pass
