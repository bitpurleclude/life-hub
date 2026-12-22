# -*- coding: utf-8 -*-
"""装修全案默认档案与毛坯刚需新房种子模板加载器（从 YAML 模板读取，支持数据仓覆写）。"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from lifehub.core.workspace_common import load_workspace_template

_TEMPLATE_NAME = "house_renovation"
_DATA_OVERRIDE_RELPATH = "房产/数据/装修模板.yaml"


def default_renovation_profile(data_root: Path | None = None) -> dict[str, Any]:
    """返回约 75㎡ 毛坯刚需新房的默认装修画像配置（支持数据仓 YAML 覆写）。"""
    profile, _entries = load_workspace_template(
        _TEMPLATE_NAME,
        data_root=data_root,
        override_relpath=_DATA_OVERRIDE_RELPATH,
    )
    return profile


def default_renovation_entries(data_root: Path | None = None) -> list[dict[str, Any]]:
    """返回约 75㎡ 毛坯刚需新房的默认全案条目（16 避坑 + 16 清单 + 8 流程 + 6 笔记；支持数据仓覆写）。"""
    _profile, entries = load_workspace_template(
        _TEMPLATE_NAME,
        data_root=data_root,
        override_relpath=_DATA_OVERRIDE_RELPATH,
    )
    return entries
