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
    "tool_schema",
    "skill_index",
)


def _compute_data_root_fingerprint(data_root: Path) -> str:
    """计算数据仓内容指纹：优先读 .git HEAD SHA（干净仓时）；含修改或非 Git 时回退为 YAML/MD 文件元信息指纹。"""
    entries: list[str] = []
    git_dir = data_root / ".git"
    head_file = git_dir / "HEAD"
    if head_file.is_file():
        try:
            head_raw = head_file.read_text(encoding="utf-8", errors="ignore").strip()
            if head_raw.startswith("ref: "):
                ref_path = git_dir / head_raw[5:].strip()
                if ref_path.is_file():
                    entries.append(f"head:{ref_path.read_text(encoding='utf-8', errors='ignore').strip()}")
                else:
                    entries.append(f"head:{head_raw}")
            else:
                entries.append(f"head:{head_raw}")
        except OSError:
            pass

    if data_root.is_dir():
        for ext in ("*.yaml", "*.yml", "*.md"):
            for fp in sorted(data_root.rglob(ext)):
                rel = fp.relative_to(data_root)
                if any(part.startswith(".") for part in rel.parts):
                    continue
                try:
                    content_hash = hashlib.sha256(fp.read_bytes()).hexdigest()[:16]
                    entries.append(f"{rel.as_posix()}:{content_hash}")
                except OSError:
                    continue

    raw = "\n".join(entries).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def _compute_ledger_watermark(led: Ledger | None) -> str:
    """对 ledger.db 执行极轻量复合水印探测，捕捉绕过 Service 的外部 SQL 直写或热切库。"""
    if led is None:
        return "disconnected"
    try:
        with led.lock:
            dv_row = led.conn.execute("PRAGMA data_version").fetchone()
            dv = int(dv_row[0]) if dv_row else 0
            row = led.conn.execute(
                "SELECT "
                "(SELECT COALESCE(MAX(id), 0) FROM transactions) AS max_tx, "
                "(SELECT COUNT(*) FROM transactions) AS cnt_tx, "
                "(SELECT COALESCE(MAX(updated_at), '') FROM manual_edits) AS max_edit, "
                "(SELECT COUNT(*) FROM manual_edits) AS cnt_edit, "
                "(SELECT COALESCE(MAX(id), 0) FROM recon_runs) AS max_recon, "
                "(SELECT COALESCE(MAX(id), 0) FROM imports) AS max_imp, "
                "(SELECT COUNT(*) FROM rules) AS cnt_rules"
            ).fetchone()
        if row is None:
            return f"empty:{dv}"
        return (
            f"tx={row['max_tx']}/{row['cnt_tx']}:"
            f"ed={row['cnt_edit']}/{row['max_edit']}:"
            f"rc={row['max_recon']}:im={row['max_imp']}:rl={row['cnt_rules']}:dv={dv}"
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
