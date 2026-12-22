# -*- coding: utf-8 -*-
"""用车手账默认档案与筹备规划种子模板加载器（从 YAML 模板读取，支持数据仓覆写）。"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from lifehub.core.workspace_common import load_workspace_template

_TEMPLATE_NAME = "car_garage"
_DATA_OVERRIDE_RELPATH = "买车/数据/用车模板.yaml"


def default_car_garage_profile(data_root: Path | None = None) -> dict[str, Any]:
    """返回 15 万级纯电家用五座车筹备规划的默认档案模板（支持数据仓 YAML 覆写）。"""
    profile, _entries = load_workspace_template(
        _TEMPLATE_NAME,
        data_root=data_root,
        override_relpath=_DATA_OVERRIDE_RELPATH,
    )
    return profile


def default_car_garage_entries(data_root: Path | None = None) -> list[dict[str, Any]]:
    """返回用车手账默认模板条目（14 避坑 + 12 配件 + 4 提车清单阶段 + 5 周期提醒；支持数据仓覆写）。"""
    _profile, entries = load_workspace_template(
        _TEMPLATE_NAME,
        data_root=data_root,
        override_relpath=_DATA_OVERRIDE_RELPATH,
    )
    return entries
