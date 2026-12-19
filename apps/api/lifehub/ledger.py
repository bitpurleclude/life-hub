# -*- coding: utf-8 -*-
"""记账数据访问：表结构与「消费核算」兼容，新增 content_key 与独立人工修订表 manual_edits。

金额带符号：支出为负、收入为正。
演示数据生成位于 ledger_demo.py，真实模式热重载管理器位于 api/ledger_manager.py。
"""
from __future__ import annotations

import json
import logging
import sqlite3
import threading
from datetime import date, datetime

from lifehub.core.classify import classify_transaction, content_base_tuple, make_content_key
from lifehub.core.finance import align_monthly_flow, round_fen
from lifehub.infra.db import open_sqlite

logger = logging.getLogger(__name__)
LEDGER_SCHEMA_VERSION = 3

SCHEMA = """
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
  UNIQUE(parent_id, child_id, kind)
);
CREATE INDEX IF NOT EXISTS idx_tx_plat_time ON transactions(platform, tx_time);
CREATE INDEX IF NOT EXISTS idx_tx_direction ON transactions(direction);
CREATE INDEX IF NOT EXISTS idx_bill_stmt_bank_period ON bill_statements(bank_code, bill_period);
"""

PLATFORM_LABELS = {
    "bank": "银行卡",
    "cmb_credit": "招行信用卡",
    "icbc_credit": "工行信用卡",
    "alipay": "支付宝",
    "jd": "京东",
    "meituan": "美团",
    "wechat": "微信支付",
    "other": "其他渠道",
}
SCOPE_LABELS = {"any": "全部文本", "counterparty": "对方", "item": "商品", "summary": "摘要", "pay": "支付方式"}
LINK_LABELS = {"repay_of": "对应还款", "refund_of": "退款配对", "dedup_of": "跨源重复", "split_of": "分期摊入",
               "detail_of": "消费明细", "residue_of": "无明细残余"}

