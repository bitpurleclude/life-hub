# -*- coding: utf-8 -*-
"""Agent 持久化状态库（agent.db，SQLite WAL，纳入每日备份）：会话、消息、提案、审计与预算台账。"""
from __future__ import annotations

import json
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from lifehub.infra.db import open_sqlite

AGENT_SCHEMA_VERSION = 2

AGENT_SCHEMA = """
CREATE TABLE IF NOT EXISTS agent_sessions (
  id                   TEXT PRIMARY KEY,
  channel              TEXT NOT NULL,
  title                TEXT NOT NULL DEFAULT '新对话',
  active_model         TEXT NOT NULL DEFAULT '',
  page_context_key     TEXT NOT NULL DEFAULT '',
  checkpoint_summary   TEXT NOT NULL DEFAULT '',
  checkpoint_up_to_seq INTEGER NOT NULL DEFAULT 0,
  total_input_tokens   INTEGER NOT NULL DEFAULT 0,
  total_cached_tokens  INTEGER NOT NULL DEFAULT 0,
  total_output_tokens  INTEGER NOT NULL DEFAULT 0,
  est_cost_cny         REAL NOT NULL DEFAULT 0.0,
  created_at           TEXT NOT NULL,
  updated_at           TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_agent_sessions_updated ON agent_sessions(updated_at DESC);

CREATE TABLE IF NOT EXISTS agent_messages (
  id                   TEXT PRIMARY KEY,
  session_id           TEXT NOT NULL REFERENCES agent_sessions(id) ON DELETE CASCADE,
  seq                  INTEGER NOT NULL,
  role                 TEXT NOT NULL,
  content              TEXT NOT NULL DEFAULT '',
  tool_calls_json      TEXT NOT NULL DEFAULT '[]',
  tool_call_id         TEXT NOT NULL DEFAULT '',
  tool_name            TEXT NOT NULL DEFAULT '',
  token_usage_json     TEXT NOT NULL DEFAULT '{}',
  trace_json           TEXT NOT NULL DEFAULT '{}',
  created_at           TEXT NOT NULL,
  UNIQUE(session_id, seq)
);
CREATE INDEX IF NOT EXISTS idx_agent_messages_sess_seq ON agent_messages(session_id, seq);

CREATE TABLE IF NOT EXISTS agent_action_proposals (
  id                   TEXT PRIMARY KEY,
  session_id           TEXT NOT NULL DEFAULT '',
  domain               TEXT NOT NULL,
  target_path          TEXT NOT NULL,
  action_type          TEXT NOT NULL,
  title                TEXT NOT NULL,
  rationale            TEXT NOT NULL DEFAULT '',
  diff_json            TEXT NOT NULL,
  base_epoch_json      TEXT NOT NULL,
  status               TEXT NOT NULL DEFAULT 'pending',
  decision_note        TEXT NOT NULL DEFAULT '',
  created_at           TEXT NOT NULL,
  decided_at           TEXT,
  applied_at           TEXT
);
CREATE INDEX IF NOT EXISTS idx_proposals_status ON agent_action_proposals(status, created_at DESC);

CREATE TABLE IF NOT EXISTS agent_audit_log (
  id                   INTEGER PRIMARY KEY AUTOINCREMENT,
  session_id           TEXT NOT NULL DEFAULT '',
  channel              TEXT NOT NULL,
  tool_name            TEXT NOT NULL,
  tier                 TEXT NOT NULL,
  privacy_level        TEXT NOT NULL,
  args_redacted_json   TEXT NOT NULL DEFAULT '{}',
  cache_outcome        TEXT NOT NULL DEFAULT 'bypass',
  spilled              INTEGER NOT NULL DEFAULT 0,
  dlp_redactions       INTEGER NOT NULL DEFAULT 0,
  epoch_digest         TEXT NOT NULL DEFAULT '',
  latency_ms           INTEGER NOT NULL DEFAULT 0,
  status               TEXT NOT NULL,
  error                TEXT NOT NULL DEFAULT '',
  created_at           TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audit_created ON agent_audit_log(created_at DESC);

CREATE TABLE IF NOT EXISTS agent_budget_usage (
  usage_date           TEXT NOT NULL,
  model_id             TEXT NOT NULL,
  task_type            TEXT NOT NULL,
  request_count        INTEGER NOT NULL DEFAULT 0,
  input_tokens         INTEGER NOT NULL DEFAULT 0,
  cached_input_tokens  INTEGER NOT NULL DEFAULT 0,
  output_tokens        INTEGER NOT NULL DEFAULT 0,
  est_cost_cny         REAL NOT NULL DEFAULT 0.0,
  PRIMARY KEY (usage_date, model_id, task_type)
);

CREATE TABLE IF NOT EXISTS proactive_config (
  id                    INTEGER PRIMARY KEY CHECK (id = 1),
  enabled               INTEGER NOT NULL DEFAULT 1,
  daily_scan_time       TEXT NOT NULL DEFAULT '09:30',
  weekly_digest_enabled INTEGER NOT NULL DEFAULT 1,
  weekly_digest_day     INTEGER NOT NULL DEFAULT 6,
  weekly_digest_time    TEXT NOT NULL DEFAULT '20:00',
  anomaly_multiplier    REAL NOT NULL DEFAULT 2.5,
  anomaly_min_yuan      REAL NOT NULL DEFAULT 200.0,
  deadline_horizon_days INTEGER NOT NULL DEFAULT 14,
  webhook_url           TEXT NOT NULL DEFAULT '',
  updated_at            TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS proactive_runs (
  id              TEXT PRIMARY KEY,
  mode            TEXT NOT NULL,
  trigger         TEXT NOT NULL,
  status          TEXT NOT NULL,
  alerts_found    INTEGER NOT NULL DEFAULT 0,
  alerts_inserted INTEGER NOT NULL DEFAULT 0,
  notified        INTEGER NOT NULL DEFAULT 0,
  summary         TEXT NOT NULL DEFAULT '',
  payload_json    TEXT NOT NULL DEFAULT '{}',
  started_at      TEXT NOT NULL,
  finished_at     TEXT
);
CREATE INDEX IF NOT EXISTS idx_proactive_runs_started ON proactive_runs(started_at DESC);

CREATE TABLE IF NOT EXISTS proactive_alerts (
  id          TEXT PRIMARY KEY,
  fingerprint TEXT UNIQUE NOT NULL,
  run_id      TEXT NOT NULL DEFAULT '',
  kind        TEXT NOT NULL,
  severity    TEXT NOT NULL DEFAULT 'medium',
  domain      TEXT NOT NULL DEFAULT 'general',
  title       TEXT NOT NULL,
  summary     TEXT NOT NULL,
  detail_json TEXT NOT NULL DEFAULT '{}',
  status      TEXT NOT NULL DEFAULT 'unread',
  created_at  TEXT NOT NULL,
  updated_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_proactive_alerts_status ON proactive_alerts(status, created_at DESC);

CREATE TABLE IF NOT EXISTS im_user_sessions (
  channel          TEXT NOT NULL,
  external_user_id TEXT NOT NULL,
  session_id       TEXT NOT NULL,
  updated_at       TEXT NOT NULL,
  PRIMARY KEY (channel, external_user_id)
);
"""


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class AgentStore:
    """管理 agent.db 的全部持久化读写，消息严格 Append-Only 以保障 L1 前缀稳定。"""

    def __init__(self, path: Path | None) -> None:
        self.path = Path(path) if path is not None else None
        self._lock = threading.RLock()
        self.conn = open_sqlite(self.path, check_same_thread=False)
        with self._lock:
            self.conn.execute("PRAGMA foreign_keys = ON")
            cur_ver = int(self.conn.execute("PRAGMA user_version").fetchone()[0])
            self.conn.executescript(AGENT_SCHEMA)
            if cur_ver != AGENT_SCHEMA_VERSION:
                self.conn.execute(f"PRAGMA user_version = {AGENT_SCHEMA_VERSION}")
                self.conn.commit()

    def close(self) -> None:
        with self._lock:
            try:
                self.conn.close()
            except Exception:
                pass

    # ---------------------------------------------------------------- Sessions & Messages
    def create_session(
        self,
        *,
        channel: str = "web_drawer",
        title: str = "新对话",
        active_model: str = "",
        page_context_key: str = "",
    ) -> dict[str, Any]:
        sid = f"sess_{uuid.uuid4().hex[:16]}"
        now = _now_iso()
        with self._lock:
            self.conn.execute(
                "INSERT INTO agent_sessions("
                "id, channel, title, active_model, page_context_key, created_at, updated_at"
                ") VALUES(?,?,?,?,?,?,?)",
                (sid, channel, title.strip() or "新对话", active_model, page_context_key, now, now),
            )
            self.conn.commit()
            row = self.conn.execute("SELECT * FROM agent_sessions WHERE id = ?", (sid,)).fetchone()
        return dict(row)

    def get_session(self, session_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self.conn.execute("SELECT * FROM agent_sessions WHERE id = ?", (session_id,)).fetchone()
        return dict(row) if row is not None else None

    def list_sessions(self, *, limit: int = 30) -> list[dict[str, Any]]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT * FROM agent_sessions ORDER BY updated_at DESC LIMIT ?",
                (max(1, min(100, int(limit))),),
            ).fetchall()
        return [dict(r) for r in rows]

    def update_session_meta(
        self,
        session_id: str,
        *,
        title: str | None = None,
        active_model: str | None = None,
        page_context_key: str | None = None,
    ) -> dict[str, Any] | None:
        now = _now_iso()
        with self._lock:
            prev = self.conn.execute("SELECT * FROM agent_sessions WHERE id = ?", (session_id,)).fetchone()
            if prev is None:
                return None
            self.conn.execute(
                "UPDATE agent_sessions SET title = ?, active_model = ?, page_context_key = ?, updated_at = ? WHERE id = ?",
                (
                    title.strip() if title else prev["title"],
                    active_model if active_model is not None else prev["active_model"],
                    page_context_key if page_context_key is not None else prev["page_context_key"],
                    now,
                    session_id,
                ),
            )
            self.conn.commit()
            row = self.conn.execute("SELECT * FROM agent_sessions WHERE id = ?", (session_id,)).fetchone()
        return dict(row) if row else None

    def update_session_checkpoint(self, session_id: str, *, summary: str, up_to_seq: int) -> None:
        now = _now_iso()
        with self._lock:
            self.conn.execute(
                "UPDATE agent_sessions SET checkpoint_summary = ?, checkpoint_up_to_seq = ?, updated_at = ? WHERE id = ?",
                (summary, int(up_to_seq), now, session_id),
            )
            self.conn.commit()

    def add_session_usage(
        self,
        session_id: str,
        *,
        input_tokens: int,
        cached_tokens: int,
        output_tokens: int,
        est_cost_cny: float,
    ) -> None:
        now = _now_iso()
        with self._lock:
            self.conn.execute(
                "UPDATE agent_sessions SET "
                "total_input_tokens = total_input_tokens + ?, "
                "total_cached_tokens = total_cached_tokens + ?, "
                "total_output_tokens = total_output_tokens + ?, "
                "est_cost_cny = ROUND(est_cost_cny + ?, 6), "
                "updated_at = ? WHERE id = ?",
                (int(input_tokens), int(cached_tokens), int(output_tokens), float(est_cost_cny), now, session_id),
            )
            self.conn.commit()

    def append_message(
        self,
        session_id: str,
        *,
        role: str,
        content: str = "",
        tool_calls: list[dict[str, Any]] | None = None,
        tool_call_id: str = "",
        tool_name: str = "",
        token_usage: dict[str, Any] | None = None,
        trace: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        mid = f"msg_{uuid.uuid4().hex[:16]}"
        now = _now_iso()
        with self._lock:
            mx = self.conn.execute(
                "SELECT COALESCE(MAX(seq), 0) AS mx FROM agent_messages WHERE session_id = ?",
                (session_id,),
            ).fetchone()
            seq = int(mx["mx"]) + 1 if mx else 1
            self.conn.execute(
                "INSERT INTO agent_messages("
                "id, session_id, seq, role, content, tool_calls_json, tool_call_id, tool_name, "
                "token_usage_json, trace_json, created_at"
                ") VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (
                    mid,
                    session_id,
                    seq,
                    role,
                    content,
                    json.dumps(tool_calls or [], ensure_ascii=False),
                    tool_call_id,
                    tool_name,
                    json.dumps(token_usage or {}, ensure_ascii=False),
                    json.dumps(trace or {}, ensure_ascii=False),
                    now,
                ),
            )
            self.conn.execute("UPDATE agent_sessions SET updated_at = ? WHERE id = ?", (now, session_id))
            self.conn.commit()
            row = self.conn.execute("SELECT * FROM agent_messages WHERE id = ?", (mid,)).fetchone()
        return self._decode_message(row)

    def list_messages(self, session_id: str, *, after_seq: int = 0) -> list[dict[str, Any]]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT * FROM agent_messages WHERE session_id = ? AND seq > ? ORDER BY seq ASC",
                (session_id, int(after_seq)),
            ).fetchall()
        return [self._decode_message(r) for r in rows]

    @staticmethod
    def _decode_message(row: Any) -> dict[str, Any]:
        return {
            "id": row["id"],
            "session_id": row["session_id"],
            "seq": int(row["seq"]),
            "role": row["role"],
            "content": row["content"],
            "tool_calls": json.loads(row["tool_calls_json"] or "[]"),
            "tool_call_id": row["tool_call_id"],
            "tool_name": row["tool_name"],
            "token_usage": json.loads(row["token_usage_json"] or "{}"),
            "trace": json.loads(row["trace_json"] or "{}"),
            "created_at": row["created_at"],
        }

    # ---------------------------------------------------------------- Tier 2 Proposals
    def create_proposal(
        self,
        *,
        session_id: str,
        domain: str,
        target_path: str,
        action_type: str,
        title: str,
        rationale: str,
        diff: dict[str, Any],
        base_epoch: dict[str, Any],
    ) -> dict[str, Any]:
        pid = f"prop_{uuid.uuid4().hex[:16]}"
        now = _now_iso()
        with self._lock:
            self.conn.execute(
                "INSERT INTO agent_action_proposals("
                "id, session_id, domain, target_path, action_type, title, rationale, diff_json, base_epoch_json, status, created_at"
                ") VALUES(?,?,?,?,?,?,?,?,?,'pending',?)",
                (
                    pid,
                    session_id,
                    domain,
                    target_path,
                    action_type,
                    title,
                    rationale,
                    json.dumps(diff, ensure_ascii=False),
                    json.dumps(base_epoch, ensure_ascii=False),
                    now,
                ),
            )
            self.conn.commit()
            row = self.conn.execute("SELECT * FROM agent_action_proposals WHERE id = ?", (pid,)).fetchone()
        return self._decode_proposal(row)

    def get_proposal(self, proposal_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self.conn.execute("SELECT * FROM agent_action_proposals WHERE id = ?", (proposal_id,)).fetchone()
        return self._decode_proposal(row) if row is not None else None

    def list_proposals(self, *, status: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            if status and status != "all":
                rows = self.conn.execute(
                    "SELECT * FROM agent_action_proposals WHERE status = ? ORDER BY created_at DESC LIMIT ?",
                    (status, max(1, min(200, int(limit)))),
                ).fetchall()
            else:
                rows = self.conn.execute(
                    "SELECT * FROM agent_action_proposals ORDER BY created_at DESC LIMIT ?",
                    (max(1, min(200, int(limit))),),
                ).fetchall()
        return [self._decode_proposal(r) for r in rows]

    def decide_proposal(self, proposal_id: str, *, decision: str, note: str = "") -> dict[str, Any] | None:
        if decision not in {"approved", "rejected", "stale"}:
            raise ValueError(f"非法审批状态：{decision}")
        now = _now_iso()
        with self._lock:
            prev = self.conn.execute("SELECT * FROM agent_action_proposals WHERE id = ?", (proposal_id,)).fetchone()
            if prev is None:
                return None
            self.conn.execute(
                "UPDATE agent_action_proposals SET status = ?, decision_note = ?, decided_at = ? WHERE id = ?",
                (decision, note.strip(), now, proposal_id),
            )
            self.conn.commit()
            row = self.conn.execute("SELECT * FROM agent_action_proposals WHERE id = ?", (proposal_id,)).fetchone()
        return self._decode_proposal(row) if row else None

    @staticmethod
    def _decode_proposal(row: Any) -> dict[str, Any]:
        return {
            "id": row["id"],
            "session_id": row["session_id"],
            "domain": row["domain"],
            "target_path": row["target_path"],
            "action_type": row["action_type"],
            "title": row["title"],
            "rationale": row["rationale"],
            "diff": json.loads(row["diff_json"] or "{}"),
            "base_epoch": json.loads(row["base_epoch_json"] or "{}"),
            "status": row["status"],
            "decision_note": row["decision_note"],
            "created_at": row["created_at"],
            "decided_at": row["decided_at"],
            "applied_at": row["applied_at"],
        }

    # ---------------------------------------------------------------- Audit & Budget
    def record_audit(
        self,
        *,
        session_id: str,
        channel: str,
        tool_name: str,
        tier: str,
        privacy_level: str,
        args_redacted: dict[str, Any],
        cache_outcome: str,
        spilled: bool,
        dlp_redactions: int,
        epoch_digest: str,
        latency_ms: int,
        status: str,
        error: str = "",
    ) -> None:
        now = _now_iso()
        with self._lock:
            self.conn.execute(
                "INSERT INTO agent_audit_log("
                "session_id, channel, tool_name, tier, privacy_level, args_redacted_json, "
                "cache_outcome, spilled, dlp_redactions, epoch_digest, latency_ms, status, error, created_at"
                ") VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    session_id,
                    channel,
                    tool_name,
                    tier,
                    privacy_level,
                    json.dumps(args_redacted, ensure_ascii=False),
                    cache_outcome,
                    1 if spilled else 0,
                    int(dlp_redactions),
                    epoch_digest,
                    int(latency_ms),
                    status,
                    error[:500],
                    now,
                ),
            )
            self.conn.commit()

    def list_recent_audit(self, *, limit: int = 30) -> list[dict[str, Any]]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT * FROM agent_audit_log ORDER BY id DESC LIMIT ?",
                (max(1, min(200, int(limit))),),
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["spilled"] = bool(d["spilled"])
            d["args_redacted"] = json.loads(d.pop("args_redacted_json") or "{}")
            out.append(d)
        return out

    def record_budget_usage(
        self,
        *,
        model_id: str,
        task_type: str,
        input_tokens: int,
        cached_input_tokens: int,
        output_tokens: int,
        est_cost_cny: float,
        usage_date: str | None = None,
    ) -> None:
        day = usage_date or datetime.now(timezone.utc).date().isoformat()
        with self._lock:
            self.conn.execute(
                "INSERT INTO agent_budget_usage("
                "usage_date, model_id, task_type, request_count, input_tokens, cached_input_tokens, output_tokens, est_cost_cny"
                ") VALUES(?,?,?,1,?,?,?,?) "
                "ON CONFLICT(usage_date, model_id, task_type) DO UPDATE SET "
                "request_count = request_count + 1, "
                "input_tokens = input_tokens + excluded.input_tokens, "
                "cached_input_tokens = cached_input_tokens + excluded.cached_input_tokens, "
                "output_tokens = output_tokens + excluded.output_tokens, "
                "est_cost_cny = ROUND(est_cost_cny + excluded.est_cost_cny, 6)",
                (
                    day,
                    model_id,
                    task_type,
                    int(input_tokens),
                    int(cached_input_tokens),
                    int(output_tokens),
                    float(est_cost_cny),
                ),
            )
            self.conn.commit()

    def budget_summary(self, *, today_iso: str | None = None) -> dict[str, Any]:
        today = today_iso or datetime.now(timezone.utc).date().isoformat()
        month_prefix = f"{today[:7]}-%"
        since_7d = (datetime.fromisoformat(f"{today}T00:00:00").date() - timedelta(days=6)).isoformat()
        with self._lock:
            day_row = self.conn.execute(
                "SELECT COALESCE(SUM(request_count),0) AS reqs, COALESCE(SUM(input_tokens),0) AS inp, "
                "COALESCE(SUM(cached_input_tokens),0) AS cached, COALESCE(SUM(output_tokens),0) AS outp, "
                "COALESCE(SUM(est_cost_cny),0.0) AS cost "
                "FROM agent_budget_usage WHERE usage_date = ?",
                (today,),
            ).fetchone()
            mon_row = self.conn.execute(
                "SELECT COALESCE(SUM(request_count),0) AS reqs, COALESCE(SUM(input_tokens),0) AS inp, "
                "COALESCE(SUM(cached_input_tokens),0) AS cached, COALESCE(SUM(output_tokens),0) AS outp, "
                "COALESCE(SUM(est_cost_cny),0.0) AS cost "
                "FROM agent_budget_usage WHERE usage_date LIKE ?",
                (month_prefix,),
            ).fetchone()
            daily_rows = self.conn.execute(
                "SELECT usage_date, model_id, task_type, request_count, input_tokens, cached_input_tokens, output_tokens, est_cost_cny "
                "FROM agent_budget_usage WHERE usage_date >= ? ORDER BY usage_date DESC, model_id ASC",
                (since_7d,),
            ).fetchall()
        return {
            "today": {
                "date": today,
                "requests": int(day_row["reqs"]),
                "input_tokens": int(day_row["inp"]),
                "cached_input_tokens": int(day_row["cached"]),
                "output_tokens": int(day_row["outp"]),
                "est_cost_cny": round(float(day_row["cost"]), 4),
            },
            "month": {
                "month": today[:7],
                "requests": int(mon_row["reqs"]),
                "input_tokens": int(mon_row["inp"]),
                "cached_input_tokens": int(mon_row["cached"]),
                "output_tokens": int(mon_row["outp"]),
                "est_cost_cny": round(float(mon_row["cost"]), 4),
            },
            "recent_days": [dict(r) for r in daily_rows],
        }

    # ---------------------------------------------------------------- Phase 2: 主动巡检与 IM 映射
    def get_proactive_config(self) -> dict[str, Any]:
        with self._lock:
            row = self.conn.execute("SELECT * FROM proactive_config WHERE id = 1").fetchone()
            if row is not None:
                d = dict(row)
                d["enabled"] = bool(d["enabled"])
                d["weekly_digest_enabled"] = bool(d["weekly_digest_enabled"])
                return d
        return {
            "id": 1,
            "enabled": True,
            "daily_scan_time": "09:30",
            "weekly_digest_enabled": True,
            "weekly_digest_day": 6,
            "weekly_digest_time": "20:00",
            "anomaly_multiplier": 2.5,
            "anomaly_min_yuan": 200.0,
            "deadline_horizon_days": 14,
            "webhook_url": "",
            "updated_at": "",
        }

    def save_proactive_config(
        self,
        *,
        enabled: bool,
        daily_scan_time: str,
        weekly_digest_enabled: bool,
        weekly_digest_day: int,
        weekly_digest_time: str,
        anomaly_multiplier: float,
        anomaly_min_yuan: float,
        deadline_horizon_days: int,
        webhook_url: str = "",
        updated_at: str | None = None,
    ) -> dict[str, Any]:
        now = updated_at or _now_iso()
        with self._lock:
            self.conn.execute(
                "INSERT INTO proactive_config("
                "id, enabled, daily_scan_time, weekly_digest_enabled, weekly_digest_day, "
                "weekly_digest_time, anomaly_multiplier, anomaly_min_yuan, deadline_horizon_days, webhook_url, updated_at"
                ") VALUES(1,?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(id) DO UPDATE SET "
                "enabled=excluded.enabled, daily_scan_time=excluded.daily_scan_time, "
                "weekly_digest_enabled=excluded.weekly_digest_enabled, weekly_digest_day=excluded.weekly_digest_day, "
                "weekly_digest_time=excluded.weekly_digest_time, anomaly_multiplier=excluded.anomaly_multiplier, "
                "anomaly_min_yuan=excluded.anomaly_min_yuan, deadline_horizon_days=excluded.deadline_horizon_days, "
                "webhook_url=excluded.webhook_url, updated_at=excluded.updated_at",
                (
                    1 if enabled else 0,
                    daily_scan_time.strip() or "09:30",
                    1 if weekly_digest_enabled else 0,
                    max(0, min(6, int(weekly_digest_day))),
                    weekly_digest_time.strip() or "20:00",
                    max(1.2, min(10.0, float(anomaly_multiplier))),
                    max(10.0, float(anomaly_min_yuan)),
                    max(1, min(90, int(deadline_horizon_days))),
                    webhook_url.strip(),
                    now,
                ),
            )
            self.conn.commit()
        return self.get_proactive_config()

    def record_proactive_run(
        self,
        *,
        run_id: str,
        mode: str,
        trigger: str,
        status: str,
        alerts_found: int,
        alerts_inserted: int,
        notified: bool,
        summary: str,
        payload: dict[str, Any],
        started_at: str,
        finished_at: str,
    ) -> dict[str, Any]:
        with self._lock:
            self.conn.execute(
                "INSERT OR REPLACE INTO proactive_runs("
                "id, mode, trigger, status, alerts_found, alerts_inserted, notified, summary, payload_json, started_at, finished_at"
                ") VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (
                    run_id,
                    mode,
                    trigger,
                    status,
                    int(alerts_found),
                    int(alerts_inserted),
                    1 if notified else 0,
                    summary,
                    json.dumps(payload, ensure_ascii=False),
                    started_at,
                    finished_at,
                ),
            )
            self.conn.commit()
            row = self.conn.execute("SELECT * FROM proactive_runs WHERE id = ?", (run_id,)).fetchone()
        return self._decode_proactive_run(row)

    def list_proactive_runs(self, *, mode: str | None = None, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock:
            if mode:
                rows = self.conn.execute(
                    "SELECT * FROM proactive_runs WHERE mode = ? ORDER BY started_at DESC LIMIT ?",
                    (mode, max(1, min(100, int(limit)))),
                ).fetchall()
            else:
                rows = self.conn.execute(
                    "SELECT * FROM proactive_runs ORDER BY started_at DESC LIMIT ?",
                    (max(1, min(100, int(limit))),),
                ).fetchall()
        return [self._decode_proactive_run(r) for r in rows]

    @staticmethod
    def _decode_proactive_run(row: Any) -> dict[str, Any]:
        return {
            "id": str(row["id"]),
            "mode": str(row["mode"]),
            "trigger": str(row["trigger"]),
            "status": str(row["status"]),
            "alerts_found": int(row["alerts_found"]),
            "alerts_inserted": int(row["alerts_inserted"]),
            "notified": bool(row["notified"]),
            "summary": str(row["summary"] or ""),
            "payload": json.loads(row["payload_json"] or "{}"),
            "started_at": str(row["started_at"]),
            "finished_at": row["finished_at"],
        }

    def upsert_proactive_alerts(
        self,
        alerts: list[dict[str, Any]],
        *,
        run_id: str,
        now_iso: str | None = None,
    ) -> tuple[int, list[dict[str, Any]]]:
        """按 fingerprint 去重入库；返回 (新插入数量, 新插入的告警列表)。"""
        ts = now_iso or _now_iso()
        inserted_items: list[dict[str, Any]] = []
        with self._lock:
            for item in alerts:
                fp = str(item["fingerprint"])
                exists = self.conn.execute("SELECT 1 FROM proactive_alerts WHERE fingerprint = ?", (fp,)).fetchone()
                if exists is not None:
                    continue
                aid = f"alt_{uuid.uuid4().hex[:14]}"
                self.conn.execute(
                    "INSERT INTO proactive_alerts("
                    "id, fingerprint, run_id, kind, severity, domain, title, summary, detail_json, status, created_at, updated_at"
                    ") VALUES(?,?,?,?,?,?,?,?,?,'unread',?,?)",
                    (
                        aid,
                        fp,
                        run_id,
                        str(item["kind"]),
                        str(item.get("severity") or "medium"),
                        str(item.get("domain") or "general"),
                        str(item["title"]),
                        str(item["summary"]),
                        json.dumps(item.get("detail") or {}, ensure_ascii=False),
                        ts,
                        ts,
                    ),
                )
                row = self.conn.execute("SELECT * FROM proactive_alerts WHERE id = ?", (aid,)).fetchone()
                inserted_items.append(self._decode_alert(row))
            self.conn.commit()
        return len(inserted_items), inserted_items

    def list_proactive_alerts(self, *, status: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            if status and status != "all":
                if status == "active":
                    rows = self.conn.execute(
                        "SELECT * FROM proactive_alerts WHERE status IN ('unread', 'read') "
                        "ORDER BY CASE severity WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END, created_at DESC LIMIT ?",
                        (max(1, min(200, int(limit))),),
                    ).fetchall()
                else:
                    rows = self.conn.execute(
                        "SELECT * FROM proactive_alerts WHERE status = ? "
                        "ORDER BY CASE severity WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END, created_at DESC LIMIT ?",
                        (status, max(1, min(200, int(limit)))),
                    ).fetchall()
            else:
                rows = self.conn.execute(
                    "SELECT * FROM proactive_alerts ORDER BY created_at DESC LIMIT ?",
                    (max(1, min(200, int(limit))),),
                ).fetchall()
        return [self._decode_alert(r) for r in rows]

    def patch_proactive_alert(self, alert_id: str, *, status: str) -> dict[str, Any] | None:
        if status not in {"unread", "read", "resolved", "dismissed"}:
            raise ValueError(f"非法告警状态：{status}")
        now = _now_iso()
        with self._lock:
            prev = self.conn.execute("SELECT 1 FROM proactive_alerts WHERE id = ?", (alert_id,)).fetchone()
            if prev is None:
                return None
            self.conn.execute(
                "UPDATE proactive_alerts SET status = ?, updated_at = ? WHERE id = ?",
                (status, now, alert_id),
            )
            self.conn.commit()
            row = self.conn.execute("SELECT * FROM proactive_alerts WHERE id = ?", (alert_id,)).fetchone()
        return self._decode_alert(row) if row else None

    @staticmethod
    def _decode_alert(row: Any) -> dict[str, Any]:
        return {
            "id": str(row["id"]),
            "fingerprint": str(row["fingerprint"]),
            "run_id": str(row["run_id"] or ""),
            "kind": str(row["kind"]),
            "severity": str(row["severity"]),
            "domain": str(row["domain"]),
            "title": str(row["title"]),
            "summary": str(row["summary"]),
            "detail": json.loads(row["detail_json"] or "{}"),
            "status": str(row["status"]),
            "created_at": str(row["created_at"]),
            "updated_at": str(row["updated_at"]),
        }

    def get_or_create_im_session(
        self,
        *,
        channel: str,
        external_user_id: str,
        active_model: str = "",
        title_prefix: str = "飞书私信",
    ) -> dict[str, Any]:
        now = _now_iso()
        with self._lock:
            row = self.conn.execute(
                "SELECT session_id FROM im_user_sessions WHERE channel = ? AND external_user_id = ?",
                (channel, external_user_id),
            ).fetchone()
            if row is not None:
                sess = self.get_session(str(row["session_id"]))
                if sess is not None:
                    return sess
            sess = self.create_session(
                channel=channel,
                title=f"{title_prefix} · {external_user_id[-6:]}",
                active_model=active_model,
                page_context_key=f"im:{channel}",
            )
            self.conn.execute(
                "INSERT OR REPLACE INTO im_user_sessions(channel, external_user_id, session_id, updated_at) VALUES(?,?,?,?)",
                (channel, external_user_id, sess["id"], now),
            )
            self.conn.commit()
            return sess


def seed_demo_agent(store: AgentStore, *, fixed_today: Any = None) -> None:
    """演示模式注入 1 条确定性示例会话（纯虚构内容，便于侧边抽屉与契约导出开箱可用）。"""
    sid = "sess_demo_welcome"
    if store.get_session(sid) is not None:
        return
    ts = f"{fixed_today.isoformat()}T09:00:00+00:00" if fixed_today is not None else _now_iso()
    with store._lock:
        store.conn.execute(
            "INSERT OR IGNORE INTO agent_sessions("
            "id, channel, title, active_model, page_context_key, checkpoint_summary, checkpoint_up_to_seq, "
            "total_input_tokens, total_cached_tokens, total_output_tokens, est_cost_cny, created_at, updated_at"
            ") VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (sid, "web_drawer", "演示对话 · 车房与收支速览", "deepseek-chat", "/", "", 0, 1200, 900, 260, 0.0018, ts, ts),
        )
        store.conn.execute(
            "INSERT OR IGNORE INTO agent_messages("
            "id, session_id, seq, role, content, tool_calls_json, tool_call_id, tool_name, "
            "token_usage_json, trace_json, created_at"
            ") VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (
                "msg_demo_01",
                sid,
                1,
                "user",
                "帮我看下当前事实基线和车房联动情况",
                "[]",
                "",
                "",
                "{}",
                "{}",
                ts,
            ),
        )
        store.conn.execute(
            "INSERT OR IGNORE INTO agent_messages("
            "id, session_id, seq, role, content, tool_calls_json, tool_call_id, tool_name, "
            "token_usage_json, trace_json, created_at"
            ") VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (
                "msg_demo_02",
                sid,
                2,
                "assistant",
                "已基于当前演示数据完成 L2 快照读取：买车候选与购房基准方案均已同步，你可以继续追问具体首付比例或月度支出构成。",
                "[]",
                "",
                "",
                json.dumps({"input": 1200, "cachedInput": 900, "output": 260, "estCostCny": 0.0018}),
                json.dumps(
                    {
                        "model": "deepseek-chat",
                        "prefixHash": "demo000000000000",
                        "tools": [{"tool": "facts.get_brief", "tier": "T0", "cacheOutcome": "l2_hit", "spilled": False, "latencyMs": 2}],
                    },
                    ensure_ascii=False,
                ),
                ts,
            ),
        )
        store.conn.execute(
            "INSERT OR IGNORE INTO proactive_alerts("
            "id, fingerprint, run_id, kind, severity, domain, title, summary, detail_json, status, created_at, updated_at"
            ") VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                "alt_demo_01",
                "demo:deadline:car-test-drive",
                "run_demo_01",
                "deadline_soon",
                "medium",
                "car",
                "待办即将到期：到店试驾并索取书面报价",
                "演示主动巡检示例告警：截止日临近，建议提前预约试驾并核对金融政策。",
                json.dumps({"task_id": "demo-car-test-drive", "days_left": 0}, ensure_ascii=False),
                "unread",
                ts,
                ts,
            ),
        )
        store.conn.execute(
            "INSERT OR IGNORE INTO proactive_runs("
            "id, mode, trigger, status, alerts_found, alerts_inserted, notified, summary, payload_json, started_at, finished_at"
            ") VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (
                "run_demo_01",
                "anomaly_scan",
                "scheduled",
                "completed",
                1,
                1,
                0,
                "演示巡检完成：发现 1 条待办到期提醒，未发现异常大额扣款。",
                json.dumps({"subscriptions": [], "spikes": []}, ensure_ascii=False),
                ts,
                ts,
            ),
        )
        store.conn.commit()
