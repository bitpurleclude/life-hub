# -*- coding: utf-8 -*-
"""专题工作区路由公共辅助：条目载荷校验与确定性种子时间戳。"""
from __future__ import annotations

from pydantic import BaseModel, ValidationError

from lifehub.api.common import ApiError
from lifehub.settings import Settings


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
