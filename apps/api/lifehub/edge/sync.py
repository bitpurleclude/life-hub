# -*- coding: utf-8 -*-
"""Phase 4 端云协同底座：本地 P0 节点探活、L7 离线降级快照缓存与幂等 Outbox 断网回放队列。"""
from __future__ import annotations

import json
import sqlite3
import time
import urllib.error
import urllib.request
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Any

from lifehub.agent.db import AgentStore
from lifehub.cache.store import CacheStore
from lifehub.settings import Settings

EDGE_AGENT_SCHEMA = """
CREATE TABLE IF NOT EXISTS edge_nodes (
  node_id      TEXT PRIMARY KEY,
  name         TEXT NOT NULL,
  role         TEXT NOT NULL,
  base_url     TEXT NOT NULL DEFAULT '',
  status       TEXT NOT NULL DEFAULT 'unknown',
  latency_ms   INTEGER,
  last_seen_at TEXT,
  last_error   TEXT NOT NULL DEFAULT '',
  meta_json    TEXT NOT NULL DEFAULT '{}',
  created_at   TEXT NOT NULL,
  updated_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS edge_outbox (
  id              TEXT PRIMARY KEY,
  node_id         TEXT NOT NULL,
  action_type     TEXT NOT NULL,
  payload_json    TEXT NOT NULL,
  idempotency_key TEXT UNIQUE NOT NULL,
  status          TEXT NOT NULL DEFAULT 'pending',
  attempts        INTEGER NOT NULL DEFAULT 0,
  last_error      TEXT NOT NULL DEFAULT '',
  created_at      TEXT NOT NULL,
  updated_at      TEXT NOT NULL,
  dispatched_at   TEXT
);
CREATE INDEX IF NOT EXISTS idx_edge_outbox_node_status
  ON edge_outbox(node_id, status, created_at ASC);
"""

EDGE_CACHE_SCHEMA = """
CREATE TABLE IF NOT EXISTS edge_snapshot_cache (
  cache_key    TEXT PRIMARY KEY,
  node_id      TEXT NOT NULL,
  resource     TEXT NOT NULL,
  payload_json TEXT NOT NULL,
  size_bytes   INTEGER NOT NULL DEFAULT 0,
  synced_at    TEXT NOT NULL,
  expires_at   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_edge_snap_node_res
  ON edge_snapshot_cache(node_id, resource);
"""


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


