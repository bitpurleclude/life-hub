# -*- coding: utf-8 -*-
"""Singleflight 并发防击穿合并器：同一时刻对同一 Cache Key 仅执行一次底层计算。"""
from __future__ import annotations

import threading
from collections.abc import Callable
from typing import TypeVar

T = TypeVar("T")


class _Call:
    def __init__(self) -> None:
        self.event = threading.Event()
        self.value: object = None
        self.error: BaseException | None = None


class Singleflight:
    """线程安全的请求合并器，防止并发请求同时击穿缓存或重复调用外部接口。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._inflight: dict[str, _Call] = {}

    def do(self, key: str, fn: Callable[[], T]) -> tuple[T, bool]:
        """执行或等待同 key 的在途调用，返回 (result, shared)。"""
        with self._lock:
            existing = self._inflight.get(key)
            if existing is None:
                call = _Call()
                self._inflight[key] = call
                leader = True
            else:
                call = existing
                leader = False

        if not leader:
            call.event.wait()
            if call.error is not None:
                raise call.error
            return call.value, True  # type: ignore[return-value]

        try:
            call.value = fn()
        except BaseException as exc:
            call.error = exc
            raise
        finally:
            with self._lock:
                self._inflight.pop(key, None)
            call.event.set()
        return call.value, False  # type: ignore[return-value]
