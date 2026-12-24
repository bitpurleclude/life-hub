# -*- coding: utf-8 -*-
"""记账数据访问：表结构与「消费核算」兼容，新增 content_key 与独立人工修订表 manual_edits。

金额带符号：支出为负、收入为正。
演示数据生成位于 ledger_demo.py，真实模式热重载管理器位于 api/ledger_manager.py。
"""
from __future__ import annotations

import json
import logging
import sqlite3
from collections.abc import Callable
from datetime import date, datetime

from lifehub.core.aa_offset import compute_aa_signed_net, rank_aa_candidates
from lifehub.core.classify import classify_transaction, content_base_tuple, make_content_key
from lifehub.core.finance import align_monthly_flow, round_fen
from lifehub.infra.db import BaseSQLiteStore, json_dumps, json_loads, open_sqlite

logger = logging.getLogger(__name__)
LEDGER_SCHEMA_VERSION = 5

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  account_key TEXT NOT NULL UNIQUE,
  institution TEXT NOT NULL DEFAULT '',
  account_type TEXT NOT NULL DEFAULT 'debit',
  display_name TEXT NOT NULL,
  card_last4 TEXT DEFAULT '',
  currency TEXT NOT NULL DEFAULT 'CNY',
  enabled INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS bill_documents (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  source_type TEXT NOT NULL DEFAULT 'web_upload',
  channel TEXT NOT NULL DEFAULT 'unknown',
  account_id INTEGER,
  account_key TEXT DEFAULT '',
  orig_filename TEXT NOT NULL DEFAULT '',
  file_format TEXT NOT NULL DEFAULT '',
  file_sha256 TEXT NOT NULL UNIQUE,
  stored_path TEXT NOT NULL DEFAULT '',
  envelope_path TEXT DEFAULT '',
  is_encrypted INTEGER NOT NULL DEFAULT 0,
  unlock_method TEXT NOT NULL DEFAULT 'none',
  status TEXT NOT NULL DEFAULT 'uploaded',
  bill_period TEXT DEFAULT '',
  cycle_start TEXT,
  cycle_end TEXT,
  due_date TEXT,
  date_from TEXT,
  date_to TEXT,
  currency TEXT NOT NULL DEFAULT 'CNY',
  opening_balance_yuan REAL,
  closing_balance_yuan REAL,
  prev_balance_yuan REAL,
  new_charges_yuan REAL,
  payments_credits_yuan REAL,
  statement_total_yuan REAL,
  parsed_net_yuan REAL,
  reconcile_diff_yuan REAL,
  rows_total INTEGER NOT NULL DEFAULT 0,
  rows_new INTEGER NOT NULL DEFAULT 0,
  rows_dup INTEGER NOT NULL DEFAULT 0,
  rows_cross_deduped INTEGER NOT NULL DEFAULT 0,
  parser_version TEXT NOT NULL DEFAULT '',
  email_message_id TEXT,
  email_subject TEXT DEFAULT '',
  email_from TEXT DEFAULT '',
  email_date TEXT,
  error_message TEXT DEFAULT '',
  imported_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS account_secrets (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  scope TEXT NOT NULL DEFAULT 'account',
  account_id INTEGER,
  institution TEXT DEFAULT '',
  label TEXT NOT NULL,
  ciphertext_b64 TEXT NOT NULL,
  hint TEXT DEFAULT '',
  last_used_at TEXT,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS imports (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts TEXT NOT NULL,
  platform TEXT NOT NULL,
  orig_name TEXT NOT NULL,
  stored_path TEXT NOT NULL,
  sha256 TEXT NOT NULL,
  date_from TEXT, date_to TEXT,
  rows_total INTEGER DEFAULT 0,
  rows_new INTEGER DEFAULT 0,
  rows_dup INTEGER DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'ok',
  message TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS bill_statements (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  bank_code TEXT NOT NULL,
  bill_period TEXT NOT NULL,
  cycle_start TEXT,
  cycle_end TEXT,
  due_date TEXT,
  currency TEXT NOT NULL DEFAULT 'CNY',
  prev_balance_yuan REAL,
  new_charges_yuan REAL,
  payments_credits_yuan REAL,
  statement_total_yuan REAL,
  parsed_net_yuan REAL,
  reconcile_diff_yuan REAL,
  tx_count INTEGER DEFAULT 0,
  status TEXT NOT NULL,
  parser_version TEXT NOT NULL,
  email_message_id TEXT,
  email_subject TEXT DEFAULT '',
  email_from TEXT DEFAULT '',
  email_date TEXT,
  eml_sha256 TEXT NOT NULL,
  eml_path TEXT NOT NULL,
  error_message TEXT DEFAULT '',
  imported_at TEXT NOT NULL,
  UNIQUE(eml_sha256)
);
CREATE TABLE IF NOT EXISTS mail_sync_state (
  mailbox_key TEXT PRIMARY KEY,
  uidvalidity INTEGER,
  last_uid INTEGER DEFAULT 0,
  last_sync_at TEXT,
  last_status TEXT DEFAULT 'idle',
  last_error TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS mail_sync_runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  started_at TEXT NOT NULL,
  finished_at TEXT,
  trigger TEXT NOT NULL,
  emails_scanned INTEGER DEFAULT 0,
  statements_new INTEGER DEFAULT 0,
  statements_failed INTEGER DEFAULT 0,
  tx_inserted INTEGER DEFAULT 0,
  tx_deduped INTEGER DEFAULT 0,
  status TEXT NOT NULL,
  summary TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS transactions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  platform TEXT NOT NULL,
  dedup_key TEXT NOT NULL,
  content_key TEXT,
  tx_time TEXT NOT NULL,
  posted_date TEXT,
  amount REAL NOT NULL,
  summary TEXT DEFAULT '',
  counterparty TEXT DEFAULT '',
  item TEXT DEFAULT '',
  pay_method TEXT DEFAULT '',
  status TEXT DEFAULT '',
  order_no TEXT DEFAULT '',
  balance REAL,
  bill_period TEXT,
  statement_id INTEGER,
  document_id INTEGER,
  account_key TEXT DEFAULT '',
  source TEXT NOT NULL DEFAULT 'import',
  import_id INTEGER,
  search_text TEXT DEFAULT '',
  raw TEXT DEFAULT '{}',
  direction TEXT,
  direction_user TEXT,           -- 遗留列，新写入以 manual_edits 为准
  category_auto TEXT, note_auto TEXT,
  classify_by TEXT,
  category_user TEXT, note_user TEXT,
  confirmed INTEGER DEFAULT 0,
  flags TEXT DEFAULT '{}',
  UNIQUE(platform, dedup_key)
);
CREATE TABLE IF NOT EXISTS manual_edits (
  content_key TEXT PRIMARY KEY,
  category_user TEXT,
  note_user TEXT,
  direction_user TEXT,
  confirmed INTEGER,
  duplicate_of_key TEXT,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS rules (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  platform TEXT NOT NULL DEFAULT 'any',
  scope TEXT NOT NULL DEFAULT 'any',
  pattern TEXT NOT NULL,
  category TEXT NOT NULL,
  note TEXT DEFAULT '',
  amount REAL,
  date TEXT,
  priority INTEGER DEFAULT 100,
  enabled INTEGER DEFAULT 1,
  builtin INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS categories (
  name TEXT PRIMARY KEY,
  kind TEXT NOT NULL DEFAULT 'expense',
  star INTEGER DEFAULT 0,
  display_order INTEGER DEFAULT 999,
  note TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS recon_runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts TEXT NOT NULL,
  ok INTEGER NOT NULL DEFAULT 1,
  summary TEXT DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS recon_findings (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id INTEGER NOT NULL,
  level TEXT NOT NULL,
  code TEXT DEFAULT '',
  message TEXT NOT NULL,
  detail TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS tx_links (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  parent_id INTEGER NOT NULL,
  child_id INTEGER NOT NULL,
  kind TEXT NOT NULL,
  note TEXT DEFAULT '',
  source TEXT NOT NULL DEFAULT 'recon',
  confidence TEXT NOT NULL DEFAULT 'high',
  UNIQUE(parent_id, child_id, kind)
);
CREATE TABLE IF NOT EXISTS trips (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT NOT NULL DEFAULT 'trip',
  name TEXT NOT NULL,
  destination TEXT DEFAULT '',
  start_date TEXT NOT NULL,
  end_date TEXT NOT NULL,
  budget_yuan REAL,
  companions INTEGER NOT NULL DEFAULT 1,
  status TEXT NOT NULL DEFAULT 'planning',
  note TEXT DEFAULT '',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS trip_items (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  trip_id INTEGER NOT NULL,
  content_key TEXT NOT NULL UNIQUE,
  role TEXT NOT NULL DEFAULT 'expense',
  bucket TEXT DEFAULT '',
  source TEXT NOT NULL DEFAULT 'manual',
  note TEXT DEFAULT '',
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tx_plat_time ON transactions(platform, tx_time);
CREATE INDEX IF NOT EXISTS idx_tx_direction ON transactions(direction);
CREATE INDEX IF NOT EXISTS idx_tx_order_no ON transactions(order_no);
CREATE INDEX IF NOT EXISTS idx_bill_stmt_bank_period ON bill_statements(bank_code, bill_period);
CREATE INDEX IF NOT EXISTS idx_bill_docs_channel_status ON bill_documents(channel, status);
CREATE INDEX IF NOT EXISTS idx_tx_links_parent_kind ON tx_links(parent_id, kind);
CREATE INDEX IF NOT EXISTS idx_tx_links_child_kind ON tx_links(child_id, kind);
CREATE INDEX IF NOT EXISTS idx_trip_items_trip_id ON trip_items(trip_id);
"""

PLATFORM_LABELS = {
    "bank": "银行卡",
    "bank_debit": "储蓄卡",
    "cmb_credit": "招行信用卡",
    "icbc_credit": "工行信用卡",
    "alipay": "支付宝",
    "jd": "京东",
    "meituan": "美团",
    "wechat": "微信支付",
    "other": "其他渠道",
}
SCOPE_LABELS = {"any": "全部文本", "counterparty": "对方", "item": "商品", "summary": "摘要", "pay": "支付方式"}
LINK_LABELS = {"repay_of": "对应还款", "refund_of": "退款配对", "dedup_of": "跨源重复", "transfer_pair": "内部互转",
               "split_of": "分期摊入", "detail_of": "消费明细", "residue_of": "无明细残余", "aa_offset": "AA回款冲抵"}

# 查询时将独立人工修订表 manual_edits 与 AA 回款冲抵汇总叠加在 transactions 之上
TX_JOIN = (
    "LEFT JOIN manual_edits m ON m.content_key = t.content_key "
    "LEFT JOIN transactions dup ON dup.content_key = m.duplicate_of_key "
    "LEFT JOIN ("
    "  SELECT l.parent_id AS tx_id, COUNT(*) AS aa_count, "
    "         COALESCE(SUM(CASE WHEN c.amount > 0 THEN c.amount ELSE 0 END), 0.0) AS aa_offset_yuan "
    "  FROM tx_links l JOIN transactions c ON c.id = l.child_id "
    "  WHERE l.kind = 'aa_offset' GROUP BY l.parent_id"
    ") aa_p ON aa_p.tx_id = t.id "
    "LEFT JOIN ("
    "  SELECT l.child_id AS tx_id, MIN(l.parent_id) AS aa_parent_id "
    "  FROM tx_links l WHERE l.kind = 'aa_offset' GROUP BY l.child_id"
    ") aa_c ON aa_c.tx_id = t.id "
    "LEFT JOIN trip_items ti ON ti.content_key = t.content_key AND ti.role <> 'excluded' "
    "LEFT JOIN trips tr ON tr.id = ti.trip_id"
)
EFF_DUP_OF = (
    "CASE WHEN m.duplicate_of_key IS NOT NULL THEN dup.id "
    "ELSE json_extract(t.flags,'$.duplicate_of') END"
)
EFF_DIRECTION = (
    "CASE WHEN m.duplicate_of_key IS NOT NULL AND dup.id IS NOT NULL THEN 'excluded' "
    "WHEN aa_c.aa_parent_id IS NOT NULL THEN 'excluded' "
    "WHEN m.direction_user IS NOT NULL THEN m.direction_user "
    "WHEN t.direction_user IS NOT NULL THEN t.direction_user "
    "ELSE t.direction END"
)
EFF_EXPENSE_YUAN = (
    "CASE WHEN (-t.amount - COALESCE(aa_p.aa_offset_yuan, 0.0)) > 0 "
    "THEN (-t.amount - COALESCE(aa_p.aa_offset_yuan, 0.0)) ELSE 0.0 END"
)
EFF_CATEGORY_USER = "COALESCE(m.category_user, t.category_user)"
EFF_CATEGORY = "COALESCE(m.category_user, t.category_user, t.category_auto)"
EFF_NOTE = "COALESCE(m.note_user, t.note_user, t.note_auto)"
EFF_CONFIRMED = "CASE WHEN m.confirmed IS NOT NULL THEN m.confirmed ELSE t.confirmed END"
EFF_STATUS = (
    f"CASE WHEN {EFF_DUP_OF} IS NOT NULL THEN 'duplicate' "
    f"WHEN {EFF_CONFIRMED}=0 AND COALESCE(json_extract(t.flags,'$.pending'),0)=1 THEN 'pending' "
    "ELSE 'confirmed' END"
)
PENDING_SQL = f"{EFF_STATUS}='pending' AND {EFF_DIRECTION}<>'excluded'"
EFF = (
    f"{EFF_DIRECTION} AS eff_direction, {EFF_CATEGORY} AS eff_category, "
    f"{EFF_CATEGORY_USER} AS eff_category_user, {EFF_NOTE} AS eff_note, "
    f"{EFF_CONFIRMED} AS eff_confirmed, {EFF_DUP_OF} AS eff_duplicate_of, {EFF_STATUS} AS eff_status, "
    "COALESCE(aa_p.aa_offset_yuan, 0.0) AS eff_aa_offset_yuan, "
    "COALESCE(aa_p.aa_count, 0) AS eff_aa_offset_count, "
    "aa_c.aa_parent_id AS eff_aa_parent_id, "
    "tr.id AS eff_trip_id, tr.name AS eff_trip_name"
)


def _blank_panorama_year(year: int) -> dict:
    return {
        "year": year,
        "expense_yuan": 0.0,
        "income_yuan": 0.0,
        "net_yuan": 0.0,
        "tx_count": 0,
        "active_months": 0,
        "months": [
            {
                "month": m,
                "key": f"{year}-{m:02d}",
                "expense_yuan": 0.0,
                "income_yuan": 0.0,
                "net_yuan": 0.0,
                "tx_count": 0,
                "days": {},
            }
            for m in range(1, 13)
        ],
    }


def _panorama_range_label(first: str, last: str) -> str:
    if not first or not last:
        return "暂无数据"
    return f"{first[:4]}.{first[5:]} — {last[:4]}.{last[5:]}"


def _finalize_panorama(mode: str, years: list[dict]) -> dict:
    """全景聚合统一在输出边界舍入一次（内部累计保留原始浮点数，避免逐层舍入差 1 分）。"""
    out_years: list[dict] = []
    all_active_months: list[dict] = []
    all_any_months: list[dict] = []
    raw_total_expense = 0.0
    raw_total_income = 0.0
    total_tx_count = 0

    for y in years:
        raw_y_exp = 0.0
        raw_y_inc = 0.0
        y_tx_count = 0
        y_active_months = 0
        out_months: list[dict] = []
        for mo in y["months"]:
            raw_m_exp = sum(float(d["expense_yuan"]) for d in mo["days"].values())
            raw_m_inc = sum(float(d["income_yuan"]) for d in mo["days"].values())
            m_tx = sum(int(d["tx_count"]) for d in mo["days"].values())
            out_days = {
                dk: {
                    "expense_yuan": round_fen(dv["expense_yuan"]),
                    "income_yuan": round_fen(dv["income_yuan"]),
                    "tx_count": int(dv["tx_count"]),
                }
                for dk, dv in mo["days"].items()
            }
            m_obj = {
                "month": mo["month"],
                "key": mo["key"],
                "expense_yuan": round_fen(raw_m_exp),
                "income_yuan": round_fen(raw_m_inc),
                "net_yuan": round_fen(raw_m_inc - raw_m_exp),
                "tx_count": m_tx,
                "days": out_days,
                "_raw_exp": raw_m_exp,
            }
            out_months.append(m_obj)
            raw_y_exp += raw_m_exp
            raw_y_inc += raw_m_inc
            y_tx_count += m_tx
            if raw_m_exp > 0:
                y_active_months += 1
                all_active_months.append(m_obj)
            if m_tx > 0:
                all_any_months.append(m_obj)

        raw_total_expense += raw_y_exp
        raw_total_income += raw_y_inc
        total_tx_count += y_tx_count
        out_years.append({
            "year": y["year"],
            "expense_yuan": round_fen(raw_y_exp),
            "income_yuan": round_fen(raw_y_inc),
            "net_yuan": round_fen(raw_y_inc - raw_y_exp),
            "tx_count": y_tx_count,
            "active_months": y_active_months,
            "months": out_months,
            "_raw_exp": raw_y_exp,
        })

    peak_month = max(all_active_months, key=lambda m: m["_raw_exp"]) if all_active_months else None
    peak_year = max(out_years, key=lambda y: y["_raw_exp"]) if out_years else None
    first_key = all_active_months[0]["key"] if all_active_months else (all_any_months[0]["key"] if all_any_months else "")
    last_key = all_active_months[-1]["key"] if all_active_months else (all_any_months[-1]["key"] if all_any_months else "")
    n_active = len(all_active_months)

    # 剥离内部辅助字段 _raw_exp
    for y in out_years:
        y.pop("_raw_exp", None)
        for m in y["months"]:
            m.pop("_raw_exp", None)

    totals = {
        "expense_yuan": round_fen(raw_total_expense),
        "income_yuan": round_fen(raw_total_income),
        "net_yuan": round_fen(raw_total_income - raw_total_expense),
        "tx_count": total_tx_count,
        "years": len(out_years),
        "active_months": n_active,
        "monthly_avg_yuan": round_fen(raw_total_expense / n_active) if n_active else 0.0,
        "peak_month": (
            {"key": peak_month["key"], "expense_yuan": peak_month["expense_yuan"], "count": peak_month["tx_count"]}
            if peak_month else None
        ),
        "peak_year": (
            {"year": peak_year["year"], "expense_yuan": peak_year["expense_yuan"]}
            if peak_year else None
        ),
        "range_label": _panorama_range_label(first_key, last_key),
        "first_month": first_key,
        "last_month": last_key,
    }
    return {"mode": mode, "years": out_years, "totals": totals}


class Ledger(BaseSQLiteStore):
    """对 SQLite 的一层薄封装。所有访问都过同一把锁（接口跑在线程池里），写操作统一走自动回滚事务并支持写入回调。"""

    def __init__(
        self,
        conn: sqlite3.Connection,
        *,
        on_write: Callable[[], None] | None = None,
    ):
        super().__init__(conn=conn)
        self._on_write: Callable[[], None] | None = on_write
        self.inbox: list[dict] = []
        self.files: list[dict] = []

    def set_on_write_callback(self, callback: Callable[[], None] | None) -> None:
        self._on_write = callback

    def _notify_write(self) -> None:
        if self._tx_depth != 0:
            return
        cb = self._on_write
        if cb is not None:
            try:
                cb()
            except Exception:
                logger.warning("ledger on_write callback failed", exc_info=True)

    def q(self, sql: str, params: tuple = ()) -> list[dict]:
        with self.read() as conn:
            return [dict(r) for r in conn.execute(sql, params).fetchall()]

    def q1(self, sql: str, params: tuple = ()) -> dict | None:
        rows = self.q(sql, params)
        return rows[0] if rows else None

    def x(self, sql: str, params: tuple = ()) -> int:
        with self.transaction() as conn:
            cur = conn.execute(sql, params)
            last_id = cur.lastrowid
        self._notify_write()
        return last_id

    def to_api(self, row: dict) -> dict:
        dup_of = row.get("eff_duplicate_of")
        if dup_of is None:
            flags = json.loads(row.get("flags") or "{}")
            dup_of = flags.get("duplicate_of")
        if dup_of is not None:
            dup_of = int(dup_of)
        aa_offset_yuan = round_fen(float(row.get("eff_aa_offset_yuan") or 0.0))
        aa_offset_count = int(row.get("eff_aa_offset_count") or 0)
        aa_parent_raw = row.get("eff_aa_parent_id")
        aa_parent_id = int(aa_parent_raw) if aa_parent_raw is not None else None
        net_amount_yuan = compute_aa_signed_net(row["amount"], aa_offset_yuan, aa_offset_count)
        return {
            "id": row["id"],
            "platform": row["platform"],
            "platform_label": PLATFORM_LABELS.get(row["platform"], row["platform"]),
            "account_key": row.get("account_key") or "",
            "tx_time": row["tx_time"],
            "date": row["tx_time"][:10],
            "time": row["tx_time"][11:16],
            "amount_yuan": row["amount"],
            "net_amount_yuan": net_amount_yuan,
            "aa_offset_yuan": aa_offset_yuan,
            "aa_offset_count": aa_offset_count,
            "aa_parent_id": aa_parent_id,
            "direction": row["eff_direction"],
            "summary": row["summary"] or "",
            "counterparty": row["counterparty"] or "",
            "item": row["item"] or "",
            "pay_method": row["pay_method"] or "",
            "order_no": row["order_no"] or "",
            "balance_yuan": row["balance"],
            "category": row["eff_category"],
            "category_auto": row["category_auto"],
            "category_user": row.get("eff_category_user", row["category_user"]),
            "note": row["eff_note"] or "",
            "classify_by": row["classify_by"] or "",
            "status": row["eff_status"],
            "manually_confirmed": bool(row.get("eff_confirmed", row["confirmed"])),
            "duplicate_of": dup_of,
            "source": row["source"],
            "trip_id": int(row["eff_trip_id"]) if row.get("eff_trip_id") is not None else None,
            "trip_name": row.get("eff_trip_name") or None,
        }

    def get(self, tx_id: int, with_links: bool = True) -> dict | None:
        row = self.q1(f"SELECT t.*, {EFF} FROM transactions t {TX_JOIN} WHERE t.id=?", (tx_id,))
        if row is None:
            return None
        out = self.to_api(row)
        out["links"] = self.links(tx_id) if with_links else []
        return out

    def links(self, tx_id: int) -> list[dict]:
        rows = self.q(
            "SELECT l.kind, l.note, l.source, p.id AS p_id, p.tx_time AS p_time, p.amount AS p_amount, "
            "p.counterparty AS p_cp, p.item AS p_item, c.id AS c_id, c.tx_time AS c_time, c.amount AS c_amount, "
            "c.counterparty AS c_cp, c.item AS c_item "
            "FROM tx_links l JOIN transactions p ON p.id=l.parent_id JOIN transactions c ON c.id=l.child_id "
            "WHERE l.parent_id=? OR l.child_id=? ORDER BY l.id", (tx_id, tx_id))
        out = []
        for r in rows:
            mine_is_parent = r["p_id"] == tx_id
            oid, otime, oamount, ocp, oitem = (
                (r["c_id"], r["c_time"], r["c_amount"], r["c_cp"], r["c_item"]) if mine_is_parent
                else (r["p_id"], r["p_time"], r["p_amount"], r["p_cp"], r["p_item"]))
            out.append({"kind": r["kind"], "kind_label": LINK_LABELS.get(r["kind"], r["kind"]), "note": r["note"] or "",
                        "side": "child" if mine_is_parent else "parent", "other_id": oid, "other_tx_time": otime,
                        "other_amount_yuan": oamount, "other_counterparty": ocp or "", "other_item": oitem or ""})
        return out

    def totals(self, where: str = "", params: tuple = (), *, exclude_trips: bool = False) -> dict:
        if exclude_trips:
            clause = f"{where} AND tr.id IS NULL" if where.strip() else "WHERE tr.id IS NULL"
        else:
            clause = where
        return self.q1(
            f"SELECT COALESCE(SUM(CASE WHEN {EFF_DIRECTION}='expense' THEN {EFF_EXPENSE_YUAN} END),0) AS spend, "
            f"COALESCE(SUM(CASE WHEN {EFF_DIRECTION}='income' THEN t.amount END),0) AS income, "
            f"COALESCE(SUM(CASE WHEN {EFF_DIRECTION}='transfer' AND t.amount<0 THEN -t.amount END),0) AS transfer_out, "
            f"COALESCE(SUM(CASE WHEN {EFF_DIRECTION}='transfer' AND t.amount>0 THEN t.amount END),0) AS transfer_in "
            f"FROM transactions t {TX_JOIN} {clause}", params)

    def trip_expense_stats(self, where: str = "", params: tuple = ()) -> tuple[float, int]:
        """返回指定过滤条件下已归属行程的有效净支出总额与笔数（用于剔除旅行口径提示）。"""
        row = self.q1(
            f"SELECT COALESCE(SUM({EFF_EXPENSE_YUAN}), 0.0) AS amt, COUNT(*) AS cnt "
            f"FROM transactions t {TX_JOIN} "
            f"WHERE {EFF_DIRECTION}='expense' AND tr.id IS NOT NULL {where}",
            params,
        )
        return round_fen(float(row["amt"])), int(row["cnt"])

    def flow(self, by: str, where: str = "", params: tuple = (), *, exclude_trips: bool = False) -> list[dict]:
        key = "substr(t.tx_time,1,7)" if by == "month" else "substr(t.tx_time,1,10)"
        trip_filter = "AND tr.id IS NULL" if exclude_trips else ""
        return self.q(
            f"SELECT {key} AS k, "
            f"COALESCE(SUM(CASE WHEN {EFF_DIRECTION}='income' THEN t.amount END),0) AS income, "
            f"COALESCE(SUM(CASE WHEN {EFF_DIRECTION}='expense' THEN {EFF_EXPENSE_YUAN} END),0) AS expense, COUNT(*) AS n "
            f"FROM transactions t {TX_JOIN} WHERE {EFF_DIRECTION} IN ('expense','income') {trip_filter} {where} GROUP BY k ORDER BY k", params)

    def by(self, col: str, where: str = "", params: tuple = (), *, exclude_trips: bool = False) -> list[dict]:
        target = EFF_CATEGORY if col == "category" else f"t.{col}"
        trip_filter = "AND tr.id IS NULL" if exclude_trips else ""
        return self.q(f"SELECT {target} AS k, COUNT(*) AS n, SUM({EFF_EXPENSE_YUAN}) AS amt FROM transactions t {TX_JOIN} "
                      f"WHERE {EFF_DIRECTION}='expense' {trip_filter} {where} GROUP BY k ORDER BY amt DESC", params)

    def months(self) -> list[str]:
        return [r["m"] for r in self.q(
            f"SELECT DISTINCT substr(t.tx_time,1,7) AS m FROM transactions t {TX_JOIN} WHERE {EFF_DIRECTION} IN ('expense','income') ORDER BY m")]

    def aligned_monthly_flow(
        self,
        *,
        limit: int | None = None,
        min_complete_day: int = 25,
        drop_incomplete_tail: bool = False,
        trim_before_first_salary: bool = False,
        exclude_trips: bool = False,
    ) -> list[dict]:
        """按发薪周期对齐迟发工资/社保补贴归属月（委托 core.finance.align_monthly_flow）。"""
        trip_filter = "AND tr.id IS NULL" if exclude_trips else ""
        rows = self.q(
            f"SELECT substr(t.tx_time,1,7) AS k, "
            f"COALESCE(SUM(CASE WHEN {EFF_DIRECTION}='income' THEN t.amount END),0) AS income, "
            f"COALESCE(SUM(CASE WHEN {EFF_DIRECTION}='expense' THEN {EFF_EXPENSE_YUAN} END),0) AS expense, "
            f"MAX(CAST(substr(t.tx_time,9,2) AS INTEGER)) AS max_day, COUNT(*) AS n "
            f"FROM transactions t {TX_JOIN} WHERE {EFF_DIRECTION} IN ('expense','income') {trip_filter} GROUP BY k ORDER BY k"
        )
        salary_rows = self.q(
            f"SELECT substr(t.tx_time,1,7) AS m, CAST(substr(t.tx_time,9,2) AS INTEGER) AS d, "
            f"{EFF_CATEGORY} AS cat, t.amount "
            f"FROM transactions t {TX_JOIN} "
            f"WHERE {EFF_DIRECTION}='income' AND {EFF_CATEGORY} IN ('工资收入', '社保补贴') "
            f"ORDER BY t.tx_time, t.id"
        )
        return align_monthly_flow(
            rows,
            salary_rows,
            limit=limit,
            min_complete_day=min_complete_day,
            drop_incomplete_tail=drop_incomplete_tail,
            trim_before_first_salary=trim_before_first_salary,
        )

    def complete_monthly_flow(self, limit: int = 6, min_complete_day: int = 25) -> list[dict]:
        """取最近最多 limit 个完整月的收支汇总（从首个发薪月起算，剔除末尾未满月）。"""
        return self.aligned_monthly_flow(
            limit=limit,
            min_complete_day=min_complete_day,
            drop_incomplete_tail=True,
            trim_before_first_salary=True,
        )

    def latest_month_progress(self, after_month: str | None) -> dict | None:
        """若账本最新收支月晚于 after_month（即被满月口径剔除的进行中月），返回其累计支出与末笔日期。"""
        if not after_month:
            return None
        months = self.months()
        if not months or months[-1] <= after_month:
            return None
        ym = months[-1]
        t = self.totals("WHERE t.tx_time LIKE ?", (f"{ym}-%",))
        last_row = self.q1(
            f"SELECT MAX(substr(t.tx_time, 1, 10)) AS d FROM transactions t {TX_JOIN} "
            f"WHERE {EFF_DIRECTION} IN ('expense','income') AND t.tx_time LIKE ?",
            (f"{ym}-%",),
        )
        return {
            "month": ym,
            "expense_yuan": round_fen(float(t["spend"])),
            "last_date": str(last_row["d"]) if (last_row and last_row["d"]) else None,
        }

    def pending_count(self) -> int:
        return self.q1(f"SELECT COUNT(*) AS n FROM transactions t {TX_JOIN} WHERE {PENDING_SQL}")["n"]

    def latest_bank_balance(self) -> tuple[float, str] | None:
        """取银行卡流水里最近一笔非空余额与交易日期（YYYY-MM-DD）。"""
        row = self.q1(
            "SELECT balance, substr(tx_time, 1, 10) AS tx_date FROM transactions "
            "WHERE platform='bank' AND balance IS NOT NULL ORDER BY tx_time DESC, id DESC LIMIT 1"
        )
        if row is None or row["balance"] is None:
            return None
        return (round_fen(float(row["balance"])), str(row["tx_date"]))

    def transactions(self, *, month: str | None, platform: str | None, category: str | None, direction: str | None,
                     status: str | None, q: str | None, date: str | None, page: int, page_size: int,
                     account_key: str | None = None, document_id: int | None = None) -> dict:
        where, params = ["1=1"], []
        if month:
            where.append("t.tx_time LIKE ?"); params.append(f"{month}-%")
        if date:
            where.append("t.tx_time LIKE ?"); params.append(f"{date}%")
        if platform:
            where.append("t.platform=?"); params.append(platform)
        if account_key:
            where.append("t.account_key=?"); params.append(account_key)
        if document_id is not None:
            where.append("t.document_id=?"); params.append(int(document_id))
        if category:
            where.append(f"{EFF_CATEGORY}=?"); params.append(category)
        if direction:
            where.append(f"{EFF_DIRECTION}=?"); params.append(direction)
        if status:
            where.append(f"{EFF_STATUS}=?"); params.append(status)
        if q:
            where.append("t.search_text LIKE ?"); params.append(f"%{q}%")
        clause = " AND ".join(where)
        total = self.q1(f"SELECT COUNT(*) AS n FROM transactions t {TX_JOIN} WHERE {clause}", tuple(params))["n"]
        page = max(1, page)
        page_size = min(max(1, page_size), 500)
        rows = self.q(f"SELECT t.*, {EFF} FROM transactions t {TX_JOIN} WHERE {clause} ORDER BY t.tx_time DESC, t.id DESC LIMIT ? OFFSET ?",
                      tuple(params) + (page_size, (page - 1) * page_size))
        return {"total": total, "page": page, "page_size": page_size, "items": [self.to_api(r) for r in rows]}

    def scoped(self, where: str, params: tuple = (), order: str = "t.tx_time DESC, t.id DESC",
               limit: int | None = None) -> list[dict]:
        sql = f"SELECT t.*, {EFF} FROM transactions t {TX_JOIN} WHERE {where} ORDER BY {order}"
        rows = self.q(sql + (" LIMIT ?" if limit else ""), params + ((limit,) if limit else ()))
        return [self.to_api(r) for r in rows]

    def day_items(self, day: str) -> list[dict]:
        return self.scoped(f"t.tx_time LIKE ? AND {EFF_DIRECTION} IN ('expense','income')", (f"{day}%",), order="t.tx_time, t.id")

    def expense_rows_for_classification(self) -> list[dict]:
        """返回全部有效支出流水（含稳定 content_key、原始金额与 AA 净额），供用车手账等跨模块归类。"""
        rows = self.q(
            f"SELECT t.id, t.content_key, t.platform, t.tx_time, t.amount, t.summary, t.counterparty, t.item, "
            f"t.pay_method, t.source, {EFF} FROM transactions t {TX_JOIN} "
            f"WHERE {EFF_DIRECTION}='expense' ORDER BY t.tx_time DESC, t.id DESC"
        )
        out: list[dict] = []
        for r in rows:
            gross = round_fen(max(0.0, -float(r["amount"] or 0.0)))
            aa_off = round_fen(max(0.0, float(r.get("eff_aa_offset_yuan") or 0.0)))
            net = round_fen(max(0.0, gross - aa_off))
            ckey = r.get("content_key") or make_content_key(
                r["platform"], r["tx_time"], float(r["amount"] or 0.0), r.get("counterparty"), r.get("item"), 1
            )
            out.append({
                "tx_id": int(r["id"]),
                "content_key": str(ckey),
                "platform": str(r["platform"]),
                "platform_label": PLATFORM_LABELS.get(r["platform"], r["platform"]),
                "tx_time": str(r["tx_time"]),
                "date": str(r["tx_time"])[:10],
                "time": str(r["tx_time"])[11:16],
                "gross_amount_yuan": gross,
                "aa_offset_yuan": aa_off,
                "amount_yuan": net,
                "summary": str(r.get("summary") or ""),
                "counterparty": str(r.get("counterparty") or ""),
                "item": str(r.get("item") or ""),
                "pay_method": str(r.get("pay_method") or ""),
                "ledger_category": str(r.get("eff_category") or "未分类"),
                "note": str(r.get("eff_note") or ""),
                "source": str(r.get("source") or ""),
            })
        return out

    def panorama(self) -> dict:
        """按 年 → 月 → 日 三层聚合收支（累加保留原始浮点数，输出边界统一舍入一次）。"""
        rows = self.q(
            f"SELECT CAST(substr(t.tx_time,1,4) AS INTEGER) AS y, "
            f"CAST(substr(t.tx_time,6,2) AS INTEGER) AS m, "
            f"CAST(substr(t.tx_time,9,2) AS INTEGER) AS d, "
            f"COUNT(*) AS tx_count, "
            f"COALESCE(SUM(CASE WHEN {EFF_DIRECTION}='expense' THEN {EFF_EXPENSE_YUAN} END), 0) AS expense, "
            f"COALESCE(SUM(CASE WHEN {EFF_DIRECTION}='income' THEN t.amount END), 0) AS income "
            f"FROM transactions t {TX_JOIN} WHERE {EFF_DIRECTION} IN ('expense','income') "
            f"GROUP BY y, m, d ORDER BY y, m, d"
        )
        years: dict[int, dict] = {}
        for r in rows:
            y, m, d = int(r["y"]), int(r["m"]), int(r["d"])
            yr = years.setdefault(y, _blank_panorama_year(y))
            mo = yr["months"][m - 1]
            mo["days"][str(d)] = {
                "expense_yuan": float(r["expense"] or 0.0),
                "income_yuan": float(r["income"] or 0.0),
                "tx_count": int(r["tx_count"] or 0),
            }
        ordered = [years[y] for y in sorted(years)]
        return _finalize_panorama("ledger", ordered)

    # ---- 写操作
    def _ensure_tx_content_key_locked(self, row: sqlite3.Row | dict) -> str:
        ckey = row["content_key"] if "content_key" in row.keys() else None
        if ckey:
            return str(ckey)
        base = content_base_tuple(row["platform"], row["tx_time"], float(row["amount"]), row["counterparty"], row["item"])
        seq = 1
        while True:
            cand = make_content_key(base[0], base[1], base[2], base[3], base[4], seq)
            hit = self.conn.execute("SELECT id FROM transactions WHERE content_key=?", (cand,)).fetchone()
            if hit is None or int(hit["id"]) == int(row["id"]):
                self.conn.execute("UPDATE transactions SET content_key=? WHERE id=?", (cand, row["id"]))
                return cand
            seq += 1

    def patch(self, tx_id: int, *, category: str | None = None, note: str | None = None, confirmed: int | None = None,
              duplicate_of: int | None = None, clear_dup: bool = False) -> dict | None:
        with self.transaction() as conn:
            row = conn.execute("SELECT * FROM transactions WHERE id=?", (tx_id,)).fetchone()
            if row is None:
                return None

            # 先做全部参数与目标存在性校验，再执行任何表写入（且异常时由 transaction 自动回滚）
            if category is not None:
                if not conn.execute("SELECT 1 FROM categories WHERE name=?", (category,)).fetchone():
                    raise ValueError(f"类目 {category} 不存在")
            target_row = None
            if duplicate_of is not None:
                if int(duplicate_of) == int(tx_id):
                    raise ValueError("不能将交易标记为自身的重复")
                target_row = conn.execute("SELECT * FROM transactions WHERE id=?", (duplicate_of,)).fetchone()
                if target_row is None:
                    raise ValueError(f"交易 #{duplicate_of} 不存在")

            ckey = self._ensure_tx_content_key_locked(row)
            existing_edit = conn.execute("SELECT * FROM manual_edits WHERE content_key=?", (ckey,)).fetchone()
            flags = json_loads(row["flags"], {})

            cat_user = existing_edit["category_user"] if existing_edit else row["category_user"]
            note_user = existing_edit["note_user"] if existing_edit else row["note_user"]
            dir_user = existing_edit["direction_user"] if existing_edit else row["direction_user"]
            conf_val = existing_edit["confirmed"] if existing_edit else (row["confirmed"] if row["confirmed"] else None)
            dup_key = existing_edit["duplicate_of_key"] if existing_edit else None

            if category is not None:
                cat_user = category
            if note is not None:
                note_user = note
            if confirmed is not None:
                conf_val = 1 if confirmed else 0
                if conf_val:
                    flags.pop("pending", None)
            if duplicate_of is not None and target_row is not None:
                dup_key = self._ensure_tx_content_key_locked(target_row)
                dir_user = "excluded"
                flags.pop("duplicate_of", None)
                conn.execute(
                    "DELETE FROM tx_links WHERE kind='aa_offset' AND (parent_id=? OR child_id=?)",
                    (tx_id, tx_id),
                )
            if clear_dup:
                dup_key = None
                dir_user = None
                flags.pop("duplicate_of", None)

            now_ts = datetime.now().isoformat(timespec="seconds")
            conn.execute(
                "INSERT INTO manual_edits(content_key, category_user, note_user, direction_user, confirmed, duplicate_of_key, updated_at) "
                "VALUES(?,?,?,?,?,?,?) "
                "ON CONFLICT(content_key) DO UPDATE SET "
                "category_user=excluded.category_user, note_user=excluded.note_user, "
                "direction_user=excluded.direction_user, confirmed=excluded.confirmed, "
                "duplicate_of_key=excluded.duplicate_of_key, updated_at=excluded.updated_at",
                (ckey, cat_user, note_user, dir_user, conf_val, dup_key, now_ts),
            )

            eff_cat = cat_user or row["category_auto"] or ""
            search_text = " ".join([row["summary"] or "", row["counterparty"] or "", row["item"] or "", eff_cat])
            conn.execute(
                "UPDATE transactions SET direction_user=NULL, category_user=NULL, note_user=NULL, "
                "confirmed=0, flags=?, search_text=? WHERE id=?",
                (json_dumps(flags), search_text, tx_id),
            )
            out = self.get(tx_id)
        self._notify_write()
        return out

    def aa_candidates(self, parent_id: int, *, window_days: int = 7, q: str | None = None) -> dict | None:
        """查询某笔支出主单的 AA 回款智能推荐候选（前后 window_days 天内，支持按关键词扩大检索）。"""
        parent = self.get(parent_id, with_links=True)
        if parent is None:
            return None
        w_days = max(1, min(int(window_days), 60))
        q_clean = (q or "").strip()

        linked_rows = self.q(
            "SELECT child_id FROM tx_links WHERE parent_id=? AND kind='aa_offset'",
            (parent_id,),
        )
        linked_ids = {int(r["child_id"]) for r in linked_rows}

        where = [
            "t.id <> ?",
            "t.amount > 0",
            f"{EFF_DUP_OF} IS NULL",
            "(COALESCE(m.direction_user, t.direction_user, t.direction) = 'income' OR aa_c.aa_parent_id = ?)",
        ]
        params: list = [parent_id, parent_id]

        if q_clean:
            where.append("(t.search_text LIKE ? OR t.counterparty LIKE ? OR t.item LIKE ? OR t.summary LIKE ?)")
            like = f"%{q_clean}%"
            params.extend([like, like, like, like])
        else:
            try:
                p_date = date.fromisoformat(parent["date"])
                from datetime import timedelta
                d_from = (p_date - timedelta(days=w_days)).isoformat()
                d_to = (p_date + timedelta(days=w_days)).isoformat()
                where.append("(substr(t.tx_time, 1, 10) BETWEEN ? AND ? OR aa_c.aa_parent_id = ?)")
                params.extend([d_from, d_to, parent_id])
            except ValueError:
                pass

        raw_rows = self.q(
            f"SELECT t.*, {EFF} FROM transactions t {TX_JOIN} WHERE {' AND '.join(where)} ORDER BY t.tx_time, t.id LIMIT 200",
            tuple(params),
        )
        cand_dicts = [self.to_api(r) for r in raw_rows]
        ranked = rank_aa_candidates(
            parent,
            cand_dicts,
            linked_child_ids=linked_ids,
            window_days=3650 if q_clean else w_days,
        )
        return {
            "parent": parent,
            "window_days": w_days,
            "items": ranked,
        }

    def add_aa_offsets(self, parent_id: int, child_ids: list[int], *, note: str = "") -> dict | None:
        """批量绑定多笔收入流水作为某笔支出主单的 AA 回款冲抵（幂等、防重复占用）。"""
        with self.transaction() as conn:
            parent_row = conn.execute(
                f"SELECT t.*, {EFF} FROM transactions t {TX_JOIN} WHERE t.id=?",
                (parent_id,),
            ).fetchone()
            if parent_row is None:
                return None
            if parent_row["eff_duplicate_of"] is not None:
                raise ValueError("已标记重复的交易不能作为 AA 冲抵主单")
            if parent_row["eff_direction"] != "expense" or float(parent_row["amount"]) >= 0:
                raise ValueError("只有支出交易可以绑定 AA 回款冲抵")

            unique_ids: list[int] = []
            seen: set[int] = set()
            for raw_cid in child_ids:
                cid = int(raw_cid)
                if cid not in seen:
                    seen.add(cid)
                    unique_ids.append(cid)
            if not unique_ids:
                raise ValueError("请至少选择一笔 AA 回款流水")

            self._ensure_tx_content_key_locked(parent_row)
            note_text = (note or "").strip()[:120]

            for cid in unique_ids:
                if cid == int(parent_id):
                    raise ValueError("不能将交易关联为自身的 AA 回款")
                child_row = conn.execute(
                    f"SELECT t.*, {EFF} FROM transactions t {TX_JOIN} WHERE t.id=?",
                    (cid,),
                ).fetchone()
                if child_row is None:
                    raise ValueError(f"回款交易 #{cid} 不存在")
                if child_row["eff_duplicate_of"] is not None:
                    raise ValueError(f"交易 #{cid} 已标记为重复，无法用于 AA 冲抵")
                other_parent = child_row["eff_aa_parent_id"]
                if other_parent is not None and int(other_parent) != int(parent_id):
                    raise ValueError(f"回款交易 #{cid} 已冲抵到主单 #{other_parent}，请先解除原关联")
                already_mine = other_parent is not None and int(other_parent) == int(parent_id)
                if float(child_row["amount"]) <= 0 or (not already_mine and child_row["eff_direction"] != "income"):
                    raise ValueError(f"交易 #{cid} 不是正向收入，无法作为 AA 回款冲抵")

                self._ensure_tx_content_key_locked(child_row)
                conn.execute(
                    "INSERT INTO tx_links(parent_id, child_id, kind, note, source) VALUES(?, ?, 'aa_offset', ?, 'manual') "
                    "ON CONFLICT(parent_id, child_id, kind) DO UPDATE SET note=excluded.note, source='manual'",
                    (parent_id, cid, note_text),
                )
            out = self.get(parent_id, with_links=True)
        self._notify_write()
        return out

    def remove_aa_offset(self, parent_id: int, child_id: int) -> dict | None:
        """解除支出主单与单笔 AA 回款的冲抵关系，子单自动恢复为收入统计。"""
        with self.transaction() as conn:
            parent_row = conn.execute("SELECT id FROM transactions WHERE id=?", (parent_id,)).fetchone()
            if parent_row is None:
                return None
            conn.execute(
                "DELETE FROM tx_links WHERE parent_id=? AND child_id=? AND kind='aa_offset'",
                (parent_id, child_id),
            )
            out = self.get(parent_id, with_links=True)
        self._notify_write()
        return out

    def reclassify_auto(self) -> int:
        """按当前启用规则重算未人工改类目、未人工确认交易的自动分类，不动人工修订。"""
        with self.transaction() as conn:
            active_rules = [dict(r) for r in conn.execute(
                "SELECT * FROM rules WHERE enabled=1 ORDER BY priority, id"
            ).fetchall()]
            rows = conn.execute(
                f"SELECT t.id, t.platform, t.tx_time, t.amount, t.summary, t.counterparty, t.item, t.pay_method, "
                f"t.category_auto, t.classify_by, t.raw, "
                f"{EFF_CATEGORY_USER} AS eff_cat_user, {EFF_CONFIRMED} AS eff_conf "
                f"FROM transactions t {TX_JOIN}"
            ).fetchall()
            changed = 0
            for r in rows:
                if r["eff_cat_user"] is not None or int(r["eff_conf"] or 0) == 1:
                    continue
                raw = json_loads(r["raw"], {})
                raw_dirty = False
                if "orig_category_auto" not in raw:
                    raw["orig_category_auto"] = r["category_auto"]
                    raw["orig_classify_by"] = r["classify_by"]
                    raw_dirty = True

                tx_dict = {
                    "platform": r["platform"],
                    "tx_time": r["tx_time"],
                    "amount": r["amount"],
                    "summary": r["summary"],
                    "counterparty": r["counterparty"],
                    "item": r["item"],
                    "pay_method": r["pay_method"],
                }
                hit = classify_transaction(tx_dict, active_rules)
                if hit is not None:
                    new_cat, new_by = hit
                else:
                    new_cat = raw.get("orig_category_auto") or r["category_auto"]
                    new_by = raw.get("orig_classify_by") or r["classify_by"] or ""

                if new_cat != r["category_auto"] or new_by != (r["classify_by"] or "") or raw_dirty:
                    search_text = " ".join([r["summary"] or "", r["counterparty"] or "", r["item"] or "", new_cat or ""])
                    conn.execute(
                        "UPDATE transactions SET category_auto=?, classify_by=?, raw=?, search_text=? WHERE id=?",
                        (new_cat, new_by, json_dumps(raw), search_text, r["id"]),
                    )
                    if new_cat != r["category_auto"]:
                        changed += 1
        if changed > 0:
            self._notify_write()
        return changed

    # ---- 规则与类目
    def rules(self) -> list[dict]:
        return self.q("SELECT * FROM rules ORDER BY priority, id")

    def add_rule(self, *, platform: str, scope: str, pattern: str, category: str, note: str = "",
                 amount: float | None = None, date: str | None = None, priority: int = 100) -> dict:
        if platform not in {*PLATFORM_LABELS, "any"}:
            raise ValueError(f"平台 {platform} 不认识")
        if scope not in SCOPE_LABELS:
            raise ValueError(f"范围 {scope} 不认识")
        if not pattern.strip():
            raise ValueError("关键词不能为空")
        with self.transaction() as conn:
            if not conn.execute("SELECT 1 FROM categories WHERE name=?", (category,)).fetchone():
                raise ValueError(f"类目 {category} 不存在")
            cur = conn.execute(
                "INSERT INTO rules(platform, scope, pattern, category, note, amount, date, priority) VALUES(?,?,?,?,?,?,?,?)",
                (platform, scope, pattern.strip(), category, note, amount, date, priority),
            )
            rid = cur.lastrowid
            self.reclassify_auto()
            out = dict(conn.execute("SELECT * FROM rules WHERE id=?", (rid,)).fetchone())
        self._notify_write()
        return out

    def set_rule(self, rule_id: int, *, enabled: bool | None = None) -> dict | None:
        with self.transaction() as conn:
            row = conn.execute("SELECT * FROM rules WHERE id=?", (rule_id,)).fetchone()
            if row is None:
                return None
            if enabled is None:
                return dict(row)
            conn.execute("UPDATE rules SET enabled=? WHERE id=?", (1 if enabled else 0, rule_id))
            self.reclassify_auto()
            out = dict(conn.execute("SELECT * FROM rules WHERE id=?", (rule_id,)).fetchone())
        self._notify_write()
        return out

    def delete_rule(self, rule_id: int) -> bool:
        with self.transaction() as conn:
            row = conn.execute("SELECT builtin FROM rules WHERE id=?", (rule_id,)).fetchone()
            if row is None or row["builtin"]:
                return False
            conn.execute("DELETE FROM rules WHERE id=?", (rule_id,))
            self.reclassify_auto()
        self._notify_write()
        return True

    def categories(self) -> list[dict]:
        return self.q("SELECT * FROM categories ORDER BY display_order, name")

    # ---- 银行对账单与自动同步
    def _ensure_category_locked(self, name: str, kind: str = "expense") -> str:
        cat = (name or "").strip() or ("信用卡还款" if kind == "transfer" else "其他支出")
        hit = self.conn.execute("SELECT 1 FROM categories WHERE name=?", (cat,)).fetchone()
        if hit is None:
            max_ord = self.conn.execute("SELECT COALESCE(MAX(display_order), 0) FROM categories").fetchone()[0]
            self.conn.execute(
                "INSERT INTO categories(name, kind, star, display_order, note) VALUES(?,?,?,?,?)",
                (cat, kind, 0, int(max_ord) + 1, ""),
            )
        return cat

    def list_statements(self, *, bank_code: str | None = None, limit: int = 50) -> list[dict]:
        if bank_code:
            return self.q(
                "SELECT * FROM bill_statements WHERE bank_code=? ORDER BY bill_period DESC, id DESC LIMIT ?",
                (bank_code, max(1, int(limit))),
            )
        return self.q(
            "SELECT * FROM bill_statements ORDER BY bill_period DESC, id DESC LIMIT ?",
            (max(1, int(limit)),),
        )

    def get_statement(self, statement_id: int) -> dict | None:
        return self.q1("SELECT * FROM bill_statements WHERE id=?", (int(statement_id),))

    def find_statement_by_sha256(self, sha256: str) -> dict | None:
        return self.q1("SELECT * FROM bill_statements WHERE eml_sha256=?", (sha256,))

    def find_statement_by_message_id(self, message_id: str) -> dict | None:
        if not message_id:
            return None
        return self.q1("SELECT * FROM bill_statements WHERE email_message_id=? ORDER BY id DESC LIMIT 1", (message_id,))

    def get_sync_state(self, mailbox_key: str) -> dict | None:
        return self.q1("SELECT * FROM mail_sync_state WHERE mailbox_key=?", (mailbox_key,))

    def list_sync_states(self) -> list[dict]:
        return self.q("SELECT * FROM mail_sync_state ORDER BY mailbox_key")

    def upsert_sync_state(
        self,
        mailbox_key: str,
        *,
        uidvalidity: int | None,
        last_uid: int,
        last_sync_at: str,
        last_status: str,
        last_error: str = "",
    ) -> dict:
        with self.transaction() as conn:
            conn.execute(
                "INSERT INTO mail_sync_state(mailbox_key, uidvalidity, last_uid, last_sync_at, last_status, last_error) "
                "VALUES(?,?,?,?,?,?) "
                "ON CONFLICT(mailbox_key) DO UPDATE SET "
                "uidvalidity=excluded.uidvalidity, last_uid=excluded.last_uid, "
                "last_sync_at=excluded.last_sync_at, last_status=excluded.last_status, last_error=excluded.last_error",
                (mailbox_key, uidvalidity, int(last_uid), last_sync_at, last_status, last_error or ""),
            )
            out = dict(conn.execute("SELECT * FROM mail_sync_state WHERE mailbox_key=?", (mailbox_key,)).fetchone())
        self._notify_write()
        return out

    def list_sync_runs(self, *, limit: int = 20) -> list[dict]:
        return self.q("SELECT * FROM mail_sync_runs ORDER BY id DESC LIMIT ?", (max(1, int(limit)),))

    def record_sync_run(
        self,
        *,
        started_at: str,
        finished_at: str,
        trigger: str,
        emails_scanned: int = 0,
        statements_new: int = 0,
        statements_failed: int = 0,
        tx_inserted: int = 0,
        tx_deduped: int = 0,
        status: str = "ok",
        summary: str = "",
    ) -> int:
        return self.x(
            "INSERT INTO mail_sync_runs(started_at, finished_at, trigger, emails_scanned, statements_new, "
            "statements_failed, tx_inserted, tx_deduped, status, summary) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (
                started_at,
                finished_at,
                trigger,
                int(emails_scanned),
                int(statements_new),
                int(statements_failed),
                int(tx_inserted),
                int(tx_deduped),
                status,
                summary or "",
            ),
        )

    def save_failed_statement(
        self,
        *,
        bank_code: str,
        bill_period: str,
        status: str,
        parser_version: str,
        eml_sha256: str,
        eml_path: str,
        error_message: str,
        email_message_id: str | None = None,
        email_subject: str = "",
        email_from: str = "",
        email_date: str | None = None,
        cycle_start: str | None = None,
        cycle_end: str | None = None,
        due_date: str | None = None,
        currency: str = "CNY",
        prev_balance_yuan: float | None = None,
        new_charges_yuan: float | None = None,
        payments_credits_yuan: float | None = None,
        statement_total_yuan: float | None = None,
        parsed_net_yuan: float | None = None,
        reconcile_diff_yuan: float | None = None,
        tx_count: int = 0,
        existing_statement_id: int | None = None,
    ) -> dict:
        """保存解析失败或金额核平失败的账单记录（绝不写入残缺脏流水）。"""
        now_ts = datetime.now().isoformat(timespec="seconds")
        with self.transaction() as conn:
            target_id = existing_statement_id
            if target_id is None:
                hit = conn.execute("SELECT id FROM bill_statements WHERE eml_sha256=?", (eml_sha256,)).fetchone()
                if hit is not None:
                    target_id = int(hit["id"])
            if target_id is not None:
                conn.execute(
                    "UPDATE bill_statements SET bank_code=?, bill_period=?, cycle_start=?, cycle_end=?, due_date=?, "
                    "currency=?, prev_balance_yuan=?, new_charges_yuan=?, payments_credits_yuan=?, statement_total_yuan=?, "
                    "parsed_net_yuan=?, reconcile_diff_yuan=?, tx_count=?, status=?, parser_version=?, "
                    "email_message_id=COALESCE(?, email_message_id), email_subject=?, email_from=?, email_date=?, "
                    "eml_path=?, error_message=?, imported_at=? WHERE id=?",
                    (
                        bank_code, bill_period, cycle_start, cycle_end, due_date, currency,
                        prev_balance_yuan, new_charges_yuan, payments_credits_yuan, statement_total_yuan,
                        parsed_net_yuan, reconcile_diff_yuan, int(tx_count), status, parser_version,
                        email_message_id, email_subject, email_from, email_date, eml_path,
                        error_message[:1000], now_ts, target_id,
                    ),
                )
                sid = target_id
            else:
                cur = conn.execute(
                    "INSERT INTO bill_statements(bank_code, bill_period, cycle_start, cycle_end, due_date, currency, "
                    "prev_balance_yuan, new_charges_yuan, payments_credits_yuan, statement_total_yuan, parsed_net_yuan, "
                    "reconcile_diff_yuan, tx_count, status, parser_version, email_message_id, email_subject, email_from, "
                    "email_date, eml_sha256, eml_path, error_message, imported_at) "
                    "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        bank_code, bill_period, cycle_start, cycle_end, due_date, currency,
                        prev_balance_yuan, new_charges_yuan, payments_credits_yuan, statement_total_yuan,
                        parsed_net_yuan, reconcile_diff_yuan, int(tx_count), status, parser_version,
                        email_message_id, email_subject, email_from, email_date, eml_sha256, eml_path,
                        error_message[:1000], now_ts,
                    ),
                )
                sid = int(cur.lastrowid)
            out = dict(conn.execute("SELECT * FROM bill_statements WHERE id=?", (sid,)).fetchone())
        self._notify_write()
        return out

    def ingest_parsed_statement(
        self,
        stmt,
        *,
        eml_sha256: str,
        eml_path: str,
        parsed_net_yuan: float,
        reconcile_diff_yuan: float,
        email_message_id: str | None = None,
        email_subject: str = "",
        email_from: str = "",
        email_date: str | None = None,
        existing_statement_id: int | None = None,
        ai_suggestions: dict[int, tuple[str, str]] | None = None,
    ) -> dict:
        """原子写入已核平的银行对账单与明细，自动套用分类规则并建立还款/退款/跨源去重关联。"""
        import hashlib
        import re
        from lifehub.core.statements.reconcile import (
            match_cross_source_duplicates,
            match_refunds,
            match_repayments,
        )

        now_ts = datetime.now().isoformat(timespec="seconds")
        ai_suggestions = ai_suggestions or {}
        bank_label = PLATFORM_LABELS.get(stmt.bank_code, stmt.bank_code)

        with self.transaction():
            # 1. 幂等检查（非重解析模式下，同一份已成功入账的原件直接跳过）
            existing_by_sha = self.conn.execute(
                "SELECT id, status FROM bill_statements WHERE eml_sha256=?",
                (eml_sha256,),
            ).fetchone()
            if existing_statement_id is None and existing_by_sha is not None and existing_by_sha["status"] == "imported":
                return {
                    "statement_id": int(existing_by_sha["id"]),
                    "status": "duplicate",
                    "rows_inserted": 0,
                    "rows_deduped": 0,
                    "links_created": 0,
                    "pending_count": 0,
                }

            target_id = existing_statement_id
            if target_id is None and existing_by_sha is not None:
                target_id = int(existing_by_sha["id"])

            # 2. 若重解析旧账单，先清理该账单旧流水及其关联（保留 manual_edits）
            if target_id is not None:
                old_ids = [
                    int(r["id"])
                    for r in self.conn.execute("SELECT id FROM transactions WHERE statement_id=?", (target_id,)).fetchall()
                ]
                if old_ids:
                    ph = ",".join("?" for _ in old_ids)
                    self.conn.execute(f"DELETE FROM tx_links WHERE parent_id IN ({ph}) OR child_id IN ({ph})", tuple(old_ids + old_ids))
                    self.conn.execute(f"DELETE FROM transactions WHERE statement_id=?", (target_id,))

            # 3. 写入或更新 bill_statements 主记录
            if target_id is not None:
                self.conn.execute(
                    "UPDATE bill_statements SET bank_code=?, bill_period=?, cycle_start=?, cycle_end=?, due_date=?, "
                    "currency=?, prev_balance_yuan=?, new_charges_yuan=?, payments_credits_yuan=?, statement_total_yuan=?, "
                    "parsed_net_yuan=?, reconcile_diff_yuan=?, tx_count=?, status='imported', parser_version=?, "
                    "email_message_id=COALESCE(?, email_message_id), email_subject=?, email_from=?, email_date=?, "
                    "eml_path=?, error_message='', imported_at=? WHERE id=?",
                    (
                        stmt.bank_code, stmt.bill_period, stmt.cycle_start, stmt.cycle_end, stmt.due_date,
                        stmt.currency, stmt.prev_balance_yuan, stmt.new_charges_yuan, stmt.payments_credits_yuan,
                        stmt.statement_total_yuan, round_fen(parsed_net_yuan), round_fen(reconcile_diff_yuan),
                        len(stmt.transactions), stmt.parser_version, email_message_id, email_subject,
                        email_from, email_date, eml_path, now_ts, target_id,
                    ),
                )
                statement_id = target_id
            else:
                cur = self.conn.execute(
                    "INSERT INTO bill_statements(bank_code, bill_period, cycle_start, cycle_end, due_date, currency, "
                    "prev_balance_yuan, new_charges_yuan, payments_credits_yuan, statement_total_yuan, parsed_net_yuan, "
                    "reconcile_diff_yuan, tx_count, status, parser_version, email_message_id, email_subject, email_from, "
                    "email_date, eml_sha256, eml_path, error_message, imported_at) "
                    "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,'imported',?,?,?,?,?,?,?,'',?)",
                    (
                        stmt.bank_code, stmt.bill_period, stmt.cycle_start, stmt.cycle_end, stmt.due_date,
                        stmt.currency, stmt.prev_balance_yuan, stmt.new_charges_yuan, stmt.payments_credits_yuan,
                        stmt.statement_total_yuan, round_fen(parsed_net_yuan), round_fen(reconcile_diff_yuan),
                        len(stmt.transactions), stmt.parser_version, email_message_id, email_subject,
                        email_from, email_date, eml_sha256, eml_path, now_ts,
                    ),
                )
                statement_id = int(cur.lastrowid)

            # 4. 若同银行同账期存在旧版 imported 账单（银行修订重发），标 superseded 并移除旧流水（保留 manual_edits）
            old_stmts = self.conn.execute(
                "SELECT id FROM bill_statements WHERE bank_code=? AND bill_period=? AND status='imported' AND id<>?",
                (stmt.bank_code, stmt.bill_period, statement_id),
            ).fetchall()
            for os_row in old_stmts:
                os_id = int(os_row["id"])
                old_tx_ids = [
                    int(r["id"])
                    for r in self.conn.execute("SELECT id FROM transactions WHERE statement_id=?", (os_id,)).fetchall()
                ]
                if old_tx_ids:
                    ph = ",".join("?" for _ in old_tx_ids)
                    self.conn.execute(
                        f"DELETE FROM tx_links WHERE parent_id IN ({ph}) OR child_id IN ({ph})",
                        tuple(old_tx_ids + old_tx_ids),
                    )
                    self.conn.execute("DELETE FROM transactions WHERE statement_id=?", (os_id,))
                self.conn.execute("UPDATE bill_statements SET status='superseded' WHERE id=?", (os_id,))

            # 5. 准备规则、类目与既有 content_key 集合
            active_rules = [
                dict(r)
                for r in self.conn.execute("SELECT * FROM rules WHERE enabled=1 ORDER BY priority, id").fetchall()
            ]
            used_ckeys = {
                str(r["content_key"])
                for r in self.conn.execute("SELECT content_key FROM transactions WHERE content_key IS NOT NULL").fetchall()
            }
            manual_keys = {
                str(r["content_key"]): dict(r)
                for r in self.conn.execute("SELECT * FROM manual_edits").fetchall()
            }

            dates = [t.tx_date for t in stmt.transactions if t.tx_date]
            date_from = min(dates) if dates else stmt.cycle_start
            date_to = max(dates) if dates else stmt.cycle_end
            imp_cur = self.conn.execute(
                "INSERT INTO imports(ts, platform, orig_name, stored_path, sha256, date_from, date_to, "
                "rows_total, rows_new, rows_dup, status, message) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    now_ts,
                    stmt.bank_code,
                    f"{bank_label}_{stmt.bill_period}.eml",
                    eml_path,
                    eml_sha256,
                    date_from,
                    date_to,
                    len(stmt.transactions),
                    len(stmt.transactions),
                    0,
                    "ok",
                    f"自动导入 {bank_label} {stmt.bill_period} 对账单（{len(stmt.transactions)} 笔，核平差额 {reconcile_diff_yuan:.2f} 元）",
                ),
            )
            import_id = int(imp_cur.lastrowid)

            # 6. 逐笔写入 transactions
            dedup_seq: dict[tuple, int] = {}
            inserted_rows: list[dict] = []
            pending_count = 0
            for idx, tx in enumerate(stmt.transactions):
                tx_time = f"{tx.tx_date} 12:00:00"
                account_key = f"{stmt.bank_code}:{tx.card_last4}" if tx.card_last4 else stmt.bank_code
                pay_parts = [f"{bank_label}({tx.card_last4})" if tx.card_last4 else bank_label]
                if tx.pay_channel and tx.pay_channel != "直刷":
                    pay_parts.append(tx.pay_channel)
                pay_method = "·".join(pay_parts)

                if tx.tx_kind in {"repayment", "deposit"}:
                    direction = "transfer"
                    signed = abs(round_fen(tx.amount_yuan))
                elif tx.tx_kind == "refund":
                    direction = "expense"
                    signed = abs(round_fen(tx.amount_yuan))
                else:
                    direction = "expense"
                    signed = -abs(round_fen(tx.amount_yuan)) if tx.amount_yuan != 0 else 0.0

                merchant_hash = hashlib.sha1(tx.raw_merchant.encode("utf-8")).hexdigest()[:10]
                dkey_base = (stmt.bank_code, tx.card_last4, stmt.bill_period, tx.tx_date, tx.posted_date or "", f"{signed:.2f}", merchant_hash)
                dseq = dedup_seq.get(dkey_base, 0) + 1
                dedup_seq[dkey_base] = dseq
                dedup_key = f"{stmt.bank_code}:{tx.card_last4}:{stmt.bill_period}:{tx.tx_date}:{tx.posted_date or ''}:{signed:.2f}:{merchant_hash}:{dseq}"

                base = content_base_tuple(stmt.bank_code, tx_time, signed, tx.merchant, tx.raw_merchant)
                cseq = 1
                ckey = make_content_key(base[0], base[1], base[2], base[3], base[4], cseq)
                while ckey in used_ckeys:
                    cseq += 1
                    ckey = make_content_key(base[0], base[1], base[2], base[3], base[4], cseq)
                used_ckeys.add(ckey)

                flags: dict = {}
                note_auto = ""
                if tx.orig_currency and tx.orig_currency.upper() != "CNY" and tx.orig_amount is not None:
                    note_auto = f"原币种 {tx.orig_currency} {tx.orig_amount:.2f}"
                    fx_rate = tx.raw_row.get("fx_rate")
                    fx_src = tx.raw_row.get("fx_rate_source")
                    if fx_rate:
                        src_label = "同日购汇汇率" if fx_src == "same_day_exchange" else "账单购汇均价"
                        note_auto += f"（按{src_label} {float(fx_rate):.4f} 折算）"
                    elif tx.raw_row.get("fx_unconverted"):
                        note_auto += "（待补充折算汇率）"
                        if tx.tx_kind not in {"repayment", "deposit", "transfer"}:
                            flags["fx_unconverted"] = 1
                            flags["pending"] = 1

                if tx.tx_kind in {"repayment", "deposit"}:
                    cat_auto = self._ensure_category_locked("信用卡还款", "transfer")
                    classify_by = f"statement:{tx.tx_kind}"
                elif tx.tx_kind == "transfer":
                    cat_auto = self._ensure_category_locked("内部划转", "transfer")
                    classify_by = "statement:transfer"
                elif tx.tx_kind == "fee":
                    cat_auto = self._ensure_category_locked("银行费用", "expense")
                    classify_by = "statement:fee"
                else:
                    tx_for_rule = {
                        "platform": stmt.bank_code,
                        "tx_time": tx_time,
                        "amount": signed,
                        "summary": tx.summary,
                        "counterparty": tx.merchant,
                        "item": tx.raw_merchant,
                        "pay_method": pay_method,
                    }
                    hit = classify_transaction(tx_for_rule, active_rules)
                    if hit is not None:
                        cat_auto = self._ensure_category_locked(hit[0], "expense")
                        classify_by = hit[1]
                    elif idx in ai_suggestions:
                        sug_cat, sug_note = ai_suggestions[idx]
                        cat_auto = self._ensure_category_locked(sug_cat, "expense")
                        classify_by = "ai_suggest"
                        if sug_note:
                            note_auto = f"{note_auto}；{sug_note}".strip("；") if note_auto else sug_note
                        flags["pending"] = 1
                    else:
                        cat_auto = self._ensure_category_locked("其他支出", "expense")
                        classify_by = "statement:unmatched"
                        flags["pending"] = 1

                raw_payload = {
                    "orig_category_auto": cat_auto,
                    "orig_classify_by": classify_by,
                    "tx_kind": tx.tx_kind,
                    "pay_channel": tx.pay_channel,
                    "card_last4": tx.card_last4,
                    "orig_amount": tx.orig_amount,
                    "orig_currency": tx.orig_currency,
                    "raw_row": tx.raw_row,
                }
                manual = manual_keys.get(ckey)
                eff_cat = (manual.get("category_user") if manual and manual.get("category_user") else cat_auto)
                search_text = " ".join([tx.summary or "", tx.merchant or "", tx.raw_merchant or "", eff_cat or ""])
                tcur = self.conn.execute(
                    "INSERT INTO transactions(platform, dedup_key, content_key, tx_time, posted_date, amount, summary, "
                    "counterparty, item, pay_method, status, bill_period, statement_id, account_key, source, import_id, "
                    "search_text, raw, direction, direction_user, category_auto, note_auto, classify_by, category_user, "
                    "note_user, confirmed, flags) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        stmt.bank_code, dedup_key, ckey, tx_time, tx.posted_date, signed, tx.summary,
                        tx.merchant, tx.raw_merchant, pay_method, "已入账", stmt.bill_period, statement_id,
                        account_key, "mail_statement", import_id, search_text,
                        json.dumps(raw_payload, ensure_ascii=False), direction, None, cat_auto, note_auto,
                        classify_by, None, None, 0, json.dumps(flags, ensure_ascii=False),
                    ),
                )
                tx_id = int(tcur.lastrowid)
                row_info = {
                    "id": tx_id,
                    "platform": stmt.bank_code,
                    "account_key": account_key,
                    "tx_time": tx_time,
                    "date": tx.tx_date,
                    "amount": signed,
                    "direction": direction,
                    "tx_kind": tx.tx_kind,
                    "counterparty": tx.merchant,
                    "item": tx.raw_merchant,
                    "pay_method": pay_method,
                    "pay_channel": tx.pay_channel,
                    "category_auto": cat_auto,
                    "classify_by": classify_by,
                    "flags": flags,
                    "content_key": ckey,
                }
                inserted_rows.append(row_info)

            # 7. 自动建立还款、退款与跨源去重关系
            links_created = 0
            rows_deduped = 0

            # 7a. 还款配对（对比储蓄卡 transfer 出账）
            bank_transfers = [
                dict(r)
                for r in self.conn.execute(
                    "SELECT id, tx_time, amount, counterparty, item, pay_method FROM transactions "
                    "WHERE platform='bank' AND direction='transfer' AND amount < 0"
                ).fetchall()
            ]
            for prop in match_repayments(inserted_rows, bank_transfers):
                self.conn.execute(
                    "INSERT OR IGNORE INTO tx_links(parent_id, child_id, kind, note, source) VALUES(?,?,?,?,?)",
                    (prop.parent_id, prop.child_id, prop.kind, prop.note, "statement_sync"),
                )
                links_created += 1

            # 7b. 退款配对（对比同卡 60 天内消费，若退款未命中规则则继承原消费分类）
            same_card_expenses = [
                dict(r)
                for r in self.conn.execute(
                    f"SELECT t.id, t.account_key, t.tx_time, t.amount, t.counterparty, t.item, {EFF_CATEGORY} AS eff_category "
                    f"FROM transactions t {TX_JOIN} "
                    f"WHERE t.platform=? AND {EFF_DIRECTION}='expense' AND t.amount < 0",
                    (stmt.bank_code,),
                ).fetchall()
            ]
            inserted_by_id = {r["id"]: r for r in inserted_rows}
            for prop in match_refunds(inserted_rows, same_card_expenses):
                self.conn.execute(
                    "INSERT OR IGNORE INTO tx_links(parent_id, child_id, kind, note, source) VALUES(?,?,?,?,?)",
                    (prop.parent_id, prop.child_id, prop.kind, prop.note, "statement_sync"),
                )
                links_created += 1
                child = inserted_by_id.get(prop.child_id)
                if child and child["classify_by"] == "statement:unmatched" and prop.inherited_category:
                    inherited = self._ensure_category_locked(prop.inherited_category, "expense")
                    child["flags"].pop("pending", None)
                    child["category_auto"] = inherited
                    child["classify_by"] = f"refund_of#{prop.parent_id}"
                    self.conn.execute(
                        "UPDATE transactions SET category_auto=?, classify_by=?, flags=? WHERE id=?",
                        (inherited, child["classify_by"], json.dumps(child["flags"], ensure_ascii=False), child["id"]),
                    )

            # 7c. 跨源去重（对比既有支付宝/微信/京东/美团流水，防止历史过渡期或偶发导入重复统计）
            other_platform_txs = [
                dict(r)
                for r in self.conn.execute(
                    f"SELECT t.id, t.platform, t.tx_time, t.amount, t.counterparty, t.item, t.pay_method "
                    f"FROM transactions t {TX_JOIN} "
                    f"WHERE t.platform IN ('alipay','wechat','jd','meituan') AND {EFF_DIRECTION}='expense' "
                    f"AND t.amount < 0 AND {EFF_DUP_OF} IS NULL"
                ).fetchall()
            ]
            for prop in match_cross_source_duplicates(inserted_rows, other_platform_txs):
                self.conn.execute(
                    "INSERT OR IGNORE INTO tx_links(parent_id, child_id, kind, note, source) VALUES(?,?,?,?,?)",
                    (prop.parent_id, prop.child_id, prop.kind, prop.note, "statement_sync"),
                )
                links_created += 1
                if prop.confidence == "high":
                    child = inserted_by_id.get(prop.child_id)
                    if child is not None:
                        child["flags"]["duplicate_of"] = prop.parent_id
                        child["flags"].pop("pending", None)
                        self.conn.execute(
                            "UPDATE transactions SET direction='excluded', flags=? WHERE id=?",
                            (json.dumps(child["flags"], ensure_ascii=False), child["id"]),
                        )
                        rows_deduped += 1

            for r in inserted_rows:
                manual = manual_keys.get(r["content_key"])
                is_conf = bool(manual and manual.get("confirmed") == 1)
                is_dup = bool(r["flags"].get("duplicate_of") or (manual and manual.get("duplicate_of_key")))
                if not is_conf and not is_dup and r["flags"].get("pending") == 1:
                    pending_count += 1

            if rows_deduped:
                self.conn.execute(
                    "UPDATE imports SET rows_new=?, rows_dup=? WHERE id=?",
                    (len(inserted_rows) - rows_deduped, rows_deduped, import_id),
                )

            result = {
                "statement_id": statement_id,
                "status": "imported",
                "rows_inserted": len(inserted_rows),
                "rows_deduped": rows_deduped,
                "links_created": links_created,
                "pending_count": pending_count,
            }
        self._notify_write()
        return result

    # ---- 全渠道账单中心：账户、加密密码簿、统一账单文档与全渠道勾稽
    def list_accounts(self) -> list[dict]:
        rows = self.q("SELECT * FROM accounts ORDER BY enabled DESC, account_type, id")
        out: list[dict] = []
        for acc in rows:
            akey = acc["account_key"]
            stats = self.q1(
                "SELECT COUNT(*) AS n, MAX(substr(tx_time,1,10)) AS last_tx_date FROM transactions WHERE account_key=?",
                (akey,),
            )
            bal_row = self.q1(
                "SELECT balance, substr(tx_time,1,10) AS bal_date FROM transactions "
                "WHERE account_key=? AND balance IS NOT NULL ORDER BY tx_time DESC, id DESC LIMIT 1",
                (akey,),
            )
            doc_row = self.q1(
                "SELECT bill_period, statement_total_yuan, due_date, status FROM bill_documents "
                "WHERE account_key=? AND status='imported' ORDER BY bill_period DESC, id DESC LIMIT 1",
                (akey,),
            )
            out.append(
                {
                    "id": int(acc["id"]),
                    "account_key": acc["account_key"],
                    "institution": acc["institution"] or "",
                    "account_type": acc["account_type"] or "debit",
                    "display_name": acc["display_name"],
                    "card_last4": acc["card_last4"] or "",
                    "currency": acc["currency"] or "CNY",
                    "enabled": bool(acc["enabled"]),
                    "tx_count": int(stats["n"] or 0) if stats else 0,
                    "last_tx_date": stats["last_tx_date"] if stats else None,
                    "latest_balance_yuan": round_fen(float(bal_row["balance"])) if (bal_row and bal_row["balance"] is not None) else None,
                    "latest_bill_period": doc_row["bill_period"] if doc_row else None,
                    "latest_statement_total_yuan": doc_row["statement_total_yuan"] if doc_row else None,
                    "latest_due_date": doc_row["due_date"] if doc_row else None,
                }
            )
        return out

    def upsert_account(
        self,
        *,
        account_key: str,
        institution: str,
        account_type: str,
        display_name: str,
        card_last4: str = "",
        currency: str = "CNY",
    ) -> dict:
        key = (account_key or "").strip()
        if not key:
            raise ValueError("account_key 不能为空")
        now_ts = datetime.now().isoformat(timespec="seconds")
        with self.transaction() as conn:
            existing = conn.execute("SELECT * FROM accounts WHERE account_key=?", (key,)).fetchone()
            if existing is not None:
                new_last4 = card_last4 or existing["card_last4"] or ""
                new_inst = institution or existing["institution"] or ""
                conn.execute(
                    "UPDATE accounts SET institution=?, card_last4=?, updated_at=? WHERE id=?",
                    (new_inst, new_last4, now_ts, existing["id"]),
                )
                out = dict(conn.execute("SELECT * FROM accounts WHERE id=?", (existing["id"],)).fetchone())
            else:
                cur = conn.execute(
                    "INSERT INTO accounts(account_key, institution, account_type, display_name, card_last4, currency, enabled, created_at, updated_at) "
                    "VALUES(?,?,?,?,?,?,1,?,?)",
                    (key, institution or "", account_type or "debit", display_name or key, card_last4 or "", currency or "CNY", now_ts, now_ts),
                )
                out = dict(conn.execute("SELECT * FROM accounts WHERE id=?", (cur.lastrowid,)).fetchone())
        self._notify_write()
        return out

    def patch_account(
        self,
        account_id: int,
        *,
        display_name: str | None = None,
        card_last4: str | None = None,
        enabled: bool | None = None,
    ) -> dict | None:
        now_ts = datetime.now().isoformat(timespec="seconds")
        with self.transaction() as conn:
            row = conn.execute("SELECT * FROM accounts WHERE id=?", (int(account_id),)).fetchone()
            if row is None:
                return None
            new_name = display_name.strip() if (display_name is not None and display_name.strip()) else row["display_name"]
            new_last4 = card_last4.strip() if card_last4 is not None else (row["card_last4"] or "")
            new_enabled = (1 if enabled else 0) if enabled is not None else int(row["enabled"])
            conn.execute(
                "UPDATE accounts SET display_name=?, card_last4=?, enabled=?, updated_at=? WHERE id=?",
                (new_name, new_last4, new_enabled, now_ts, int(account_id)),
            )
            out = dict(conn.execute("SELECT * FROM accounts WHERE id=?", (int(account_id),)).fetchone())
        self._notify_write()
        return out

    def list_secrets(self) -> list[dict]:
        """返回密码簿脱敏元数据（绝不返回明文或密文）。"""
        return self.q(
            "SELECT s.id, s.scope, s.account_id, a.display_name AS account_name, s.institution, "
            "s.label, s.hint, s.last_used_at, s.created_at "
            "FROM account_secrets s LEFT JOIN accounts a ON a.id = s.account_id "
            "ORDER BY s.id DESC"
        )

    def list_secrets_internal(self) -> list[dict]:
        return self.q("SELECT * FROM account_secrets ORDER BY last_used_at DESC, id DESC")

    def add_secret(
        self,
        *,
        scope: str,
        account_id: int | None,
        institution: str,
        label: str,
        ciphertext_b64: str,
        hint: str = "",
    ) -> dict:
        if scope not in {"account", "institution", "global"}:
            raise ValueError(f"不支持的密码作用域：{scope}")
        now_ts = datetime.now().isoformat(timespec="seconds")
        with self.transaction() as conn:
            cur = conn.execute(
                "INSERT INTO account_secrets(scope, account_id, institution, label, ciphertext_b64, hint, created_at) "
                "VALUES(?,?,?,?,?,?,?)",
                (scope, account_id, (institution or "").strip(), label.strip(), ciphertext_b64, (hint or "").strip(), now_ts),
            )
            sid = int(cur.lastrowid)
            row = conn.execute(
                "SELECT s.id, s.scope, s.account_id, a.display_name AS account_name, s.institution, "
                "s.label, s.hint, s.last_used_at, s.created_at "
                "FROM account_secrets s LEFT JOIN accounts a ON a.id = s.account_id WHERE s.id=?",
                (sid,),
            ).fetchone()
            out = dict(row)
        self._notify_write()
        return out

    def touch_secret_used(self, secret_id: int) -> None:
        now_ts = datetime.now().isoformat(timespec="seconds")
        self.x("UPDATE account_secrets SET last_used_at=? WHERE id=?", (now_ts, int(secret_id)))

    def delete_secret(self, secret_id: int) -> bool:
        with self.transaction() as conn:
            cur = conn.execute("DELETE FROM account_secrets WHERE id=?", (int(secret_id),))
            deleted = cur.rowcount > 0
        if deleted:
            self._notify_write()
        return deleted

    def list_bill_documents(
        self,
        *,
        channel: str | None = None,
        status: str | None = None,
        limit: int = 100,
    ) -> list[dict]:
        where, params = ["1=1"], []
        if channel:
            where.append("channel=?"); params.append(channel)
        if status:
            where.append("status=?"); params.append(status)
        params.append(max(1, int(limit)))
        return self.q(
            f"SELECT * FROM bill_documents WHERE {' AND '.join(where)} ORDER BY imported_at DESC, id DESC LIMIT ?",
            tuple(params),
        )

    def get_bill_document(self, doc_id: int) -> dict | None:
        return self.q1("SELECT * FROM bill_documents WHERE id=?", (int(doc_id),))

    def find_bill_document_by_sha256(self, sha256: str) -> dict | None:
        return self.q1("SELECT * FROM bill_documents WHERE file_sha256=?", (sha256,))

    def save_bill_document_state(
        self,
        *,
        source_type: str,
        channel: str,
        orig_filename: str,
        file_format: str,
        file_sha256: str,
        stored_path: str,
        status: str,
        is_encrypted: bool = False,
        unlock_method: str = "none",
        bill_period: str = "",
        parser_version: str = "",
        error_message: str = "",
        account_id: int | None = None,
        account_key: str = "",
        opening_balance_yuan: float | None = None,
        closing_balance_yuan: float | None = None,
        statement_total_yuan: float | None = None,
        parsed_net_yuan: float | None = None,
        reconcile_diff_yuan: float | None = None,
        rows_total: int = 0,
        email_meta: dict | None = None,
        existing_doc_id: int | None = None,
    ) -> dict:
        """保存待解锁、解析失败或未核平拦截的账单文档记录（绝不写入脏流水）。"""
        now_ts = datetime.now().isoformat(timespec="seconds")
        em = email_meta or {}
        with self.transaction() as conn:
            target_id = existing_doc_id
            if target_id is None:
                hit = conn.execute("SELECT id FROM bill_documents WHERE file_sha256=?", (file_sha256,)).fetchone()
                if hit is not None:
                    target_id = int(hit["id"])
            if target_id is not None:
                conn.execute(
                    "UPDATE bill_documents SET source_type=?, channel=?, account_id=COALESCE(?, account_id), "
                    "account_key=CASE WHEN ?!='' THEN ? ELSE account_key END, orig_filename=?, file_format=?, "
                    "stored_path=?, is_encrypted=?, unlock_method=?, status=?, bill_period=?, opening_balance_yuan=?, "
                    "closing_balance_yuan=?, statement_total_yuan=?, parsed_net_yuan=?, reconcile_diff_yuan=?, "
                    "rows_total=?, parser_version=?, email_message_id=COALESCE(?, email_message_id), "
                    "email_subject=CASE WHEN ?!='' THEN ? ELSE email_subject END, "
                    "email_from=CASE WHEN ?!='' THEN ? ELSE email_from END, "
                    "email_date=COALESCE(?, email_date), error_message=?, imported_at=? WHERE id=?",
                    (
                        source_type, channel, account_id, account_key, account_key, orig_filename, file_format,
                        stored_path, int(bool(is_encrypted)), unlock_method, status, bill_period,
                        opening_balance_yuan, closing_balance_yuan, statement_total_yuan, parsed_net_yuan,
                        reconcile_diff_yuan, int(rows_total), parser_version,
                        em.get("message_id"), em.get("subject") or "", em.get("subject") or "",
                        em.get("sender") or "", em.get("sender") or "", em.get("date"),
                        (error_message or "")[:1000], now_ts, target_id,
                    ),
                )
                doc_id = target_id
            else:
                cur = conn.execute(
                    "INSERT INTO bill_documents(source_type, channel, account_id, account_key, orig_filename, file_format, "
                    "file_sha256, stored_path, is_encrypted, unlock_method, status, bill_period, opening_balance_yuan, "
                    "closing_balance_yuan, statement_total_yuan, parsed_net_yuan, reconcile_diff_yuan, rows_total, "
                    "parser_version, email_message_id, email_subject, email_from, email_date, error_message, imported_at) "
                    "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        source_type, channel, account_id, account_key, orig_filename, file_format,
                        file_sha256, stored_path, int(bool(is_encrypted)), unlock_method, status, bill_period,
                        opening_balance_yuan, closing_balance_yuan, statement_total_yuan, parsed_net_yuan,
                        reconcile_diff_yuan, int(rows_total), parser_version,
                        em.get("message_id"), em.get("subject") or "", em.get("sender") or "", em.get("date"),
                        (error_message or "")[:1000], now_ts,
                    ),
                )
                doc_id = int(cur.lastrowid)
            out = dict(conn.execute("SELECT * FROM bill_documents WHERE id=?", (doc_id,)).fetchone())
        self._notify_write()
        return out

    def ingest_parsed_batch(
        self,
        batch,
        recon,
        *,
        source_type: str,
        orig_filename: str,
        file_format: str,
        file_sha256: str,
        stored_path: str,
        envelope_path: str = "",
        is_encrypted: bool = False,
        unlock_method: str = "none",
        email_meta: dict | None = None,
        existing_doc_id: int | None = None,
        ai_suggestions: dict[int, tuple[str, str]] | None = None,
    ) -> dict:
        """全渠道原子写入已核平账单批次，并执行方案 A 双向跨源消重与勾稽。"""
        import hashlib
        import re

        now_ts = datetime.now().isoformat(timespec="seconds")
        em = email_meta or {}
        ai_suggestions = ai_suggestions or {}
        tx_source = "mail_statement" if source_type == "mail_imap" else "import_file"

        with self.transaction():
            acc = self.upsert_account(
                account_key=batch.account_key,
                institution=batch.institution,
                account_type=batch.account_type,
                display_name=batch.account_display_name,
                card_last4=batch.card_last4,
                currency=batch.currency,
            )
            account_id = int(acc["id"])

            existing_by_sha = self.conn.execute(
                "SELECT id, status FROM bill_documents WHERE file_sha256=?",
                (file_sha256,),
            ).fetchone()
            if existing_doc_id is None and existing_by_sha is not None and existing_by_sha["status"] == "imported":
                return {
                    "document_id": int(existing_by_sha["id"]),
                    "account_id": account_id,
                    "status": "duplicate",
                    "rows_total": len(batch.transactions),
                    "rows_new": 0,
                    "rows_dup": len(batch.transactions),
                    "rows_cross_deduped": 0,
                    "pending_count": 0,
                }

            target_id = existing_doc_id
            if target_id is None and existing_by_sha is not None:
                target_id = int(existing_by_sha["id"])

            # 若重解析旧文档，清理该文档旧流水与关联（保留 manual_edits）
            if target_id is not None:
                old_ids = [
                    int(r["id"])
                    for r in self.conn.execute("SELECT id FROM transactions WHERE document_id=?", (target_id,)).fetchall()
                ]
                if old_ids:
                    ph = ",".join("?" for _ in old_ids)
                    self.conn.execute(f"DELETE FROM tx_links WHERE parent_id IN ({ph}) OR child_id IN ({ph})", tuple(old_ids + old_ids))
                    self.conn.execute("DELETE FROM transactions WHERE document_id=?", (target_id,))

            if target_id is not None:
                self.conn.execute(
                    "UPDATE bill_documents SET source_type=?, channel=?, account_id=?, account_key=?, orig_filename=?, "
                    "file_format=?, stored_path=?, envelope_path=CASE WHEN ?!='' THEN ? ELSE envelope_path END, "
                    "is_encrypted=?, unlock_method=?, status='imported', bill_period=?, cycle_start=?, cycle_end=?, "
                    "due_date=?, date_from=?, date_to=?, currency=?, opening_balance_yuan=?, closing_balance_yuan=?, "
                    "prev_balance_yuan=?, new_charges_yuan=?, payments_credits_yuan=?, statement_total_yuan=?, "
                    "parsed_net_yuan=?, reconcile_diff_yuan=?, rows_total=?, parser_version=?, "
                    "email_message_id=COALESCE(?, email_message_id), email_subject=?, email_from=?, email_date=?, "
                    "error_message='', imported_at=? WHERE id=?",
                    (
                        source_type, batch.channel, account_id, batch.account_key, orig_filename, file_format,
                        stored_path, envelope_path, envelope_path, int(bool(is_encrypted)), unlock_method,
                        batch.bill_period, batch.cycle_start, batch.cycle_end, batch.due_date, batch.date_from,
                        batch.date_to, batch.currency, batch.opening_balance_yuan, batch.closing_balance_yuan,
                        batch.prev_balance_yuan, batch.new_charges_yuan, batch.payments_credits_yuan,
                        batch.statement_total_yuan, round_fen(recon.parsed_net_yuan), round_fen(recon.diff_yuan),
                        len(batch.transactions), batch.parser_version, em.get("message_id"),
                        em.get("subject") or "", em.get("sender") or "", em.get("date"), now_ts, target_id,
                    ),
                )
                doc_id = target_id
            else:
                cur = self.conn.execute(
                    "INSERT INTO bill_documents(source_type, channel, account_id, account_key, orig_filename, file_format, "
                    "file_sha256, stored_path, envelope_path, is_encrypted, unlock_method, status, bill_period, cycle_start, "
                    "cycle_end, due_date, date_from, date_to, currency, opening_balance_yuan, closing_balance_yuan, "
                    "prev_balance_yuan, new_charges_yuan, payments_credits_yuan, statement_total_yuan, parsed_net_yuan, "
                    "reconcile_diff_yuan, rows_total, parser_version, email_message_id, email_subject, email_from, "
                    "email_date, error_message, imported_at) "
                    "VALUES(?,?,?,?,?,?,?,?,?,?,?,'imported',?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'',?)",
                    (
                        source_type, batch.channel, account_id, batch.account_key, orig_filename, file_format,
                        file_sha256, stored_path, envelope_path, int(bool(is_encrypted)), unlock_method,
                        batch.bill_period, batch.cycle_start, batch.cycle_end, batch.due_date, batch.date_from,
                        batch.date_to, batch.currency, batch.opening_balance_yuan, batch.closing_balance_yuan,
                        batch.prev_balance_yuan, batch.new_charges_yuan, batch.payments_credits_yuan,
                        batch.statement_total_yuan, round_fen(recon.parsed_net_yuan), round_fen(recon.diff_yuan),
                        len(batch.transactions), batch.parser_version, em.get("message_id"),
                        em.get("subject") or "", em.get("sender") or "", em.get("date"), now_ts,
                    ),
                )
                doc_id = int(cur.lastrowid)

            # 信用卡同账号同账期修订重发自动替代旧版
            if batch.account_type == "credit" and batch.bill_period:
                old_docs = self.conn.execute(
                    "SELECT id FROM bill_documents WHERE channel=? AND account_key=? AND bill_period=? AND status='imported' AND id<>?",
                    (batch.channel, batch.account_key, batch.bill_period, doc_id),
                ).fetchall()
                for od in old_docs:
                    oid = int(od["id"])
                    old_tx_ids = [
                        int(r["id"])
                        for r in self.conn.execute("SELECT id FROM transactions WHERE document_id=?", (oid,)).fetchall()
                    ]
                    if old_tx_ids:
                        ph = ",".join("?" for _ in old_tx_ids)
                        self.conn.execute(f"DELETE FROM tx_links WHERE parent_id IN ({ph}) OR child_id IN ({ph})", tuple(old_tx_ids + old_tx_ids))
                        self.conn.execute("DELETE FROM transactions WHERE document_id=?", (oid,))
                    self.conn.execute("UPDATE bill_documents SET status='superseded' WHERE id=?", (oid,))

            active_rules = [dict(r) for r in self.conn.execute("SELECT * FROM rules WHERE enabled=1 ORDER BY priority, id").fetchall()]
            used_ckeys = {
                str(r["content_key"])
                for r in self.conn.execute("SELECT content_key FROM transactions WHERE content_key IS NOT NULL").fetchall()
            }
            manual_keys = {
                str(r["content_key"]): dict(r)
                for r in self.conn.execute("SELECT * FROM manual_edits").fetchall()
            }
            existing_orders = {
                (str(r["platform"]), str(r["order_no"]))
                for r in self.conn.execute("SELECT platform, order_no FROM transactions WHERE order_no IS NOT NULL AND order_no<>''").fetchall()
            }
            existing_dedups = {
                (str(r["platform"]), str(r["dedup_key"]))
                for r in self.conn.execute("SELECT platform, dedup_key FROM transactions").fetchall()
            }

            imp_cur = self.conn.execute(
                "INSERT INTO imports(ts, platform, orig_name, stored_path, sha256, date_from, date_to, "
                "rows_total, rows_new, rows_dup, status, message) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    now_ts, batch.channel, orig_filename, stored_path, file_sha256,
                    batch.date_from, batch.date_to, len(batch.transactions), 0, 0, "ok", recon.message,
                ),
            )
            import_id = int(imp_cur.lastrowid)

            dedup_seq: dict[tuple, int] = {}
            rows_new = 0
            rows_dup = 0
            inserted_ids: list[int] = []

            for idx, tx in enumerate(batch.transactions):
                if tx.order_no and (tx.channel, tx.order_no) in existing_orders:
                    rows_dup += 1
                    continue

                if tx.order_no:
                    dedup_key = f"{tx.channel}:order:{tx.order_no}"
                else:
                    m_hash = hashlib.sha1((tx.raw_merchant or tx.counterparty or "").encode("utf-8")).hexdigest()[:10]
                    bal_tag = f"{tx.balance_yuan:.2f}" if tx.balance_yuan is not None else ""
                    base_d = (tx.channel, tx.account_key, tx.tx_time[:10], tx.posted_date or "", f"{tx.amount_yuan:.2f}", bal_tag, m_hash)
                    seq = dedup_seq.get(base_d, 0) + 1
                    dedup_seq[base_d] = seq
                    dedup_key = f"{tx.channel}:{tx.account_key}:{tx.tx_time[:10]}:{tx.amount_yuan:.2f}:{bal_tag}:{m_hash}:{seq}"

                if (tx.channel, dedup_key) in existing_dedups:
                    rows_dup += 1
                    continue

                base = content_base_tuple(tx.channel, tx.tx_time, tx.amount_yuan, tx.counterparty, tx.item)
                cseq = 1
                ckey = make_content_key(base[0], base[1], base[2], base[3], base[4], cseq)
                while ckey in used_ckeys:
                    cseq += 1
                    ckey = make_content_key(base[0], base[1], base[2], base[3], base[4], cseq)
                used_ckeys.add(ckey)

                flags: dict = {}
                note_auto = ""
                if tx.orig_currency and tx.orig_currency.upper() != "CNY" and tx.orig_amount is not None:
                    note_auto = f"原币种 {tx.orig_currency} {tx.orig_amount:.2f}"
                    fx_rate = tx.raw_row.get("fx_rate")
                    fx_src = tx.raw_row.get("fx_rate_source")
                    if fx_rate:
                        src_label = "同日购汇汇率" if fx_src == "same_day_exchange" else "账单购汇均价"
                        note_auto += f"（按{src_label} {float(fx_rate):.4f} 折算）"
                    elif tx.raw_row.get("fx_unconverted"):
                        note_auto += "（待补充折算汇率）"
                        if tx.direction == "expense":
                            flags["fx_unconverted"] = 1
                            flags["pending"] = 1

                if tx.direction == "transfer":
                    cat_name = "信用卡还款" if tx.tx_kind in {"repayment", "deposit"} else "内部划转"
                    cat_auto = self._ensure_category_locked(cat_name, "transfer")
                    classify_by = f"bill:{tx.tx_kind}"
                elif tx.direction == "income":
                    if any(k in f"{tx.summary} {tx.counterparty} {tx.item}" for k in ("工资", "代发", "薪资")):
                        cat_auto = self._ensure_category_locked("工资收入", "income")
                        classify_by = "bill:salary"
                    elif any(k in f"{tx.summary} {tx.counterparty} {tx.item}" for k in ("社保", "公积金", "补贴")):
                        cat_auto = self._ensure_category_locked("社保补贴", "income")
                        classify_by = "bill:subsidy"
                    else:
                        cat_auto = self._ensure_category_locked("其他收入", "income")
                        classify_by = "bill:income"
                elif tx.tx_kind == "fee":
                    cat_auto = self._ensure_category_locked("银行费用", "expense")
                    classify_by = "bill:fee"
                else:
                    tx_for_rule = {
                        "platform": tx.channel,
                        "tx_time": tx.tx_time,
                        "amount": tx.amount_yuan,
                        "summary": tx.summary,
                        "counterparty": tx.counterparty,
                        "item": tx.item,
                        "pay_method": tx.pay_method,
                    }
                    hit = classify_transaction(tx_for_rule, active_rules)
                    if hit is not None:
                        cat_auto = self._ensure_category_locked(hit[0], "expense")
                        classify_by = hit[1]
                    elif idx in ai_suggestions:
                        sug_cat, sug_note = ai_suggestions[idx]
                        cat_auto = self._ensure_category_locked(sug_cat, "expense")
                        classify_by = "ai_suggest"
                        if sug_note:
                            note_auto = f"{note_auto}；{sug_note}".strip("；") if note_auto else sug_note
                        flags["pending"] = 1
                    else:
                        cat_auto = self._ensure_category_locked("其他支出", "expense")
                        classify_by = "bill:unmatched"
                        flags["pending"] = 1

                raw_payload = {
                    "orig_category_auto": cat_auto,
                    "orig_classify_by": classify_by,
                    "tx_kind": tx.tx_kind,
                    "pay_channel": tx.pay_channel,
                    "card_last4": tx.card_last4,
                    "orig_amount": tx.orig_amount,
                    "orig_currency": tx.orig_currency,
                    "raw_row": tx.raw_row,
                }
                manual = manual_keys.get(ckey)
                eff_cat = (manual.get("category_user") if manual and manual.get("category_user") else cat_auto)
                search_text = " ".join([tx.summary or "", tx.counterparty or "", tx.item or "", eff_cat or ""])
                tcur = self.conn.execute(
                    "INSERT INTO transactions(platform, dedup_key, content_key, tx_time, posted_date, amount, summary, "
                    "counterparty, item, pay_method, status, order_no, balance, bill_period, document_id, account_key, "
                    "source, import_id, search_text, raw, direction, direction_user, category_auto, note_auto, classify_by, "
                    "category_user, note_user, confirmed, flags) "
                    "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        tx.channel, dedup_key, ckey, tx.tx_time, tx.posted_date, tx.amount_yuan, tx.summary,
                        tx.counterparty, tx.item, tx.pay_method, "已入账", tx.order_no, tx.balance_yuan,
                        batch.bill_period, doc_id, tx.account_key, tx_source, import_id, search_text,
                        json.dumps(raw_payload, ensure_ascii=False), tx.direction, None, cat_auto, note_auto,
                        classify_by, None, None, 0, json.dumps(flags, ensure_ascii=False),
                    ),
                )
                tx_id = int(tcur.lastrowid)
                inserted_ids.append(tx_id)
                existing_dedups.add((tx.channel, dedup_key))
                if tx.order_no:
                    existing_orders.add((tx.channel, tx.order_no))
                rows_new += 1

            # 同步维护旧 bill_statements 表（仅限月度信用卡账单 YYYY-MM，避免每日提醒污染）
            if batch.channel in {"cmb_credit", "icbc_credit"} and re.fullmatch(r"\d{4}-\d{2}", batch.bill_period or ""):
                st_hit = self.conn.execute("SELECT id FROM bill_statements WHERE eml_sha256=?", (file_sha256,)).fetchone()
                if st_hit is None:
                    self.conn.execute(
                        "INSERT INTO bill_statements(bank_code, bill_period, cycle_start, cycle_end, due_date, currency, "
                        "prev_balance_yuan, new_charges_yuan, payments_credits_yuan, statement_total_yuan, parsed_net_yuan, "
                        "reconcile_diff_yuan, tx_count, status, parser_version, email_message_id, email_subject, email_from, "
                        "email_date, eml_sha256, eml_path, error_message, imported_at) "
                        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,'imported',?,?,?,?,?,?,?,'',?)",
                        (
                            batch.channel, batch.bill_period, batch.cycle_start, batch.cycle_end, batch.due_date,
                            batch.currency, batch.prev_balance_yuan, batch.new_charges_yuan, batch.payments_credits_yuan,
                            batch.statement_total_yuan, round_fen(recon.parsed_net_yuan), round_fen(recon.diff_yuan),
                            rows_new, batch.parser_version, em.get("message_id"), em.get("subject") or orig_filename,
                            em.get("sender") or "", em.get("date"), file_sha256, stored_path, now_ts,
                        ),
                    )
                else:
                    self.conn.execute(
                        "UPDATE bill_statements SET status='imported', tx_count=?, parsed_net_yuan=?, reconcile_diff_yuan=?, "
                        "error_message='', imported_at=? WHERE id=?",
                        (rows_new, round_fen(recon.parsed_net_yuan), round_fen(recon.diff_yuan), now_ts, st_hit["id"]),
                    )

            # 触发全渠道方案 A 双向消重与勾稽（同一事务内原子执行）
            recon_out = self.run_full_reconcile()

            cross_cnt = 0
            if inserted_ids:
                ph = ",".join("?" for _ in inserted_ids)
                cross_row = self.conn.execute(
                    f"SELECT COUNT(*) AS n FROM tx_links WHERE kind='dedup_of' AND confidence='high' "
                    f"AND (parent_id IN ({ph}) OR child_id IN ({ph}))",
                    tuple(inserted_ids + inserted_ids),
                ).fetchone()
                cross_cnt = int(cross_row["n"] or 0) if cross_row else 0
            self.conn.execute(
                "UPDATE bill_documents SET rows_new=?, rows_dup=?, rows_cross_deduped=? WHERE id=?",
                (rows_new, rows_dup, cross_cnt, doc_id),
            )
            self.conn.execute(
                "UPDATE imports SET rows_new=?, rows_dup=? WHERE id=?",
                (rows_new, rows_dup + cross_cnt, import_id),
            )
            result = {
                "document_id": doc_id,
                "account_id": account_id,
                "status": "imported",
                "rows_total": len(batch.transactions),
                "rows_new": rows_new,
                "rows_dup": rows_dup,
                "rows_cross_deduped": cross_cnt,
                "pending_count": self.pending_count(),
                "recon_ok": recon_out["ok"],
            }
        self._notify_write()
        return result

    def run_full_reconcile(self) -> dict:
        """全渠道重新勾稽（方案 A 详情优先双向消重 + 还款/互转/退款闭环 + 分账户余额链校验）。"""
        from lifehub.core.billing.reconcile import (
            match_cross_source_dedup_plan_a,
            match_internal_transfers,
            match_refunds_all,
            match_repayments_all,
            verify_account_balance_chains,
        )

        now_ts = datetime.now().isoformat(timespec="seconds")
        with self.transaction():
            # 1. 清理此前由 bill_recon 自动生成的关联与自动排除标记（绝不动 manual_edits）
            self.conn.execute("DELETE FROM tx_links WHERE source='bill_recon'")
            auto_rows = self.conn.execute("SELECT id, flags, raw FROM transactions WHERE flags LIKE '%\"auto_dedup\"%'").fetchall()
            for ar in auto_rows:
                fl = json.loads(ar["flags"] or "{}")
                if fl.get("auto_dedup"):
                    fl.pop("auto_dedup", None)
                    fl.pop("duplicate_of", None)
                    self.conn.execute(
                        "UPDATE transactions SET direction='expense', flags=? WHERE id=?",
                        (json.dumps(fl, ensure_ascii=False), ar["id"]),
                    )

            # 2. 读取当前有效流水快照（排除人工已标记 duplicate 的记录参与再次配对）
            rows = [
                dict(r)
                for r in self.conn.execute(
                    f"SELECT t.id, t.platform, t.account_key, t.content_key, t.tx_time, t.amount, t.balance, "
                    f"t.counterparty, t.item, t.summary, t.pay_method, t.classify_by, t.flags, "
                    f"{EFF_DIRECTION} AS direction, {EFF_CATEGORY} AS eff_category, {EFF_DUP_OF} AS eff_dup "
                    f"FROM transactions t {TX_JOIN} ORDER BY t.tx_time, t.id"
                ).fetchall()
            ]
            active_for_match = [r for r in rows if r.get("eff_dup") is None]
            by_id = {int(r["id"]): r for r in rows}

            # 3. 方案 A 双向跨源消重（微信/支付宝明细优先，银行卡代扣排除统计但保留余额链）
            dedup_props = match_cross_source_dedup_plan_a(active_for_match)
            high_dedup = 0
            med_dedup = 0
            for prop in dedup_props:
                self.conn.execute(
                    "INSERT OR IGNORE INTO tx_links(parent_id, child_id, kind, note, source, confidence) VALUES(?,?,?,?,?,?)",
                    (prop.parent_id, prop.child_id, prop.kind, prop.note, "bill_recon", prop.confidence),
                )
                if prop.exclude_child:
                    high_dedup += 1
                    child = by_id.get(prop.child_id)
                    parent = by_id.get(prop.parent_id)
                    if child is not None:
                        fl = json.loads(child.get("flags") or "{}")
                        fl["duplicate_of"] = prop.parent_id
                        fl["auto_dedup"] = 1
                        fl.pop("pending", None)
                        self.conn.execute(
                            "UPDATE transactions SET direction='excluded', flags=? WHERE id=?",
                            (json.dumps(fl, ensure_ascii=False), prop.child_id),
                        )
                        # 无损继承人工修订：若被消重的银行卡流水之前有人工分类/备注，迁移到微信/支付宝主记录
                        if prop.migrate_manual_from_child and parent is not None and child.get("content_key") and parent.get("content_key"):
                            c_edit = self.conn.execute(
                                "SELECT * FROM manual_edits WHERE content_key=?",
                                (child["content_key"],),
                            ).fetchone()
                            if c_edit is not None and (c_edit["category_user"] or c_edit["note_user"]):
                                p_edit = self.conn.execute(
                                    "SELECT * FROM manual_edits WHERE content_key=?",
                                    (parent["content_key"],),
                                ).fetchone()
                                if p_edit is None:
                                    self.conn.execute(
                                        "INSERT INTO manual_edits(content_key, category_user, note_user, direction_user, confirmed, duplicate_of_key, updated_at) "
                                        "VALUES(?,?,?,?,?,?,?)",
                                        (
                                            parent["content_key"],
                                            c_edit["category_user"],
                                            c_edit["note_user"],
                                            None,
                                            c_edit["confirmed"],
                                            None,
                                            now_ts,
                                        ),
                                    )
                                else:
                                    new_cat = p_edit["category_user"] or c_edit["category_user"]
                                    new_note = p_edit["note_user"] or c_edit["note_user"]
                                    self.conn.execute(
                                        "UPDATE manual_edits SET category_user=?, note_user=?, updated_at=? WHERE content_key=?",
                                        (new_cat, new_note, now_ts, parent["content_key"]),
                                    )
                else:
                    med_dedup += 1

            # 4. 还款、内部互转、退款闭环配对
            repay_props = match_repayments_all(active_for_match)
            for prop in repay_props:
                self.conn.execute(
                    "INSERT OR IGNORE INTO tx_links(parent_id, child_id, kind, note, source, confidence) VALUES(?,?,?,?,?,?)",
                    (prop.parent_id, prop.child_id, prop.kind, prop.note, "bill_recon", prop.confidence),
                )

            transfer_props = match_internal_transfers(active_for_match)
            for prop in transfer_props:
                self.conn.execute(
                    "INSERT OR IGNORE INTO tx_links(parent_id, child_id, kind, note, source, confidence) VALUES(?,?,?,?,?,?)",
                    (prop.parent_id, prop.child_id, prop.kind, prop.note, "bill_recon", prop.confidence),
                )

            refund_props = match_refunds_all(active_for_match)
            for prop in refund_props:
                self.conn.execute(
                    "INSERT OR IGNORE INTO tx_links(parent_id, child_id, kind, note, source, confidence) VALUES(?,?,?,?,?,?)",
                    (prop.parent_id, prop.child_id, prop.kind, prop.note, "bill_recon", prop.confidence),
                )
                child = by_id.get(prop.child_id)
                if child and str(child.get("classify_by") or "").endswith(":unmatched") and prop.inherited_category:
                    inherited = self._ensure_category_locked(prop.inherited_category, "expense")
                    fl = json.loads(child.get("flags") or "{}")
                    fl.pop("pending", None)
                    self.conn.execute(
                        "UPDATE transactions SET category_auto=?, classify_by=?, flags=? WHERE id=?",
                        (inherited, f"refund_of#{prop.parent_id}", json.dumps(fl, ensure_ascii=False), prop.child_id),
                    )

            # 5. 分账户余额链校验 + 汇总 findings
            findings: list[dict[str, str]] = verify_account_balance_chains(rows)
            findings.append(
                {
                    "level": "ok",
                    "code": "cross_dedup",
                    "message": (
                        f"方案 A 全渠道消重完成：自动消重 {high_dedup} 笔，还款闭环 {len(repay_props)} 组，"
                        f"内部互转 {len(transfer_props)} 组，退款配对 {len(refund_props)} 笔"
                    ),
                }
            )
            if med_dedup > 0:
                findings.append(
                    {
                        "level": "warn",
                        "code": "dup_suspect",
                        "message": f"发现 {med_dedup} 组疑似跨源重复消费（中置信度未自动剔除），建议在明细核验确认",
                    }
                )
            needs_pwd = int(
                self.conn.execute("SELECT COUNT(*) AS n FROM bill_documents WHERE status='needs_password'").fetchone()["n"] or 0
            )
            if needs_pwd > 0:
                findings.append(
                    {
                        "level": "warn",
                        "code": "needs_password",
                        "message": f"仍有 {needs_pwd} 份加密账单等待输入密码或上传密码截图解锁",
                    }
                )
            mismatch_docs = int(
                self.conn.execute("SELECT COUNT(*) AS n FROM bill_documents WHERE status='reconcile_mismatch'").fetchone()["n"] or 0
            )
            if mismatch_docs > 0:
                findings.append(
                    {
                        "level": "error",
                        "code": "doc_reconcile_mismatch",
                        "message": f"有 {mismatch_docs} 份账单金额未核平（已拦截未入账），请检查原件后重解析",
                    }
                )
            pend = self.pending_count()
            if pend > 0:
                findings.append(
                    {
                        "level": "warn",
                        "code": "pending_confirm",
                        "message": f"尚有 {pend} 笔交易待人工确认分类",
                    }
                )

            ok_flag = 1 if all(f["level"] != "error" for f in findings) else 0
            cur = self.conn.execute(
                "INSERT INTO recon_runs(ts, ok, summary) VALUES(?,?,?)",
                (
                    now_ts,
                    ok_flag,
                    json.dumps(
                        {
                            "cross_dedup": high_dedup,
                            "suspect_dedup": med_dedup,
                            "repayments": len(repay_props),
                            "transfers": len(transfer_props),
                            "refunds": len(refund_props),
                            "pending": pend,
                        },
                        ensure_ascii=False,
                    ),
                ),
            )
            run_id = int(cur.lastrowid)
            for f in findings:
                self.conn.execute(
                    "INSERT INTO recon_findings(run_id, level, code, message, detail) VALUES(?,?,?,?,?)",
                    (run_id, f["level"], f["code"], f["message"], ""),
                )
            out = {"ts": now_ts, "ok": bool(ok_flag), "findings": findings}
        self._notify_write()
        return out

    # ---- 导入、勾稽、报表（演示动作仅在演示模式暴露）
    def imports_info(self) -> dict:
        last = self.q1("SELECT * FROM recon_runs ORDER BY id DESC LIMIT 1")
        findings = self.q("SELECT level, code, message FROM recon_findings WHERE run_id=? ORDER BY id", (last["id"],)) if last else []
        history = self.q("SELECT id, ts, platform, orig_name, rows_new, rows_dup, status, message FROM imports ORDER BY id DESC")
        return {
            "inbox": list(self.inbox),
            "last_recon": ({**last, "ok": bool(last["ok"]), "findings": findings} if last else None),
            "history": history,
            "files": list(self.files),
        }

    def demo_upload(self, name: str, size: int, platform: str) -> dict:
        item = {"name": name, "size_bytes": size, "platform": platform, "status": "ready"}
        self.inbox.append(item)
        return item

    def demo_run_import(self) -> dict:
        if not self.inbox:
            raise ValueError("inbox 里没有待处理文件")
        n = len(self.inbox)
        rows_new, rows_dup = 36 * n, 2 * n
        self.x("INSERT INTO imports(ts, platform, orig_name, stored_path, sha256, rows_total, rows_new, rows_dup, status, message) "
               "VALUES(?,?,?,?,?,?,?,?,?,?)",
               (f"{date.today()} 12:00:00", "alipay", "示例账单_本期.zip", "(演示，未真正保存)",
                "demo" + "0" * 60, rows_new + rows_dup, rows_new, rows_dup, "ok", f"导入 {rows_new} 笔，跳过 {rows_dup} 行"))
        self.inbox.clear()
        return {"status": "ok", "message": f"已处理 {n} 个文件，新增 {rows_new} 笔（演示）", "rows_new": rows_new, "rows_dup": rows_dup}

    def demo_recon(self, ts: str | None = None) -> dict:
        run_ts = ts or f"{date.today()} 12:05:00"
        with self.transaction() as conn:
            cur = conn.execute("INSERT INTO recon_runs(ts, ok, summary) VALUES(?,?,?)", (run_ts, 1, "{}"))
            rid = int(cur.lastrowid)
            for level, code, msg in (("ok", "balance", "银行期初 + 流水 = 期末，差额 0.00"),
                                     ("warn", "pending", "有 8 笔待确认归类"),
                                     ("warn", "dup_suspect", "有 1 组疑似重复，待复核")):
                conn.execute("INSERT INTO recon_findings(run_id, level, code, message) VALUES(?,?,?,?)", (rid, level, code, msg))
        self._notify_write()
        return self.imports_info()["last_recon"]

    def demo_report(self, kind: str) -> dict:
        label = {"excel": "统一收支报表", "review_pack": "AI复核包"}[kind]
        item = {"name": f"{label}_演示_{date.today():%Y%m%d}.{'xlsx' if kind == 'excel' else 'zip'}",
                "size_bytes": 1024 * (190 if kind == "excel" else 96), "kind": kind, "demo": True}
        self.files.insert(0, item)
        return item


def migrate_ledger_schema(conn: sqlite3.Connection) -> dict:
    """升级旧库表结构：补齐 v2/v3 新增列与索引，并将 transactions 中遗留的人工位一次性迁移至 manual_edits。

    当库已处于最新 LEDGER_SCHEMA_VERSION 且核心表已存在时直接快速返回，避免每次连接全表扫描与写头页。
    """
    cur_ver = int(conn.execute("PRAGMA user_version").fetchone()[0])
    if cur_ver >= LEDGER_SCHEMA_VERSION:
        has_core = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='transactions'"
        ).fetchone()
        if has_core is not None:
            total_edits = conn.execute("SELECT COUNT(*) FROM manual_edits").fetchone()[0]
            return {
                "legacy_manual_count": 0,
                "migrated_count": 0,
                "total_manual_edits": int(total_edits),
            }

    conn.executescript(SCHEMA)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(transactions)").fetchall()}
    if "content_key" not in cols:
        conn.execute("ALTER TABLE transactions ADD COLUMN content_key TEXT")
    if "statement_id" not in cols:
        conn.execute("ALTER TABLE transactions ADD COLUMN statement_id INTEGER")
    if "document_id" not in cols:
        conn.execute("ALTER TABLE transactions ADD COLUMN document_id INTEGER")
    if "account_key" not in cols:
        conn.execute("ALTER TABLE transactions ADD COLUMN account_key TEXT DEFAULT ''")
    if "posted_date" not in cols:
        conn.execute("ALTER TABLE transactions ADD COLUMN posted_date TEXT")
    link_cols = {r[1] for r in conn.execute("PRAGMA table_info(tx_links)").fetchall()}
    if "confidence" not in link_cols:
        conn.execute("ALTER TABLE tx_links ADD COLUMN confidence TEXT NOT NULL DEFAULT 'high'")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_tx_statement_id ON transactions(statement_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_tx_document_id ON transactions(document_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_tx_account_key ON transactions(account_key)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_tx_order_no ON transactions(order_no)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_tx_source ON transactions(source)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_bill_docs_channel_status ON bill_documents(channel, status)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_tx_links_parent_kind ON tx_links(parent_id, kind)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_tx_links_child_kind ON tx_links(child_id, kind)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_trip_items_trip_id ON trip_items(trip_id)")

    # v3 -> v4 迁移：将历史 bill_statements 无损回填进统一 bill_documents，并关联 transactions.document_id
    legacy_stmts = conn.execute("SELECT * FROM bill_statements ORDER BY id").fetchall()
    for st in legacy_stmts:
        hit = conn.execute("SELECT id FROM bill_documents WHERE file_sha256=?", (st["eml_sha256"],)).fetchone()
        if hit is None:
            cur = conn.execute(
                "INSERT INTO bill_documents(source_type, channel, account_key, orig_filename, file_format, file_sha256, "
                "stored_path, is_encrypted, unlock_method, status, bill_period, cycle_start, cycle_end, due_date, "
                "date_from, date_to, currency, prev_balance_yuan, new_charges_yuan, payments_credits_yuan, "
                "statement_total_yuan, parsed_net_yuan, reconcile_diff_yuan, rows_total, rows_new, parser_version, "
                "email_message_id, email_subject, email_from, email_date, error_message, imported_at) "
                "VALUES('mail_imap',?,?,?,?,?,?,0,'none',?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    st["bank_code"],
                    st["bank_code"],
                    f"{st['bank_code']}_{st['bill_period']}.eml",
                    "eml",
                    st["eml_sha256"],
                    st["eml_path"],
                    st["status"],
                    st["bill_period"],
                    st["cycle_start"],
                    st["cycle_end"],
                    st["due_date"],
                    st["cycle_start"],
                    st["cycle_end"],
                    st["currency"] or "CNY",
                    st["prev_balance_yuan"],
                    st["new_charges_yuan"],
                    st["payments_credits_yuan"],
                    st["statement_total_yuan"],
                    st["parsed_net_yuan"],
                    st["reconcile_diff_yuan"],
                    int(st["tx_count"] or 0),
                    int(st["tx_count"] or 0),
                    st["parser_version"],
                    st["email_message_id"],
                    st["email_subject"] or "",
                    st["email_from"] or "",
                    st["email_date"],
                    st["error_message"] or "",
                    st["imported_at"],
                ),
            )
            doc_id = int(cur.lastrowid)
        else:
            doc_id = int(hit["id"])
        conn.execute("UPDATE transactions SET document_id=? WHERE statement_id=? AND document_id IS NULL", (doc_id, st["id"]))

    all_rows = conn.execute(
        "SELECT id, platform, tx_time, amount, counterparty, item, content_key, "
        "category_user, note_user, direction_user, confirmed, flags "
        "FROM transactions ORDER BY tx_time, id"
    ).fetchall()
    seen: dict[tuple[str, str, float, str, str], int] = {}
    id_to_ckey: dict[int, str] = {}
    used_keys: set[str] = {str(r["content_key"]) for r in all_rows if r["content_key"]}
    for r in all_rows:
        ckey = r["content_key"]
        if not ckey:
            base = content_base_tuple(r["platform"], r["tx_time"], float(r["amount"]), r["counterparty"], r["item"])
            seq = seen.get(base, 0) + 1
            cand = make_content_key(base[0], base[1], base[2], base[3], base[4], seq)
            while cand in used_keys:
                seq += 1
                cand = make_content_key(base[0], base[1], base[2], base[3], base[4], seq)
            seen[base] = seq
            used_keys.add(cand)
            ckey = cand
            conn.execute("UPDATE transactions SET content_key=? WHERE id=?", (ckey, r["id"]))
        id_to_ckey[int(r["id"])] = str(ckey)

    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_tx_content_key "
        "ON transactions(content_key) WHERE content_key IS NOT NULL"
    )

    existing_keys = {r[0] for r in conn.execute("SELECT content_key FROM manual_edits").fetchall()}
    legacy_manual_count = 0
    migrated_count = 0
    now_ts = datetime.now().isoformat(timespec="seconds")
    for r in all_rows:
        flags = json.loads(r["flags"] or "{}")
        dup_id = flags.get("duplicate_of")
        has_manual = (
            r["category_user"] is not None
            or r["note_user"] is not None
            or r["direction_user"] is not None
            or dup_id is not None
            or int(r["confirmed"] or 0) == 1
        )
        if not has_manual:
            continue
        legacy_manual_count += 1
        ckey = id_to_ckey[int(r["id"])]
        if ckey in existing_keys:
            continue
        dup_key = id_to_ckey.get(int(dup_id)) if dup_id is not None else None
        dir_user = "excluded" if dup_key is not None else r["direction_user"]
        if dup_id is not None and dup_key is None and dir_user == "excluded":
            dir_user = None
        conf_val = 1 if int(r["confirmed"] or 0) == 1 else None
        conn.execute(
            "INSERT INTO manual_edits(content_key, category_user, note_user, direction_user, confirmed, duplicate_of_key, updated_at) "
            "VALUES(?,?,?,?,?,?,?)",
            (ckey, r["category_user"], r["note_user"], dir_user, conf_val, dup_key, now_ts),
        )
        existing_keys.add(ckey)
        migrated_count += 1

    conn.execute(f"PRAGMA user_version = {LEDGER_SCHEMA_VERSION}")
    conn.commit()
    total_edits = conn.execute("SELECT COUNT(*) FROM manual_edits").fetchone()[0]
    return {
        "legacy_manual_count": legacy_manual_count,
        "migrated_count": migrated_count,
        "total_manual_edits": int(total_edits),
    }


def connect(db_path=None, *, on_write: Callable[[], None] | None = None) -> Ledger:
    conn = open_sqlite(db_path, check_same_thread=False)
    migrate_ledger_schema(conn)
    return Ledger(conn, on_write=on_write)


def __getattr__(name: str):
    """兼容旧导入路径（避免与 ledger_demo / api.ledger_manager 循环依赖）。"""
    if name in {"DEMO_END", "DEMO_START", "build_demo_panorama", "demo_panorama_day", "seed_demo"}:
        from lifehub import ledger_demo

        return getattr(ledger_demo, name)
    if name == "LedgerManager":
        from lifehub.api.ledger_manager import LedgerManager

        return LedgerManager
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
