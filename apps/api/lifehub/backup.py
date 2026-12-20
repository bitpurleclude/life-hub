# -*- coding: utf-8 -*-
"""SQLite 在线备份工具：真实模式启动时自动备份 state.db 与 ledger.db，并按数量轮转保留。"""
from __future__ import annotations

import logging
import sqlite3
from datetime import datetime
from pathlib import Path

logger = logging.getLogger("lifehub.backup")


def backup_sqlite_db(db_path: Path, backup_dir: Path, *, keep: int = 10) -> Path | None:
    """使用 SQLite 在线 backup() API 拷贝数据库文件并清理超额旧备份。"""
    if not db_path.is_file():
        return None
    backup_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    target = backup_dir / f"{db_path.stem}_{ts}.db"
    src = sqlite3.connect(str(db_path))
    src.execute("PRAGMA busy_timeout = 5000")
    dst = sqlite3.connect(str(target))
    dst.execute("PRAGMA busy_timeout = 5000")
    try:
        src.backup(dst)
        dst.commit()
    except Exception:
        target.unlink(missing_ok=True)
        raise
    finally:
        dst.close()
        src.close()

    # 按文件名（含时间戳）保留最近 keep 份
    if keep > 0:
        existing = sorted(backup_dir.glob(f"{db_path.stem}_*.db"))
        for old in existing[:-keep]:
            old.unlink(missing_ok=True)
    return target


def backup_real_databases(
    state_db: Path | None,
    ledger_db: Path | None,
    agent_db: Path | None = None,
    *,
    keep: int = 10,
) -> list[Path]:
    """真实模式启动时备份已存在的状态库、账本库与 Agent 运行库（cache.db 为可重建缓存，永不纳入备份）。"""
    saved: list[Path] = []
    for db_path in (state_db, ledger_db, agent_db):
        if db_path is None or not db_path.is_file():
            continue
        backup_dir = db_path.parent / "backup"
        try:
            out = backup_sqlite_db(db_path, backup_dir, keep=keep)
            if out is not None:
                saved.append(out)
        except Exception as exc:
            logger.warning("启动备份 %s 失败（已跳过）：%s", db_path, exc)
    return saved
