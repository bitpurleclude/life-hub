# -*- coding: utf-8 -*-
"""M1 缓存底座与 Epoch 失效测试：精准失效、不误伤、外部直写兜底、Singleflight、Spillover 与坏库自愈。"""
from __future__ import annotations

import threading
import time
from datetime import date
from pathlib import Path

from lifehub.cache import CacheStore, EpochBus, Singleflight, SnapshotManager, SpilloverManager
from lifehub.ledger import connect
from lifehub.ledger_demo import seed_demo
from lifehub.settings import DEMO_ROOT
from lifehub.sources import get_world
from lifehub.state import StateStore


def test_epoch_precise_invalidation_without_over_invalidation(tmp_path: Path):
    store = StateStore(tmp_path / "state.db")
    led = seed_demo(connect(tmp_path / "ledger.db"))
    cache = CacheStore(tmp_path / "cache.db")
    bus = EpochBus(store=store, data_root=DEMO_ROOT, ledger_provider=lambda: led, probe_interval_seconds=0.0)
    snaps = SnapshotManager(cache=cache, epoch_bus=bus)
    w = get_world(DEMO_ROOT, True)
    today = date(2026, 12, 10)

    try:
        # 首次均 miss，二次均命中 l2_hit
        _, o1 = snaps.get("ledger_rolling_overview", world=w, store=store, ledger=led, today=today)
        _, o2 = snaps.get("car_decision_matrix", world=w, store=store, ledger=led, today=today)
        assert o1 == "miss" and o2 == "miss"

        _, o1_hit = snaps.get("ledger_rolling_overview", world=w, store=store, ledger=led, today=today)
        _, o2_hit = snaps.get("car_decision_matrix", world=w, store=store, ledger=led, today=today)
        assert o1_hit == "l2_hit" and o2_hit == "l2_hit"

        # 仅修改账本（bump ledger）：账本快照失效，买车快照继续保持热命中
        bus.bump("ledger")
        _, o1_after = snaps.get("ledger_rolling_overview", world=w, store=store, ledger=led, today=today)
        _, o2_after = snaps.get("car_decision_matrix", world=w, store=store, ledger=led, today=today)
        assert o1_after == "miss"
        assert o2_after == "l2_hit"
    finally:
        led.conn.close()
        cache.close()
        store.conn.close()


def test_external_direct_sql_write_triggers_ledger_epoch_invalidation(tmp_path: Path):
    db_path = tmp_path / "ledger.db"
    store = StateStore(tmp_path / "state.db")
    led = seed_demo(connect(db_path))
    cache = CacheStore(tmp_path / "cache.db")
    bus = EpochBus(store=store, data_root=DEMO_ROOT, ledger_provider=lambda: led, probe_interval_seconds=0.0)
    snaps = SnapshotManager(cache=cache, epoch_bus=bus)
    w = get_world(DEMO_ROOT, True)
    today = date(2026, 12, 10)

    try:
        snap1, _ = snaps.get("ledger_rolling_overview", world=w, store=store, ledger=led, today=today)
        # 绕过 Python Service，直接对 ledger.db 写一条 manual_edits
        ext = connect(db_path)
        try:
            ext.conn.execute(
                "INSERT OR REPLACE INTO manual_edits(content_key, note_user, updated_at) VALUES(?,?,?)",
                ("external_direct_probe_key", "外部直写测试", "2026-12-10T12:00:00"),
            )
            ext.conn.commit()
        finally:
            ext.conn.close()

        snap2, outcome2 = snaps.get(
            "ledger_rolling_overview",
            world=w,
            store=store,
            ledger=led,
            today=today,
            force_probe=True,
        )
        assert outcome2 == "miss"
        assert snap2["epoch_digest"] != snap1["epoch_digest"]
    finally:
        led.conn.close()
        cache.close()
        store.conn.close()


def test_singleflight_coalesces_concurrent_calls():
    sf = Singleflight()
    calls = 0
    lock = threading.Lock()

    def _work() -> int:
        nonlocal calls
        with lock:
            calls += 1
        time.sleep(0.05)
        return 42

    results: list[tuple[int, bool]] = []
    threads = [threading.Thread(target=lambda: results.append(sf.do("same_key", _work))) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert calls == 1
    assert all(val == 42 for val, _ in results)
    assert sum(1 for _, shared in results if shared) == 4


def test_cache_db_corruption_auto_heals(tmp_path: Path):
    cache_path = tmp_path / "cache.db"
    cache_path.write_bytes(b"NOT A VALID SQLITE DATABASE FILE CORRUPTED GARBAGE" * 20)

    cache = CacheStore(cache_path)
    try:
        assert cache.rebuilt_count >= 1
        cache.put_tool_result(
            cache_key="tool:demo:1",
            tool_name="facts.get_brief",
            args_hash="abc",
            policy="DOMAIN_READ",
            epoch_digest="e1",
            result={"ok": True},
        )
        rec, state = cache.get_tool_result("tool:demo:1")
        assert state == "hit"
        assert rec is not None and rec["result"]["ok"] is True
    finally:
        cache.close()


def test_spillover_truncates_and_inspects_rows(tmp_path: Path):
    cache = CacheStore(tmp_path / "cache.db")
    spill = SpilloverManager(cache, bytes_threshold=512, rows_threshold=10, sample_rows=5)
    try:
        rows = [
            {
                "id": i + 1,
                "category": "餐饮" if i % 2 == 0 else "交通",
                "amount_yuan": -float((i + 1) * 10),
                "summary": f"示例交易 #{i + 1}",
            }
            for i in range(60)
        ]
        envelope, ref_id = spill.maybe_spill(
            tool_name="ledger.query_transactions",
            rows=rows,
            summary={"count": 60},
        )
        assert envelope["spilled"] is True
        assert ref_id is not None
        assert len(envelope["sample_rows"]) == 5

        filtered = spill.inspect(ref_id, equals={"category": "餐饮"}, sort_by="amount_yuan", page=1, page_size=10)
        assert filtered["matched_rows"] == 30
        assert len(filtered["rows"]) == 10
        assert filtered["rows"][0]["category"] == "餐饮"

        grouped = spill.inspect(ref_id, group_by="category", sum_field="amount_yuan")
        assert len(grouped["groups"]) == 2
        assert {g["key"] for g in grouped["groups"]} == {"餐饮", "交通"}
    finally:
        cache.close()