class EdgeManager:
    """管理边缘节点注册/探活、L7 离线降级只读快照（cache.db）与断网写操作 Outbox 队列（agent.db）。"""

    def __init__(self, agent_store: AgentStore, cache_store: CacheStore, settings: Settings) -> None:
        self.agent_store = agent_store
        self.cache_store = cache_store
        self.settings = settings
        self._init_tables()
        if self.settings.agent_local_base_url:
            self.register_node(
                "local_p0_llm",
                name="本地 P0 隐私推理节点",
                role="local_p0_llm",
                base_url=self.settings.agent_local_base_url,
                meta={"model": self.settings.agent_local_model or ""},
            )

    def _init_tables(self) -> None:
        with self.agent_store._lock:
            self.agent_store.conn.executescript(EDGE_AGENT_SCHEMA)
            self.agent_store.conn.commit()
        self._ensure_cache_table()

    def _ensure_cache_table(self) -> None:
        with self.cache_store._lock:
            self.cache_store.conn.executescript(EDGE_CACHE_SCHEMA)
            self.cache_store.conn.commit()

    # ---------------------------------------------------------------- Edge Nodes
    def register_node(
        self,
        node_id: str,
        *,
        name: str,
        role: str,
        base_url: str = "",
        meta: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        nid = str(node_id or "").strip()
        if not nid:
            raise ValueError("node_id 不能为空")
        now = _iso(_utcnow())
        clean_url = str(base_url or "").strip().rstrip("/")
        meta_json = json.dumps(meta or {}, ensure_ascii=False)
        with self.agent_store._lock:
            self.agent_store.conn.execute(
                "INSERT INTO edge_nodes("
                "node_id, name, role, base_url, status, meta_json, created_at, updated_at"
                ") VALUES(?,?,?,?,'unknown',?,?,?) "
                "ON CONFLICT(node_id) DO UPDATE SET "
                "name=excluded.name, role=excluded.role, base_url=excluded.base_url, "
                "meta_json=excluded.meta_json, updated_at=excluded.updated_at",
                (nid, str(name or nid).strip(), str(role or "edge").strip(), clean_url, meta_json, now, now),
            )
            self.agent_store.conn.commit()
            row = self.agent_store.conn.execute(
                "SELECT * FROM edge_nodes WHERE node_id = ?",
                (nid,),
            ).fetchone()
        return self._decode_node(row)

    def get_node(self, node_id: str) -> dict[str, Any] | None:
        with self.agent_store._lock:
            row = self.agent_store.conn.execute(
                "SELECT * FROM edge_nodes WHERE node_id = ?",
                (node_id,),
            ).fetchone()
        return self._decode_node(row) if row is not None else None

    def list_nodes(self) -> list[dict[str, Any]]:
        with self.agent_store._lock:
            rows = self.agent_store.conn.execute(
                "SELECT * FROM edge_nodes ORDER BY node_id ASC"
            ).fetchall()
        return [self._decode_node(r) for r in rows]

    def probe_node(self, node_id: str, *, timeout_seconds: float = 3.0) -> dict[str, Any]:
        """对边缘/本地 P0 节点执行轻量 HTTP GET 探活（优先 /models，404/405 时回退 /healthz）。"""
        node = self.get_node(node_id)
        if node is None:
            raise ValueError(f"未注册的边缘节点：{node_id}")

        base_url = str(node["base_url"] or "").strip().rstrip("/")
        now = _iso(_utcnow())
        if not base_url:
            return self._update_node_status(
                node_id,
                status="offline",
                latency_ms=None,
                last_seen_at=node.get("last_seen_at"),
                last_error="节点未配置 base_url",
                updated_at=now,
            )

        timeout = max(0.2, float(timeout_seconds))
        candidates = (f"{base_url}/models", f"{base_url}/healthz")
        t0 = time.perf_counter()
        last_err = ""
        online = False

        for idx, url in enumerate(candidates):
            req = urllib.request.Request(url, headers={"Accept": "application/json"}, method="GET")
            try:
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    if 200 <= int(getattr(resp, "status", 200)) < 400:
                        online = True
                        break
                    last_err = f"HTTP {getattr(resp, 'status', 500)}"
            except urllib.error.HTTPError as exc:
                last_err = f"HTTP {exc.code}"
                # 仅在首个探测路径不存在（404/405）时尝试回退 /healthz
                if idx == 0 and exc.code in {404, 405}:
                    continue
                break
            except urllib.error.URLError as exc:
                last_err = f"URLError: {exc.reason}"
                break
            except TimeoutError:
                last_err = f"Timeout (>{timeout}s)"
                break
            except Exception as exc:
                last_err = str(exc)
                break

        latency_ms = max(0, int((time.perf_counter() - t0) * 1000))
        return self._update_node_status(
            node_id,
            status="online" if online else "offline",
            latency_ms=latency_ms,
            last_seen_at=now if online else node.get("last_seen_at"),
            last_error="" if online else last_err[:300],
            updated_at=now,
        )

    def _update_node_status(
        self,
        node_id: str,
        *,
        status: str,
        latency_ms: int | None,
        last_seen_at: str | None,
        last_error: str,
        updated_at: str,
    ) -> dict[str, Any]:
        with self.agent_store._lock:
            self.agent_store.conn.execute(
                "UPDATE edge_nodes SET status = ?, latency_ms = ?, last_seen_at = ?, last_error = ?, updated_at = ? "
                "WHERE node_id = ?",
                (status, latency_ms, last_seen_at, last_error, updated_at, node_id),
            )
            self.agent_store.conn.commit()
            row = self.agent_store.conn.execute(
                "SELECT * FROM edge_nodes WHERE node_id = ?",
                (node_id,),
            ).fetchone()
        return self._decode_node(row)

    @staticmethod
    def _decode_node(row: Any) -> dict[str, Any]:
        return {
            "node_id": str(row["node_id"]),
            "name": str(row["name"]),
            "role": str(row["role"]),
            "base_url": str(row["base_url"] or ""),
            "status": str(row["status"]),
            "latency_ms": int(row["latency_ms"]) if row["latency_ms"] is not None else None,
            "last_seen_at": row["last_seen_at"],
            "last_error": str(row["last_error"] or ""),
            "meta": json.loads(row["meta_json"] or "{}"),
            "created_at": str(row["created_at"]),
            "updated_at": str(row["updated_at"]),
        }

    # ---------------------------------------------------------------- L7 Edge Fallback Snapshot Cache
    def read_with_fallback(
        self,
        node_id: str,
        resource: str,
        fetcher: Callable[[], dict[str, Any]],
        *,
        ttl_seconds: int = 86400,
    ) -> dict[str, Any]:
        """优先在线拉取并刷新 L7 快照；远端异常时自动降级返回本地缓存快照并显式标注 stale_since。"""
        cache_key = f"edge:{node_id}:{resource}"
        now = _utcnow()
        now_iso = _iso(now)

        try:
            data = fetcher()
            exp_iso = _iso(now + timedelta(seconds=max(30, int(ttl_seconds))))
            payload_json = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            size_bytes = len(payload_json.encode("utf-8"))
            self._put_edge_snapshot(
                cache_key=cache_key,
                node_id=node_id,
                resource=resource,
                payload_json=payload_json,
                size_bytes=size_bytes,
                synced_at=now_iso,
                expires_at=exp_iso,
            )
            self.cache_store.record_metric("L7_EDGE", miss=True)
            return {
                "data": data,
                "stale": False,
                "stale_since": None,
                "source": "live",
                "node_id": node_id,
                "resource": resource,
                "synced_at": now_iso,
            }
        except Exception as exc:
            cached = self._get_edge_snapshot(cache_key, now_iso)
            if cached is not None:
                self.cache_store.record_metric("L7_EDGE", stale_hit=True)
                return {
                    "data": cached["payload"],
                    "stale": True,
                    "stale_since": cached["synced_at"],
                    "source": "edge_cache_fallback",
                    "node_id": node_id,
                    "resource": resource,
                    "warning": (
                        f"节点 {node_id} 资源 {resource} 实时拉取失败（{exc}），"
                        f"已降级返回 {cached['synced_at']} 同步的本地 L7 快照。"
                    ),
                }
            raise

    def _put_edge_snapshot(
        self,
        *,
        cache_key: str,
        node_id: str,
        resource: str,
        payload_json: str,
        size_bytes: int,
        synced_at: str,
        expires_at: str,
    ) -> None:
        with self.cache_store._lock:
            try:
                self.cache_store.conn.execute(
                    "INSERT OR REPLACE INTO edge_snapshot_cache("
                    "cache_key, node_id, resource, payload_json, size_bytes, synced_at, expires_at"
                    ") VALUES(?,?,?,?,?,?,?)",
                    (cache_key, node_id, resource, payload_json, size_bytes, synced_at, expires_at),
                )
                self.cache_store.conn.commit()
            except sqlite3.OperationalError:
                self._ensure_cache_table()
                self.cache_store.conn.execute(
                    "INSERT OR REPLACE INTO edge_snapshot_cache("
                    "cache_key, node_id, resource, payload_json, size_bytes, synced_at, expires_at"
                    ") VALUES(?,?,?,?,?,?,?)",
                    (cache_key, node_id, resource, payload_json, size_bytes, synced_at, expires_at),
                )
                self.cache_store.conn.commit()

    def _get_edge_snapshot(self, cache_key: str, now_iso: str) -> dict[str, Any] | None:
        with self.cache_store._lock:
            try:
                row = self.cache_store.conn.execute(
                    "SELECT * FROM edge_snapshot_cache WHERE cache_key = ? AND expires_at > ?",
                    (cache_key, now_iso),
                ).fetchone()
            except sqlite3.OperationalError:
                self._ensure_cache_table()
                return None
            if row is None:
                return None
            return {
                "cache_key": str(row["cache_key"]),
                "node_id": str(row["node_id"]),
                "resource": str(row["resource"]),
                "payload": json.loads(row["payload_json"]),
                "synced_at": str(row["synced_at"]),
                "expires_at": str(row["expires_at"]),
            }

    # ---------------------------------------------------------------- Outbox Queue
    def enqueue_outbox(
        self,
        node_id: str,
        action_type: str,
        payload: dict[str, Any],
        *,
        idempotency_key: str,
    ) -> dict[str, Any]:
        """幂等入队断网写操作：相同 idempotency_key 直接返回已有记录，绝不重复建单。"""
        nid = str(node_id or "").strip()
        atype = str(action_type or "").strip()
        ikey = str(idempotency_key or "").strip()
        if not nid or not atype or not ikey:
            raise ValueError("node_id、action_type、idempotency_key 均不能为空")

        now = _iso(_utcnow())
        with self.agent_store._lock:
            existing = self.agent_store.conn.execute(
                "SELECT * FROM edge_outbox WHERE idempotency_key = ?",
                (ikey,),
            ).fetchone()
            if existing is not None:
                return self._decode_outbox(existing)

            oid = f"obx_{uuid.uuid4().hex[:14]}"
            self.agent_store.conn.execute(
                "INSERT INTO edge_outbox("
                "id, node_id, action_type, payload_json, idempotency_key, status, attempts, last_error, created_at, updated_at, dispatched_at"
                ") VALUES(?,?,?,?,?,'pending',0,'',?,?,NULL)",
                (oid, nid, atype, json.dumps(payload, ensure_ascii=False), ikey, now, now),
            )
            self.agent_store.conn.commit()
            row = self.agent_store.conn.execute(
                "SELECT * FROM edge_outbox WHERE id = ?",
                (oid,),
            ).fetchone()
        return self._decode_outbox(row)

    def list_outbox(
        self,
        *,
        status: str | None = "pending",
        node_id: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        lim = max(1, min(200, int(limit)))
        clauses: list[str] = []
        params: list[Any] = []
        if status and status != "all":
            clauses.append("status = ?")
            params.append(status)
        if node_id:
            clauses.append("node_id = ?")
            params.append(node_id)
        where = f"WHERE {' AND '.join(clauses)} " if clauses else ""
        params.append(lim)
        with self.agent_store._lock:
            rows = self.agent_store.conn.execute(
                f"SELECT * FROM edge_outbox {where}ORDER BY created_at ASC, rowid ASC LIMIT ?",
                params,
            ).fetchall()
        return [self._decode_outbox(r) for r in rows]

    def flush_outbox(
        self,
        node_id: str,
        dispatcher: Callable[[dict[str, Any]], bool],
    ) -> dict[str, Any]:
        """按 FIFO 顺序回放指定节点的待发送 Outbox 队列，成功标 dispatched，失败累计 attempts 与错误详情。"""
        items = self.list_outbox(status="pending", node_id=node_id, limit=200)
        dispatched = 0
        failed = 0
        errors: list[dict[str, Any]] = []

        for item in items:
            now = _iso(_utcnow())
            ok = False
            err_msg = ""
            try:
                ok = bool(dispatcher(item))
                if not ok:
                    err_msg = "dispatcher 返回 False"
            except Exception as exc:
                ok = False
                err_msg = str(exc)[:300]

            with self.agent_store._lock:
                if ok:
                    self.agent_store.conn.execute(
                        "UPDATE edge_outbox SET status = 'dispatched', attempts = attempts + 1, "
                        "last_error = '', dispatched_at = ?, updated_at = ? WHERE id = ?",
                        (now, now, item["id"]),
                    )
                    dispatched += 1
                else:
                    self.agent_store.conn.execute(
                        "UPDATE edge_outbox SET attempts = attempts + 1, last_error = ?, updated_at = ? WHERE id = ?",
                        (err_msg, now, item["id"]),
                    )
                    failed += 1
                    errors.append({"id": item["id"], "idempotency_key": item["idempotency_key"], "error": err_msg})
                self.agent_store.conn.commit()

        remaining = len(self.list_outbox(status="pending", node_id=node_id, limit=200))
        return {
            "node_id": node_id,
            "processed": len(items),
            "dispatched": dispatched,
            "failed": failed,
            "remaining_pending": remaining,
            "errors": errors,
        }

    @staticmethod
    def _decode_outbox(row: Any) -> dict[str, Any]:
        return {
            "id": str(row["id"]),
            "node_id": str(row["node_id"]),
            "action_type": str(row["action_type"]),
            "payload": json.loads(row["payload_json"] or "{}"),
            "idempotency_key": str(row["idempotency_key"]),
            "status": str(row["status"]),
            "attempts": int(row["attempts"]),
            "last_error": str(row["last_error"] or ""),
            "created_at": str(row["created_at"]),
            "updated_at": str(row["updated_at"]),
            "dispatched_at": row["dispatched_at"],
        }
