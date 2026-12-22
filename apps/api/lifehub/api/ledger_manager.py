# -*- coding: utf-8 -*-
"""真实模式下的免重启账本管理器（接口层组件）。

职责：
1. 自动监听运行期上传归档目录（LIFEHUB_REPORTS_DIR）与仓库只读归档目录（收支/报表/）下的最新报表，文件变化时热重导并安全切换连接；
2. 仅在外部原子替换 ledger.db（inode 变化）或主动重导时重开连接，避免普通 SQLite 写操作触发无意义的频繁重连与全表扫描；
3. 重导替换 db_path 与清理 -wal/-shm 前先加锁安全关闭旧连接（失败则安全重开旧库），杜绝 WAL sidecar unlink 竞态与并发报 Cannot operate on a closed database；
4. 上传文件先落盘到 .lifehub/inbox/，校验合法且不重名后才移入 upload_dir，绝不污染只读 git 仓库；
5. 支持将 on_ledger_change 回调透传给 Ledger 及热切换/外部替换路径，自动推进 ledger Epoch。
"""
from __future__ import annotations

import hashlib
import logging
import shutil
import threading
import zipfile
from collections.abc import Callable
from pathlib import Path

from lifehub.infra.db import open_sqlite
from lifehub.ledger import Ledger, connect

logger = logging.getLogger(__name__)


class FileExistsConflictError(ValueError):
    """上传同名文件冲突（接口层映射为 HTTP 409）。"""


class InvalidUploadError(ValueError):
    """上传文件内容校验失败（接口层映射为 HTTP 422）。"""


