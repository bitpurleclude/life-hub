# -*- coding: utf-8 -*-
"""L3 大结果溢出缓存管理器（Spillover）：超阈值结果自动压缩落盘，LLM 通过 ref_id 二次下钻。"""
from __future__ import annotations

import json
import uuid
from typing import Any

from lifehub.cache.store import CacheStore

SPILLOVER_BYTES_THRESHOLD = 4096
SPILLOVER_ROWS_THRESHOLD = 30
SPILLOVER_SAMPLE_ROWS = 10


class SpilloverManager:
    def __init__(
        self,
        store: CacheStore,
        *,
        bytes_threshold: int = SPILLOVER_BYTES_THRESHOLD,
        rows_threshold: int = SPILLOVER_ROWS_THRESHOLD,
        sample_rows: int = SPILLOVER_SAMPLE_ROWS,
    ) -> None:
        self.store = store
        self.bytes_threshold = max(512, int(bytes_threshold))
        self.rows_threshold = max(5, int(rows_threshold))
        self.sample_rows = max(1, int(sample_rows))

    def maybe_spill(
        self,
        *,
        tool_name: str,
        rows: list[dict[str, Any]],
        summary: dict[str, Any],
        extra: dict[str, Any] | None = None,
        ttl_seconds: int = 7200,
    ) -> tuple[dict[str, Any], str | None]:
        """当行数或体积超阈值时压缩落盘并返回精简摘要信封；否则直接原样返回。"""
        base = {"spilled": False, "total_rows": len(rows), "summary": summary, "rows": rows}
        if extra:
            base.update(extra)
        serialized = json.dumps(base, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if len(rows) <= self.rows_threshold and len(serialized) <= self.bytes_threshold:
            return base, None

        ref_id = f"ref_{uuid.uuid4().hex[:16]}"
        schema = sorted({k for r in rows[:20] if isinstance(r, dict) for k in r.keys()})
        self.store.put_spillover(
            ref_id=ref_id,
            tool_name=tool_name,
            rows=rows,
            schema=schema,
            summary=summary,
            ttl_seconds=ttl_seconds,
        )
        self.store.record_metric(
            "L3_SPILL",
            hit=True,
            saved_tokens_est=max(0, (len(serialized) - 1024) // 3),
        )
        envelope: dict[str, Any] = {
            "spilled": True,
            "ref_id": ref_id,
            "total_rows": len(rows),
            "schema": schema,
            "summary": summary,
            "sample_rows": rows[: self.sample_rows],
            "hint": "结果体较大已进入溢出缓存。如需精确筛选、排序、分组或翻页，请调用 system.inspect_spillover_ref",
        }
        if extra:
            envelope.update(extra)
        return envelope, ref_id

    def inspect(
        self,
        ref_id: str,
        *,
        equals: dict[str, Any] | None = None,
        contains: str | None = None,
        min_value: dict[str, float] | None = None,
        max_value: dict[str, float] | None = None,
        sort_by: str | None = None,
        descending: bool = False,
        group_by: str | None = None,
        sum_field: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> dict[str, Any]:
        blob = self.store.get_spillover(ref_id)
        if blob is None:
            raise KeyError(f"溢出缓存 {ref_id} 不存在或已过期，请重新执行原查询工具")

        rows: list[dict[str, Any]] = list(blob["rows"])
        if equals:
            for k, expected in equals.items():
                rows = [r for r in rows if r.get(k) == expected]
        if contains:
            needle = contains.strip().lower()
            if needle:
                rows = [
                    r
                    for r in rows
                    if needle in json.dumps(r, ensure_ascii=False).lower()
                ]
        if min_value:
            for k, lo in min_value.items():
                rows = [
                    r
                    for r in rows
                    if isinstance(r.get(k), (int, float)) and float(r[k]) >= float(lo)
                ]
        if max_value:
            for k, hi in max_value.items():
                rows = [
                    r
                    for r in rows
                    if isinstance(r.get(k), (int, float)) and float(r[k]) <= float(hi)
                ]

        if group_by:
            buckets: dict[str, dict[str, Any]] = {}
            for r in rows:
                gk = str(r.get(group_by) if r.get(group_by) is not None else "未分组")
                b = buckets.setdefault(gk, {"key": gk, "count": 0, "sum": 0.0})
                b["count"] += 1
                if sum_field and isinstance(r.get(sum_field), (int, float)):
                    b["sum"] = round(b["sum"] + float(r[sum_field]), 2)
            groups = sorted(
                buckets.values(),
                key=lambda x: (abs(x["sum"]) if sum_field else x["count"]),
                reverse=True,
            )
            return {
                "ref_id": ref_id,
                "tool_name": blob["tool_name"],
                "matched_rows": len(rows),
                "group_by": group_by,
                "sum_field": sum_field,
                "groups": groups[:50],
            }

        if sort_by:
            rows.sort(
                key=lambda r: (
                    r.get(sort_by) is None,
                    r.get(sort_by) if isinstance(r.get(sort_by), (int, float, str)) else str(r.get(sort_by)),
                ),
                reverse=descending,
            )

        p = max(1, int(page))
        ps = max(1, min(50, int(page_size)))
        start = (p - 1) * ps
        return {
            "ref_id": ref_id,
            "tool_name": blob["tool_name"],
            "total_rows": blob["total_rows"],
            "matched_rows": len(rows),
            "page": p,
            "page_size": ps,
            "rows": rows[start : start + ps],
        }
