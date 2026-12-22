# -*- coding: utf-8 -*-
"""可重建缓存存储层（进程内 Bounded LRU + SQLite WAL cache.db），带损坏自愈、扩展表统一管理与机会式 GC。"""
from __future__ import annotations

import logging
import sqlite3
import time
import zlib
from collections import OrderedDict
from collections.abc import Callable, Sequence
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from lifehub.infra.db import BaseSQLiteStore, json_dumps, json_loads, open_sqlite

logger = logging.getLogger("lifehub.cache")

CACHE_SCHEMA_VERSION = 1
DEFAULT_LRU_MAX_ITEMS = 512
DEFAULT_LRU_MAX_BYTES = 32 * 1024 * 1024
DEFAULT_DISK_SOFT_LIMIT_BYTES = 256 * 1024 * 1024
DEFAULT_GC_WRITE_INTERVAL = 64
DEFAULT_GC_MIN_INTERVAL_SECONDS = 1800.0

CACHE_SCHEMA = """
CREATE TABLE IF NOT EXISTS snapshot_cache (
  cache_key         TEXT PRIMARY KEY,
  domain            TEXT NOT NULL,
  view_name         TEXT NOT NULL,
  epoch_digest      TEXT NOT NULL,
  epoch_detail_json TEXT NOT NULL,
  payload_json      TEXT NOT NULL,
  payload_md        TEXT NOT NULL DEFAULT '',
  token_est         INTEGER NOT NULL DEFAULT 0,
  size_bytes        INTEGER NOT NULL DEFAULT 0,
  created_at        TEXT NOT NULL,
  last_hit_at       TEXT NOT NULL,
  hit_count         INTEGER NOT NULL DEFAULT 0,
  expires_at        TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_snapshot_domain_view ON snapshot_cache(domain, view_name, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_snapshot_lru ON snapshot_cache(last_hit_at ASC);

CREATE TABLE IF NOT EXISTS tool_result_cache (
  cache_key         TEXT PRIMARY KEY,
  tool_name         TEXT NOT NULL,
  args_hash         TEXT NOT NULL,
  policy            TEXT NOT NULL,
  epoch_digest      TEXT NOT NULL,
  status            TEXT NOT NULL DEFAULT 'ok',
  result_json       TEXT NOT NULL,
  ref_id            TEXT DEFAULT NULL,
  size_bytes        INTEGER NOT NULL DEFAULT 0,
  created_at        TEXT NOT NULL,
  stale_at          TEXT NOT NULL,
  expires_at        TEXT NOT NULL,
  last_hit_at       TEXT NOT NULL,
  hit_count         INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_tool_cache_name ON tool_result_cache(tool_name, expires_at);
CREATE INDEX IF NOT EXISTS idx_tool_cache_lru ON tool_result_cache(last_hit_at ASC);

CREATE TABLE IF NOT EXISTS idempotency_keys (
  idempotency_key   TEXT PRIMARY KEY,
  tool_name         TEXT NOT NULL,
  args_hash         TEXT NOT NULL,
  status            TEXT NOT NULL,
  response_json     TEXT NOT NULL DEFAULT '{}',
  created_at        TEXT NOT NULL,
  expires_at        TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_idempotency_expires ON idempotency_keys(expires_at);

CREATE TABLE IF NOT EXISTS spillover_blobs (
  ref_id            TEXT PRIMARY KEY,
  tool_name         TEXT NOT NULL,
  total_rows        INTEGER NOT NULL DEFAULT 0,
  schema_json       TEXT NOT NULL DEFAULT '[]',
  summary_json      TEXT NOT NULL DEFAULT '{}',
  payload_blob      BLOB NOT NULL,
  encoding          TEXT NOT NULL DEFAULT 'zlib',
  raw_bytes         INTEGER NOT NULL DEFAULT 0,
  compressed_bytes  INTEGER NOT NULL DEFAULT 0,
  created_at        TEXT NOT NULL,
  expires_at        TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_spillover_expires ON spillover_blobs(expires_at);

CREATE TABLE IF NOT EXISTS cache_metrics_daily (
  metric_date       TEXT NOT NULL,
  layer             TEXT NOT NULL,
  hits              INTEGER NOT NULL DEFAULT 0,
  misses            INTEGER NOT NULL DEFAULT 0,
  stale_hits        INTEGER NOT NULL DEFAULT 0,
  evictions         INTEGER NOT NULL DEFAULT 0,
  saved_tokens_est  INTEGER NOT NULL DEFAULT 0,
  saved_latency_ms  INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (metric_date, layer)
);
"""


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


