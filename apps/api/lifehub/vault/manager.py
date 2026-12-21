# -*- coding: utf-8 -*-
"""轻量文档域资料库管理器：安全入库、L4 CAS 复用、体检趋势聚合与演示数据初始化。"""
from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from lifehub.agent.db import AgentStore
from lifehub.cache.epoch import EpochBus
from lifehub.cache.store import CacheStore
from lifehub.vault.cas import VaultCasCache
from lifehub.vault.parsers import PARSER_VERSION

ALLOWED_DOMAINS = ("health", "insurance", "subscription", "general")
_CUSTOM_DOMAIN_RE = re.compile(r"^[a-z0-9_\u4e00-\u9fff-]{1,24}$")

VAULT_SCHEMA = """
CREATE TABLE IF NOT EXISTS vault_documents (
  id              TEXT PRIMARY KEY,
  domain          TEXT NOT NULL,
  filename        TEXT NOT NULL,
  safe_rel_path   TEXT NOT NULL DEFAULT '',
  sha256          TEXT NOT NULL,
  size_bytes      INTEGER NOT NULL DEFAULT 0,
  doc_date        TEXT NOT NULL DEFAULT '',
  tags_json       TEXT NOT NULL DEFAULT '[]',
  parser_version  TEXT NOT NULL DEFAULT 'v1',
  summary         TEXT NOT NULL DEFAULT '',
  structured_json TEXT NOT NULL DEFAULT '{}',
  cas_hit         INTEGER NOT NULL DEFAULT 0,
  created_at      TEXT NOT NULL,
  updated_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_vault_docs_domain_date ON vault_documents(domain, doc_date DESC, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_vault_docs_sha ON vault_documents(sha256);

CREATE TABLE IF NOT EXISTS vault_metrics (
  id           INTEGER PRIMARY KEY AUTOINCREMENT,
  doc_id       TEXT NOT NULL REFERENCES vault_documents(id) ON DELETE CASCADE,
  domain       TEXT NOT NULL,
  doc_date     TEXT NOT NULL DEFAULT '',
  metric_key   TEXT NOT NULL,
  metric_label TEXT NOT NULL,
  value        REAL NOT NULL,
  unit         TEXT NOT NULL DEFAULT '',
  flag         TEXT NOT NULL DEFAULT 'normal',
  created_at   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_vault_metrics_domain_key_date ON vault_metrics(domain, metric_key, doc_date ASC);
CREATE INDEX IF NOT EXISTS idx_vault_metrics_doc ON vault_metrics(doc_id);
"""


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def validate_domain(domain: str) -> str:
    """校验并规范化文档域名称（内置域 + 安全自定义域）。"""
    norm = (domain or "").strip().lower()
    if norm in ALLOWED_DOMAINS or _CUSTOM_DOMAIN_RE.match(norm):
        return norm
    raise ValueError(f"非法文档域名称：{domain!r}")


def sanitize_filename(filename: str) -> str:
    """净化上传文件名，杜绝路径穿越与非法控制字符。"""
    raw = (filename or "").replace("\\", "/")
    base = raw.rsplit("/", 1)[-1].strip()
    # 移除连续点号与路径穿越残留
    base = base.replace("..", "_")
    # 仅保留中英文、数字、点、下划线、短横线
    cleaned = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff._-]+", "_", base).strip("._-")
    if not cleaned:
        return "document.txt"
    if len(cleaned) > 120:
        stem = Path(cleaned).stem[:100].rstrip("._-") or "document"
        suffix = Path(cleaned).suffix[:16]
        cleaned = f"{stem}{suffix}"
    return cleaned


