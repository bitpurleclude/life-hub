# -*- coding: utf-8 -*-
"""接口公共约定。

- JSON 字段与查询参数一律驼峰命名；Python 侧写蛇形，序列化时自动转。
- 不包外壳：成功直接返回数据对象；失败返回 {"error": {"code", "message", "requestId", "details"}}。
- 金额单位一律为元；比例用小数；日期 YYYY-MM-DD，月份 YYYY-MM。
"""
from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import Query
from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel
from starlette.requests import Request


def _title(name: str, _info) -> str:
    """交互文档里的字段标题：duplicate_of → Duplicate Of（默认会拼成 Duplicateof）。"""
    return " ".join(part.capitalize() for part in name.split("_"))


class CamelModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, serialize_by_alias=True, extra="forbid",
                              field_title_generator=_title)


class ErrorOut(CamelModel):
    code: str
    message: str
    request_id: str | None = None
    details: Any = None


class ErrorBody(CamelModel):
    error: ErrorOut


class ApiError(Exception):
    """带错误码的业务异常，由 main.py 统一转成 JSON。"""

    def __init__(self, status: int, code: str, message: str, details: Any = None):
        super().__init__(message)
        self.status, self.code, self.message, self.details = status, code, message, details


def not_found(what: str) -> ApiError:
    return ApiError(404, "not_found", f"找不到{what}")


def ledger_not_connected() -> ApiError:
    return ApiError(501, "ledger_not_connected", "账本还没并入本系统：记账接口目前只在演示模式下有数据")


def source_invalid(errors: list[str]) -> ApiError:
    return ApiError(503, "source_invalid", "源文件有结构错误，请先跑 python -m lifehub check", errors)


def request_id(request: Request) -> str:
    return request.headers.get("x-request-id") or uuid.uuid4().hex[:12]


def q(model: type[BaseModel]) -> Any:
    """把一个 CamelModel 声明成查询参数组。"""
    return Annotated[model, Query()]


def days_left(deadline, today) -> int | None:
    return None if deadline is None else (deadline - today).days
