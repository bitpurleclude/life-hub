# -*- coding: utf-8 -*-
"""L0 统一域版本向量总线（EpochVector）与外部直写兜底探针。"""
from __future__ import annotations

import hashlib
import json
import threading
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from lifehub.ledger import Ledger
from lifehub.sources import signature as sources_signature
from lifehub.state import StateStore

DEFAULT_EPOCH_KEYS = (
    "data_git",
    "ledger",
    "car",
    "house",
    "tasks",
    "radar",
    "workspace",
    "vault",
    "proactive",
    "tool_schema",
    "skill_index",
)


_DATA_ROOT_FP_LOCK = threading.Lock()
_DATA_ROOT_FP_CACHE: dict[str, tuple[tuple[str, tuple[tuple[str, int, int], ...]], str]] = {}


def _read_git_head_entry(data_root: Path) -> str:
    git_dir = data_root / ".git"
    head_file = git_dir / "HEAD"
    if not head_file.is_file():
        return ""
    try:
        head_raw = head_file.read_text(encoding="utf-8", errors="ignore").strip()
        if head_raw.startswith("ref: "):
            ref_path = git_dir / head_raw[5:].strip()
            if ref_path.is_file():
                return f"head:{ref_path.read_text(encoding='utf-8', errors='ignore').strip()}"
        return f"head:{head_raw}"
    except OSError:
        return ""


def _compute_data_root_fingerprint(data_root: Path) -> str:
    """计算数据仓轻量指纹：每次探测仅检查 .git HEAD 与 lifehub.sources.signature() 的 (mtime_ns, size) 元信息；
    仅在元信息变化或首次冷启动时才读取源文件正文计算跨机器/跨 clone 确定性内容摘要。
    """
    head_entry = _read_git_head_entry(data_root)
    meta_items: list[tuple[str, int, int]] = []
    if data_root.is_dir():
        for rel, mtime_ns in sources_signature(data_root):
            try:
                size = (data_root / rel).stat().st_size
            except OSError:
                size = -1
            meta_items.append((rel, int(mtime_ns), int(size)))

    meta_key = (head_entry, tuple(meta_items))
    cache_key = str(data_root.resolve()) if data_root.exists() else str(data_root)
    with _DATA_ROOT_FP_LOCK:
        cached = _DATA_ROOT_FP_CACHE.get(cache_key)
        if cached is not None and cached[0] == meta_key:
            return cached[1]

    entries: list[str] = []
    if head_entry:
        entries.append(head_entry)
    for rel, _, _ in sorted(meta_items, key=lambda x: x[0]):
        fp = data_root / rel
        try:
            content_hash = hashlib.sha256(fp.read_bytes()).hexdigest()[:16]
            entries.append(f"{Path(rel).as_posix()}:{content_hash}")
        except OSError:
            continue

    raw = "\n".join(entries).encode("utf-8")
    digest = hashlib.sha256(raw).hexdigest()[:16]
    with _DATA_ROOT_FP_LOCK:
        _DATA_ROOT_FP_CACHE[cache_key] = (meta_key, digest)
    return digest


