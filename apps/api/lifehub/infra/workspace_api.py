# -*- coding: utf-8 -*-
"""专题工作区路由公共辅助：载荷校验、分桶组装、确定性种子时间戳与标准 CRUD 路由工厂。"""
from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date
import inspect
from pathlib import Path
from typing import Any
import uuid

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ValidationError

from lifehub.api import deps
from lifehub.api.common import ApiError, not_found
from lifehub.settings import Settings
from lifehub.sources import World
from lifehub.state import StateStore


def validate_workspace_payload(
    kind: str,
    raw: dict,
    payload_models: dict[str, type[BaseModel]],
    *,
    domain_label: str,
) -> dict:
    model_cls = payload_models.get(kind)
    if model_cls is None:
        raise ApiError(422, "validation_failed", f"不支持的{domain_label}条目类型：{kind}")
    try:
        parsed = model_cls.model_validate(raw)
    except ValidationError as exc:
        details = [{"field": ".".join(str(x) for x in e["loc"]), "message": e["msg"]} for e in exc.errors()]
        raise ApiError(422, "validation_failed", f"{domain_label}条目字段校验失败", details) from exc
    return parsed.model_dump(by_alias=False)


def seed_now_iso(settings: Settings) -> str | None:
    if settings.fixed_today is not None:
        return f"{settings.fixed_today.isoformat()}T00:00:00"
    return None


def bucket_workspace_entries(
    entries: Sequence[dict[str, Any]],
    bucket_models: dict[str, tuple[str, type[BaseModel]]],
) -> dict[str, list[Any]]:
    """按条目 kind 分桶并校验为对应的输出模型列表。

    Args:
        entries: 状态库返回的工作区条目列表。
        bucket_models: ``{entry_kind: (bucket_key, OutputModelClass)}`` 映射。
    """
    buckets: dict[str, list[Any]] = {bucket_key: [] for bucket_key, _ in bucket_models.values()}
    for rec in entries:
        kind = str(rec.get("kind") or "")
        mapping = bucket_models.get(kind)
        if mapping is None:
            continue
        bucket_key, model_cls = mapping
        common = {
            "id": rec["id"],
            "sort_order": rec["sort_order"],
            "updated_at": rec.get("updated_at"),
        }
        payload = rec.get("payload") or {}
        buckets[bucket_key].append(model_cls.model_validate({**payload, **common}))
    return buckets


@dataclass(frozen=True)
class WorkspaceRouterSpec:
    """标准专题工作区 6 端点路由工厂声明。"""

    prefix: str
    tags: Sequence[str]
    workspace_key: str
    domain_label: str
    profile_in_model: type[BaseModel]
    entry_upsert_model: type[BaseModel]
    workspace_out_model: type[BaseModel]
    payload_models: dict[str, type[BaseModel]]
    default_profile_fn: Callable[..., dict[str, Any]]
    default_entries_fn: Callable[..., list[dict[str, Any]]]
    build_output: Callable[[World, StateStore, dict[str, Any], list[dict[str, Any]], date], Any]
    summaries: dict[str, str] = field(default_factory=dict)
    endpoint_slug: str | None = None


def _bind_default_fn(fn: Callable[..., Any]) -> Callable[[Path | None], Any]:
    sig = inspect.signature(fn)
    positional = [
        p
        for p in sig.parameters.values()
        if p.kind in (
            inspect.Parameter.POSITIONAL_ONLY,
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
            inspect.Parameter.VAR_POSITIONAL,
        )
    ]
    if not positional:
        return lambda _data_root: fn()
    return lambda data_root: fn(data_root)


