# -*- coding: utf-8 -*-
"""通用收支归档导入器：从 统一收支报表_*.xlsx 与 AI复核包_*.zip 构建本地 SQLite ledger.db。

纯标准库实现（zipfile + xml + csv + json + sqlite3），不含任何硬编码个人数据。
人工修订独立保存在 manual_edits 表（主键为 content_key），重导时只重建基础流水，
不改坏、不复制人工修订，并在出现未认领修订或余额未核平时明确告警。
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
import sqlite3
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime
from pathlib import Path

from lifehub.core.classify import (
    assign_content_keys,
    classify_transaction,
    content_base_tuple,
    make_content_key,
    parse_content_key,
)
from lifehub.infra.db import open_sqlite
from lifehub.ledger import LEDGER_SCHEMA_VERSION, SCHEMA

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
NS_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
NS = {"m": NS_MAIN}
BANK_KEYWORDS = ("银行", "农行", "农商", "农信", "工行", "建行", "招行", "中行", "交行", "邮储", "储蓄卡", "信用卡", "bank")
REQUIRED_DETAIL_SHEETS = ("支出明细", "收入明细", "划转与还款")


def _col_index(cell_ref: str) -> int:
    letters = "".join(ch for ch in cell_ref if ch.isalpha())
    idx = 0
    for ch in letters:
        idx = idx * 26 + (ord(ch.upper()) - ord("A") + 1)
    return max(0, idx - 1)


def _read_xlsx_sheets(xlsx_path: Path) -> dict[str, list[list[str]]]:
    sheets: dict[str, list[list[str]]] = {}
    with zipfile.ZipFile(xlsx_path) as zf:
        names = set(zf.namelist())
        if "xl/workbook.xml" not in names or "xl/_rels/workbook.xml.rels" not in names:
            raise ValueError(f"{xlsx_path.name} 不是有效的 Excel 工作簿（缺少 workbook.xml）")
        sst: list[str] = []
        if "xl/sharedStrings.xml" in names:
            root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in root.findall("m:si", NS):
                sst.append("".join(t.text or "" for t in si.iter(f"{{{NS_MAIN}}}t")))
        wb = ET.fromstring(zf.read("xl/workbook.xml"))
        rels = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
        rel_map = {el.attrib["Id"]: el.attrib["Target"].lstrip("/") for el in rels}
        for sh in wb.findall(".//m:sheet", NS):
            name = sh.attrib["name"]
            rid = sh.attrib["{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"]
            target = rel_map[rid]
            if not target.startswith("xl/"):
                target = "xl/" + target
            sroot = ET.fromstring(zf.read(target))
            rows_out: list[list[str]] = []
            for r in sroot.findall(".//m:sheetData/m:row", NS):
                cells: dict[int, str] = {}
                max_col = -1
                for c in r.findall("m:c", NS):
                    col = _col_index(c.attrib.get("r", "A1"))
                    max_col = max(max_col, col)
                    t = c.attrib.get("t")
                    v = c.find("m:v", NS)
                    is_el = c.find("m:is", NS)
                    if t == "inlineStr" and is_el is not None:
                        val = "".join(x.text or "" for x in is_el.iter(f"{{{NS_MAIN}}}t"))
                    elif v is None or v.text is None:
                        val = ""
                    elif t == "s":
                        val = sst[int(v.text)]
                    else:
                        val = v.text
                    cells[col] = val.strip()
                if max_col >= 0:
                    rows_out.append([cells.get(i, "") for i in range(max_col + 1)])
            sheets[name] = rows_out
    if not any(name in sheets for name in REQUIRED_DETAIL_SHEETS):
        raise ValueError(f"{xlsx_path.name} 缺少收支明细工作表（至少需要 {'/'.join(REQUIRED_DETAIL_SHEETS)} 之一）")
    return sheets


def validate_archive_xlsx(xlsx_path: Path) -> dict[str, list[list[str]]]:
    """校验归档 Excel 是否可解析且包含明细工作表。"""
    return _read_xlsx_sheets(xlsx_path)


def _normalize_platform(source_label: str) -> str:
    s = (source_label or "").strip().lower()
    if "支付宝" in s or "alipay" in s:
        return "alipay"
    if "微信" in s or "wechat" in s:
        return "wechat"
    if "京东" in s or "jd" in s:
        return "jd"
    if "美团" in s or "meituan" in s:
        return "meituan"
    if any(k in s for k in BANK_KEYWORDS):
        return "bank"
    return "other"


def _parse_float(raw: str) -> float | None:
    if not raw:
        return None
    try:
        return round(float(raw.replace(",", "")), 2)
    except ValueError:
        return None


def _read_existing_state(db_path: Path) -> dict:
    """在重导新报表前，从现有 ledger.db 只读提取：
    - manual_edits（含旧版 transactions 上尚未迁移的人工位）
    - custom_rules（用户手工新增规则）
    - rule_enabled_map（规则启停状态）
    - prev_imports（历史导入记录）
    - preserved_txs（source != 'archive_xlsx' 的银行自动同步等非归档流水）
    - bill_statements / mail_sync_state / mail_sync_runs / preserved_links
    """
    state: dict = {
        "manual_map": {},
        "custom_rules": [],
        "rule_enabled_map": {},
        "prev_imports": [],
        "preserved_txs": [],
        "bill_statements": [],
        "bill_documents": [],
        "accounts": [],
        "account_secrets": [],
        "mail_sync_state": [],
        "mail_sync_runs": [],
        "preserved_links": [],
    }
    manual_map = state["manual_map"]
    custom_rules = state["custom_rules"]
    rule_enabled_map = state["rule_enabled_map"]
    prev_imports = state["prev_imports"]

    if not db_path.is_file():
        return state

    old = open_sqlite(db_path, check_same_thread=False)
    try:
        tables = {r[0] for r in old.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}

        if "manual_edits" in tables:
            for r in old.execute("SELECT * FROM manual_edits").fetchall():
                manual_map[str(r["content_key"])] = {
                    "content_key": str(r["content_key"]),
                    "category_user": r["category_user"],
                    "note_user": r["note_user"],
                    "direction_user": r["direction_user"],
                    "confirmed": r["confirmed"],
                    "duplicate_of_key": r["duplicate_of_key"],
                    "updated_at": r["updated_at"],
                }

        id_to_ckey: dict[int, str] = {}
        preserved_ids: set[int] = set()
        # 兼容尚未迁移到 manual_edits 的旧库：一次性从 transactions 提取遗留人工位，并保留非归档流水
        if "transactions" in tables:
            cols = {r[1] for r in old.execute("PRAGMA table_info(transactions)").fetchall()}
            has_ckey = "content_key" in cols
            select_ckey = "content_key" if has_ckey else "NULL AS content_key"
            rows = old.execute(
                f"SELECT *, {select_ckey} FROM transactions ORDER BY tx_time, id"
                if not has_ckey
                else "SELECT * FROM transactions ORDER BY tx_time, id"
            ).fetchall()
            seen: dict[tuple[str, str, float, str, str], int] = {}
            used_keys: set[str] = {str(r["content_key"]) for r in rows if r["content_key"]}
            for r in rows:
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
                id_to_ckey[int(r["id"])] = str(ckey)

            now_ts = datetime.now().isoformat(timespec="seconds")
            for r in rows:
                rdict = dict(r)
                rdict["content_key"] = id_to_ckey[int(r["id"])]
                src = str(rdict.get("source") or "archive_xlsx")
                if src not in {"archive_xlsx", "import"}:
                    preserved_ids.add(int(r["id"]))
                    flags_p = json.loads(r["flags"] or "{}")
                    dup_id_p = flags_p.get("duplicate_of")
                    rdict["_auto_dup_ckey"] = id_to_ckey.get(int(dup_id_p)) if dup_id_p is not None else None
                    state["preserved_txs"].append(rdict)
                    # 非归档流水的 manual_edits 已直接存于 manual_edits 表，避免把自动去重 flags.duplicate_of 误当遗留人工修订
                    continue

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
                ckey = id_to_ckey[int(r["id"])]
                if ckey in manual_map:
                    continue
                dup_key = id_to_ckey.get(int(dup_id)) if dup_id is not None else None
                manual_map[ckey] = {
                    "content_key": ckey,
                    "category_user": r["category_user"],
                    "note_user": r["note_user"],
                    "direction_user": "excluded" if dup_key is not None else r["direction_user"],
                    "confirmed": 1 if int(r["confirmed"] or 0) == 1 else None,
                    "duplicate_of_key": dup_key,
                    "updated_at": now_ts,
                }

        if "rules" in tables:
            for r in old.execute("SELECT * FROM rules ORDER BY id").fetchall():
                rkey = (r["platform"], r["scope"], r["pattern"], r["category"])
                rule_enabled_map[rkey] = int(r["enabled"])
                if not r["builtin"]:
                    custom_rules.append(dict(r))

        if "imports" in tables:
            for r in old.execute("SELECT * FROM imports ORDER BY id").fetchall():
                prev_imports.append(dict(r))

        if "bill_statements" in tables:
            for r in old.execute("SELECT * FROM bill_statements ORDER BY id").fetchall():
                state["bill_statements"].append(dict(r))

        if "bill_documents" in tables:
            for r in old.execute("SELECT * FROM bill_documents ORDER BY id").fetchall():
                state["bill_documents"].append(dict(r))

        if "accounts" in tables:
            for r in old.execute("SELECT * FROM accounts ORDER BY id").fetchall():
                state["accounts"].append(dict(r))

        if "account_secrets" in tables:
            for r in old.execute("SELECT * FROM account_secrets ORDER BY id").fetchall():
                state["account_secrets"].append(dict(r))

        if "mail_sync_state" in tables:
            for r in old.execute("SELECT * FROM mail_sync_state ORDER BY mailbox_key").fetchall():
                state["mail_sync_state"].append(dict(r))

        if "mail_sync_runs" in tables:
            for r in old.execute("SELECT * FROM mail_sync_runs ORDER BY id").fetchall():
                state["mail_sync_runs"].append(dict(r))

        if "tx_links" in tables:
            for r in old.execute("SELECT * FROM tx_links ORDER BY id").fetchall():
                pid, cid = int(r["parent_id"]), int(r["child_id"])
                is_manual_link = (r["source"] == "manual" or r["kind"] == "aa_offset")
                if is_manual_link or pid in preserved_ids or cid in preserved_ids:
                    p_ckey = id_to_ckey.get(pid)
                    c_ckey = id_to_ckey.get(cid)
                    if p_ckey and c_ckey:
                        state["preserved_links"].append({
                            "parent_ckey": p_ckey,
                            "child_ckey": c_ckey,
                            "kind": r["kind"],
                            "note": r["note"] or "",
                            "source": r["source"] or ("manual" if is_manual_link else "statement_sync"),
                        })
    finally:
        old.close()

    return state


def _has_effective_manual(edit: dict) -> bool:
    return (
        edit.get("category_user") is not None
        or edit.get("note_user") is not None
        or edit.get("direction_user") is not None
        or edit.get("duplicate_of_key") is not None
        or edit.get("confirmed") is not None
    )


def import_from_archive(db_path: Path, xlsx_path: Path, review_zip_path: Path | None = None) -> dict:
    """将统一收支报表 xlsx 与可选 AI 复核包 zip 导入到目标 SQLite 数据库。

    - 失败时清理临时文件，保留旧库不受影响；
    - 人工修订独立存于 manual_edits（按 content_key 1 对 1 绑定），不复制、不漂移行号；
    - 统计未认领的修订与无法解析的重复目标，写入勾稽 warn 并返回；
    - 真实核算“银行期初 + 流水 = 期末”，差额超过 0.01 元记 error 并标本次勾稽不通过。
    """
    db_path.parent.mkdir(parents=True, exist_ok=True)
    # 先校验并读取归档，失败直接抛错，不碰旧库也不建临时文件
    sheets = _read_xlsx_sheets(xlsx_path)

    prev_state = _read_existing_state(db_path)
    prev_manual_map = prev_state["manual_map"]
    prev_custom_rules = prev_state["custom_rules"]
    prev_rule_enabled = prev_state["rule_enabled_map"]
    prev_imports = prev_state["prev_imports"]
    preserved_txs = prev_state["preserved_txs"]
    preserved_statements = prev_state["bill_statements"]
    preserved_documents = prev_state["bill_documents"]
    preserved_accounts = prev_state["accounts"]
    preserved_secrets = prev_state["account_secrets"]
    preserved_sync_state = prev_state["mail_sync_state"]
    preserved_sync_runs = prev_state["mail_sync_runs"]
    preserved_links = prev_state["preserved_links"]

    tmp_path = db_path.with_suffix(db_path.suffix + ".tmp")
    for suffix in ("", "-wal", "-shm"):
        p = Path(f"{tmp_path}{suffix}")
        if p.exists():
            try:
                p.unlink()
            except OSError:
                pass

    conn = open_sqlite(tmp_path, check_same_thread=False)
    try:
        conn.executescript(SCHEMA)

        # 1. 导入类目与规则（优先从复核包 rules.json，并合并保留已有手工规则与启停状态）
        known_categories: set[str] = set()
        seen_rules: set[tuple] = set()
        rules_count = 0
        review_rows: list[dict] = []
        manifest: dict = {}

        if review_zip_path and review_zip_path.is_file():
            with zipfile.ZipFile(review_zip_path) as zf:
                if "rules.json" in zf.namelist():
                    rj = json.loads(zf.read("rules.json").decode("utf-8"))
                    for idx, cat in enumerate(rj.get("categories", [])):
                        name = (cat.get("name") or "").strip()
                        if not name or name in known_categories:
                            continue
                        known_categories.add(name)
                        conn.execute(
                            "INSERT INTO categories(name, kind, star, display_order, note) VALUES(?,?,?,?,?)",
                            (name, cat.get("kind") or "expense", int(bool(cat.get("star"))), idx, cat.get("note") or ""),
                        )
                    for r in rj.get("rules", []):
                        rkey = (r.get("platform") or "any", r.get("scope") or "any", r.get("pattern") or "", r.get("category") or "其他支出")
                        seen_rules.add(rkey)
                        enabled = prev_rule_enabled.get(rkey, int(bool(r.get("enabled", True))))
                        conn.execute(
                            "INSERT INTO rules(platform, scope, pattern, category, note, amount, date, priority, enabled, builtin) "
                            "VALUES(?,?,?,?,?,?,?,?,?,?)",
                            (
                                rkey[0], rkey[1], rkey[2], rkey[3],
                                r.get("note") or "",
                                r.get("amount"),
                                r.get("date"),
                                int(r.get("priority") if r.get("priority") is not None else 100),
                                enabled,
                                int(bool(r.get("builtin", False))),
                            ),
                        )
                        rules_count += 1
                if "review.csv" in zf.namelist():
                    raw_csv = zf.read("review.csv").decode("utf-8-sig")
                    review_rows = list(csv.DictReader(io.StringIO(raw_csv)))
                if "manifest.json" in zf.namelist():
                    manifest = json.loads(zf.read("manifest.json").decode("utf-8"))

        # 恢复用户手工新增的规则
        for r in prev_custom_rules:
            rkey = (r["platform"], r["scope"], r["pattern"], r["category"])
            if rkey in seen_rules:
                continue
            seen_rules.add(rkey)
            conn.execute(
                "INSERT INTO rules(platform, scope, pattern, category, note, amount, date, priority, enabled, builtin) "
                "VALUES(?,?,?,?,?,?,?,?,?,?)",
                (r["platform"], r["scope"], r["pattern"], r["category"], r.get("note") or "",
                 r.get("amount"), r.get("date"), int(r.get("priority", 100)), int(r.get("enabled", 1)), 0),
            )
            rules_count += 1

        def ensure_category(name: str, kind: str) -> str:
            cat = (name or "").strip() or ("划转还款" if kind == "transfer" else "其他支出")
            if cat not in known_categories:
                known_categories.add(cat)
                conn.execute(
                    "INSERT INTO categories(name, kind, star, display_order, note) VALUES(?,?,?,?,?)",
                    (cat, kind, 0, len(known_categories), ""),
                )
            return cat

        active_rules = [dict(r) for r in conn.execute("SELECT * FROM rules WHERE enabled=1 ORDER BY priority, id").fetchall()]
        for r in active_rules:
            ensure_category(r["category"], "expense")

        # 2. 解析明细表（支出明细 / 收入明细 / 划转与还款）
        tx_records: list[dict] = []
        has_salary_in_income = any(
            len(r) >= 3 and DATE_RE.match(r[0]) and ("工资" in r[2] or "薪" in r[2])
            for r in sheets.get("收入明细", [])[1:]
        )

        def collect_sheet(sheet_name: str, direction: str) -> None:
            rows = sheets.get(sheet_name, [])
            for idx, row in enumerate(rows[1:], start=2):
                if len(row) < 6:
                    continue
                d = row[0]
                if not DATE_RE.match(d):
                    continue
                amt = _parse_float(row[5])
                if amt is None:
                    continue
                platform = _normalize_platform(row[1])
                raw_cat = row[2]
                cp = row[3]
                desc = row[4]
                eff_dir = direction
                classify_by = "archive:统一收支报表"

                if (
                    not has_salary_in_income
                    and direction == "transfer"
                    and platform == "bank"
                    and amt > 0
                    and ("本人他卡转入" in raw_cat or "超级网银转入" in desc)
                ):
                    eff_dir = "income"
                    raw_cat = "工资收入"
                    classify_by = "rule:他卡转入归为工资收入"

                if eff_dir == "expense":
                    signed = -abs(amt)
                elif eff_dir == "income":
                    signed = abs(amt)
                else:
                    signed = amt
                cat = ensure_category(raw_cat, eff_dir)
                tx_records.append(
                    {
                        "platform": platform,
                        "dedup_key": f"{sheet_name}:{idx}:{d}:{signed}:{cp[:24]}",
                        "tx_time": f"{d} 12:00:00",
                        "amount": signed,
                        "summary": raw_cat,
                        "counterparty": cp or ("本人他卡(农信行)" if classify_by.startswith("rule:") else ""),
                        "item": desc,
                        "pay_method": row[1],
                        "direction": eff_dir,
                        "category_auto": cat,
                        "classify_by": classify_by,
                        "raw": {"orig_category_auto": cat, "orig_classify_by": classify_by},
                        "flags": {},
                        "confirmed": 0,
                    }
                )

        collect_sheet("支出明细", "expense")
        collect_sheet("收入明细", "income")
        collect_sheet("划转与还款", "transfer")

        # 3. 结合复核包 review.csv 标注待确认条目与精确时间
        by_key: dict[tuple[str, str, float], list[dict]] = {}
        for rec in tx_records:
            key = (rec["tx_time"][:10], rec["platform"], round(abs(rec["amount"]), 2))
            by_key.setdefault(key, []).append(rec)

        for rev in review_rows:
            tx_time = (rev.get("tx_time") or "").strip()
            if len(tx_time) < 10 or not DATE_RE.match(tx_time[:10]):
                continue
            plat = _normalize_platform(rev.get("platform") or "")
            amt = _parse_float(rev.get("amount") or "")
            if amt is None:
                continue
            cp = (rev.get("counterparty") or "").strip()
            cands = by_key.get((tx_time[:10], plat, round(abs(amt), 2)), [])
            target = next((c for c in cands if c["counterparty"] == cp and not c["flags"].get("pending")), None)
            if target is None:
                target = next((c for c in cands if not c["flags"].get("pending")), None)
            if target is not None:
                target["tx_time"] = tx_time if len(tx_time) >= 19 else f"{tx_time[:10]} 12:00:00"
                if rev.get("pay_method"):
                    target["pay_method"] = rev["pay_method"]
                if rev.get("classify_by"):
                    target["classify_by"] = rev["classify_by"]
                    target["raw"]["orig_classify_by"] = rev["classify_by"]
                target["confirmed"] = 0
                target["flags"] = {"pending": 1}

        # 4. 排序并分配唯一内容键 content_key（避让保留的非归档交易 content_key）
        tx_records.sort(key=lambda r: (r["tx_time"], r["dedup_key"]))
        assign_content_keys(tx_records)
        preserved_by_ckey = {str(r["content_key"]): r for r in preserved_txs if r.get("content_key")}
        rec_by_ckey = {r["content_key"]: r for r in tx_records}
        new_ckeys = set(rec_by_ckey) | set(preserved_by_ckey)

        # 5. 1 对 1 认领与校验历史人工修订（绝不复制给两笔交易，不漂移 duplicate_of 行号）
        final_manual: dict[str, dict] = {}
        exact_claimed: set[str] = set()
        unmatched_edits: list[tuple[str, dict]] = []

        for old_ckey, edit in prev_manual_map.items():
            if not _has_effective_manual(edit):
                continue
            if old_ckey in new_ckeys:
                final_manual[old_ckey] = dict(edit)
                exact_claimed.add(old_ckey)
            else:
                unmatched_edits.append((old_ckey, dict(edit)))

        # 对精确键未命中的修订，只在尚未被精确认领的新交易中按 (日期, 平台, 金额, 对方) 做严格 1 对 1 消费
        loose_pool: dict[tuple[str, str, float, str], list[str]] = {}
        for rec in tx_records:
            ckey = rec["content_key"]
            if ckey in exact_claimed:
                continue
            lk = (rec["tx_time"][:10], rec["platform"], round(float(rec["amount"]), 2), rec["counterparty"])
            loose_pool.setdefault(lk, []).append(ckey)

        remapped: dict[str, str] = {}
        unclaimed_edits = 0
        for old_ckey, edit in unmatched_edits:
            parsed = parse_content_key(old_ckey)
            matched_new_ckey: str | None = None
            if parsed is not None:
                plat, d, amt, cp, _it, _seq = parsed
                lk = (d, plat, amt, cp)
                cands = loose_pool.get(lk)
                if cands:
                    matched_new_ckey = cands.pop(0)
            if matched_new_ckey is not None:
                edit["content_key"] = matched_new_ckey
                final_manual[matched_new_ckey] = edit
                remapped[old_ckey] = matched_new_ckey
            else:
                # 仍保留在 manual_edits 表中以便追溯，并计入未认领数
                final_manual[old_ckey] = edit
                unclaimed_edits += 1

        # 校验所有人工修订中的 duplicate_of_key（按内容键解析，找不到目标则去掉重复标记并计入未认领）
        for ckey, edit in final_manual.items():
            dup_key = edit.get("duplicate_of_key")
            if dup_key is None:
                continue
            if dup_key in remapped:
                dup_key = remapped[dup_key]
                edit["duplicate_of_key"] = dup_key
            if ckey in new_ckeys:
                if dup_key not in new_ckeys or dup_key == ckey:
                    edit["duplicate_of_key"] = None
                    if edit.get("direction_user") == "excluded":
                        edit["direction_user"] = None
                    unclaimed_edits += 1

        for ckey, edit in final_manual.items():
            if edit.get("category_user"):
                if ckey in rec_by_ckey:
                    rec_dir = rec_by_ckey[ckey]["direction"]
                elif ckey in preserved_by_ckey:
                    rec_dir = preserved_by_ckey[ckey].get("direction") or "expense"
                else:
                    rec_dir = "expense"
                ensure_category(edit["category_user"], rec_dir)
            conn.execute(
                "INSERT INTO manual_edits(content_key, category_user, note_user, direction_user, confirmed, duplicate_of_key, updated_at) "
                "VALUES(?,?,?,?,?,?,?)",
                (
                    ckey,
                    edit.get("category_user"),
                    edit.get("note_user"),
                    edit.get("direction_user"),
                    edit.get("confirmed"),
                    edit.get("duplicate_of_key"),
                    edit.get("updated_at") or datetime.now().isoformat(timespec="seconds"),
                ),
            )

        # 6. 套用分类规则重算自动分类（不动人工改过类目或已人工确认的交易）
        for rec in tx_records:
            edit = final_manual.get(rec["content_key"])
            if edit and (edit.get("category_user") is not None or edit.get("confirmed") == 1):
                continue
            hit = classify_transaction(rec, active_rules)
            if hit is not None:
                rec["category_auto"], rec["classify_by"] = hit

        # 统计待确认笔数（结合 manual_edits 的确认与重复状态）
        pending_matched = 0
        for rec in tx_records:
            edit = final_manual.get(rec["content_key"])
            is_dup = bool(edit and edit.get("duplicate_of_key"))
            is_conf = bool(edit and edit.get("confirmed") == 1)
            eff_dir = (edit.get("direction_user") if edit and edit.get("direction_user") else rec["direction"])
            if not is_dup and not is_conf and rec["flags"].get("pending") == 1 and eff_dir != "excluded":
                pending_matched += 1

        # 7. 提取银行期初/期末余额并真实核算“期初 + 流水 = 期末”
        recon_summary = manifest.get("recon_summary") or {}
        bank_opening = recon_summary.get("bank_opening")
        bank_closing = recon_summary.get("bank_closing")
        bank_sheet_rows = [
            r for r in sheets.get("银行流水全明细", [])[1:]
            if len(r) >= 5 and DATE_RE.match(r[0]) and _parse_float(r[4]) is not None
        ]
        bank_flow_sum: float | None = None
        if bank_sheet_rows:
            first_bal = _parse_float(bank_sheet_rows[0][4])
            first_amt = _parse_float(bank_sheet_rows[0][3])
            last_bal = _parse_float(bank_sheet_rows[-1][4])
            if first_bal is not None and first_amt is not None:
                bank_opening = round(first_bal - first_amt, 2)
            if last_bal is not None:
                bank_closing = last_bal
            amts = [_parse_float(r[3]) for r in bank_sheet_rows]
            if all(a is not None for a in amts):
                bank_flow_sum = sum(float(a) for a in amts if a is not None)
        elif bank_opening is not None and bank_closing is not None:
            bank_flow_sum = sum(float(r["amount"]) for r in tx_records if r["platform"] == "bank")

        bank_indices = [i for i, r in enumerate(tx_records) if r["platform"] == "bank"]
        if bank_indices:
            if bank_opening is not None:
                tx_records[bank_indices[0]]["balance"] = float(bank_opening)
            if bank_closing is not None:
                tx_records[bank_indices[-1]]["balance"] = float(bank_closing)

        # 8. 保留历史 imports 并追加本次导入记录
        for h in prev_imports:
            conn.execute(
                "INSERT INTO imports(ts, platform, orig_name, stored_path, sha256, date_from, date_to, rows_total, rows_new, rows_dup, status, message) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    h["ts"], h["platform"], h["orig_name"], h["stored_path"], h["sha256"],
                    h.get("date_from"), h.get("date_to"), h.get("rows_total", 0),
                    h.get("rows_new", 0), h.get("rows_dup", 0), h.get("status", "ok"), h.get("message", ""),
                ),
            )

        sha = hashlib.sha256(xlsx_path.read_bytes()).hexdigest()
        dates = [r["tx_time"][:10] for r in tx_records]
        date_from = min(dates) if dates else None
        date_to = max(dates) if dates else None
        gen_ts = manifest.get("generated_at") or f"{date_to or '2026-10-25'} 12:00:00"

        cur = conn.execute(
            "INSERT INTO imports(ts, platform, orig_name, stored_path, sha256, date_from, date_to, rows_total, rows_new, rows_dup, status, message) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (gen_ts, "alipay", xlsx_path.name, str(xlsx_path), sha, date_from, date_to,
             len(tx_records), len(tx_records), 0, "ok", f"从归档报表导入 {len(tx_records)} 条真实流水"),
        )
        import_id = cur.lastrowid

        for rec in tx_records:
            edit = final_manual.get(rec["content_key"])
            eff_cat = (edit.get("category_user") if edit and edit.get("category_user") else rec["category_auto"])
            search_text = " ".join([rec["summary"], rec["counterparty"], rec["item"], eff_cat])
            conn.execute(
                "INSERT INTO transactions(platform, dedup_key, content_key, tx_time, amount, summary, counterparty, item, pay_method, status, "
                "balance, source, import_id, search_text, raw, direction, direction_user, category_auto, category_user, note_user, "
                "classify_by, confirmed, flags) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    rec["platform"], rec["dedup_key"], rec["content_key"], rec["tx_time"], rec["amount"], rec["summary"],
                    rec["counterparty"], rec["item"], rec["pay_method"], "交易成功", rec.get("balance"),
                    "archive_xlsx", import_id, search_text, json.dumps(rec["raw"], ensure_ascii=False),
                    rec["direction"], None, rec["category_auto"], None, None,
                    rec["classify_by"], 0, json.dumps(rec["flags"], ensure_ascii=False),
                ),
            )

        # 8b. 双源共存：无损恢复非归档数据（账户、密码簿、统一账单文档、历史账单、同步游标、运行日志、流水与关联）
        for acc in preserved_accounts:
            conn.execute(
                "INSERT INTO accounts(id, account_key, institution, account_type, display_name, card_last4, currency, enabled, created_at, updated_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?)",
                (
                    acc["id"], acc["account_key"], acc.get("institution") or "", acc.get("account_type") or "debit",
                    acc["display_name"], acc.get("card_last4") or "", acc.get("currency") or "CNY",
                    int(acc.get("enabled", 1)), acc["created_at"], acc["updated_at"],
                ),
            )

        for sec in preserved_secrets:
            conn.execute(
                "INSERT INTO account_secrets(id, scope, account_id, institution, label, ciphertext_b64, hint, last_used_at, created_at) "
                "VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    sec["id"], sec.get("scope") or "account", sec.get("account_id"), sec.get("institution") or "",
                    sec["label"], sec["ciphertext_b64"], sec.get("hint") or "", sec.get("last_used_at"), sec["created_at"],
                ),
            )

        for doc in preserved_documents:
            conn.execute(
                "INSERT INTO bill_documents(id, source_type, channel, account_id, account_key, orig_filename, file_format, "
                "file_sha256, stored_path, envelope_path, is_encrypted, unlock_method, status, bill_period, cycle_start, "
                "cycle_end, due_date, date_from, date_to, currency, opening_balance_yuan, closing_balance_yuan, "
                "prev_balance_yuan, new_charges_yuan, payments_credits_yuan, statement_total_yuan, parsed_net_yuan, "
                "reconcile_diff_yuan, rows_total, rows_new, rows_dup, rows_cross_deduped, parser_version, "
                "email_message_id, email_subject, email_from, email_date, error_message, imported_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    doc["id"], doc.get("source_type") or "web_upload", doc.get("channel") or "unknown",
                    doc.get("account_id"), doc.get("account_key") or "", doc.get("orig_filename") or "",
                    doc.get("file_format") or "", doc["file_sha256"], doc.get("stored_path") or "",
                    doc.get("envelope_path") or "", int(doc.get("is_encrypted") or 0),
                    doc.get("unlock_method") or "none", doc["status"], doc.get("bill_period") or "",
                    doc.get("cycle_start"), doc.get("cycle_end"), doc.get("due_date"), doc.get("date_from"),
                    doc.get("date_to"), doc.get("currency") or "CNY", doc.get("opening_balance_yuan"),
                    doc.get("closing_balance_yuan"), doc.get("prev_balance_yuan"), doc.get("new_charges_yuan"),
                    doc.get("payments_credits_yuan"), doc.get("statement_total_yuan"), doc.get("parsed_net_yuan"),
                    doc.get("reconcile_diff_yuan"), int(doc.get("rows_total") or 0), int(doc.get("rows_new") or 0),
                    int(doc.get("rows_dup") or 0), int(doc.get("rows_cross_deduped") or 0),
                    doc.get("parser_version") or "", doc.get("email_message_id"), doc.get("email_subject") or "",
                    doc.get("email_from") or "", doc.get("email_date"), doc.get("error_message") or "",
                    doc["imported_at"],
                ),
            )

        for st in preserved_statements:
            conn.execute(
                "INSERT INTO bill_statements(id, bank_code, bill_period, cycle_start, cycle_end, due_date, currency, "
                "prev_balance_yuan, new_charges_yuan, payments_credits_yuan, statement_total_yuan, parsed_net_yuan, "
                "reconcile_diff_yuan, tx_count, status, parser_version, email_message_id, email_subject, email_from, "
                "email_date, eml_sha256, eml_path, error_message, imported_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    st["id"], st["bank_code"], st["bill_period"], st.get("cycle_start"), st.get("cycle_end"),
                    st.get("due_date"), st.get("currency") or "CNY", st.get("prev_balance_yuan"),
                    st.get("new_charges_yuan"), st.get("payments_credits_yuan"), st.get("statement_total_yuan"),
                    st.get("parsed_net_yuan"), st.get("reconcile_diff_yuan"), st.get("tx_count", 0),
                    st["status"], st["parser_version"], st.get("email_message_id"), st.get("email_subject") or "",
                    st.get("email_from") or "", st.get("email_date"), st["eml_sha256"], st["eml_path"],
                    st.get("error_message") or "", st["imported_at"],
                ),
            )

        for ms in preserved_sync_state:
            conn.execute(
                "INSERT INTO mail_sync_state(mailbox_key, uidvalidity, last_uid, last_sync_at, last_status, last_error) "
                "VALUES(?,?,?,?,?,?)",
                (
                    ms["mailbox_key"], ms.get("uidvalidity"), int(ms.get("last_uid") or 0),
                    ms.get("last_sync_at"), ms.get("last_status") or "idle", ms.get("last_error") or "",
                ),
            )

        for mr in preserved_sync_runs:
            conn.execute(
                "INSERT INTO mail_sync_runs(id, started_at, finished_at, trigger, emails_scanned, statements_new, "
                "statements_failed, tx_inserted, tx_deduped, status, summary) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (
                    mr["id"], mr["started_at"], mr.get("finished_at"), mr["trigger"],
                    int(mr.get("emails_scanned") or 0), int(mr.get("statements_new") or 0),
                    int(mr.get("statements_failed") or 0), int(mr.get("tx_inserted") or 0),
                    int(mr.get("tx_deduped") or 0), mr["status"], mr.get("summary") or "",
                ),
            )

        for ptx in preserved_txs:
            if ptx.get("category_auto"):
                ensure_category(ptx["category_auto"], ptx.get("direction") or "expense")
            conn.execute(
                "INSERT INTO transactions(platform, dedup_key, content_key, tx_time, posted_date, amount, summary, "
                "counterparty, item, pay_method, status, order_no, balance, bill_period, statement_id, document_id, account_key, "
                "source, import_id, search_text, raw, direction, direction_user, category_auto, note_auto, classify_by, "
                "category_user, note_user, confirmed, flags) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    ptx["platform"], ptx["dedup_key"], ptx["content_key"], ptx["tx_time"], ptx.get("posted_date"),
                    ptx["amount"], ptx.get("summary") or "", ptx.get("counterparty") or "", ptx.get("item") or "",
                    ptx.get("pay_method") or "", ptx.get("status") or "", ptx.get("order_no") or "",
                    ptx.get("balance"), ptx.get("bill_period"), ptx.get("statement_id"), ptx.get("document_id"),
                    ptx.get("account_key") or "",
                    ptx["source"], ptx.get("import_id"), ptx.get("search_text") or "", ptx.get("raw") or "{}",
                    ptx.get("direction"), ptx.get("direction_user"), ptx.get("category_auto"), ptx.get("note_auto"),
                    ptx.get("classify_by"), ptx.get("category_user"), ptx.get("note_user"),
                    int(ptx.get("confirmed") or 0), ptx.get("flags") or "{}",
                ),
            )

        # 按新行号重映射保留流水上的自动 duplicate_of 与 tx_links
        if preserved_txs or preserved_links:
            ckey_to_new_id = {
                str(r["content_key"]): int(r["id"])
                for r in conn.execute("SELECT id, content_key FROM transactions WHERE content_key IS NOT NULL").fetchall()
            }
            for ptx in preserved_txs:
                dup_ckey = ptx.get("_auto_dup_ckey")
                if not dup_ckey:
                    continue
                my_id = ckey_to_new_id.get(str(ptx["content_key"]))
                if my_id is None:
                    continue
                new_dup_id = ckey_to_new_id.get(str(dup_ckey))
                flags_p = json.loads(ptx.get("flags") or "{}")
                if new_dup_id is not None and new_dup_id != my_id:
                    flags_p["duplicate_of"] = new_dup_id
                    conn.execute(
                        "UPDATE transactions SET flags=? WHERE id=?",
                        (json.dumps(flags_p, ensure_ascii=False), my_id),
                    )
                else:
                    flags_p.pop("duplicate_of", None)
                    new_dir = "expense" if ptx.get("direction") == "excluded" else ptx.get("direction")
                    conn.execute(
                        "UPDATE transactions SET direction=?, flags=? WHERE id=?",
                        (new_dir, json.dumps(flags_p, ensure_ascii=False), my_id),
                    )
            for lk in preserved_links:
                p_ckey = remapped.get(lk["parent_ckey"], lk["parent_ckey"])
                c_ckey = remapped.get(lk["child_ckey"], lk["child_ckey"])
                pid = ckey_to_new_id.get(p_ckey)
                cid = ckey_to_new_id.get(c_ckey)
                if pid is not None and cid is not None and pid != cid:
                    conn.execute(
                        "INSERT OR IGNORE INTO tx_links(parent_id, child_id, kind, note, source) VALUES(?,?,?,?,?)",
                        (pid, cid, lk["kind"], lk["note"], lk["source"]),
                    )

        conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_tx_content_key "
            "ON transactions(content_key) WHERE content_key IS NOT NULL"
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_tx_statement_id ON transactions(statement_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_tx_document_id ON transactions(document_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_tx_account_key ON transactions(account_key)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_tx_source ON transactions(source)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_tx_links_parent_kind ON tx_links(parent_id, kind)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_tx_links_child_kind ON tx_links(child_id, kind)")

        # 9. 写入真实勾稽结果
        recon_ok = 1
        findings = [
            ("ok", "archive_import", f"已导入真实归档报表 {xlsx_path.name}（{date_from} ~ {date_to}，共 {len(tx_records)} 笔）"),
        ]
        if bank_opening is None or bank_closing is None or bank_flow_sum is None:
            findings.append(("warn", "balance_unavailable", "缺少银行期初、期末余额或完整银行流水，无法核对余额连续性"))
        else:
            diff = round((float(bank_opening) + float(bank_flow_sum)) - float(bank_closing), 2)
            if abs(diff) > 0.01:
                recon_ok = 0
                findings.append((
                    "error",
                    "balance_mismatch",
                    f"银行卡期初 {bank_opening:,.2f} + 流水 {bank_flow_sum:,.2f} ≠ 期末 {bank_closing:,.2f} 元，差额 {diff:+,.2f} 元",
                ))
            else:
                findings.append((
                    "ok",
                    "balance",
                    f"银行卡期初 {bank_opening:,.2f} + 流水 {bank_flow_sum:,.2f} = 期末 {bank_closing:,.2f} 元，差额 {diff:.2f} 元，已核平",
                ))
        if unclaimed_edits > 0:
            findings.append((
                "warn",
                "unclaimed_edits",
                f"有 {unclaimed_edits} 条历史人工修订未在本次导入中匹配到对应流水或重复目标，请复核",
            ))
        if pending_matched > 0:
            findings.append(("warn", "pending", f"复核包中标记了 {pending_matched} 笔待确认归类"))

        rcur = conn.execute(
            "INSERT INTO recon_runs(ts, ok, summary) VALUES(?,?,?)",
            (gen_ts, recon_ok, json.dumps(recon_summary, ensure_ascii=False)),
        )
        run_id = rcur.lastrowid
        for lv, code, msg in findings:
            conn.execute(
                "INSERT INTO recon_findings(run_id, level, code, message) VALUES(?,?,?,?)",
                (run_id, lv, code, msg),
            )

        conn.execute(f"PRAGMA user_version = {LEDGER_SCHEMA_VERSION}")
        conn.commit()
        # 刷盘并切回 DELETE 模式，确保临时库自包含且不残留孤儿 -wal/-shm sidecar
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        conn.execute("PRAGMA journal_mode = DELETE")
        conn.close()
        os.replace(tmp_path, db_path)
        for suffix in ("-wal", "-shm"):
            sidecar = db_path.parent / f"{db_path.name}{suffix}"
            if sidecar.exists():
                try:
                    sidecar.unlink()
                except OSError:
                    pass
    except Exception:
        try:
            conn.close()
        except Exception:
            pass
        for suffix in ("", "-wal", "-shm"):
            p = Path(f"{tmp_path}{suffix}")
            if p.exists():
                try:
                    p.unlink()
                except Exception:
                    pass
        raise

    return {
        "db": str(db_path),
        "transactions": len(tx_records),
        "categories": len(known_categories),
        "rules": rules_count,
        "pending": pending_matched,
        "unclaimed_edits": unclaimed_edits,
        "recon_ok": bool(recon_ok),
        "date_from": date_from,
        "date_to": date_to,
        "xlsx_name": xlsx_path.name,
        "sha256": sha,
    }


def find_latest_archive(reports_dir: Path) -> tuple[Path | None, Path | None]:
    """从 收支/报表/ 找出最新一期 统一收支报表_*.xlsx 与 AI复核包_*.zip。"""
    if not reports_dir.is_dir():
        return None, None
    xlsxs = sorted(reports_dir.glob("统一收支报表_*.xlsx"))
    zips = sorted(reports_dir.glob("AI复核包_*.zip"))
    return (xlsxs[-1] if xlsxs else None), (zips[-1] if zips else None)
