# -*- coding: utf-8 -*-
"""旅行 / 专项账本 SQLite 持久化操作（与 Ledger 解耦，减少主文件改动冲突）。"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from lifehub.core.trips import (
    BUCKET_LABELS,
    compute_trip_summary,
    compute_trips_rollup,
    infer_trip_bucket,
    rank_trip_candidates,
)
from lifehub.ledger import EFF, TX_JOIN, Ledger

VALID_TRIP_STATUSES = {"planning", "active", "settled"}
VALID_TRIP_ROLES = {"expense", "refund", "excluded"}


def _build_trip_item_rows(led: Ledger, trip_id: int) -> list[dict[str, Any]]:
    rows = led.q(
        f"SELECT t.*, {EFF}, ti_rel.id AS ti_id, ti_rel.role AS ti_role, ti_rel.bucket AS ti_bucket, "
        f"ti_rel.source AS ti_source, ti_rel.note AS ti_note "
        f"FROM trip_items ti_rel "
        f"JOIN transactions t ON t.content_key = ti_rel.content_key "
        f"{TX_JOIN} "
        f"WHERE ti_rel.trip_id = ? "
        f"ORDER BY t.tx_time, t.id",
        (int(trip_id),),
    )
    items: list[dict[str, Any]] = []
    for r in rows:
        api_tx = led.to_api(r)
        bucket = str(r.get("ti_bucket") or "").strip() or infer_trip_bucket(
            api_tx.get("category"), api_tx.get("counterparty"), api_tx.get("item"), api_tx.get("summary")
        )
        items.append(
            {
                **api_tx,
                "role": r["ti_role"],
                "bucket": bucket,
                "bucket_label": BUCKET_LABELS.get(bucket, bucket),
                "link_source": r["ti_source"] or "manual",
                "link_note": r["ti_note"] or "",
            }
        )
    return items


def _format_trip_summary(trip: dict[str, Any], items: list[dict[str, Any]]) -> dict[str, Any]:
    stats = compute_trip_summary(trip, items)
    return {
        "id": int(trip["id"]),
        "kind": trip.get("kind") or "trip",
        "name": trip["name"],
        "destination": trip.get("destination") or "",
        "start_date": trip["start_date"],
        "end_date": trip["end_date"],
        "status": trip.get("status") or "planning",
        "note": trip.get("note") or "",
        "created_at": trip["created_at"],
        "updated_at": trip["updated_at"],
        **stats,
    }


def list_trips(led: Ledger, *, kind: str = "trip") -> dict[str, Any]:
    trip_rows = led.q(
        "SELECT * FROM trips WHERE kind = ? ORDER BY start_date DESC, id DESC",
        (kind,),
    )
    summaries: list[dict[str, Any]] = []
    for tr in trip_rows:
        items = _build_trip_item_rows(led, int(tr["id"]))
        summaries.append(_format_trip_summary(tr, items))
    return {
        "rollup": compute_trips_rollup(summaries),
        "items": summaries,
    }


def get_trip_detail(led: Ledger, trip_id: int) -> dict[str, Any] | None:
    tr = led.q1("SELECT * FROM trips WHERE id = ?", (int(trip_id),))
    if tr is None:
        return None
    items = _build_trip_item_rows(led, int(trip_id))
    summary = _format_trip_summary(tr, items)
    return {
        **summary,
        "transactions": items,
    }


def create_trip(
    led: Ledger,
    *,
    name: str,
    start_date: str,
    end_date: str,
    destination: str = "",
    budget_yuan: float | None = None,
    companions: int = 1,
    status: str = "planning",
    note: str = "",
    kind: str = "trip",
    now_ts: str | None = None,
) -> dict[str, Any]:
    clean_name = name.strip()
    if not clean_name:
        raise ValueError("行程名称不能为空")
    if end_date < start_date:
        raise ValueError("结束日期不能早于开始日期")
    eff_status = status if status in VALID_TRIP_STATUSES else "planning"
    eff_ts = now_ts or datetime.now().isoformat(timespec="seconds")
    with led.transaction():
        cur = led.conn.execute(
            "INSERT INTO trips(kind, name, destination, start_date, end_date, budget_yuan, companions, status, note, created_at, updated_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (
                kind,
                clean_name,
                destination.strip(),
                start_date,
                end_date,
                budget_yuan,
                max(1, int(companions)),
                eff_status,
                note.strip(),
                eff_ts,
                eff_ts,
            ),
        )
        new_id = int(cur.lastrowid)
    led._notify_write()
    return get_trip_detail(led, new_id)  # type: ignore[return-value]


def patch_trip(led: Ledger, trip_id: int, fields: dict[str, Any]) -> dict[str, Any] | None:
    cur = led.q1("SELECT * FROM trips WHERE id = ?", (int(trip_id),))
    if cur is None:
        return None
    name = str(fields["name"]).strip() if fields.get("name") is not None else cur["name"]
    if not name:
        raise ValueError("行程名称不能为空")
    start_date = str(fields.get("start_date") or cur["start_date"])
    end_date = str(fields.get("end_date") or cur["end_date"])
    if end_date < start_date:
        raise ValueError("结束日期不能早于开始日期")
    destination = str(fields["destination"]).strip() if fields.get("destination") is not None else (cur["destination"] or "")
    budget_yuan = fields["budget_yuan"] if "budget_yuan" in fields else cur["budget_yuan"]
    companions = max(1, int(fields["companions"])) if fields.get("companions") is not None else int(cur["companions"] or 1)
    status = str(fields.get("status") or cur["status"] or "planning")
    if status not in VALID_TRIP_STATUSES:
        raise ValueError(f"不支持的状态：{status}")
    note = str(fields["note"]).strip() if fields.get("note") is not None else (cur["note"] or "")
    now_ts = datetime.now().isoformat(timespec="seconds")
    with led.transaction():
        led.conn.execute(
            "UPDATE trips SET name=?, destination=?, start_date=?, end_date=?, budget_yuan=?, companions=?, status=?, note=?, updated_at=? "
            "WHERE id=?",
            (name, destination, start_date, end_date, budget_yuan, companions, status, note, now_ts, int(trip_id)),
        )
    led._notify_write()
    return get_trip_detail(led, int(trip_id))


def delete_trip(led: Ledger, trip_id: int) -> bool:
    cur = led.q1("SELECT id FROM trips WHERE id = ?", (int(trip_id),))
    if cur is None:
        return False
    with led.transaction():
        led.conn.execute("DELETE FROM trip_items WHERE trip_id = ?", (int(trip_id),))
        led.conn.execute("DELETE FROM trips WHERE id = ?", (int(trip_id),))
    led._notify_write()
    return True


def add_trip_items(
    led: Ledger,
    trip_id: int,
    tx_ids: list[int],
    *,
    role: str = "expense",
    bucket: str = "",
    source: str = "manual",
    note: str = "",
    reassign: bool = True,
    now_ts: str | None = None,
) -> dict[str, Any]:
    tr = led.q1("SELECT * FROM trips WHERE id = ?", (int(trip_id),))
    if tr is None:
        raise KeyError(f"行程 #{trip_id} 不存在")
    eff_role = role if role in VALID_TRIP_ROLES else "expense"
    clean_bucket = bucket.strip() if bucket.strip() in BUCKET_LABELS else ""
    eff_ts = now_ts or datetime.now().isoformat(timespec="seconds")
    added = 0
    with led.transaction():
        for tx_id in tx_ids:
            row = led.conn.execute(
                "SELECT id, content_key, amount FROM transactions WHERE id = ?",
                (int(tx_id),),
            ).fetchone()
            if row is None or not row["content_key"]:
                continue
            ckey = str(row["content_key"])
            row_role = eff_role
            if eff_role == "expense" and float(row["amount"]) > 0:
                row_role = "refund"
            existing = led.conn.execute(
                "SELECT id, trip_id FROM trip_items WHERE content_key = ?",
                (ckey,),
            ).fetchone()
            if existing is not None:
                if not reassign and int(existing["trip_id"]) != int(trip_id):
                    continue
                led.conn.execute(
                    "UPDATE trip_items SET trip_id=?, role=?, bucket=CASE WHEN ?!='' THEN ? ELSE bucket END, note=CASE WHEN ?!='' THEN ? ELSE note END "
                    "WHERE id=?",
                    (int(trip_id), row_role, clean_bucket, clean_bucket, note.strip(), note.strip(), int(existing["id"])),
                )
            else:
                led.conn.execute(
                    "INSERT INTO trip_items(trip_id, content_key, role, bucket, source, note, created_at) "
                    "VALUES(?,?,?,?,?,?,?)",
                    (int(trip_id), ckey, row_role, clean_bucket, source, note.strip(), eff_ts),
                )
            added += 1
        led.conn.execute("UPDATE trips SET updated_at=? WHERE id=?", (eff_ts, int(trip_id)))
    led._notify_write()
    detail = get_trip_detail(led, int(trip_id))
    assert detail is not None
    return {"added_count": added, "trip": detail}


def remove_trip_item(led: Ledger, trip_id: int, tx_id: int) -> dict[str, Any] | None:
    tr = led.q1("SELECT id FROM trips WHERE id = ?", (int(trip_id),))
    if tr is None:
        return None
    row = led.q1("SELECT content_key FROM transactions WHERE id = ?", (int(tx_id),))
    if row is None or not row.get("content_key"):
        return get_trip_detail(led, int(trip_id))
    now_ts = datetime.now().isoformat(timespec="seconds")
    with led.transaction():
        led.conn.execute(
            "DELETE FROM trip_items WHERE trip_id = ? AND content_key = ?",
            (int(trip_id), str(row["content_key"])),
        )
        led.conn.execute("UPDATE trips SET updated_at=? WHERE id=?", (now_ts, int(trip_id)))
    led._notify_write()
    return get_trip_detail(led, int(trip_id))


def trip_candidates(
    led: Ledger,
    trip_id: int,
    *,
    days_before: int = 14,
    days_after: int = 5,
    query: str = "",
) -> dict[str, Any] | None:
    tr = led.q1("SELECT * FROM trips WHERE id = ?", (int(trip_id),))
    if tr is None:
        return None
    assigned_rows = led.q("SELECT content_key, trip_id FROM trip_items")
    assigned_map = {str(r["content_key"]): int(r["trip_id"]) for r in assigned_rows}

    raw_rows = led.q(f"SELECT t.*, {EFF} FROM transactions t {TX_JOIN} ORDER BY t.tx_time DESC, t.id DESC")
    cands: list[dict[str, Any]] = []
    for r in raw_rows:
        item = led.to_api(r)
        item["content_key"] = r.get("content_key") or ""
        cands.append(item)

    ranked = rank_trip_candidates(
        tr,
        cands,
        assigned_map=assigned_map,
        days_before=days_before,
        days_after=days_after,
        query=query,
    )
    for entry in ranked:
        entry["tx"].pop("content_key", None)
    return {
        "trip_id": int(trip_id),
        "days_before": days_before,
        "days_after": days_after,
        "items": ranked,
    }
