# -*- coding: utf-8 -*-
"""状态库：待办的勾选、拍板结果这类运行期状态。

分工：待办的“定义”在 YAML 里（随 git），待办的“状态”在这里（服务可写、手机可勾）。
path 为 None 时用内存库，重启即清空（演示模式用）。
"""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from lifehub.infra.db import open_sqlite

STATE_SCHEMA_VERSION = 6

SCHEMA = """
CREATE TABLE IF NOT EXISTS task_state (
  task_id TEXT PRIMARY KEY,
  status TEXT NOT NULL,            -- done | dismissed
  resolution TEXT DEFAULT '',      -- 拍板结论或备注
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ui_prefs (
  pref_key TEXT PRIMARY KEY,
  payload TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS auth_sessions (
  token_hash TEXT PRIMARY KEY,
  username TEXT NOT NULL,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  user_agent TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS car_radar_config (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  enabled INTEGER NOT NULL DEFAULT 1,
  routine_interval_days INTEGER NOT NULL DEFAULT 3,
  routine_run_time TEXT NOT NULL DEFAULT '08:30',
  monthly_enabled INTEGER NOT NULL DEFAULT 1,
  monthly_day INTEGER NOT NULL DEFAULT 12,
  monthly_run_time TEXT NOT NULL DEFAULT '09:00',
  custom_focus TEXT NOT NULL DEFAULT '',
  webhook_url TEXT NOT NULL DEFAULT '',
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS car_radar_runs (
  id TEXT PRIMARY KEY,
  mode TEXT NOT NULL,              -- routine | monthly
  trigger TEXT NOT NULL,           -- scheduled | manual | ingest | cli
  status TEXT NOT NULL,            -- running | completed | failed
  model TEXT NOT NULL DEFAULT '',
  started_at TEXT NOT NULL,
  finished_at TEXT,
  fetched_count INTEGER NOT NULL DEFAULT 0,
  inserted_count INTEGER NOT NULL DEFAULT 0,
  deduped_count INTEGER NOT NULL DEFAULT 0,
  prompt_tokens INTEGER NOT NULL DEFAULT 0,
  completion_tokens INTEGER NOT NULL DEFAULT 0,
  summary TEXT NOT NULL DEFAULT '',
  error TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS car_radar_items (
  id TEXT PRIMARY KEY,
  fingerprint TEXT UNIQUE NOT NULL,
  run_id TEXT,
  mode TEXT NOT NULL DEFAULT 'routine',
  category TEXT NOT NULL,          -- new_model | finance | promo | policy | sales | risk | revival
  impact TEXT NOT NULL DEFAULT 'medium',      -- high | medium | low
  confidence TEXT NOT NULL DEFAULT 'medium',  -- high | medium | low
  car_id TEXT,
  brand_id TEXT,
  entity_name TEXT NOT NULL DEFAULT '',
  title TEXT NOT NULL,
  summary TEXT NOT NULL,
  action_hint TEXT NOT NULL DEFAULT '',
  patch_json TEXT NOT NULL DEFAULT '{}',
  sources_json TEXT NOT NULL DEFAULT '[]',
  published_at TEXT,
  discovered_at TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'unread',      -- unread | read | starred | adopted | dismissed
  user_note TEXT NOT NULL DEFAULT '',
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS house_custom_scenarios (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  payload_json TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS workspace_profiles (
  workspace_key TEXT PRIMARY KEY,
  payload_json TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS workspace_entries (
  id TEXT PRIMARY KEY,
  workspace_key TEXT NOT NULL,
  kind TEXT NOT NULL,
  sort_order INTEGER NOT NULL DEFAULT 0,
  payload_json TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS domain_epochs (
  epoch_key TEXT PRIMARY KEY,
  version INTEGER NOT NULL DEFAULT 1,
  fingerprint TEXT NOT NULL DEFAULT '',
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_car_radar_items_status ON car_radar_items(status, discovered_at DESC);
CREATE INDEX IF NOT EXISTS idx_car_radar_items_car ON car_radar_items(car_id);
CREATE INDEX IF NOT EXISTS idx_car_radar_items_brand ON car_radar_items(brand_id);
CREATE INDEX IF NOT EXISTS idx_car_radar_runs_started ON car_radar_runs(started_at DESC);
CREATE INDEX IF NOT EXISTS idx_workspace_entries_key_kind ON workspace_entries(workspace_key, kind, sort_order, created_at);
CREATE INDEX IF NOT EXISTS idx_domain_epochs_updated ON domain_epochs(updated_at);
"""