class VaultManager:
    """管理个人轻量文档域（健康体检、保单、订阅与通用文档），元数据存 agent.db、解析索引存 cache.db。"""

    def __init__(
        self,
        vault_dir: Path | None,
        agent_store: AgentStore,
        cache_store: CacheStore,
        epoch_bus: EpochBus,
    ) -> None:
        self.vault_dir = Path(vault_dir) if vault_dir is not None else None
        self.agent_store = agent_store
        self.cache_store = cache_store
        self.epoch_bus = epoch_bus
        self.cas = VaultCasCache(cache_store)
        self._init_tables()

    def _init_tables(self) -> None:
        with self.agent_store._lock:
            self.agent_store.conn.executescript(VAULT_SCHEMA)
            self.agent_store.conn.commit()

    def _write_raw_file(self, domain: str, sha256: str, safe_name: str, data: bytes) -> str:
        if self.vault_dir is None:
            return ""
        root = self.vault_dir.resolve()
        target_dir = (root / domain).resolve()
        if target_dir != root and root not in target_dir.parents:
            raise ValueError("非法存储目录路径")
        target_dir.mkdir(parents=True, exist_ok=True)

        stored_name = f"{sha256[:12]}_{safe_name}"
        target_path = (target_dir / stored_name).resolve()
        if root not in target_path.parents:
            raise ValueError("检测到非法路径穿越")
        target_path.write_bytes(data)
        return target_path.relative_to(root).as_posix()

    @staticmethod
    def _make_doc_id(domain: str, sha256: str) -> str:
        digest = hashlib.sha256(f"{domain}:{sha256}".encode("utf-8")).hexdigest()[:16]
        return f"doc_{digest}"

    @staticmethod
    def _decode_doc(row: Any, *, metrics: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        doc: dict[str, Any] = {
            "id": str(row["id"]),
            "domain": str(row["domain"]),
            "filename": str(row["filename"]),
            "safe_rel_path": str(row["safe_rel_path"] or ""),
            "sha256": str(row["sha256"]),
            "size_bytes": int(row["size_bytes"]),
            "doc_date": str(row["doc_date"] or ""),
            "tags": json.loads(row["tags_json"] or "[]"),
            "parser_version": str(row["parser_version"] or PARSER_VERSION),
            "summary": str(row["summary"] or ""),
            "structured": json.loads(row["structured_json"] or "{}"),
            "cas_hit": bool(row["cas_hit"]),
            "created_at": str(row["created_at"]),
            "updated_at": str(row["updated_at"]),
        }
        if metrics is not None:
            doc["metrics"] = metrics
        return doc

    def ingest_bytes(
        self,
        domain: str,
        filename: str,
        data: bytes,
        *,
        doc_date: str | None = None,
        tags: list[str] | None = None,
        parser_version: str = PARSER_VERSION,
        parse_fn: Callable[..., dict[str, Any]] | None = None,
        now_iso_override: str | None = None,
    ) -> dict[str, Any]:
        """入库原始文档字节：路径净化、SHA256、L4 CAS 解析复用、指标入库与全文索引。"""
        norm_domain = validate_domain(domain)
        safe_name = sanitize_filename(filename)
        payload = bytes(data or b"")
        sha256 = hashlib.sha256(payload).hexdigest()
        doc_id = self._make_doc_id(norm_domain, sha256)
        safe_rel_path = self._write_raw_file(norm_domain, sha256, safe_name, payload)

        parsed, cas_hit = self.cas.get_or_parse(
            sha256,
            norm_domain,
            safe_name,
            payload,
            parser_version=parser_version,
            parse_fn=parse_fn,
        )

        structured = parsed.get("structured") if isinstance(parsed.get("structured"), dict) else {}
        summary = str(parsed.get("summary") or "")
        chunks = parsed.get("chunks") if isinstance(parsed.get("chunks"), list) else []

        inferred_date = (
            (doc_date or "").strip()
            or str(structured.get("report_date") or "").strip()
            or str(structured.get("effective_date") or "").strip()
            or (str(structured["dates"][0]) if structured.get("dates") else "")
            or datetime.now(timezone.utc).date().isoformat()
        )

        clean_tags: list[str] = []
        for t in tags or []:
            s = str(t).strip()
            if s and s not in clean_tags:
                clean_tags.append(s)

        now_iso = now_iso_override or _now_iso()
        metrics_list = structured.get("metrics") if isinstance(structured.get("metrics"), list) else []

        with self.agent_store._lock:
            prev = self.agent_store.conn.execute(
                "SELECT created_at FROM vault_documents WHERE id = ?",
                (doc_id,),
            ).fetchone()
            created_at = str(prev["created_at"]) if prev is not None else now_iso

            self.agent_store.conn.execute(
                "INSERT INTO vault_documents("
                "id, domain, filename, safe_rel_path, sha256, size_bytes, doc_date, tags_json, "
                "parser_version, summary, structured_json, cas_hit, created_at, updated_at"
                ") VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(id) DO UPDATE SET "
                "filename=excluded.filename, safe_rel_path=excluded.safe_rel_path, size_bytes=excluded.size_bytes, "
                "doc_date=excluded.doc_date, tags_json=excluded.tags_json, parser_version=excluded.parser_version, "
                "summary=excluded.summary, structured_json=excluded.structured_json, cas_hit=excluded.cas_hit, "
                "updated_at=excluded.updated_at",
                (
                    doc_id,
                    norm_domain,
                    safe_name,
                    safe_rel_path,
                    sha256,
                    len(payload),
                    inferred_date,
                    json.dumps(clean_tags, ensure_ascii=False),
                    parser_version,
                    summary,
                    json.dumps(structured, ensure_ascii=False),
                    1 if cas_hit else 0,
                    created_at,
                    now_iso,
                ),
            )

            self.agent_store.conn.execute("DELETE FROM vault_metrics WHERE doc_id = ?", (doc_id,))
            for m in metrics_list:
                if not isinstance(m, dict) or "key" not in m or "value" not in m:
                    continue
                self.agent_store.conn.execute(
                    "INSERT INTO vault_metrics("
                    "doc_id, domain, doc_date, metric_key, metric_label, value, unit, flag, created_at"
                    ") VALUES(?,?,?,?,?,?,?,?,?)",
                    (
                        doc_id,
                        norm_domain,
                        inferred_date,
                        str(m["key"]),
                        str(m.get("label") or m["key"]),
                        float(m["value"]),
                        str(m.get("unit") or ""),
                        str(m.get("flag") or "normal"),
                        now_iso,
                    ),
                )

            self.agent_store.conn.commit()
            row = self.agent_store.conn.execute(
                "SELECT * FROM vault_documents WHERE id = ?",
                (doc_id,),
            ).fetchone()
            metric_rows = self.agent_store.conn.execute(
                "SELECT * FROM vault_metrics WHERE doc_id = ? ORDER BY id ASC",
                (doc_id,),
            ).fetchall()

        self.cas.index_document(doc_id, norm_domain, safe_name, [str(c) for c in chunks])
        self.epoch_bus.bump("vault")

        decoded_metrics = [
            {
                "key": str(r["metric_key"]),
                "label": str(r["metric_label"]),
                "value": float(r["value"]),
                "unit": str(r["unit"]),
                "flag": str(r["flag"]),
                "doc_date": str(r["doc_date"]),
            }
            for r in metric_rows
        ]
        return self._decode_doc(row, metrics=decoded_metrics)

    def list_documents(self, *, domain: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        cap = max(1, min(200, int(limit)))
        norm_domain = domain.strip().lower() if domain and domain.strip().lower() != "all" else None
        with self.agent_store._lock:
            if norm_domain:
                rows = self.agent_store.conn.execute(
                    "SELECT * FROM vault_documents WHERE domain = ? ORDER BY doc_date DESC, updated_at DESC LIMIT ?",
                    (norm_domain, cap),
                ).fetchall()
            else:
                rows = self.agent_store.conn.execute(
                    "SELECT * FROM vault_documents ORDER BY doc_date DESC, updated_at DESC LIMIT ?",
                    (cap,),
                ).fetchall()
        return [self._decode_doc(r) for r in rows]

    def get_document(self, doc_id: str) -> dict[str, Any] | None:
        with self.agent_store._lock:
            row = self.agent_store.conn.execute(
                "SELECT * FROM vault_documents WHERE id = ?",
                (doc_id,),
            ).fetchone()
            if row is None:
                return None
            metric_rows = self.agent_store.conn.execute(
                "SELECT * FROM vault_metrics WHERE doc_id = ? ORDER BY id ASC",
                (doc_id,),
            ).fetchall()
        metrics = [
            {
                "key": str(r["metric_key"]),
                "label": str(r["metric_label"]),
                "value": float(r["value"]),
                "unit": str(r["unit"]),
                "flag": str(r["flag"]),
                "doc_date": str(r["doc_date"]),
            }
            for r in metric_rows
        ]
        return self._decode_doc(row, metrics=metrics)

    def delete_document(self, doc_id: str) -> bool:
        with self.agent_store._lock:
            row = self.agent_store.conn.execute(
                "SELECT id, safe_rel_path FROM vault_documents WHERE id = ?",
                (doc_id,),
            ).fetchone()
            if row is None:
                return False
            rel_path = str(row["safe_rel_path"] or "")
            self.agent_store.conn.execute("DELETE FROM vault_metrics WHERE doc_id = ?", (doc_id,))
            self.agent_store.conn.execute("DELETE FROM vault_documents WHERE id = ?", (doc_id,))
            other = (
                self.agent_store.conn.execute(
                    "SELECT 1 FROM vault_documents WHERE safe_rel_path = ? LIMIT 1",
                    (rel_path,),
                ).fetchone()
                if rel_path
                else None
            )
            self.agent_store.conn.commit()

        if self.vault_dir is not None and rel_path and other is None:
            root = self.vault_dir.resolve()
            fp = (root / rel_path).resolve()
            if root in fp.parents:
                try:
                    fp.unlink(missing_ok=True)
                except OSError:
                    pass

        self.cas.delete_index(doc_id)
        self.epoch_bus.bump("vault")
        return True

    def search(self, query: str, *, domain: str | None = None, limit: int = 20) -> list[dict[str, Any]]:
        raw_hits = self.cas.search(query, domain=domain, limit=limit)
        if not raw_hits:
            return []
        doc_ids = list({h["doc_id"] for h in raw_hits})
        placeholders = ",".join("?" for _ in doc_ids)
        with self.agent_store._lock:
            rows = self.agent_store.conn.execute(
                f"SELECT id, filename, doc_date, summary, tags_json FROM vault_documents WHERE id IN ({placeholders})",
                tuple(doc_ids),
            ).fetchall()
        meta_map = {
            str(r["id"]): {
                "filename": str(r["filename"]),
                "doc_date": str(r["doc_date"]),
                "summary": str(r["summary"]),
                "tags": json.loads(r["tags_json"] or "[]"),
            }
            for r in rows
        }
        enriched: list[dict[str, Any]] = []
        for h in raw_hits:
            meta = meta_map.get(h["doc_id"])
            if meta is None:
                continue
            enriched.append({**h, **meta})
        return enriched

    def health_trends(self, *, metric_key: str | None = None) -> dict[str, Any]:
        """按日期升序聚合体检指标趋势、环比变化与异常提醒。"""
        with self.agent_store._lock:
            if metric_key and metric_key.strip():
                rows = self.agent_store.conn.execute(
                    "SELECT m.doc_id, m.doc_date, m.metric_key, m.metric_label, m.value, m.unit, m.flag, "
                    "COALESCE(d.filename, '') AS filename "
                    "FROM vault_metrics m LEFT JOIN vault_documents d ON d.id = m.doc_id "
                    "WHERE m.domain = 'health' AND m.metric_key = ? "
                    "ORDER BY m.doc_date ASC, m.id ASC",
                    (metric_key.strip().lower(),),
                ).fetchall()
            else:
                rows = self.agent_store.conn.execute(
                    "SELECT m.doc_id, m.doc_date, m.metric_key, m.metric_label, m.value, m.unit, m.flag, "
                    "COALESCE(d.filename, '') AS filename "
                    "FROM vault_metrics m LEFT JOIN vault_documents d ON d.id = m.doc_id "
                    "WHERE m.domain = 'health' "
                    "ORDER BY m.doc_date ASC, m.id ASC"
                ).fetchall()

        grouped: dict[str, list[dict[str, Any]]] = {}
        report_dates: set[str] = set()
        for r in rows:
            k = str(r["metric_key"])
            d = str(r["doc_date"])
            if d:
                report_dates.add(d)
            grouped.setdefault(k, []).append(
                {
                    "doc_id": str(r["doc_id"]),
                    "filename": str(r["filename"]),
                    "doc_date": d,
                    "label": str(r["metric_label"]),
                    "value": round(float(r["value"]), 4),
                    "unit": str(r["unit"]),
                    "flag": str(r["flag"]),
                }
            )

        metrics_summary: list[dict[str, Any]] = []
        abnormal_alerts: list[dict[str, Any]] = []

        for k in sorted(grouped):
            pts = grouped[k]
            latest = pts[-1]
            prev = pts[-2] if len(pts) >= 2 else None
            delta = round(latest["value"] - prev["value"], 4) if prev is not None else None
            delta_pct = (
                round((delta / prev["value"]) * 100.0, 2)
                if (delta is not None and prev is not None and abs(prev["value"]) > 1e-9)
                else None
            )
            if delta is None or abs(delta) < 1e-6:
                trend = "stable"
            elif delta > 0:
                trend = "up"
            else:
                trend = "down"

            is_abnormal = latest["flag"] in {"high", "low"}
            item = {
                "metric_key": k,
                "label": latest["label"],
                "unit": latest["unit"],
                "count": len(pts),
                "series": [
                    {
                        "doc_id": p["doc_id"],
                        "filename": p["filename"],
                        "doc_date": p["doc_date"],
                        "value": p["value"],
                        "unit": p["unit"],
                        "flag": p["flag"],
                    }
                    for p in pts
                ],
                "latest": {
                    "doc_id": latest["doc_id"],
                    "filename": latest["filename"],
                    "doc_date": latest["doc_date"],
                    "value": latest["value"],
                    "unit": latest["unit"],
                    "flag": latest["flag"],
                },
                "previous": (
                    {
                        "doc_id": prev["doc_id"],
                        "filename": prev["filename"],
                        "doc_date": prev["doc_date"],
                        "value": prev["value"],
                        "unit": prev["unit"],
                        "flag": prev["flag"],
                    }
                    if prev is not None
                    else None
                ),
                "delta": delta,
                "delta_pct": delta_pct,
                "trend": trend,
                "is_abnormal": is_abnormal,
            }
            metrics_summary.append(item)

            if is_abnormal:
                direction_zh = "偏高" if latest["flag"] == "high" else "偏低"
                delta_text = f"（较上次 {delta:+.2f} {latest['unit']}）" if delta is not None else ""
                abnormal_alerts.append(
                    {
                        "metric_key": k,
                        "label": latest["label"],
                        "value": latest["value"],
                        "unit": latest["unit"],
                        "flag": latest["flag"],
                        "doc_date": latest["doc_date"],
                        "delta": delta,
                        "trend": trend,
                        "message": f"{latest['label']} {latest['value']} {latest['unit']} {direction_zh}{delta_text}",
                    }
                )

        return {
            "metric_count": len(metrics_summary),
            "report_dates": sorted(report_dates),
            "metrics": metrics_summary,
            "abnormal_alerts": abnormal_alerts,
        }

    def seed_demo_vault(self, fixed_today: date | None = None) -> dict[str, Any]:
        """初始化纯虚构演示文档（2 份跨年体检报告 + 1 份医疗险保单），重复调用幂等。"""
        _ = fixed_today  # 保留统一签名，演示报告使用固定跨年日期便于回归断言
        demo_docs = [
            (
                "health",
                "示例体检报告_2025.md",
                "2025-11-15",
                ["年度体检", "演示数据"],
                (
                    "# 2025 年度健康体检报告（纯虚构演示数据）\n\n"
                    "- 体检日期：2025-11-15\n"
                    "- 体检机构：康安示例体检中心\n\n"
                    "## 核心指标\n"
                    "- 空腹血糖：5.0 mmol/L\n"
                    "- 总胆固醇：4.85 mmol/L\n"
                    "- 甘油三酯：1.32 mmol/L\n"
                    "- 低密度脂蛋白 (LDL-C)：3.05 mmol/L\n"
                    "- 高密度脂蛋白 (HDL-C)：1.28 mmol/L\n"
                    "- 尿酸：378 umol/L\n"
                    "- 谷丙转氨酶 (ALT)：24 U/L\n"
                    "- 收缩压：118 mmHg\n"
                    "- 舒张压：76 mmHg\n"
                    "- BMI：22.4 kg/m2\n\n"
                    "## 医生建议\n"
                    "各项常规指标处于参考范围，建议保持每周 3 次有氧运动并控制晚间高油饮食。\n"
                ).encode("utf-8"),
            ),
            (
                "health",
                "示例体检报告_2026.md",
                "2026-11-15",
                ["年度体检", "血脂关注", "演示数据"],
                (
                    "# 2026 年度健康体检报告（纯虚构演示数据）\n\n"
                    "- 体检日期：2026-11-15\n"
                    "- 体检机构：康安示例体检中心\n\n"
                    "## 核心指标\n"
                    "- 空腹血糖：5.1 mmol/L\n"
                    "- 总胆固醇：5.38 mmol/L\n"
                    "- 甘油三酯：1.48 mmol/L\n"
                    "- 低密度脂蛋白 (LDL-C)：3.62 mmol/L\n"
                    "- 高密度脂蛋白 (HDL-C)：1.24 mmol/L\n"
                    "- 尿酸：395 umol/L\n"
                    "- 谷丙转氨酶 (ALT)：26 U/L\n"
                    "- 收缩压：121 mmHg\n"
                    "- 舒张压：78 mmHg\n"
                    "- BMI：22.8 kg/m2\n\n"
                    "## 医生建议\n"
                    "低密度脂蛋白较上年略有升高，总胆固醇轻度偏高；空腹血糖保持正常，建议减少精制碳水与饱和脂肪摄入，3 个月后复查血脂四项。\n"
                ).encode("utf-8"),
            ),
            (
                "insurance",
                "示例百万医疗保单_2026.md",
                "2026-01-01",
                ["医疗险", "年度保单", "演示数据"],
                (
                    "# 家庭商业医疗险保单摘要（纯虚构演示数据）\n\n"
                    "保单名称：安享无忧百万医疗险（演示版）\n"
                    "基本保额：300万元\n"
                    "年缴保费：680元\n"
                    "生效日期：2026-01-01\n"
                    "续保日期：2027-01-01\n"
                    "等待期：30天\n"
                    "年免赔额：10000元\n"
                    "保障亮点：一般医疗300万、重疾医疗600万0免赔、质子重离子100%报销、含指定院外特药\n"
                ).encode("utf-8"),
            ),
        ]

        fixed_ts = f"{fixed_today.isoformat()}T09:00:00+00:00" if fixed_today is not None else None
        seeded: list[dict[str, Any]] = []
        for dom, fname, ddate, tags, raw in demo_docs:
            seeded.append(
                self.ingest_bytes(
                    dom,
                    fname,
                    raw,
                    doc_date=ddate,
                    tags=tags,
                    now_iso_override=fixed_ts,
                )
            )
        return {"seeded": len(seeded), "documents": seeded}