def create_workspace_router(spec: WorkspaceRouterSpec) -> APIRouter:
    """生成标准专题工作区路由：GET "" / PUT /profile / POST /entries / PUT /entries/{id} / DELETE /entries/{id} / POST /reset。"""
    router = APIRouter(prefix=spec.prefix, tags=list(spec.tags))
    slug = spec.endpoint_slug or spec.workspace_key.replace(".", "_")
    default_profile = _bind_default_fn(spec.default_profile_fn)
    default_entries = _bind_default_fn(spec.default_entries_fn)

    def _validate(kind: str, raw: dict) -> dict:
        return validate_workspace_payload(
            kind,
            raw,
            spec.payload_models,
            domain_label=spec.domain_label,
        )

    def _load_seeded(store: StateStore, settings: Settings) -> tuple[dict, list[dict]]:
        return store.ensure_workspace_seeded(
            spec.workspace_key,
            default_profile(settings.data_root),
            default_entries(settings.data_root),
            now_iso=seed_now_iso(settings),
        )

    def get_workspace(
        w: World = Depends(deps.world),
        store: StateStore = Depends(deps.state),
        today: date = Depends(deps.today),
        settings: Settings = Depends(deps.settings),
    ):
        profile_rec, entries = _load_seeded(store, settings)
        return spec.build_output(w, store, profile_rec, entries, today)

    get_workspace.__name__ = f"get_{slug}_workspace"
    get_workspace.__annotations__ = {
        "w": World,
        "store": StateStore,
        "today": date,
        "settings": Settings,
    }
    router.add_api_route(
        "",
        get_workspace,
        methods=["GET"],
        response_model=spec.workspace_out_model,
        summary=spec.summaries.get("get") or f"获取{spec.domain_label}工作区",
    )

    def update_profile(
        body,
        w: World = Depends(deps.world),
        store: StateStore = Depends(deps.state),
        today: date = Depends(deps.today),
        settings: Settings = Depends(deps.settings),
    ):
        _load_seeded(store, settings)
        profile_rec = store.save_workspace_profile(spec.workspace_key, body.model_dump(by_alias=False))
        entries = store.list_workspace_entries(spec.workspace_key)
        return spec.build_output(w, store, profile_rec, entries, today)

    update_profile.__name__ = f"update_{slug}_profile"
    update_profile.__annotations__ = {
        "body": spec.profile_in_model,
        "w": World,
        "store": StateStore,
        "today": date,
        "settings": Settings,
    }
    router.add_api_route(
        "/profile",
        update_profile,
        methods=["PUT"],
        response_model=spec.workspace_out_model,
        summary=spec.summaries.get("update_profile") or f"更新{spec.domain_label}档案与配置参数",
    )

    def create_entry(
        body,
        w: World = Depends(deps.world),
        store: StateStore = Depends(deps.state),
        today: date = Depends(deps.today),
        settings: Settings = Depends(deps.settings),
    ):
        profile_rec, _entries = _load_seeded(store, settings)
        validated = _validate(body.kind, body.payload)
        entry_id = f"{body.kind}-{uuid.uuid4().hex[:8]}"
        store.save_workspace_entry(
            spec.workspace_key,
            entry_id,
            body.kind,
            validated,
            sort_order=body.sort_order,
        )
        entries = store.list_workspace_entries(spec.workspace_key)
        return spec.build_output(w, store, profile_rec, entries, today)

    create_entry.__name__ = f"create_{slug}_entry"
    create_entry.__annotations__ = {
        "body": spec.entry_upsert_model,
        "w": World,
        "store": StateStore,
        "today": date,
        "settings": Settings,
    }
    router.add_api_route(
        "/entries",
        create_entry,
        methods=["POST"],
        status_code=201,
        response_model=spec.workspace_out_model,
        summary=spec.summaries.get("create_entry") or f"新增{spec.domain_label}条目",
    )

    def update_entry(
        entry_id: str,
        body,
        w: World = Depends(deps.world),
        store: StateStore = Depends(deps.state),
        today: date = Depends(deps.today),
        settings: Settings = Depends(deps.settings),
    ):
        profile_rec, _entries = _load_seeded(store, settings)
        existing = store.get_workspace_entry(spec.workspace_key, entry_id)
        if existing is None:
            raise not_found(f"{spec.domain_label}条目 {entry_id}")
        validated = _validate(body.kind, body.payload)
        store.save_workspace_entry(
            spec.workspace_key,
            entry_id,
            body.kind,
            validated,
            sort_order=body.sort_order,
        )
        entries = store.list_workspace_entries(spec.workspace_key)
        return spec.build_output(w, store, profile_rec, entries, today)

    update_entry.__name__ = f"update_{slug}_entry"
    update_entry.__annotations__ = {
        "entry_id": str,
        "body": spec.entry_upsert_model,
        "w": World,
        "store": StateStore,
        "today": date,
        "settings": Settings,
    }
    router.add_api_route(
        "/entries/{entry_id}",
        update_entry,
        methods=["PUT"],
        response_model=spec.workspace_out_model,
        summary=spec.summaries.get("update_entry") or f"更新指定{spec.domain_label}条目",
    )

    def delete_entry(
        entry_id: str,
        w: World = Depends(deps.world),
        store: StateStore = Depends(deps.state),
        today: date = Depends(deps.today),
        settings: Settings = Depends(deps.settings),
    ):
        profile_rec, _entries = _load_seeded(store, settings)
        if not store.delete_workspace_entry(spec.workspace_key, entry_id):
            raise not_found(f"{spec.domain_label}条目 {entry_id}")
        entries = store.list_workspace_entries(spec.workspace_key)
        return spec.build_output(w, store, profile_rec, entries, today)

    delete_entry.__name__ = f"delete_{slug}_entry"
    delete_entry.__annotations__ = {
        "entry_id": str,
        "w": World,
        "store": StateStore,
        "today": date,
        "settings": Settings,
    }
    router.add_api_route(
        "/entries/{entry_id}",
        delete_entry,
        methods=["DELETE"],
        response_model=spec.workspace_out_model,
        summary=spec.summaries.get("delete_entry") or f"删除指定{spec.domain_label}条目",
    )

    def reset_workspace(
        w: World = Depends(deps.world),
        store: StateStore = Depends(deps.state),
        today: date = Depends(deps.today),
        settings: Settings = Depends(deps.settings),
    ):
        profile_rec, entries = store.reset_workspace(
            spec.workspace_key,
            default_profile(settings.data_root),
            default_entries(settings.data_root),
            now_iso=seed_now_iso(settings),
        )
        return spec.build_output(w, store, profile_rec, entries, today)

    reset_workspace.__name__ = f"reset_{slug}_workspace"
    reset_workspace.__annotations__ = {
        "w": World,
        "store": StateStore,
        "today": date,
        "settings": Settings,
    }
    router.add_api_route(
        "/reset",
        reset_workspace,
        methods=["POST"],
        response_model=spec.workspace_out_model,
        summary=spec.summaries.get("reset") or f"恢复{spec.domain_label}默认模板",
    )

    return router