class _BoundedLRU:
    """线程安全由外层 CacheStore._lock 保障的轻量进程内有界 LRU。"""

    def __init__(self, max_items: int = DEFAULT_LRU_MAX_ITEMS, max_bytes: int = DEFAULT_LRU_MAX_BYTES) -> None:
        self.max_items = max(16, int(max_items))
        self.max_bytes = max(64 * 1024, int(max_bytes))
        self._data: OrderedDict[str, tuple[Any, int, str]] = OrderedDict()
        self._total_bytes = 0

    def get(self, key: str, now_iso: str) -> Any | None:
        item = self._data.get(key)
        if item is None:
            return None
        value, size_bytes, expires_at = item
        if expires_at <= now_iso:
            self._data.pop(key, None)
            self._total_bytes = max(0, self._total_bytes - size_bytes)
            return None
        self._data.move_to_end(key)
        return value

    def put(self, key: str, value: Any, size_bytes: int, expires_at: str) -> int:
        evicted = 0
        prev = self._data.pop(key, None)
        if prev is not None:
            self._total_bytes = max(0, self._total_bytes - prev[1])
        if size_bytes > self.max_bytes:
            return evicted
        self._data[key] = (value, size_bytes, expires_at)
        self._total_bytes += size_bytes
        while len(self._data) > self.max_items or self._total_bytes > self.max_bytes:
            _, (_, sz, _) = self._data.popitem(last=False)
            self._total_bytes = max(0, self._total_bytes - sz)
            evicted += 1
        return evicted

    def clear(self) -> None:
        self._data.clear()
        self._total_bytes = 0

    def stats(self) -> dict[str, int]:
        return {"items": len(self._data), "bytes": self._total_bytes, "max_bytes": self.max_bytes}