class StateStore:
    def __init__(self, path: Path | None, *, fixed_now: str | None = None):
        self._lock = threading.RLock()
        self._fixed_now = fixed_now
        self.conn = open_sqlite(path, check_same_thread=False)
        with self._lock:
            cur_ver = int(self.conn.execute("PRAGMA user_version").fetchone()[0])
            self.conn.executescript(SCHEMA)
            if cur_ver != STATE_SCHEMA_VERSION:
                self.conn.execute(f"PRAGMA user_version = {STATE_SCHEMA_VERSION}")
                self.conn.commit()

    def all(self) -> dict[str, dict]:
        with self._lock:
            rows = self.conn.execute("SELECT * FROM task_state").fetchall()
        return {r["task_id"]: dict(r) for r in rows}

    def set(self, task_id: str, status: str, resolution: str | None = None) -> dict:
        """写状态；改回 open 等于删掉这条记录。resolution=None 保留旧结论，resolution='' 显式清空。"""
        with self._lock:
            if status == "open":
                self.conn.execute("DELETE FROM task_state WHERE task_id=?", (task_id,))
                self._bump_epoch_unlocked("tasks")
                self.conn.commit()
                return {"task_id": task_id, "status": "open", "resolution": "", "updated_at": None}
            if resolution is None:
                prev = self.conn.execute("SELECT resolution FROM task_state WHERE task_id=?", (task_id,)).fetchone()
                eff_resolution = prev["resolution"] if prev else ""
            else:
                eff_resolution = resolution
            self.conn.execute(
                "INSERT INTO task_state(task_id, status, resolution, updated_at) VALUES(?,?,?,?) "
                "ON CONFLICT(task_id) DO UPDATE SET status=excluded.status, "
                "resolution=excluded.resolution, updated_at=excluded.updated_at",
                (task_id, status, eff_resolution, date.today().isoformat()),
            )
            self._bump_epoch_unlocked("tasks")
            self.conn.commit()
            return dict(self.conn.execute("SELECT * FROM task_state WHERE task_id=?", (task_id,)).fetchone())

    def get_pref(self, key: str) -> dict | None:
        with self._lock:
            row = self.conn.execute("SELECT payload, updated_at FROM ui_prefs WHERE pref_key=?", (key,)).fetchone()
        if row is None:
            return None
        try:
            data = json.loads(row["payload"])
        except (TypeError, ValueError):
            return None
        return {"data": data, "updated_at": row["updated_at"]}

    def set_pref(self, key: str, data: dict) -> dict:
        now = datetime.now().isoformat(timespec="seconds")
        with self._lock:
            self.conn.execute(
                "INSERT INTO ui_prefs(pref_key, payload, updated_at) VALUES(?,?,?) "
                "ON CONFLICT(pref_key) DO UPDATE SET payload=excluded.payload, updated_at=excluded.updated_at",
                (key, json.dumps(data, ensure_ascii=False), now),
            )
            if key == "car_decision":
                self._bump_epoch_unlocked("car")
            self.conn.commit()
        return {"data": data, "updated_at": now}

    def create_session(self, token_hash: str, username: str, ttl_seconds: int, user_agent: str = "") -> dict:
        now_dt = datetime.now(timezone.utc)
        exp_dt = now_dt + timedelta(seconds=max(60, int(ttl_seconds)))
        now_iso = now_dt.isoformat(timespec="seconds")
        exp_iso = exp_dt.isoformat(timespec="seconds")
        ua = (user_agent or "")[:256]
        with self._lock:
            self.conn.execute("DELETE FROM auth_sessions WHERE expires_at <= ?", (now_iso,))
            self.conn.execute(
                "INSERT OR REPLACE INTO auth_sessions(token_hash, username, created_at, expires_at, user_agent) "
                "VALUES(?,?,?,?,?)",
                (token_hash, username, now_iso, exp_iso, ua),
            )
            self.conn.commit()
        return {"username": username, "created_at": now_iso, "expires_at": exp_iso}

    def get_session(self, token_hash: str) -> dict | None:
        now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._lock:
            row = self.conn.execute(
                "SELECT token_hash, username, created_at, expires_at FROM auth_sessions WHERE token_hash=?",
                (token_hash,),
            ).fetchone()
            if row is None:
                return None
            if row["expires_at"] <= now_iso:
                self.conn.execute("DELETE FROM auth_sessions WHERE token_hash=?", (token_hash,))
                self.conn.commit()
                return None
            return dict(row)

    def delete_session(self, token_hash: str) -> None:
        with self._lock:
            self.conn.execute("DELETE FROM auth_sessions WHERE token_hash=?", (token_hash,))
            self.conn.commit()

    def delete_all_sessions(self) -> int:
        with self._lock:
            cur = self.conn.execute("DELETE FROM auth_sessions")
            self.conn.commit()
            return cur.rowcount

    # ---------------------------------------------------------------- 选车情报雷达
    def get_radar_config(self) -> dict | None:
        with self._lock:
            row = self.conn.execute("SELECT * FROM car_radar_config WHERE id = 1").fetchone()
        if row is None:
            return None
        d = dict(row)
        d["enabled"] = bool(d["enabled"])
        d["monthly_enabled"] = bool(d["monthly_enabled"])
        return d

    def save_radar_config(
        self,
        *,
        enabled: bool,
        routine_interval_days: int,
        routine_run_time: str,
        monthly_enabled: bool,
        monthly_day: int,
        monthly_run_time: str,
        custom_focus: str = "",
        webhook_url: str = "",
        updated_at: str | None = None,
    ) -> dict:
        now = updated_at or datetime.now().isoformat(timespec="seconds")
        with self._lock:
            self.conn.execute(
                "INSERT INTO car_radar_config("
                "id, enabled, routine_interval_days, routine_run_time, "
                "monthly_enabled, monthly_day, monthly_run_time, custom_focus, webhook_url, updated_at"
                ") VALUES(1,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(id) DO UPDATE SET "
                "enabled=excluded.enabled, "
                "routine_interval_days=excluded.routine_interval_days, "
                "routine_run_time=excluded.routine_run_time, "
                "monthly_enabled=excluded.monthly_enabled, "
                "monthly_day=excluded.monthly_day, "
                "monthly_run_time=excluded.monthly_run_time, "
                "custom_focus=excluded.custom_focus, "
                "webhook_url=excluded.webhook_url, "
                "updated_at=excluded.updated_at",
                (
                    1 if enabled else 0,
                    max(1, min(30, int(routine_interval_days))),
                    routine_run_time,
                    1 if monthly_enabled else 0,
                    max(1, min(28, int(monthly_day))),
                    monthly_run_time,
                    custom_focus.strip(),
                    webhook_url.strip(),
                    now,
                ),
            )
            self._bump_epoch_unlocked("radar")
            self.conn.commit()
        return self.get_radar_config() or {}

    def create_radar_run(
        self,
        *,
        run_id: str,
        mode: str,
        trigger: str,
        model: str = "",
        started_at: str | None = None,
        status: str = "running",
    ) -> dict:
        ts = started_at or datetime.now().isoformat(timespec="seconds")
        with self._lock:
            self.conn.execute(
                "INSERT INTO car_radar_runs(id, mode, trigger, status, model, started_at) VALUES(?,?,?,?,?,?)",
                (run_id, mode, trigger, status, model, ts),
            )
            self.conn.commit()
            row = self.conn.execute("SELECT * FROM car_radar_runs WHERE id=?", (run_id,)).fetchone()
        return dict(row)

    def finish_radar_run(
        self,
        run_id: str,
        *,
        status: str,
        finished_at: str | None = None,
        fetched_count: int = 0,
        inserted_count: int = 0,
        deduped_count: int = 0,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        summary: str = "",
        error: str = "",
    ) -> dict | None:
        ts = finished_at or datetime.now().isoformat(timespec="seconds")
        with self._lock:
            self.conn.execute(
                "UPDATE car_radar_runs SET "
                "status=?, finished_at=?, fetched_count=?, inserted_count=?, deduped_count=?, "
                "prompt_tokens=?, completion_tokens=?, summary=?, error=? "
                "WHERE id=?",
                (
                    status,
                    ts,
                    int(fetched_count),
                    int(inserted_count),
                    int(deduped_count),
                    int(prompt_tokens),
                    int(completion_tokens),
                    summary,
                    error,
                    run_id,
                ),
            )
            self.conn.commit()
            row = self.conn.execute("SELECT * FROM car_radar_runs WHERE id=?", (run_id,)).fetchone()
        return dict(row) if row else None

    def list_radar_runs(self, *, limit: int = 20) -> list[dict]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT * FROM car_radar_runs ORDER BY started_at DESC LIMIT ?",
                (max(1, min(100, int(limit))),),
            ).fetchall()
        return [dict(r) for r in rows]

    def latest_radar_run(self, *, mode: str | None = None, status: str | None = None) -> dict | None:
        clauses: list[str] = []
        params: list[object] = []
        if mode is not None:
            clauses.append("mode = ?")
            params.append(mode)
        if status is not None:
            clauses.append("status = ?")
            params.append(status)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._lock:
            row = self.conn.execute(
                f"SELECT * FROM car_radar_runs {where} ORDER BY started_at DESC LIMIT 1",
                tuple(params),
            ).fetchone()
        return dict(row) if row else None

    def count_radar_runs_since(self, since_iso: str) -> int:
        with self._lock:
            row = self.conn.execute(
                "SELECT COUNT(*) AS n FROM car_radar_runs WHERE started_at >= ? AND trigger != 'ingest'",
                (since_iso,),
            ).fetchone()
        return int(row["n"]) if row else 0

    def _decode_radar_item(self, row: sqlite3.Row) -> dict:
        d = dict(row)
        try:
            d["patch"] = json.loads(d.pop("patch_json") or "{}")
        except (TypeError, ValueError):
            d["patch"] = {}
        try:
            d["sources"] = json.loads(d.pop("sources_json") or "[]")
        except (TypeError, ValueError):
            d["sources"] = []
        return d

    def upsert_radar_items(
        self,
        items: list[dict],
        *,
        run_id: str | None = None,
        discovered_at: str | None = None,
    ) -> tuple[int, int, list[str]]:
        """按 fingerprint 去重入库；返回 (新增数, 去重跳过数, 新增条目 id 列表)。"""
        now = discovered_at or datetime.now().isoformat(timespec="seconds")
        inserted = 0
        deduped = 0
        inserted_ids: list[str] = []
        with self._lock:
            for item in items:
                fp = str(item["fingerprint"])
                exists = self.conn.execute(
                    "SELECT id FROM car_radar_items WHERE fingerprint = ?",
                    (fp,),
                ).fetchone()
                if exists is not None:
                    deduped += 1
                    continue
                item_id = str(item["id"])
                disc = str(item.get("discovered_at") or now)
                upd = str(item.get("updated_at") or disc)
                self.conn.execute(
                    "INSERT INTO car_radar_items("
                    "id, fingerprint, run_id, mode, category, impact, confidence, "
                    "car_id, brand_id, entity_name, title, summary, action_hint, "
                    "patch_json, sources_json, published_at, discovered_at, status, user_note, updated_at"
                    ") VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        item_id,
                        fp,
                        item.get("run_id") or run_id,
                        str(item.get("mode") or "routine"),
                        str(item["category"]),
                        str(item.get("impact") or "medium"),
                        str(item.get("confidence") or "medium"),
                        item.get("car_id") or None,
                        item.get("brand_id") or None,
                        str(item.get("entity_name") or ""),
                        str(item["title"]),
                        str(item["summary"]),
                        str(item.get("action_hint") or ""),
                        json.dumps(item.get("patch") or {}, ensure_ascii=False),
                        json.dumps(item.get("sources") or [], ensure_ascii=False),
                        item.get("published_at") or None,
                        disc,
                        str(item.get("status") or "unread"),
                        str(item.get("user_note") or ""),
                        upd,
                    ),
                )
                inserted += 1
                inserted_ids.append(item_id)
            if inserted > 0:
                self._bump_epoch_unlocked("radar")
            self.conn.commit()
        return inserted, deduped, inserted_ids

    def list_radar_items(
        self,
        *,
        category: str | None = None,
        impact: str | None = None,
        status: str | None = None,
        car_id: str | None = None,
        brand_id: str | None = None,
        limit: int = 100,
    ) -> list[dict]:
        clauses: list[str] = []
        params: list[object] = []
        if category:
            clauses.append("category = ?")
            params.append(category)
        if impact:
            clauses.append("impact = ?")
            params.append(impact)
        if status and status != "all":
            if status == "active":
                clauses.append("status IN ('unread', 'read', 'starred')")
            else:
                clauses.append("status = ?")
                params.append(status)
        if car_id:
            clauses.append("car_id = ?")
            params.append(car_id)
        if brand_id:
            clauses.append("brand_id = ?")
            params.append(brand_id)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        order = (
            "ORDER BY "
            "CASE status WHEN 'starred' THEN 0 WHEN 'unread' THEN 1 WHEN 'read' THEN 2 WHEN 'adopted' THEN 3 ELSE 4 END, "
            "CASE impact WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END, "
            "discovered_at DESC"
        )
        params.append(max(1, min(300, int(limit))))
        with self._lock:
            rows = self.conn.execute(
                f"SELECT * FROM car_radar_items {where} {order} LIMIT ?",
                tuple(params),
            ).fetchall()
        return [self._decode_radar_item(r) for r in rows]

    def get_radar_item(self, item_id: str) -> dict | None:
        with self._lock:
            row = self.conn.execute("SELECT * FROM car_radar_items WHERE id = ?", (item_id,)).fetchone()
        return self._decode_radar_item(row) if row else None

    def patch_radar_item(
        self,
        item_id: str,
        *,
        status: str | None = None,
        user_note: str | None = None,
        updated_at: str | None = None,
    ) -> dict | None:
        with self._lock:
            prev = self.conn.execute("SELECT * FROM car_radar_items WHERE id = ?", (item_id,)).fetchone()
            if prev is None:
                return None
            new_status = status if status is not None else prev["status"]
            new_note = user_note if user_note is not None else prev["user_note"]
            now = updated_at or datetime.now().isoformat(timespec="seconds")
            self.conn.execute(
                "UPDATE car_radar_items SET status = ?, user_note = ?, updated_at = ? WHERE id = ?",
                (new_status, new_note, now, item_id),
            )
            self._bump_epoch_unlocked("radar")
            self.conn.commit()
            row = self.conn.execute("SELECT * FROM car_radar_items WHERE id = ?", (item_id,)).fetchone()
        return self._decode_radar_item(row) if row else None

    def radar_counts(self) -> dict:
        with self._lock:
            rows = self.conn.execute(
                "SELECT status, impact, category, car_id FROM car_radar_items"
            ).fetchall()
        total = len(rows)
        unread = 0
        unread_high = 0
        starred = 0
        adopted = 0
        by_category: dict[str, int] = {}
        by_car_active: dict[str, int] = {}
        for r in rows:
            st = r["status"]
            if st == "unread":
                unread += 1
                if r["impact"] == "high":
                    unread_high += 1
            elif st == "starred":
                starred += 1
            elif st == "adopted":
                adopted += 1
            if st != "dismissed":
                cat = r["category"]
                by_category[cat] = by_category.get(cat, 0) + 1
            if st in {"unread", "starred"} and r["car_id"]:
                cid = r["car_id"]
                by_car_active[cid] = by_car_active.get(cid, 0) + 1
        return {
            "total": total,
            "unread": unread,
            "unread_high": unread_high,
            "starred": starred,
            "adopted": adopted,
            "by_category": by_category,
            "by_car_active": by_car_active,
        }

    def recent_radar_titles(self, *, limit: int = 40) -> list[dict]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT title, category, entity_name, published_at, status "
                "FROM car_radar_items ORDER BY discovered_at DESC LIMIT ?",
                (max(1, min(100, int(limit))),),
            ).fetchall()
        return [dict(r) for r in rows]

    # ---------------------------------------------------------------- 买房自定义方案
    def _decode_house_scenario(self, row: sqlite3.Row) -> dict:
        try:
            payload = json.loads(row["payload_json"] or "{}")
            if not isinstance(payload, dict):
                payload = {}
        except (TypeError, ValueError):
            payload = {}
        return {
            "id": row["id"],
            "name": row["name"],
            "payload": payload,
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def list_house_scenarios(self) -> list[dict]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT id, name, payload_json, created_at, updated_at "
                "FROM house_custom_scenarios ORDER BY created_at ASC, id ASC"
            ).fetchall()
        return [self._decode_house_scenario(r) for r in rows]

    def get_house_scenario(self, scenario_id: str) -> dict | None:
        with self._lock:
            row = self.conn.execute(
                "SELECT id, name, payload_json, created_at, updated_at "
                "FROM house_custom_scenarios WHERE id = ?",
                (scenario_id,),
            ).fetchone()
        return self._decode_house_scenario(row) if row else None

    def save_house_scenario(self, scenario_id: str, name: str, payload: dict) -> dict:
        now = datetime.now().isoformat(timespec="seconds")
        raw = json.dumps(payload, ensure_ascii=False)
        with self._lock:
            prev = self.conn.execute(
                "SELECT created_at FROM house_custom_scenarios WHERE id = ?",
                (scenario_id,),
            ).fetchone()
            created_at = prev["created_at"] if prev else now
            self.conn.execute(
                "INSERT INTO house_custom_scenarios(id, name, payload_json, created_at, updated_at) "
                "VALUES(?,?,?,?,?) "
                "ON CONFLICT(id) DO UPDATE SET "
                "name=excluded.name, payload_json=excluded.payload_json, updated_at=excluded.updated_at",
                (scenario_id, name, raw, created_at, now),
            )
            self._bump_epoch_unlocked("house")
            self.conn.commit()
            row = self.conn.execute(
                "SELECT id, name, payload_json, created_at, updated_at "
                "FROM house_custom_scenarios WHERE id = ?",
                (scenario_id,),
            ).fetchone()
        return self._decode_house_scenario(row)

    def delete_house_scenario(self, scenario_id: str) -> bool:
        with self._lock:
            cur = self.conn.execute(
                "DELETE FROM house_custom_scenarios WHERE id = ?",
                (scenario_id,),
            )
            if cur.rowcount > 0:
                self._bump_epoch_unlocked("house")
            self.conn.commit()
            return cur.rowcount > 0

    # ---------------------------------------------------------------- 通用专题工作台（装修 / 用车 / 未来扩展）
    def _decode_workspace_profile(self, row: sqlite3.Row) -> dict:
        try:
            payload = json.loads(row["payload_json"] or "{}")
            if not isinstance(payload, dict):
                payload = {}
        except (TypeError, ValueError):
            payload = {}
        return {
            "workspace_key": row["workspace_key"],
            "payload": payload,
            "updated_at": row["updated_at"],
        }

    def _decode_workspace_entry(self, row: sqlite3.Row) -> dict:
        try:
            payload = json.loads(row["payload_json"] or "{}")
            if not isinstance(payload, dict):
                payload = {}
        except (TypeError, ValueError):
            payload = {}
        return {
            "id": row["id"],
            "workspace_key": row["workspace_key"],
            "kind": row["kind"],
            "sort_order": int(row["sort_order"]),
            "payload": payload,
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def get_workspace_profile(self, workspace_key: str) -> dict | None:
        with self._lock:
            row = self.conn.execute(
                "SELECT workspace_key, payload_json, updated_at FROM workspace_profiles WHERE workspace_key = ?",
                (workspace_key,),
            ).fetchone()
        return self._decode_workspace_profile(row) if row else None

    def save_workspace_profile(self, workspace_key: str, payload: dict) -> dict:
        now = datetime.now().isoformat(timespec="seconds")
        raw = json.dumps(payload, ensure_ascii=False)
        with self._lock:
            self.conn.execute(
                "INSERT INTO workspace_profiles(workspace_key, payload_json, updated_at) VALUES(?,?,?) "
                "ON CONFLICT(workspace_key) DO UPDATE SET payload_json=excluded.payload_json, updated_at=excluded.updated_at",
                (workspace_key, raw, now),
            )
            self._bump_epoch_unlocked("workspace")
            self.conn.commit()
            row = self.conn.execute(
                "SELECT workspace_key, payload_json, updated_at FROM workspace_profiles WHERE workspace_key = ?",
                (workspace_key,),
            ).fetchone()
        return self._decode_workspace_profile(row)

    def list_workspace_entries(self, workspace_key: str, *, kind: str | None = None) -> list[dict]:
        with self._lock:
            if kind is not None:
                rows = self.conn.execute(
                    "SELECT id, workspace_key, kind, sort_order, payload_json, created_at, updated_at "
                    "FROM workspace_entries WHERE workspace_key = ? AND kind = ? "
                    "ORDER BY sort_order ASC, created_at ASC, id ASC",
                    (workspace_key, kind),
                ).fetchall()
            else:
                rows = self.conn.execute(
                    "SELECT id, workspace_key, kind, sort_order, payload_json, created_at, updated_at "
                    "FROM workspace_entries WHERE workspace_key = ? "
                    "ORDER BY kind ASC, sort_order ASC, created_at ASC, id ASC",
                    (workspace_key,),
                ).fetchall()
        return [self._decode_workspace_entry(r) for r in rows]

    def get_workspace_entry(self, workspace_key: str, entry_id: str) -> dict | None:
        with self._lock:
            row = self.conn.execute(
                "SELECT id, workspace_key, kind, sort_order, payload_json, created_at, updated_at "
                "FROM workspace_entries WHERE workspace_key = ? AND id = ?",
                (workspace_key, entry_id),
            ).fetchone()
        return self._decode_workspace_entry(row) if row else None

    def save_workspace_entry(
        self,
        workspace_key: str,
        entry_id: str,
        kind: str,
        payload: dict,
        *,
        sort_order: int | None = None,
    ) -> dict:
        now = datetime.now().isoformat(timespec="seconds")
        raw = json.dumps(payload, ensure_ascii=False)
        with self._lock:
            prev = self.conn.execute(
                "SELECT sort_order, created_at FROM workspace_entries WHERE id = ? AND workspace_key = ?",
                (entry_id, workspace_key),
            ).fetchone()
            if prev is not None:
                eff_order = int(prev["sort_order"]) if sort_order is None else int(sort_order)
                created_at = prev["created_at"]
            else:
                if sort_order is None:
                    mx = self.conn.execute(
                        "SELECT COALESCE(MAX(sort_order), 0) AS mx FROM workspace_entries WHERE workspace_key = ? AND kind = ?",
                        (workspace_key, kind),
                    ).fetchone()
                    eff_order = int(mx["mx"]) + 10 if mx else 10
                else:
                    eff_order = int(sort_order)
                created_at = now
            self.conn.execute(
                "INSERT INTO workspace_entries(id, workspace_key, kind, sort_order, payload_json, created_at, updated_at) "
                "VALUES(?,?,?,?,?,?,?) "
                "ON CONFLICT(id) DO UPDATE SET "
                "kind=excluded.kind, sort_order=excluded.sort_order, payload_json=excluded.payload_json, updated_at=excluded.updated_at",
                (entry_id, workspace_key, kind, eff_order, raw, created_at, now),
            )
            self._bump_epoch_unlocked("workspace")
            self.conn.commit()
            row = self.conn.execute(
                "SELECT id, workspace_key, kind, sort_order, payload_json, created_at, updated_at "
                "FROM workspace_entries WHERE workspace_key = ? AND id = ?",
                (workspace_key, entry_id),
            ).fetchone()
        return self._decode_workspace_entry(row)

    def delete_workspace_entry(self, workspace_key: str, entry_id: str) -> bool:
        with self._lock:
            cur = self.conn.execute(
                "DELETE FROM workspace_entries WHERE workspace_key = ? AND id = ?",
                (workspace_key, entry_id),
            )
            if cur.rowcount > 0:
                self._bump_epoch_unlocked("workspace")
            self.conn.commit()
            return cur.rowcount > 0

    def ensure_workspace_seeded(
        self,
        workspace_key: str,
        default_profile: dict,
        default_entries: list[dict],
        *,
        now_iso: str | None = None,
    ) -> tuple[dict, list[dict]]:
        """首次访问时按模板自动写入初始工作区档案与条目；已存在则直接读取。"""
        with self._lock:
            row = self.conn.execute(
                "SELECT workspace_key, payload_json, updated_at FROM workspace_profiles WHERE workspace_key = ?",
                (workspace_key,),
            ).fetchone()
            if row is None:
                now = now_iso or datetime.now().isoformat(timespec="seconds")
                self.conn.execute(
                    "INSERT INTO workspace_profiles(workspace_key, payload_json, updated_at) VALUES(?,?,?)",
                    (workspace_key, json.dumps(default_profile, ensure_ascii=False), now),
                )
                for item in default_entries:
                    self.conn.execute(
                        "INSERT OR IGNORE INTO workspace_entries(id, workspace_key, kind, sort_order, payload_json, created_at, updated_at) "
                        "VALUES(?,?,?,?,?,?,?)",
                        (
                            str(item["id"]),
                            workspace_key,
                            str(item["kind"]),
                            int(item.get("sort_order", 0)),
                            json.dumps(item.get("payload") or {}, ensure_ascii=False),
                            now,
                            now,
                        ),
                    )
                self.conn.commit()
                row = self.conn.execute(
                    "SELECT workspace_key, payload_json, updated_at FROM workspace_profiles WHERE workspace_key = ?",
                    (workspace_key,),
                ).fetchone()
            entries = self.conn.execute(
                "SELECT id, workspace_key, kind, sort_order, payload_json, created_at, updated_at "
                "FROM workspace_entries WHERE workspace_key = ? "
                "ORDER BY kind ASC, sort_order ASC, created_at ASC, id ASC",
                (workspace_key,),
            ).fetchall()
        return self._decode_workspace_profile(row), [self._decode_workspace_entry(r) for r in entries]

    def reset_workspace(
        self,
        workspace_key: str,
        default_profile: dict,
        default_entries: list[dict],
        *,
        now_iso: str | None = None,
    ) -> tuple[dict, list[dict]]:
        """清空指定工作区并重新载入默认规划模板。"""
        with self._lock:
            self.conn.execute("DELETE FROM workspace_entries WHERE workspace_key = ?", (workspace_key,))
            self.conn.execute("DELETE FROM workspace_profiles WHERE workspace_key = ?", (workspace_key,))
            self._bump_epoch_unlocked("workspace")
            self.conn.commit()
        return self.ensure_workspace_seeded(workspace_key, default_profile, default_entries, now_iso=now_iso)

    # ---------------------------------------------------------------- L0 域版本向量（domain_epochs）
    def _epoch_now(self) -> str:
        return self._fixed_now or datetime.now().isoformat(timespec="seconds")

    def _bump_epoch_unlocked(self, epoch_key: str, *, fingerprint: str | None = None) -> dict:
        now = self._epoch_now()
        prev = self.conn.execute(
            "SELECT version, fingerprint FROM domain_epochs WHERE epoch_key = ?",
            (epoch_key,),
        ).fetchone()
        if prev is None:
            version = 1
            eff_fp = fingerprint if fingerprint is not None else ""
            self.conn.execute(
                "INSERT INTO domain_epochs(epoch_key, version, fingerprint, updated_at) VALUES(?,?,?,?)",
                (epoch_key, version, eff_fp, now),
            )
        else:
            version = int(prev["version"]) + 1
            eff_fp = fingerprint if fingerprint is not None else str(prev["fingerprint"] or "")
            self.conn.execute(
                "UPDATE domain_epochs SET version = ?, fingerprint = ?, updated_at = ? WHERE epoch_key = ?",
                (version, eff_fp, now, epoch_key),
            )
        return {"epoch_key": epoch_key, "version": version, "fingerprint": eff_fp, "updated_at": now}

    def get_epoch(self, epoch_key: str) -> dict:
        with self._lock:
            row = self.conn.execute(
                "SELECT epoch_key, version, fingerprint, updated_at FROM domain_epochs WHERE epoch_key = ?",
                (epoch_key,),
            ).fetchone()
            if row is not None:
                return dict(row)
            now = self._epoch_now()
            self.conn.execute(
                "INSERT OR IGNORE INTO domain_epochs(epoch_key, version, fingerprint, updated_at) VALUES(?,1,'',?)",
                (epoch_key, now),
            )
            self.conn.commit()
            row = self.conn.execute(
                "SELECT epoch_key, version, fingerprint, updated_at FROM domain_epochs WHERE epoch_key = ?",
                (epoch_key,),
            ).fetchone()
            return dict(row)

    def get_epochs(self) -> dict[str, dict]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT epoch_key, version, fingerprint, updated_at FROM domain_epochs ORDER BY epoch_key"
            ).fetchall()
        return {str(r["epoch_key"]): dict(r) for r in rows}

    def bump_epoch(self, epoch_key: str, *, fingerprint: str | None = None) -> dict:
        with self._lock:
            res = self._bump_epoch_unlocked(epoch_key, fingerprint=fingerprint)
            self.conn.commit()
            return res

    def sync_epoch_fingerprint(self, epoch_key: str, fingerprint: str) -> dict:
        """若指纹变化则原子递增版本号；未变化时直接返回当前版本，用于外部直写兜底探测。"""
        with self._lock:
            row = self.conn.execute(
                "SELECT epoch_key, version, fingerprint, updated_at FROM domain_epochs WHERE epoch_key = ?",
                (epoch_key,),
            ).fetchone()
            if row is None:
                now = self._epoch_now()
                self.conn.execute(
                    "INSERT INTO domain_epochs(epoch_key, version, fingerprint, updated_at) VALUES(?,1,?,?)",
                    (epoch_key, fingerprint, now),
                )
                self.conn.commit()
                return {"epoch_key": epoch_key, "version": 1, "fingerprint": fingerprint, "updated_at": now}
            if str(row["fingerprint"] or "") == fingerprint:
                return dict(row)
            res = self._bump_epoch_unlocked(epoch_key, fingerprint=fingerprint)
            self.conn.commit()
            return res