def _compute_ledger_watermark(led: Ledger | None) -> str:
    """对 ledger.db 执行极轻量复合水印探测，捕捉绕过 Service 的外部 SQL 直写、规则启停或热切库。"""
    if led is None:
        return "disconnected"
    try:
        with led.read() as conn:
            dv_row = conn.execute("PRAGMA data_version").fetchone()
            dv = int(dv_row[0]) if dv_row else 0
            row = conn.execute(
                "SELECT "
                "(SELECT COALESCE(MAX(id), 0) FROM transactions) AS max_tx, "
                "(SELECT COUNT(*) FROM transactions) AS cnt_tx, "
                "(SELECT COALESCE(MAX(updated_at), '') FROM manual_edits) AS max_edit, "
                "(SELECT COUNT(*) FROM manual_edits) AS cnt_edit, "
                "(SELECT COALESCE(SUM("
                "  LENGTH(COALESCE(category_user, '')) + "
                "  LENGTH(COALESCE(note_user, '')) + "
                "  LENGTH(COALESCE(direction_user, '')) + "
                "  LENGTH(COALESCE(duplicate_of_key, '')) + "
                "  COALESCE(confirmed, 0)"
                "), 0) FROM manual_edits) AS sum_edit_len, "
                "(SELECT COALESCE(MAX(id), 0) FROM recon_runs) AS max_recon, "
                "(SELECT COALESCE(MAX(id), 0) FROM imports) AS max_imp, "
                "(SELECT COUNT(*) FROM rules) AS cnt_rules, "
                "(SELECT COALESCE(SUM(CASE WHEN enabled THEN id ELSE 0 END), 0) FROM rules) AS rules_sig, "
                "(SELECT COUNT(*) FROM bill_statements) AS cnt_stmt, "
                "(SELECT COALESCE(MAX(id), 0) FROM bill_statements) AS max_stmt"
            ).fetchone()
        if row is None:
            return f"empty:{dv}"
        return (
            f"tx={row['max_tx']}/{row['cnt_tx']}:"
            f"ed={row['cnt_edit']}/{row['max_edit']}/{row['sum_edit_len']}:"
            f"rc={row['max_recon']}:im={row['max_imp']}:"
            f"rl={row['cnt_rules']}/{row['rules_sig']}:"
            f"st={row['cnt_stmt']}/{row['max_stmt']}:dv={dv}"
        )
    except Exception:
        return "error"


class EpochBus:
    """跨模块统一版本号协调器，所有 L2/L3 缓存键均基于此生成，杜绝脏读与过度失效。"""

    def __init__(
        self,
        *,
        store: StateStore,
        data_root: Path,
        ledger_provider: Callable[[], Ledger | None] | None = None,
        probe_interval_seconds: float = 2.0,
    ):
        self.store = store
        self.data_root = Path(data_root)
        self._ledger_provider = ledger_provider
        self.probe_interval_seconds = max(0.0, float(probe_interval_seconds))
        self._lock = threading.RLock()
        self._last_probe_ts: dict[str, float] = {}
        self._ensure_defaults()

    def _ensure_defaults(self) -> None:
        for key in DEFAULT_EPOCH_KEYS:
            self.store.get_epoch(key)
        self.probe("data_git", force=True)
        self.probe("ledger", force=True)

    def probe(self, epoch_key: str, *, force: bool = False) -> dict[str, Any]:
        """对存在外部变更可能的域执行轻量指纹探测（带节流，默认 2 秒一次）。"""
        if epoch_key not in {"data_git", "ledger"}:
            return self.store.get_epoch(epoch_key)
        now_mono = time.monotonic()
        with self._lock:
            last = self._last_probe_ts.get(epoch_key, -1e9)
            if not force and (now_mono - last) < self.probe_interval_seconds:
                return self.store.get_epoch(epoch_key)
            if epoch_key == "data_git":
                fp = _compute_data_root_fingerprint(self.data_root)
            else:
                led = self._ledger_provider() if self._ledger_provider is not None else None
                fp = _compute_ledger_watermark(led)
            self._last_probe_ts[epoch_key] = now_mono
            return self.store.sync_epoch_fingerprint(epoch_key, fp)

    def bump(self, epoch_key: str, *, fingerprint: str | None = None) -> dict[str, Any]:
        with self._lock:
            if epoch_key in self._last_probe_ts:
                self._last_probe_ts[epoch_key] = 0.0
            return self.store.bump_epoch(epoch_key, fingerprint=fingerprint)

    def snapshot_all(self, *, force_probe: bool = False) -> dict[str, dict[str, Any]]:
        self.probe("data_git", force=force_probe)
        self.probe("ledger", force=force_probe)
        return self.store.get_epochs()

    def digest(
        self,
        keys: Sequence[str],
        *,
        force_probe: bool = False,
    ) -> tuple[str, dict[str, str | int]]:
        """返回指定依赖域集合的确定性摘要（sha256[:16]）与明细映射。"""
        uniq = sorted(set(keys))
        detail: dict[str, str | int] = {}
        for k in uniq:
            rec = self.probe(k, force=force_probe) if k in {"data_git", "ledger"} else self.store.get_epoch(k)
            if k == "data_git" and rec.get("fingerprint"):
                detail[k] = f"v{rec['version']}:{rec['fingerprint']}"
            else:
                detail[k] = int(rec["version"])
        canonical = json.dumps(detail, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        dig = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]
        return dig, detail