# 查询时将独立人工修订表 manual_edits 叠加在 transactions 之上，并把 duplicate_of_key 实时解析为当前行号
TX_JOIN = (
    "LEFT JOIN manual_edits m ON m.content_key = t.content_key "
    "LEFT JOIN transactions dup ON dup.content_key = m.duplicate_of_key"
)
EFF_DUP_OF = (
    "CASE WHEN m.duplicate_of_key IS NOT NULL THEN dup.id "
    "ELSE json_extract(t.flags,'$.duplicate_of') END"
)
EFF_DIRECTION = (
    "CASE WHEN m.duplicate_of_key IS NOT NULL AND dup.id IS NOT NULL THEN 'excluded' "
    "WHEN m.direction_user IS NOT NULL THEN m.direction_user "
    "WHEN t.direction_user IS NOT NULL THEN t.direction_user "
    "ELSE t.direction END"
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
    f"{EFF_CONFIRMED} AS eff_confirmed, {EFF_DUP_OF} AS eff_duplicate_of, {EFF_STATUS} AS eff_status"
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


class Ledger:
    """对 SQLite 的一层薄封装。所有访问都过同一把锁（接口跑在线程池里）。"""

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self.lock = threading.RLock()
        self.inbox: list[dict] = []
        self.files: list[dict] = []

    def q(self, sql: str, params: tuple = ()) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.conn.execute(sql, params).fetchall()]

    def q1(self, sql: str, params: tuple = ()) -> dict | None:
        rows = self.q(sql, params)
        return rows[0] if rows else None

    def x(self, sql: str, params: tuple = ()) -> int:
        with self.lock:
            cur = self.conn.execute(sql, params)
            self.conn.commit()
            return cur.lastrowid

    def to_api(self, row: dict) -> dict:
        dup_of = row.get("eff_duplicate_of")
        if dup_of is None:
            flags = json.loads(row.get("flags") or "{}")
            dup_of = flags.get("duplicate_of")
        if dup_of is not None:
            dup_of = int(dup_of)
        return {
            "id": row["id"],
            "platform": row["platform"],
            "platform_label": PLATFORM_LABELS.get(row["platform"], row["platform"]),
            "tx_time": row["tx_time"],
            "date": row["tx_time"][:10],
            "time": row["tx_time"][11:16],
            "amount_yuan": row["amount"],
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

    def totals(self, where: str = "", params: tuple = ()) -> dict:
        return self.q1(
            f"SELECT COALESCE(SUM(CASE WHEN {EFF_DIRECTION}='expense' THEN -t.amount END),0) AS spend, "
            f"COALESCE(SUM(CASE WHEN {EFF_DIRECTION}='income' THEN t.amount END),0) AS income, "
            f"COALESCE(SUM(CASE WHEN {EFF_DIRECTION}='transfer' AND t.amount<0 THEN -t.amount END),0) AS transfer_out, "
            f"COALESCE(SUM(CASE WHEN {EFF_DIRECTION}='transfer' AND t.amount>0 THEN t.amount END),0) AS transfer_in "
            f"FROM transactions t {TX_JOIN} {where}", params)

    def flow(self, by: str, where: str = "", params: tuple = ()) -> list[dict]:
        key = "substr(t.tx_time,1,7)" if by == "month" else "substr(t.tx_time,1,10)"
        return self.q(
            f"SELECT {key} AS k, "
            f"COALESCE(SUM(CASE WHEN {EFF_DIRECTION}='income' THEN t.amount END),0) AS income, "
            f"COALESCE(SUM(CASE WHEN {EFF_DIRECTION}='expense' THEN -t.amount END),0) AS expense, COUNT(*) AS n "
            f"FROM transactions t {TX_JOIN} WHERE {EFF_DIRECTION} IN ('expense','income') {where} GROUP BY k ORDER BY k", params)

    def by(self, col: str, where: str = "", params: tuple = ()) -> list[dict]:
        target = EFF_CATEGORY if col == "category" else f"t.{col}"
        return self.q(f"SELECT {target} AS k, COUNT(*) AS n, SUM(-t.amount) AS amt FROM transactions t {TX_JOIN} "
                      f"WHERE {EFF_DIRECTION}='expense' {where} GROUP BY k ORDER BY amt DESC", params)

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
    ) -> list[dict]:
        """按发薪周期对齐迟发工资/社保补贴归属月（委托 core.finance.align_monthly_flow）。"""
        rows = self.q(
            f"SELECT substr(t.tx_time,1,7) AS k, "
            f"COALESCE(SUM(CASE WHEN {EFF_DIRECTION}='income' THEN t.amount END),0) AS income, "
            f"COALESCE(SUM(CASE WHEN {EFF_DIRECTION}='expense' THEN -t.amount END),0) AS expense, "
            f"MAX(CAST(substr(t.tx_time,9,2) AS INTEGER)) AS max_day, COUNT(*) AS n "
            f"FROM transactions t {TX_JOIN} WHERE {EFF_DIRECTION} IN ('expense','income') GROUP BY k ORDER BY k"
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
                     status: str | None, q: str | None, date: str | None, page: int, page_size: int) -> dict:
        where, params = ["1=1"], []
        if month:
            where.append("t.tx_time LIKE ?"); params.append(f"{month}-%")
        if date:
            where.append("t.tx_time LIKE ?"); params.append(f"{date}%")
        if platform:
            where.append("t.platform=?"); params.append(platform)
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

    def panorama(self) -> dict:
        """按 年 → 月 → 日 三层聚合收支（累加保留原始浮点数，输出边界统一舍入一次）。"""
        rows = self.q(
            f"SELECT CAST(substr(t.tx_time,1,4) AS INTEGER) AS y, "
            f"CAST(substr(t.tx_time,6,2) AS INTEGER) AS m, "
            f"CAST(substr(t.tx_time,9,2) AS INTEGER) AS d, "
            f"COUNT(*) AS tx_count, "
            f"COALESCE(SUM(CASE WHEN {EFF_DIRECTION}='expense' THEN -t.amount END), 0) AS expense, "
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
        with self.lock:
            row = self.conn.execute("SELECT * FROM transactions WHERE id=?", (tx_id,)).fetchone()
            if row is None:
                return None
            ckey = self._ensure_tx_content_key_locked(row)
            existing_edit = self.conn.execute("SELECT * FROM manual_edits WHERE content_key=?", (ckey,)).fetchone()
            flags = json.loads(row["flags"] or "{}")

            cat_user = existing_edit["category_user"] if existing_edit else row["category_user"]
            note_user = existing_edit["note_user"] if existing_edit else row["note_user"]
            dir_user = existing_edit["direction_user"] if existing_edit else row["direction_user"]
            conf_val = existing_edit["confirmed"] if existing_edit else (row["confirmed"] if row["confirmed"] else None)
            dup_key = existing_edit["duplicate_of_key"] if existing_edit else None

            if category is not None:
                if not self.conn.execute("SELECT 1 FROM categories WHERE name=?", (category,)).fetchone():
                    raise ValueError(f"类目 {category} 不存在")
                cat_user = category
            if note is not None:
                note_user = note
            if confirmed is not None:
                conf_val = 1 if confirmed else 0
                if conf_val:
                    flags.pop("pending", None)
            if duplicate_of is not None:
                if int(duplicate_of) == int(tx_id):
                    raise ValueError("不能将交易标记为自身的重复")
                target_row = self.conn.execute("SELECT * FROM transactions WHERE id=?", (duplicate_of,)).fetchone()
                if target_row is None:
                    raise ValueError(f"交易 #{duplicate_of} 不存在")
                dup_key = self._ensure_tx_content_key_locked(target_row)
                dir_user = "excluded"
                flags.pop("duplicate_of", None)
            if clear_dup:
                dup_key = None
                dir_user = None
                flags.pop("duplicate_of", None)

            now_ts = datetime.now().isoformat(timespec="seconds")
            self.conn.execute(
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
            self.conn.execute(
                "UPDATE transactions SET direction_user=NULL, category_user=NULL, note_user=NULL, "
                "confirmed=0, flags=?, search_text=? WHERE id=?",
                (json.dumps(flags, ensure_ascii=False), search_text, tx_id),
            )
            self.conn.commit()
            return self.get(tx_id)

    def reclassify_auto(self) -> int:
        """按当前启用规则重算未人工改类目、未人工确认交易的自动分类，不动人工修订。"""
        with self.lock:
            active_rules = [dict(r) for r in self.conn.execute(
                "SELECT * FROM rules WHERE enabled=1 ORDER BY priority, id"
            ).fetchall()]
            rows = self.conn.execute(
                f"SELECT t.id, t.platform, t.tx_time, t.amount, t.summary, t.counterparty, t.item, t.pay_method, "
                f"t.category_auto, t.classify_by, t.raw, "
                f"{EFF_CATEGORY_USER} AS eff_cat_user, {EFF_CONFIRMED} AS eff_conf "
                f"FROM transactions t {TX_JOIN}"
            ).fetchall()
            changed = 0
            for r in rows:
                if r["eff_cat_user"] is not None or int(r["eff_conf"] or 0) == 1:
                    continue
                try:
                    raw = json.loads(r["raw"] or "{}")
                    if not isinstance(raw, dict):
                        raw = {}
                except Exception:
                    raw = {}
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
                    self.conn.execute(
                        "UPDATE transactions SET category_auto=?, classify_by=?, raw=?, search_text=? WHERE id=?",
                        (new_cat, new_by, json.dumps(raw, ensure_ascii=False), search_text, r["id"]),
                    )
                    if new_cat != r["category_auto"]:
                        changed += 1
            self.conn.commit()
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
        with self.lock:
            if not self.conn.execute("SELECT 1 FROM categories WHERE name=?", (category,)).fetchone():
                raise ValueError(f"类目 {category} 不存在")
            cur = self.conn.execute(
                "INSERT INTO rules(platform, scope, pattern, category, note, amount, date, priority) VALUES(?,?,?,?,?,?,?,?)",
                (platform, scope, pattern.strip(), category, note, amount, date, priority),
            )
            rid = cur.lastrowid
            self.conn.commit()
            self.reclassify_auto()
            return dict(self.conn.execute("SELECT * FROM rules WHERE id=?", (rid,)).fetchone())

    def set_rule(self, rule_id: int, *, enabled: bool | None = None) -> dict | None:
        with self.lock:
            row = self.conn.execute("SELECT * FROM rules WHERE id=?", (rule_id,)).fetchone()
            if row is None:
                return None
            if enabled is None:
                return dict(row)
            self.conn.execute("UPDATE rules SET enabled=? WHERE id=?", (1 if enabled else 0, rule_id))
            self.conn.commit()
            self.reclassify_auto()
            return dict(self.conn.execute("SELECT * FROM rules WHERE id=?", (rule_id,)).fetchone())

    def delete_rule(self, rule_id: int) -> bool:
        with self.lock:
            row = self.conn.execute("SELECT builtin FROM rules WHERE id=?", (rule_id,)).fetchone()
            if row is None or row["builtin"]:
                return False
            self.conn.execute("DELETE FROM rules WHERE id=?", (rule_id,))
            self.conn.commit()
            self.reclassify_auto()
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
        with self.lock:
            self.conn.execute(
                "INSERT INTO mail_sync_state(mailbox_key, uidvalidity, last_uid, last_sync_at, last_status, last_error) "
                "VALUES(?,?,?,?,?,?) "
                "ON CONFLICT(mailbox_key) DO UPDATE SET "
                "uidvalidity=excluded.uidvalidity, last_uid=excluded.last_uid, "
                "last_sync_at=excluded.last_sync_at, last_status=excluded.last_status, last_error=excluded.last_error",
                (mailbox_key, uidvalidity, int(last_uid), last_sync_at, last_status, last_error or ""),
            )
            self.conn.commit()
            return dict(self.conn.execute("SELECT * FROM mail_sync_state WHERE mailbox_key=?", (mailbox_key,)).fetchone())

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
        with self.lock:
            target_id = existing_statement_id
            if target_id is None:
                hit = self.conn.execute("SELECT id FROM bill_statements WHERE eml_sha256=?", (eml_sha256,)).fetchone()
                if hit is not None:
                    target_id = int(hit["id"])
            if target_id is not None:
                self.conn.execute(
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
                cur = self.conn.execute(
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
            self.conn.commit()
            return dict(self.conn.execute("SELECT * FROM bill_statements WHERE id=?", (sid,)).fetchone())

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
        from lifehub.core.statements.reconcile import (
            match_cross_source_duplicates,
            match_refunds,
            match_repayments,
        )

        now_ts = datetime.now().isoformat(timespec="seconds")
        ai_suggestions = ai_suggestions or {}
        bank_label = PLATFORM_LABELS.get(stmt.bank_code, stmt.bank_code)

        with self.lock:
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

                if tx.tx_kind in {"repayment", "deposit"}:
                    cat_auto = self._ensure_category_locked("信用卡还款", "transfer")
                    classify_by = f"statement:{tx.tx_kind}"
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

            self.conn.commit()
            return {
                "statement_id": statement_id,
                "status": "imported",
                "rows_inserted": len(inserted_rows),
                "rows_deduped": rows_deduped,
                "links_created": links_created,
                "pending_count": pending_count,
            }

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
        rid = self.x("INSERT INTO recon_runs(ts, ok, summary) VALUES(?,?,?)", (run_ts, 1, "{}"))
        for level, code, msg in (("ok", "balance", "银行期初 + 流水 = 期末，差额 0.00"),
                                 ("warn", "pending", "有 8 笔待确认归类"),
                                 ("warn", "dup_suspect", "有 1 组疑似重复，待复核")):
            self.x("INSERT INTO recon_findings(run_id, level, code, message) VALUES(?,?,?,?)", (rid, level, code, msg))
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
    if "account_key" not in cols:
        conn.execute("ALTER TABLE transactions ADD COLUMN account_key TEXT DEFAULT ''")
    if "posted_date" not in cols:
        conn.execute("ALTER TABLE transactions ADD COLUMN posted_date TEXT")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_tx_statement_id ON transactions(statement_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_tx_source ON transactions(source)")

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


def connect(db_path=None) -> Ledger:
    conn = open_sqlite(db_path, check_same_thread=False)
    migrate_ledger_schema(conn)
    return Ledger(conn)


def __getattr__(name: str):
    """兼容旧导入路径（避免与 ledger_demo / api.ledger_manager 循环依赖）。"""
    if name in {"DEMO_END", "DEMO_START", "build_demo_panorama", "demo_panorama_day", "seed_demo"}:
        from lifehub import ledger_demo

        return getattr(ledger_demo, name)
    if name == "LedgerManager":
        from lifehub.api.ledger_manager import LedgerManager

        return LedgerManager
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
