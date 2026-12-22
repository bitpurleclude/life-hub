# -*- coding: utf-8 -*-
"""专题工作区公共纯函数与模板加载器：避坑/阶段进度汇总、YAML 模板加载与数据仓覆写。"""
from __future__ import annotations

import copy
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

_TEMPLATES_DIR = Path(__file__).resolve().parents[1] / "templates" / "workspaces"


def _strip_comments(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: _strip_comments(v) for k, v in obj.items() if k != "_comment"}
    if isinstance(obj, list):
        return [_strip_comments(v) for v in obj]
    return obj


@lru_cache(maxsize=32)
def _load_yaml_cached(path_str: str, mtime_ns: int) -> dict[str, Any]:
    del mtime_ns  # 仅作为缓存失效键，避免修改覆写文件后读到旧内容
    raw = yaml.safe_load(Path(path_str).read_text(encoding="utf-8"))
    cleaned = _strip_comments(raw)
    return cleaned if isinstance(cleaned, dict) else {}


def _read_yaml_dict(path: Path) -> dict[str, Any]:
    stat = path.stat()
    return _load_yaml_cached(str(path.resolve()), stat.st_mtime_ns)


def load_workspace_template(
    template_name: str,
    *,
    data_root: Path | None = None,
    override_relpath: str | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """加载内置工作区 YAML 模板；若数据仓提供覆写文件则合并 profile 并按需替换 entries。

    返回深拷贝，调用方可安全修改而不污染内存缓存。
    """
    builtin_path = _TEMPLATES_DIR / f"{template_name}.yaml"
    base = _read_yaml_dict(builtin_path)
    base_profile = base.get("profile") if isinstance(base.get("profile"), dict) else {}
    base_entries = base.get("entries") if isinstance(base.get("entries"), list) else []

    profile: dict[str, Any] = base_profile
    entries: list[dict[str, Any]] = base_entries

    if data_root is not None and override_relpath:
        override_path = Path(data_root) / override_relpath
        if override_path.is_file():
            override = _read_yaml_dict(override_path)
            if isinstance(override.get("profile"), dict):
                profile = {**base_profile, **override["profile"]}
            if isinstance(override.get("entries"), list):
                entries = override["entries"]

    return copy.deepcopy(profile), copy.deepcopy(entries)


def summarize_pitfalls_and_stages(
    entries: Sequence[dict[str, Any]],
    *,
    stage_kind: str,
) -> dict[str, int]:
    """汇总工作区的避坑条目与阶段/清单勾选进度（纯函数）。"""
    pitfall_total = 0
    pitfall_redline_count = 0
    pitfall_checked_count = 0

    stage_total = 0
    stage_done_count = 0
    checklist_total = 0
    checklist_checked_count = 0

    for entry in entries:
        if not isinstance(entry, dict):
            continue
        kind = entry.get("kind")
        payload = entry.get("payload")
        if not isinstance(payload, dict):
            payload = {}

        if kind == "pitfall":
            pitfall_total += 1
            if payload.get("severity") == "redline":
                pitfall_redline_count += 1
            if bool(payload.get("checked")):
                pitfall_checked_count += 1
        elif kind == stage_kind:
            stage_total += 1
            if payload.get("status") == "done":
                stage_done_count += 1
            items = payload.get("checklist")
            if isinstance(items, list):
                for item in items:
                    if not isinstance(item, dict):
                        continue
                    checklist_total += 1
                    if bool(item.get("checked")):
                        checklist_checked_count += 1

    return {
        "pitfall_total": pitfall_total,
        "pitfall_redline_count": pitfall_redline_count,
        "pitfall_checked_count": pitfall_checked_count,
        "stage_total": stage_total,
        "stage_done_count": stage_done_count,
        "checklist_total": checklist_total,
        "checklist_checked_count": checklist_checked_count,
    }
