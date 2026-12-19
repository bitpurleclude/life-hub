# -*- coding: utf-8 -*-
"""进程内轻量后台轮询调度基类：支持唤醒与优雅退出，零外部依赖。"""
from __future__ import annotations

import logging
import threading


class IntervalScheduler:
    """单线程守护轮询基类：子类只需实现 `_should_start()` 与 `tick_once()`。"""

    def __init__(self, *, name: str, tick_seconds: int = 30, logger: logging.Logger | None = None):
        self._name = name
        self.tick_seconds = max(5, int(tick_seconds))
        self._logger = logger or logging.getLogger("lifehub.scheduler")
        self._stop_event = threading.Event()
        self._wake_event = threading.Event()
        self._thread: threading.Thread | None = None

    def _should_start(self) -> bool:
        return True

    def _on_started(self) -> None:
        self._logger.info("%s 已启动（tick=%ss）", self._name, self.tick_seconds)

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        if not self._should_start():
            return
        self._stop_event.clear()
        self._wake_event.clear()
        self._thread = threading.Thread(target=self._loop, name=self._name, daemon=True)
        self._thread.start()
        self._on_started()

    def stop(self) -> None:
        self._stop_event.set()
        self._wake_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=3)

    def wake(self) -> None:
        """配置更新后立刻唤醒检查下一次调度。"""
        self._wake_event.set()

    def _loop(self) -> None:
        while not self._stop_event.is_set():
            self._wake_event.wait(timeout=self.tick_seconds)
            self._wake_event.clear()
            if self._stop_event.is_set():
                break
            try:
                self.tick_once()
            except Exception as exc:  # pragma: no cover - 后台保活
                self._logger.warning("%s 轮询异常：%s", self._name, exc)

    def tick_once(self):  # pragma: no cover - 由子类实现
        raise NotImplementedError