class LedgerManager:
    def __init__(
        self,
        db_path: Path,
        reports_dir: Path | None = None,
        *,
        upload_dir: Path | None = None,
        on_ledger_change: Callable[[], None] | None = None,
    ):
        self.db_path = Path(db_path)
        self.reports_dir = Path(reports_dir) if reports_dir is not None else None
        self.upload_dir = Path(upload_dir) if upload_dir is not None else self.reports_dir
        self._on_ledger_change: Callable[[], None] | None = on_ledger_change
        self._lock = threading.RLock()
        self._ledger: Ledger | None = None
        self._db_id: tuple[int, int] | None = None
        self._archive_sig: tuple | None = None
        self._failed_archive_sig: tuple | None = None
        self._last_import_error: str | None = None
        self._inbox: list[dict] = []

    def set_on_ledger_change(self, callback: Callable[[], None] | None) -> None:
        with self._lock:
            self._on_ledger_change = callback
            if self._ledger is not None:
                self._ledger.set_on_write_callback(callback)

    def _notify_change(self) -> None:
        cb = self._on_ledger_change
        if cb is not None:
            try:
                cb()
            except Exception:
                logger.warning("ledger_manager on_ledger_change callback failed", exc_info=True)

    @property
    def last_import_error(self) -> str | None:
        return self._last_import_error

    @staticmethod
    def _file_sig(p: Path | None) -> tuple[int, int, int] | None:
        if p is None or not p.is_file():
            return None
        st = p.stat()
        return (st.st_ino, st.st_mtime_ns, st.st_size)

    @staticmethod
    def _db_identity(p: Path | None) -> tuple[int, int] | None:
        """只追踪设备号与 inode，区分“外部原子替换文件”和“进程内正常 SQLite 写入”。"""
        if p is None or not p.is_file():
            return None
        st = p.stat()
        return (st.st_dev, st.st_ino)

    def _archive_dirs(self) -> list[Path]:
        dirs: list[Path] = []
        for d in (self.upload_dir, self.reports_dir):
            if d is None:
                continue
            resolved = d.resolve()
            if all(existing.resolve() != resolved for existing in dirs):
                dirs.append(d)
        return dirs

    def _latest_archive(self) -> tuple[Path | None, Path | None]:
        xlsxs: list[Path] = []
        zips: list[Path] = []
        upload_resolved = self.upload_dir.resolve() if self.upload_dir is not None else None
        for d in self._archive_dirs():
            if not d.is_dir():
                continue
            xlsxs.extend(d.glob("统一收支报表_*.xlsx"))
            zips.extend(d.glob("AI复核包_*.zip"))

        def _sort_key(p: Path) -> tuple[str, int]:
            in_upload = 1 if (upload_resolved is not None and p.parent.resolve() == upload_resolved) else 0
            return (p.name, in_upload)

        xlsxs.sort(key=_sort_key)
        zips.sort(key=_sort_key)
        return (xlsxs[-1] if xlsxs else None), (zips[-1] if zips else None)

    def _current_archive_sig(self) -> tuple:
        xlsx, rzip = self._latest_archive()
        return (
            str(xlsx) if xlsx else None,
            self._file_sig(xlsx),
            str(rzip) if rzip else None,
            self._file_sig(rzip),
        )

    def _list_report_files(self) -> list[dict]:
        seen_names: set[str] = set()
        files: list[dict] = []
        for d in self._archive_dirs():
            if not d.is_dir():
                continue
            for fp in sorted(d.iterdir()):
                if fp.is_file() and fp.suffix.lower() in {".xlsx", ".zip"} and fp.name not in seen_names:
                    seen_names.add(fp.name)
                    files.append({
                        "name": fp.name,
                        "size_bytes": fp.stat().st_size,
                        "kind": "excel" if fp.suffix.lower() == ".xlsx" else "review_pack",
                        "demo": False,
                    })
        files.sort(key=lambda item: item["name"])
        return files

    def _close_ledger(self, led: Ledger | None) -> None:
        if led is not None:
            led.close()

    def _close_current(self) -> None:
        self._close_ledger(self._ledger)
        self._ledger = None
        self._db_id = None

    def _reopen(self, *, notify: bool = False) -> Ledger | None:
        if not self.db_path.is_file():
            self._close_current()
            return None
        new_led = connect(self.db_path, on_write=self._on_ledger_change)
        new_led.files = self._list_report_files()
        new_led.inbox = self._inbox
        old_led = self._ledger
        self._ledger = new_led
        self._db_id = self._db_identity(self.db_path)
        self._close_ledger(old_led)
        if notify:
            self._notify_change()
        return new_led

    def _latest_imported_sha(self) -> str | None:
        if not self.db_path.is_file():
            return None
        sql = "SELECT sha256 FROM imports WHERE orig_name LIKE '统一收支报表_%.xlsx' ORDER BY id DESC LIMIT 1"
        led = self._ledger
        if led is not None:
            try:
                row = led.q1(sql)
                return row["sha256"] if row else None
            except Exception:
                return None
        conn = open_sqlite(self.db_path, check_same_thread=False)
        try:
            row = conn.execute(sql).fetchone()
            return row["sha256"] if row else None
        except Exception:
            return None
        finally:
            conn.close()

    def sync_from_archive(self, *, force: bool = True) -> dict:
        """从归档目录热重导并切换数据库连接：先校验归档，再安全关旧连接后原子替换 db_path，失败时自动恢复旧连接。"""
        from lifehub.ledger_import import import_from_archive, validate_archive_xlsx

        with self._lock:
            xlsx, rzip = self._latest_archive()
            if xlsx is None:
                dirs_label = " / ".join(str(d) for d in self._archive_dirs()) or str(self.reports_dir)
                raise ValueError(f"归档目录 {dirs_label} 下未找到 统一收支报表_*.xlsx")
            sha = hashlib.sha256(xlsx.read_bytes()).hexdigest()
            if not force and self.db_path.is_file() and self._latest_imported_sha() == sha:
                self._archive_sig = self._current_archive_sig()
                self._failed_archive_sig = None
                self._last_import_error = None
                if self._ledger is not None:
                    self._ledger.files = self._list_report_files()
                return {
                    "status": "ok",
                    "message": f"当前账本已是最新归档报表 {xlsx.name}，无需重复导入",
                    "rows_new": 0,
                    "rows_dup": 0,
                    "unclaimed_edits": 0,
                }

            # 先校验归档可读，坏文件直接抛错，避免无谓关闭现有连接
            validate_archive_xlsx(xlsx)

            # 在替换 db_path 与 unlink -wal/-shm 之前关闭旧连接，杜绝 WAL sidecar 竞态
            had_ledger = self._ledger is not None
            self._close_current()
            try:
                info = import_from_archive(self.db_path, xlsx, rzip)
            except Exception:
                if had_ledger and self.db_path.is_file():
                    self._reopen(notify=False)
                raise

            self._reopen(notify=True)
            self._inbox.clear()
            self._archive_sig = self._current_archive_sig()
            self._failed_archive_sig = None
            self._last_import_error = None
            unclaimed = int(info.get("unclaimed_edits", 0))
            msg = f"已免重启热导入 {xlsx.name}（{info['date_from']} ~ {info['date_to']}，共 {info['transactions']} 笔，人工修订与规则已保留）"
            if unclaimed > 0:
                msg += f"；另有 {unclaimed} 条历史人工修订未匹配到对应流水"
            return {
                "status": "ok",
                "message": msg,
                "rows_new": int(info["transactions"]),
                "rows_dup": 0,
                "unclaimed_edits": unclaimed,
            }

    def add_uploaded_file(self, filename: str, data: bytes, platform: str) -> dict:
        """安全上传：一律先落盘到 inbox；同名报 409；归档文件校验能解析后才移入 upload_dir。"""
        from lifehub.ledger_import import validate_archive_xlsx

        safe_name = Path(filename or "未命名").name
        inbox_dir = self.db_path.parent / "inbox"
        target_dir = self.upload_dir
        with self._lock:
            inbox_dir.mkdir(parents=True, exist_ok=True)
            is_archive_xlsx = (
                target_dir is not None
                and safe_name.startswith("统一收支报表_")
                and safe_name.lower().endswith(".xlsx")
            )
            is_archive_zip = (
                target_dir is not None
                and safe_name.startswith("AI复核包_")
                and safe_name.lower().endswith(".zip")
            )
            is_archive = is_archive_xlsx or is_archive_zip

            inbox_target = inbox_dir / safe_name
            if inbox_target.exists():
                raise FileExistsConflictError(f"待处理区已存在同名文件：{safe_name}")
            if is_archive:
                for d in self._archive_dirs():
                    if (d / safe_name).exists():
                        raise FileExistsConflictError(f"归档目录已存在同名文件：{safe_name}，拒绝直接覆盖")

            inbox_target.write_bytes(data)
            try:
                if is_archive_xlsx:
                    validate_archive_xlsx(inbox_target)
                elif is_archive_zip:
                    with zipfile.ZipFile(inbox_target) as zf:
                        if zf.testzip() is not None:
                            raise ValueError("压缩包校验损坏")
            except Exception as exc:
                inbox_target.unlink(missing_ok=True)
                raise InvalidUploadError(f"{safe_name} 内容校验失败：{exc}") from exc

            if is_archive and target_dir is not None:
                target_dir.mkdir(parents=True, exist_ok=True)
                shutil.move(str(inbox_target), str(target_dir / safe_name))

            item = {"name": safe_name, "size_bytes": len(data), "platform": platform, "status": "ready"}
            self._inbox = [x for x in self._inbox if x["name"] != safe_name] + [item]
            if self._ledger is not None:
                self._ledger.files = self._list_report_files()
                self._ledger.inbox = self._inbox
            return item

    def get(self) -> Ledger | None:
        """每次请求调用：O(1) 检测归档目录与 ledger.db inode 变化，必要时热导入或热重连；失败时保留旧库不重复重试。"""
        with self._lock:
            arch_sig = self._current_archive_sig()
            if arch_sig != self._archive_sig and arch_sig != self._failed_archive_sig:
                xlsx, _ = self._latest_archive()
                if xlsx is not None:
                    sha = hashlib.sha256(xlsx.read_bytes()).hexdigest()
                    if not self.db_path.is_file() or self._latest_imported_sha() != sha:
                        try:
                            self.sync_from_archive(force=True)
                            return self._ledger
                        except Exception as exc:
                            self._last_import_error = f"自动导入 {xlsx.name} 失败：{exc}"
                            self._failed_archive_sig = arch_sig
                            logger.warning("账本自动热重导失败，保留现有账本连接：%s", exc)
                            if self._ledger is not None:
                                return self._ledger
                if arch_sig != self._failed_archive_sig:
                    self._archive_sig = arch_sig
                    if self._ledger is not None:
                        self._ledger.files = self._list_report_files()

            cur_id = self._db_identity(self.db_path)
            if cur_id is None:
                self._close_current()
                return None
            if self._ledger is None or self._db_id != cur_id:
                replaced = self._db_id is not None and self._db_id != cur_id
                return self._reopen(notify=replaced)
            return self._ledger