class CacheStore(BaseSQLiteStore):
    """管理 cache.db 与进程内 LRU，支持损坏自动重建、扩展表重放与优雅降级。"""

    def __init__(
        self,
        path: Path | None,
        *,
        lru_max_items: int = DEFAULT_LRU_MAX_ITEMS,
        lru_max_bytes: int = DEFAULT_LRU_MAX_BYTES,
        disk_soft_limit_bytes: int = DEFAULT_DISK_SOFT_LIMIT_BYTES,
        gc_write_interval: int = DEFAULT_GC_WRITE_INTERVAL,
        gc_min_interval_seconds: float = DEFAULT_GC_MIN_INTERVAL_SECONDS,
    ) -> None:
        self.path = Path(path) if (path is not None and str(path) != ":memory:") else None
        self.disk_soft_limit_bytes = max(1024 * 1024, int(disk_soft_limit_bytes))
        self._lru = _BoundedLRU(max_items=lru_max_items, max_bytes=lru_max_bytes)
        self.rebuilt_count = 0
        self._extensions: dict[str, dict[str, Any]] = {}
        self._gc_write_interval = max(1, int(gc_write_interval))
        self._gc_min_interval_seconds = max(0.0, float(gc_min_interval_seconds))
        self._writes_since_gc = 0
        self._last_gc_mono = time.monotonic()
        conn = self._open_with_heal()
        super().__init__(path=self.path, conn=conn)

    def _remove_db_files(self) -> None:
        if self.path is None:
            return
        for suffix in ("", "-wal", "-shm"):
            p = Path(f"{self.path}{suffix}")
            try:
                p.unlink(missing_ok=True)
            except OSError:
                pass

    def _apply_extension(self, conn: sqlite3.Connection, ext: dict[str, Any]) -> bool:
        conn.executescript(ext["sql"])
        opt_ok = True
        opt_sql = ext.get("optional_sql")
        if opt_sql:
            try:
                conn.executescript(opt_sql)
                opt_ok = True
            except sqlite3.OperationalError:
                opt_ok = False
        ext["optional_ready"] = opt_ok
        conn.commit()
        for cb in ext.get("callbacks", ()):
            try:
                cb(conn, opt_ok)
            except Exception:
                logger.warning("cache extension on_init callback failed for %s", ext.get("name"), exc_info=True)
        return opt_ok

    def _init_schema(self, conn: sqlite3.Connection) -> None:
        cur_ver = int(conn.execute("PRAGMA user_version").fetchone()[0])
        conn.executescript(CACHE_SCHEMA)
        if cur_ver < CACHE_SCHEMA_VERSION:
            conn.execute(f"PRAGMA user_version = {CACHE_SCHEMA_VERSION}")
            conn.commit()
        for ext in self._extensions.values():
            self._apply_extension(conn, ext)

    def _open_with_heal(self) -> sqlite3.Connection:
        try:
            conn = open_sqlite(self.path, check_same_thread=False)
            if self.path is not None:
                check = conn.execute("PRAGMA quick_check").fetchone()
                if check is None or str(check[0]).lower() != "ok":
                    raise sqlite3.DatabaseError(f"cache.db quick_check failed: {check}")
            self._init_schema(conn)
            return conn
        except sqlite3.DatabaseError as exc:
            logger.warning("检测到 cache.db 损坏，自动删库重建：%s", exc)
            self._remove_db_files()
            self.rebuilt_count += 1
            conn = open_sqlite(self.path, check_same_thread=False)
            self._init_schema(conn)
            return conn

    def _heal_connection(self) -> None:
        with self._lock:
            try:
                self.conn.close()
            except Exception:
                pass
            self._lru.clear()
            self._remove_db_files()
            self.rebuilt_count += 1
            self.conn = open_sqlite(self.path, check_same_thread=False)
            self._init_schema(self.conn)

    def register_extension_schema(
        self,
        name: str,
        sql: str,
        tables: Sequence[str] = (),
        *,
        optional_sql: str | None = None,
        optional_tables: Sequence[str] = (),
        expirable_tables: Sequence[str] = (),
        on_init: Callable[[sqlite3.Connection, bool], None] | None = None,
    ) -> bool:
        """注册挂载在 cache.db 上的扩展表结构；在坏库自愈时自动重放，并纳入 purge/storage_stats/GC。"""
        with self._lock:
            prev = self._extensions.get(name)
            callbacks: list[Callable[[sqlite3.Connection, bool], None]] = (
                list(prev.get("callbacks", [])) if prev else []
            )
            if on_init is not None and on_init not in callbacks:
                callbacks.append(on_init)

            eff_opt_sql = optional_sql if optional_sql is not None else (prev.get("optional_sql") if prev else None)
            eff_opt_tables = (
                tuple(optional_tables)
                if optional_tables
                else (tuple(prev.get("optional_tables", ())) if prev else ())
            )
            eff_exp_tables = tuple(
                dict.fromkeys([*(prev.get("expirable_tables", ()) if prev else ()), *expirable_tables])
            )
            eff_tables = tuple(dict.fromkeys([*(prev.get("tables", ()) if prev else ()), *tables]))

            ext: dict[str, Any] = {
                "name": name,
                "sql": sql,
                "tables": eff_tables,
                "optional_sql": eff_opt_sql,
                "optional_tables": eff_opt_tables,
                "expirable_tables": eff_exp_tables,
                "callbacks": callbacks,
                "optional_ready": False,
            }
            self._extensions[name] = ext
            return self._apply_extension(self.conn, ext)

    def _maybe_run_gc(self) -> None:
        """节流触发机会式过期清理与软上限淘汰（每 N 次写入或间隔 >= 30 分钟触发一次）。"""
        should_gc = False
        now_mono = time.monotonic()
        with self._lock:
            self._writes_since_gc += 1
            if (
                self._writes_since_gc >= self._gc_write_interval
                or (now_mono - self._last_gc_mono) >= self._gc_min_interval_seconds
            ):
                self._writes_since_gc = 0
                self._last_gc_mono = now_mono
                should_gc = True
        if should_gc:
            self.run_gc()

    # ---------------------------------------------------------------- Metrics
    def record_metric(
        self,
        layer: str,
        *,
        hit: bool = False,
        miss: bool = False,
        stale_hit: bool = False,
        evictions: int = 0,
        saved_tokens_est: int = 0,
        saved_latency_ms: int = 0,
        metric_date: str | None = None,
    ) -> None:
        day = metric_date or _utcnow().date().isoformat()
        try:
            with self.transaction() as conn:
                conn.execute(
                    "INSERT INTO cache_metrics_daily("
                    "metric_date, layer, hits, misses, stale_hits, evictions, saved_tokens_est, saved_latency_ms"
                    ") VALUES(?,?,?,?,?,?,?,?) "
                    "ON CONFLICT(metric_date, layer) DO UPDATE SET "
                    "hits = hits + excluded.hits, "
                    "misses = misses + excluded.misses, "
                    "stale_hits = stale_hits + excluded.stale_hits, "
                    "evictions = evictions + excluded.evictions, "
                    "saved_tokens_est = saved_tokens_est + excluded.saved_tokens_est, "
                    "saved_latency_ms = saved_latency_ms + excluded.saved_latency_ms",
                    (
                        day,
                        layer,
                        1 if hit else 0,
                        1 if miss else 0,
                        1 if stale_hit else 0,
                        max(0, int(evictions)),
                        max(0, int(saved_tokens_est)),
                        max(0, int(saved_latency_ms)),
                    ),
                )
        except sqlite3.DatabaseError:
            self._heal_connection()

    def get_metrics(self, *, days: int = 7, today_iso: str | None = None) -> list[dict[str, Any]]:
        anchor = datetime.fromisoformat(f"{today_iso}T00:00:00").date() if today_iso else _utcnow().date()
        since = (anchor - timedelta(days=max(1, days) - 1)).isoformat()
        try:
            with self.read() as conn:
                rows = conn.execute(
                    "SELECT metric_date, layer, hits, misses, stale_hits, evictions, saved_tokens_est, saved_latency_ms "
                    "FROM cache_metrics_daily WHERE metric_date >= ? ORDER BY metric_date DESC, layer ASC",
                    (since,),
                ).fetchall()
                return [dict(r) for r in rows]
        except sqlite3.DatabaseError:
            self._heal_connection()
            return []

    # ---------------------------------------------------------------- L2 Snapshot Cache
    def get_snapshot(self, cache_key: str) -> dict[str, Any] | None:
        now_iso = _iso(_utcnow())
        with self._lock:
            mem = self._lru.get(cache_key, now_iso)
            if mem is not None:
                return mem
            try:
                with self.transaction() as conn:
                    row = conn.execute(
                        "SELECT * FROM snapshot_cache WHERE cache_key = ? AND expires_at > ?",
                        (cache_key, now_iso),
                    ).fetchone()
                    if row is None:
                        return None
                    conn.execute(
                        "UPDATE snapshot_cache SET last_hit_at = ?, hit_count = hit_count + 1 WHERE cache_key = ?",
                        (now_iso, cache_key),
                    )
                epoch_detail = json_loads(row["epoch_detail_json"], None)
                payload = json_loads(row["payload_json"], None)
                if epoch_detail is None or payload is None:
                    raise ValueError("corrupted snapshot json")
                rec = {
                    "cache_key": row["cache_key"],
                    "domain": row["domain"],
                    "view_name": row["view_name"],
                    "epoch_digest": row["epoch_digest"],
                    "epoch_detail": epoch_detail,
                    "payload": payload,
                    "payload_md": row["payload_md"],
                    "token_est": int(row["token_est"]),
                    "size_bytes": int(row["size_bytes"]),
                    "created_at": row["created_at"],
                    "expires_at": row["expires_at"],
                }
                self._lru.put(cache_key, rec, int(row["size_bytes"]), row["expires_at"])
                return rec
            except (sqlite3.DatabaseError, ValueError):
                self._heal_connection()
                return None

    def put_snapshot(
        self,
        *,
        cache_key: str,
        domain: str,
        view_name: str,
        epoch_digest: str,
        epoch_detail: dict[str, Any],
        payload: dict[str, Any],
        payload_md: str = "",
        token_est: int = 0,
        ttl_seconds: int = 86400,
    ) -> dict[str, Any]:
        now = _utcnow()
        now_iso = _iso(now)
        exp_iso = _iso(now + timedelta(seconds=max(30, int(ttl_seconds))))
        payload_json = json_dumps(payload, sort_keys=True, compact=True)
        detail_json = json_dumps(epoch_detail, sort_keys=True, compact=True)
        size_bytes = len(payload_json.encode("utf-8")) + len(payload_md.encode("utf-8"))
        rec = {
            "cache_key": cache_key,
            "domain": domain,
            "view_name": view_name,
            "epoch_digest": epoch_digest,
            "epoch_detail": epoch_detail,
            "payload": payload,
            "payload_md": payload_md,
            "token_est": int(token_est),
            "size_bytes": size_bytes,
            "created_at": now_iso,
            "expires_at": exp_iso,
        }
        wrote = False
        try:
            with self.transaction() as conn:
                conn.execute(
                    "INSERT OR REPLACE INTO snapshot_cache("
                    "cache_key, domain, view_name, epoch_digest, epoch_detail_json, "
                    "payload_json, payload_md, token_est, size_bytes, created_at, last_hit_at, hit_count, expires_at"
                    ") VALUES(?,?,?,?,?,?,?,?,?,?,?,0,?)",
                    (
                        cache_key,
                        domain,
                        view_name,
                        epoch_digest,
                        detail_json,
                        payload_json,
                        payload_md,
                        int(token_est),
                        size_bytes,
                        now_iso,
                        now_iso,
                        exp_iso,
                    ),
                )
                self._lru.put(cache_key, rec, size_bytes, exp_iso)
                wrote = True
        except sqlite3.DatabaseError:
            self._heal_connection()
        if wrote:
            self._maybe_run_gc()
        return rec

    # ---------------------------------------------------------------- L3 Tool Result Cache
    def get_tool_result(self, cache_key: str) -> tuple[dict[str, Any] | None, str]:
        """返回 (record, state)，state 为 'hit' | 'stale' | 'miss'。"""
        now_iso = _iso(_utcnow())
        with self._lock:
            mem = self._lru.get(cache_key, now_iso)
            if mem is not None:
                state = "hit" if mem["stale_at"] > now_iso else "stale"
                return mem, state
            try:
                with self.transaction() as conn:
                    row = conn.execute(
                        "SELECT * FROM tool_result_cache WHERE cache_key = ? AND expires_at > ?",
                        (cache_key, now_iso),
                    ).fetchone()
                    if row is None:
                        return None, "miss"
                    conn.execute(
                        "UPDATE tool_result_cache SET last_hit_at = ?, hit_count = hit_count + 1 WHERE cache_key = ?",
                        (now_iso, cache_key),
                    )
                result_obj = json_loads(row["result_json"], None)
                if result_obj is None:
                    raise ValueError("corrupted tool result json")
                rec = {
                    "cache_key": row["cache_key"],
                    "tool_name": row["tool_name"],
                    "args_hash": row["args_hash"],
                    "policy": row["policy"],
                    "epoch_digest": row["epoch_digest"],
                    "status": row["status"],
                    "result": result_obj,
                    "ref_id": row["ref_id"],
                    "size_bytes": int(row["size_bytes"]),
                    "created_at": row["created_at"],
                    "stale_at": row["stale_at"],
                    "expires_at": row["expires_at"],
                }
                self._lru.put(cache_key, rec, int(row["size_bytes"]), row["expires_at"])
                state = "hit" if rec["stale_at"] > now_iso else "stale"
                return rec, state
            except (sqlite3.DatabaseError, ValueError):
                self._heal_connection()
                return None, "miss"

    def put_tool_result(
        self,
        *,
        cache_key: str,
        tool_name: str,
        args_hash: str,
        policy: str,
        epoch_digest: str,
        result: dict[str, Any],
        ref_id: str | None = None,
        ttl_seconds: int = 3600,
        swr_seconds: int | None = None,
    ) -> dict[str, Any]:
        now = _utcnow()
        now_iso = _iso(now)
        ttl = max(10, int(ttl_seconds))
        swr = ttl if swr_seconds is None else max(1, min(ttl, int(swr_seconds)))
        stale_iso = _iso(now + timedelta(seconds=swr))
        exp_iso = _iso(now + timedelta(seconds=ttl))
        result_json = json_dumps(result, compact=True)
        size_bytes = len(result_json.encode("utf-8"))
        rec = {
            "cache_key": cache_key,
            "tool_name": tool_name,
            "args_hash": args_hash,
            "policy": policy,
            "epoch_digest": epoch_digest,
            "status": "ok",
            "result": result,
            "ref_id": ref_id,
            "size_bytes": size_bytes,
            "created_at": now_iso,
            "stale_at": stale_iso,
            "expires_at": exp_iso,
        }
        wrote = False
        try:
            with self.transaction() as conn:
                conn.execute(
                    "INSERT OR REPLACE INTO tool_result_cache("
                    "cache_key, tool_name, args_hash, policy, epoch_digest, status, result_json, "
                    "ref_id, size_bytes, created_at, stale_at, expires_at, last_hit_at, hit_count"
                    ") VALUES(?,?,?,?,?,'ok',?,?,?,?,?,?,?,0)",
                    (
                        cache_key,
                        tool_name,
                        args_hash,
                        policy,
                        epoch_digest,
                        result_json,
                        ref_id,
                        size_bytes,
                        now_iso,
                        stale_iso,
                        exp_iso,
                        now_iso,
                    ),
                )
                self._lru.put(cache_key, rec, size_bytes, exp_iso)
                wrote = True
        except sqlite3.DatabaseError:
            self._heal_connection()
        if wrote:
            self._maybe_run_gc()
        return rec

    # ---------------------------------------------------------------- L3 Idempotency Keys
    def get_idempotency(self, idempotency_key: str) -> dict[str, Any] | None:
        now_iso = _iso(_utcnow())
        try:
            with self.read() as conn:
                row = conn.execute(
                    "SELECT * FROM idempotency_keys WHERE idempotency_key = ? AND expires_at > ?",
                    (idempotency_key, now_iso),
                ).fetchone()
                if row is None:
                    return None
                resp_obj = json_loads(row["response_json"], None)
                if resp_obj is None:
                    raise ValueError("corrupted idempotency json")
                return {
                    "idempotency_key": row["idempotency_key"],
                    "tool_name": row["tool_name"],
                    "args_hash": row["args_hash"],
                    "status": row["status"],
                    "response": resp_obj,
                    "created_at": row["created_at"],
                    "expires_at": row["expires_at"],
                }
        except (sqlite3.DatabaseError, ValueError):
            self._heal_connection()
            return None

    def put_idempotency(
        self,
        *,
        idempotency_key: str,
        tool_name: str,
        args_hash: str,
        status: str,
        response: dict[str, Any],
        ttl_seconds: int = 86400,
    ) -> None:
        now = _utcnow()
        now_iso = _iso(now)
        exp_iso = _iso(now + timedelta(seconds=max(60, int(ttl_seconds))))
        resp_json = json_dumps(response, compact=True)
        try:
            with self.transaction() as conn:
                conn.execute(
                    "INSERT OR REPLACE INTO idempotency_keys("
                    "idempotency_key, tool_name, args_hash, status, response_json, created_at, expires_at"
                    ") VALUES(?,?,?,?,?,?,?)",
                    (idempotency_key, tool_name, args_hash, status, resp_json, now_iso, exp_iso),
                )
        except sqlite3.DatabaseError:
            self._heal_connection()

    # ---------------------------------------------------------------- L3 Spillover Blobs
    def put_spillover(
        self,
        *,
        ref_id: str,
        tool_name: str,
        rows: list[dict[str, Any]],
        schema: list[str],
        summary: dict[str, Any],
        ttl_seconds: int = 7200,
    ) -> dict[str, Any]:
        now = _utcnow()
        now_iso = _iso(now)
        exp_iso = _iso(now + timedelta(seconds=max(60, int(ttl_seconds))))
        raw_bytes = json_dumps(rows, compact=True).encode("utf-8")
        compressed = zlib.compress(raw_bytes, level=6)
        wrote = False
        try:
            with self.transaction() as conn:
                conn.execute(
                    "INSERT OR REPLACE INTO spillover_blobs("
                    "ref_id, tool_name, total_rows, schema_json, summary_json, payload_blob, "
                    "encoding, raw_bytes, compressed_bytes, created_at, expires_at"
                    ") VALUES(?,?,?,?,?,?,'zlib',?,?,?,?)",
                    (
                        ref_id,
                        tool_name,
                        len(rows),
                        json_dumps(schema),
                        json_dumps(summary),
                        sqlite3.Binary(compressed),
                        len(raw_bytes),
                        len(compressed),
                        now_iso,
                        exp_iso,
                    ),
                )
                wrote = True
        except sqlite3.DatabaseError:
            self._heal_connection()
        if wrote:
            self._maybe_run_gc()
        return {
            "ref_id": ref_id,
            "total_rows": len(rows),
            "raw_bytes": len(raw_bytes),
            "compressed_bytes": len(compressed),
            "expires_at": exp_iso,
        }

    def get_spillover(self, ref_id: str) -> dict[str, Any] | None:
        now_iso = _iso(_utcnow())
        try:
            with self.read() as conn:
                row = conn.execute(
                    "SELECT * FROM spillover_blobs WHERE ref_id = ? AND expires_at > ?",
                    (ref_id, now_iso),
                ).fetchone()
                if row is None:
                    return None
                raw = zlib.decompress(bytes(row["payload_blob"])).decode("utf-8")
                schema_obj = json_loads(row["schema_json"], None)
                summary_obj = json_loads(row["summary_json"], None)
                rows_obj = json_loads(raw, None)
                if schema_obj is None or summary_obj is None or rows_obj is None:
                    raise ValueError("corrupted spillover json")
                return {
                    "ref_id": row["ref_id"],
                    "tool_name": row["tool_name"],
                    "total_rows": int(row["total_rows"]),
                    "schema": schema_obj,
                    "summary": summary_obj,
                    "rows": rows_obj,
                    "created_at": row["created_at"],
                    "expires_at": row["expires_at"],
                }
        except (sqlite3.DatabaseError, zlib.error, ValueError):
            self._heal_connection()
            return None

    # ---------------------------------------------------------------- GC / Purge / Stats
    def run_gc(self) -> dict[str, int]:
        """清理过期条目并在超出软容量上限时按 LRU 淘汰至 75% 水位。"""
        now_iso = _iso(_utcnow())
        removed = 0
        try:
            with self.transaction() as conn:
                exp_tables = ["snapshot_cache", "tool_result_cache", "idempotency_keys", "spillover_blobs"]
                for ext in self._extensions.values():
                    for tbl in ext.get("expirable_tables", ()):
                        if tbl not in exp_tables:
                            exp_tables.append(tbl)
                for tbl in exp_tables:
                    try:
                        cur = conn.execute(f"DELETE FROM {tbl} WHERE expires_at <= ?", (now_iso,))
                        removed += max(0, cur.rowcount)
                    except sqlite3.OperationalError:
                        continue

                total_bytes = int(
                    conn.execute(
                        "SELECT "
                        "(SELECT COALESCE(SUM(size_bytes), 0) FROM snapshot_cache) + "
                        "(SELECT COALESCE(SUM(size_bytes), 0) FROM tool_result_cache) + "
                        "(SELECT COALESCE(SUM(compressed_bytes), 0) FROM spillover_blobs)"
                    ).fetchone()[0]
                )
                target = int(self.disk_soft_limit_bytes * 0.75)
                if total_bytes > self.disk_soft_limit_bytes:
                    for tbl, col in (("tool_result_cache", "size_bytes"), ("snapshot_cache", "size_bytes")):
                        if total_bytes <= target:
                            break
                        victims = conn.execute(
                            f"SELECT cache_key, {col} AS sz FROM {tbl} ORDER BY last_hit_at ASC LIMIT 200"
                        ).fetchall()
                        for v in victims:
                            if total_bytes <= target:
                                break
                            conn.execute(f"DELETE FROM {tbl} WHERE cache_key = ?", (v["cache_key"],))
                            total_bytes -= int(v["sz"] or 0)
                            removed += 1
        except sqlite3.DatabaseError:
            self._heal_connection()
        return {"removed": removed}

    def purge(self) -> dict[str, int]:
        """手动清空全部核心与扩展缓存表（保留每日统计历史），供排障与强刷使用。"""
        cleared: dict[str, int] = {}
        try:
            with self.transaction() as conn:
                self._lru.clear()
                for tbl in ("snapshot_cache", "tool_result_cache", "idempotency_keys", "spillover_blobs"):
                    cur = conn.execute(f"DELETE FROM {tbl}")
                    cleared[tbl] = max(0, cur.rowcount)
                for ext in self._extensions.values():
                    for tbl in ext.get("tables", ()):
                        if tbl in cleared:
                            continue
                        try:
                            cur = conn.execute(f"DELETE FROM {tbl}")
                            cleared[tbl] = max(0, cur.rowcount)
                        except sqlite3.OperationalError:
                            pass
                    if ext.get("optional_ready"):
                        for tbl in ext.get("optional_tables", ()):
                            if tbl in cleared:
                                continue
                            try:
                                cur = conn.execute(f"DELETE FROM {tbl}")
                                cleared[tbl] = max(0, cur.rowcount)
                            except sqlite3.OperationalError:
                                pass
        except sqlite3.DatabaseError:
            self._heal_connection()
        return cleared

    def storage_stats(self) -> dict[str, Any]:
        try:
            with self.read() as conn:
                snap = conn.execute("SELECT COUNT(*) AS n, COALESCE(SUM(size_bytes), 0) AS b FROM snapshot_cache").fetchone()
                tool = conn.execute("SELECT COUNT(*) AS n, COALESCE(SUM(size_bytes), 0) AS b FROM tool_result_cache").fetchone()
                spill = conn.execute(
                    "SELECT COUNT(*) AS n, COALESCE(SUM(compressed_bytes), 0) AS b FROM spillover_blobs"
                ).fetchone()
                idemp = conn.execute("SELECT COUNT(*) AS n FROM idempotency_keys").fetchone()
                ext_stats: dict[str, int] = {}
                for ext in self._extensions.values():
                    for tbl in ext.get("tables", ()):
                        try:
                            row = conn.execute(f"SELECT COUNT(*) AS n FROM {tbl}").fetchone()
                            ext_stats[tbl] = int(row["n"]) if row else 0
                        except sqlite3.OperationalError:
                            ext_stats[tbl] = 0
                out: dict[str, Any] = {
                    "lru": self._lru.stats(),
                    "snapshots": {"count": int(snap["n"]), "bytes": int(snap["b"])},
                    "tool_results": {"count": int(tool["n"]), "bytes": int(tool["b"])},
                    "spillover_blobs": {"count": int(spill["n"]), "bytes": int(spill["b"])},
                    "idempotency_keys": int(idemp["n"]),
                    "rebuilt_count": self.rebuilt_count,
                }
                if ext_stats:
                    out["extensions"] = ext_stats
                return out
        except sqlite3.DatabaseError:
            self._heal_connection()
            return {"lru": self._lru.stats(), "rebuilt_count": self.rebuilt_count}
