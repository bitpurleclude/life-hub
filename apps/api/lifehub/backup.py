# -*- coding: utf-8 -*-
"""SQLite 在线备份与原件目录归档工具：真实模式启动/定时任务备份 state.db、ledger.db、agent.db 与 vault/，并按数量轮转保留。"""
from __future__ import annotations

import logging
import sqlite3
import tarfile
from datetime import datetime
from pathlib import Path

from lifehub.infra.db import DEFAULT_BUSY_TIMEOUT_MS

logger = logging.getLogger("lifehub.backup")


def backup_sqlite_db(db_path: Path, backup_dir: Path, *, keep: int = 10) -> Path | None:
    """使用 SQLite 在线 backup() API 拷贝数据库文件并清理超额旧备份。"""
    if not db_path.is_file():
        return None
    backup_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    target = backup_dir / f"{db_path.stem}_{ts}.db"
    src = sqlite3.connect(str(db_path))
    src.execute(f"PRAGMA busy_timeout = {DEFAULT_BUSY_TIMEOUT_MS}")
    dst = sqlite3.connect(str(target))
    dst.execute(f"PRAGMA busy_timeout = {DEFAULT_BUSY_TIMEOUT_MS}")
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


def backup_directory_archive(
    src_dir: Path | None,
    backup_dir: Path,
    *,
    name: str = "vault",
    keep: int = 10,
) -> Path | None:
    """将非空目录原子打包为 .tar.gz 快照（先写临时文件再 rename），并按数量轮转保留最近 keep 份。"""
    if src_dir is None or not src_dir.is_dir():
        return None
    if not any(p.is_file() for p in src_dir.rglob("*")):
        return None

    backup_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    target = backup_dir / f"{name}_{ts}.tar.gz"
    tmp_target = backup_dir / f".{name}_{ts}.tar.gz.tmp"
    try:
        with tarfile.open(tmp_target, "w:gz") as tf:
            tf.add(src_dir, arcname=name)
        tmp_target.replace(target)
    except Exception:
        tmp_target.unlink(missing_ok=True)
        target.unlink(missing_ok=True)
        raise

    if keep > 0:
        existing = sorted(backup_dir.glob(f"{name}_*.tar.gz"))
        for old in existing[:-keep]:
            old.unlink(missing_ok=True)
    return target


def backup_real_databases(
    state_db: Path | None,
    ledger_db: Path | None,
    agent_db: Path | None = None,
    *,
    vault_dir: Path | None = None,
    keep: int = 10,
) -> list[Path]:
    """真实模式启动或定时任务时备份已存在的状态库、账本库、Agent 运行库与 vault 原件目录（cache.db 为可重建缓存，永不纳入备份）。"""
    saved: list[Path] = []
    primary_backup_dir: Path | None = None
    for db_path in (state_db, ledger_db, agent_db):
        if db_path is not None and primary_backup_dir is None:
            primary_backup_dir = db_path.parent / "backup"
        if db_path is None or not db_path.is_file():
            continue
        backup_dir = db_path.parent / "backup"
        try:
            out = backup_sqlite_db(db_path, backup_dir, keep=keep)
            if out is not None:
                saved.append(out)
        except Exception as exc:
            logger.warning("启动备份 %s 失败（已跳过）：%s", db_path, exc)

    if vault_dir is not None:
        vault_backup_dir = primary_backup_dir or (vault_dir.parent / "backup")
        try:
            out = backup_directory_archive(vault_dir, vault_backup_dir, name="vault", keep=keep)
            if out is not None:
                saved.append(out)
        except Exception as exc:
            logger.warning("归档备份目录 %s 失败（已跳过）：%s", vault_dir, exc)

    return saved
