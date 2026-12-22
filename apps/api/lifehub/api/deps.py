# -*- coding: utf-8 -*-
"""接口的公共依赖：从 app.state 取配置、源、状态库、账本。"""
from __future__ import annotations

from datetime import date

from fastapi import Request

from lifehub.api.common import ledger_not_connected, source_invalid
from lifehub.ledger import Ledger
from lifehub.settings import Settings
from lifehub.sources import World, get_world
from lifehub.state import StateStore


def settings(request: Request) -> Settings:
    return request.app.state.settings


def today(request: Request) -> date:
    s = settings(request)
    return s.fixed_today or date.today()


def world(request: Request) -> World:
    s = settings(request)
    return get_world(s.data_root, s.demo)


def state(request: Request) -> StateStore:
    return request.app.state.state


def ledger_manager(request: Request):
    return getattr(request.app.state, "ledger_manager", None)


def radar_runner(request: Request):
    return request.app.state.radar_runner


def radar_scheduler(request: Request):
    return request.app.state.radar_scheduler


def statement_runner(request: Request):
    return request.app.state.statement_runner


def bill_pipeline(request: Request):
    return request.app.state.bill_pipeline


def cache_store(request: Request):
    return request.app.state.cache_store


def epoch_bus(request: Request):
    return request.app.state.epoch_bus


def snapshots(request: Request):
    return request.app.state.snapshots


def spillover(request: Request):
    return request.app.state.spillover


def agent_store(request: Request):
    return request.app.state.agent_store


def tool_gateway(request: Request):
    return request.app.state.tool_gateway


def agent_runtime(request: Request):
    return request.app.state.agent_runtime


def proactive_engine(request: Request):
    return request.app.state.proactive_engine


def proactive_scheduler(request: Request):
    return request.app.state.proactive_scheduler


def feishu_adapter(request: Request):
    return request.app.state.feishu_adapter


def vault_manager(request: Request):
    return request.app.state.vault_manager


def evolution_engine(request: Request):
    return request.app.state.evolution_engine


def edge_manager(request: Request):
    return request.app.state.edge_manager


def ledger_optional(request: Request) -> Ledger | None:
    """总控台这类接口用：账本没接入时返回 None，由调用方降级，不报错。真实模式下支持免重启热重载。"""
    mgr = getattr(request.app.state, "ledger_manager", None)
    if mgr is not None:
        led = mgr.get()
        request.app.state.ledger = led
        return led
    return request.app.state.ledger


def ledger(request: Request) -> Ledger:
    led = ledger_optional(request)
    if led is None:
        raise ledger_not_connected()
    return led


def need(w: World, *attrs: str, matter: str | tuple[str, ...] | None = None) -> None:
    """接口依赖的源缺失或有结构错误时，报 503 并只检查与本事项相关的错误，不让单个事项的错误拖垮全站。"""
    missing = [a for a in attrs if not getattr(w, a, None)]
    if matter is None:
        relevant_errors = list(w.errors)
    elif isinstance(matter, str):
        relevant_errors = w.errors_for(matter)
    else:
        seen: list[str] = list(w.errors_by_matter.get(None, ()))
        for m in matter:
            for e in w.errors_by_matter.get(m, ()):
                if e not in seen:
                    seen.append(e)
        relevant_errors = seen
    if missing or relevant_errors:
        raise source_invalid(relevant_errors + [f"缺少源数据：{a}" for a in missing])
