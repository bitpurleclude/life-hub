# -*- coding: utf-8 -*-
"""L4 内容寻址文档解析缓存（CAS）与轻量全文检索索引（FTS5 + 标准表降级）。"""
from __future__ import annotations

import inspect
import json
import re
import sqlite3
import time
import zlib
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from lifehub.cache.store import CacheStore
from lifehub.vault.parsers import (
    PARSER_VERSION,
    build_document_summary,
    chunk_text,
    extract_structured,
    extract_text,
)

CAS_SCHEMA = """
CREATE TABLE IF NOT EXISTS doc_cas_cache (
  cas_key          TEXT PRIMARY KEY,
  sha256           TEXT NOT NULL,
  parser_version   TEXT NOT NULL,
  domain           TEXT NOT NULL,
  filename         TEXT NOT NULL DEFAULT '',
  payload_blob     BLOB NOT NULL,
  encoding         TEXT NOT NULL DEFAULT 'zlib',
  raw_bytes        INTEGER NOT NULL DEFAULT 0,
  compressed_bytes INTEGER NOT NULL DEFAULT 0,
  created_at       TEXT NOT NULL,
  last_hit_at      TEXT NOT NULL,
  hit_count        INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_doc_cas_domain ON doc_cas_cache(domain, last_hit_at DESC);

CREATE TABLE IF NOT EXISTS doc_search_chunks (
  doc_id      TEXT NOT NULL,
  chunk_index INTEGER NOT NULL,
  domain      TEXT NOT NULL,
  title       TEXT NOT NULL DEFAULT '',
  content     TEXT NOT NULL DEFAULT '',
  PRIMARY KEY (doc_id, chunk_index)
);
CREATE INDEX IF NOT EXISTS idx_doc_search_domain ON doc_search_chunks(domain, doc_id);
"""

FTS_SCHEMA = """
CREATE VIRTUAL TABLE IF NOT EXISTS doc_fts USING fts5(
  doc_id UNINDEXED,
  domain UNINDEXED,
  title,
  content,
  chunk_index UNINDEXED,
  tokenize='unicode61'
);
"""


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _default_parse_bundle(domain: str, filename: str, data: bytes) -> dict[str, Any]:
    text = extract_text(filename, data)
    structured = extract_structured(domain, text)
    chunks = chunk_text(text)
    summary = build_document_summary(domain, filename, text, structured)
    return {
        "text": text,
        "structured": structured,
        "chunks": chunks,
        "summary": summary,
    }


def _invoke_parse_fn(
    parse_fn: Callable[..., dict[str, Any]],
    domain: str,
    filename: str,
    data: bytes,
) -> dict[str, Any]:
    try:
        sig = inspect.signature(parse_fn)
        params = [
            p
            for p in sig.parameters.values()
            if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
        ]
        has_varargs = any(p.kind == inspect.Parameter.VAR_POSITIONAL for p in sig.parameters.values())
        if not has_varargs:
            if len(params) == 0:
                return parse_fn()
            if len(params) == 2:
                return parse_fn(filename, data)
    except (TypeError, ValueError):
        pass
    return parse_fn(domain, filename, data)


def _tokenize_query(query: str) -> list[str]:
    cleaned = (query or "").strip()
    if not cleaned:
        return []
    tokens = [t for t in re.split(r"[\s,，。、;；:：/\\|()（）\[\]【】\"']+", cleaned) if t]
    return tokens or [cleaned]


def _build_snippet(content: str, terms: list[str], max_len: int = 180) -> str:
    txt = re.sub(r"\s+", " ", content or "").strip()
    if len(txt) <= max_len:
        return txt
    low = txt.lower()
    pos = -1
    for t in terms:
        idx = low.find(t.lower())
        if idx >= 0:
            pos = idx
            break
    if pos < 0:
        return txt[:max_len] + "…"
    start = max(0, pos - 40)
    end = min(len(txt), start + max_len)
    prefix = "…" if start > 0 else ""
    suffix = "…" if end < len(txt) else ""
    return f"{prefix}{txt[start:end]}{suffix}"


class VaultCasCache:
    """L4 内容寻址文档解析缓存（挂载在可重建 cache.db 上）与文档全文索引。"""

    def __init__(self, cache_store: CacheStore, *, enable_fts: bool = True) -> None:
        self.cache_store = cache_store
        self.fts_enabled = False
        self._fts_requested = bool(enable_fts)
        self._init_tables()

    def _init_tables(self) -> None:
        with self.cache_store._lock:
            self.cache_store.conn.executescript(CAS_SCHEMA)
            self.fts_enabled = False
            if self._fts_requested:
                try:
                    self.cache_store.conn.executescript(FTS_SCHEMA)
                    self.fts_enabled = True
                except sqlite3.OperationalError:
                    self.fts_enabled = False
            self.cache_store.conn.commit()

    @staticmethod
    def make_cas_key(sha256: str, parser_version: str, domain: str) -> str:
        return f"{sha256}:{parser_version}:{domain}"

    def get_or_parse(
        self,
        sha256: str,
        domain: str,
        filename: str,
        data: bytes,
        *,
        parser_version: str = PARSER_VERSION,
        parse_fn: Callable[..., dict[str, Any]] | None = None,
    ) -> tuple[dict[str, Any], bool]:
        """按内容哈希 + 解析器版本 + 域命中 L4 CAS；未命中则执行解析并压缩落盘。"""
        cas_key = self.make_cas_key(sha256, parser_version, domain)
        now_iso = _now_iso()

        with self.cache_store._lock:
            try:
                row = self.cache_store.conn.execute(
                    "SELECT payload_blob FROM doc_cas_cache WHERE cas_key = ?",
                    (cas_key,),
                ).fetchone()
            except sqlite3.OperationalError:
                self._init_tables()
                row = None

            if row is not None:
                try:
                    raw = zlib.decompress(bytes(row["payload_blob"])).decode("utf-8")
                    bundle = json.loads(raw)
                    self.cache_store.conn.execute(
                        "UPDATE doc_cas_cache SET last_hit_at = ?, hit_count = hit_count + 1 WHERE cas_key = ?",
                        (now_iso, cas_key),
                    )
                    self.cache_store.conn.commit()
                    self.cache_store.record_metric("L4_DOC_CAS", hit=True, saved_latency_ms=25)
                    return bundle, True
                except (zlib.error, ValueError, sqlite3.DatabaseError):
                    pass

        # 缓存未命中：在锁外执行解析（避免阻塞其他缓存操作）
        t0 = time.monotonic()
        fn = parse_fn if parse_fn is not None else _default_parse_bundle
        bundle = _invoke_parse_fn(fn, domain, filename, data)
        elapsed_ms = int((time.monotonic() - t0) * 1000)

        raw_bytes = json.dumps(bundle, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        compressed = zlib.compress(raw_bytes, level=6)

        with self.cache_store._lock:
            try:
                self.cache_store.conn.execute(
                    "INSERT OR REPLACE INTO doc_cas_cache("
                    "cas_key, sha256, parser_version, domain, filename, payload_blob, "
                    "encoding, raw_bytes, compressed_bytes, created_at, last_hit_at, hit_count"
                    ") VALUES(?,?,?,?,?,?,'zlib',?,?,?,?,0)",
                    (
                        cas_key,
                        sha256,
                        parser_version,
                        domain,
                        filename,
                        sqlite3.Binary(compressed),
                        len(raw_bytes),
                        len(compressed),
                        now_iso,
                        now_iso,
                    ),
                )
                self.cache_store.conn.commit()
            except sqlite3.OperationalError:
                self._init_tables()
                self.cache_store.conn.execute(
                    "INSERT OR REPLACE INTO doc_cas_cache("
                    "cas_key, sha256, parser_version, domain, filename, payload_blob, "
                    "encoding, raw_bytes, compressed_bytes, created_at, last_hit_at, hit_count"
                    ") VALUES(?,?,?,?,?,?,'zlib',?,?,?,?,0)",
                    (
                        cas_key,
                        sha256,
                        parser_version,
                        domain,
                        filename,
                        sqlite3.Binary(compressed),
                        len(raw_bytes),
                        len(compressed),
                        now_iso,
                        now_iso,
                    ),
                )
                self.cache_store.conn.commit()

        self.cache_store.record_metric("L4_DOC_CAS", miss=True, saved_latency_ms=0 if elapsed_ms < 0 else 0)
        return bundle, False

    def index_document(self, doc_id: str, domain: str, title: str, chunks: list[str]) -> int:
        """为文档重建分块检索索引（写入标准表并同步写入 FTS5）。"""
        norm_chunks = [c.strip() for c in (chunks or []) if c and c.strip()]
        if not norm_chunks and title:
            norm_chunks = [title]

        with self.cache_store._lock:
            try:
                self._delete_index_unlocked(doc_id)
            except sqlite3.OperationalError:
                self._init_tables()
                self._delete_index_unlocked(doc_id)

            for idx, chunk in enumerate(norm_chunks):
                self.cache_store.conn.execute(
                    "INSERT OR REPLACE INTO doc_search_chunks(doc_id, chunk_index, domain, title, content) "
                    "VALUES(?,?,?,?,?)",
                    (doc_id, idx, domain, title, chunk),
                )
                if self.fts_enabled:
                    try:
                        self.cache_store.conn.execute(
                            "INSERT INTO doc_fts(doc_id, domain, title, content, chunk_index) VALUES(?,?,?,?,?)",
                            (doc_id, domain, title, chunk, idx),
                        )
                    except sqlite3.OperationalError:
                        self.fts_enabled = False
            self.cache_store.conn.commit()
        return len(norm_chunks)

    def _delete_index_unlocked(self, doc_id: str) -> None:
        self.cache_store.conn.execute("DELETE FROM doc_search_chunks WHERE doc_id = ?", (doc_id,))
        if self.fts_enabled:
            try:
                self.cache_store.conn.execute("DELETE FROM doc_fts WHERE doc_id = ?", (doc_id,))
            except sqlite3.OperationalError:
                self.fts_enabled = False

    def delete_index(self, doc_id: str) -> None:
        with self.cache_store._lock:
            try:
                self._delete_index_unlocked(doc_id)
                self.cache_store.conn.commit()
            except sqlite3.OperationalError:
                self._init_tables()

    def search(self, query: str, *, domain: str | None = None, limit: int = 20) -> list[dict[str, Any]]:
        """全文检索文档分块：优先 FTS5 词项匹配，并补充标准表子串匹配以稳定支持中文短语。"""
        terms = _tokenize_query(query)
        if not terms:
            return []
        cap = max(1, min(100, int(limit)))
        norm_domain = domain.strip().lower() if domain and domain.strip().lower() != "all" else None

        hits: list[dict[str, Any]] = []
        seen: set[tuple[str, int]] = set()

        with self.cache_store._lock:
            # 1. FTS5 检索（按 bm25 排序）
            if self.fts_enabled:
                safe_fts_terms = [t.replace('"', '""') for t in terms if t]
                fts_expr = " OR ".join(f'"{t}"' for t in safe_fts_terms)
                try:
                    if norm_domain:
                        rows = self.cache_store.conn.execute(
                            "SELECT doc_id, domain, title, content, chunk_index, bm25(doc_fts) AS rank "
                            "FROM doc_fts WHERE doc_fts MATCH ? AND domain = ? ORDER BY rank ASC LIMIT ?",
                            (fts_expr, norm_domain, cap),
                        ).fetchall()
                    else:
                        rows = self.cache_store.conn.execute(
                            "SELECT doc_id, domain, title, content, chunk_index, bm25(doc_fts) AS rank "
                            "FROM doc_fts WHERE doc_fts MATCH ? ORDER BY rank ASC LIMIT ?",
                            (fts_expr, cap),
                        ).fetchall()
                    for r in rows:
                        key = (str(r["doc_id"]), int(r["chunk_index"]))
                        if key in seen:
                            continue
                        seen.add(key)
                        hits.append(
                            {
                                "doc_id": str(r["doc_id"]),
                                "domain": str(r["domain"]),
                                "title": str(r["title"]),
                                "chunk_index": int(r["chunk_index"]),
                                "snippet": _build_snippet(str(r["content"]), terms),
                                "match_mode": "fts5",
                                "score": round(-float(r["rank"]), 4),
                            }
                        )
                except sqlite3.OperationalError:
                    pass

            # 2. 标准表 LIKE 检索（无 FTS5 降级 + 中文子串补齐）
            if len(hits) < cap:
                try:
                    where_parts: list[str] = []
                    params: list[Any] = []
                    if norm_domain:
                        where_parts.append("domain = ?")
                        params.append(norm_domain)

                    term_clauses: list[str] = []
                    for t in terms[:6]:
                        term_clauses.append("(title LIKE ? OR content LIKE ?)")
                        like_val = f"%{t}%"
                        params.extend([like_val, like_val])
                    where_parts.append("(" + " OR ".join(term_clauses) + ")")
                    params.append(cap * 2)

                    sql = (
                        "SELECT doc_id, domain, title, content, chunk_index "
                        "FROM doc_search_chunks WHERE " + " AND ".join(where_parts) + " LIMIT ?"
                    )
                    rows = self.cache_store.conn.execute(sql, tuple(params)).fetchall()
                    scored: list[tuple[int, dict[str, Any]]] = []
                    for r in rows:
                        key = (str(r["doc_id"]), int(r["chunk_index"]))
                        if key in seen:
                            continue
                        hay = f"{r['title']} {r['content']}".lower()
                        match_cnt = sum(1 for t in terms if t.lower() in hay)
                        if match_cnt <= 0:
                            continue
                        seen.add(key)
                        scored.append(
                            (
                                match_cnt,
                                {
                                    "doc_id": str(r["doc_id"]),
                                    "domain": str(r["domain"]),
                                    "title": str(r["title"]),
                                    "chunk_index": int(r["chunk_index"]),
                                    "snippet": _build_snippet(str(r["content"]), terms),
                                    "match_mode": "fallback_like",
                                    "score": float(match_cnt),
                                },
                            )
                        )
                    scored.sort(key=lambda item: (-item[0], item[1]["doc_id"], item[1]["chunk_index"]))
                    for _, item in scored:
                        hits.append(item)
                        if len(hits) >= cap:
                            break
                except sqlite3.OperationalError:
                    self._init_tables()

        return hits[:cap]

    def stats(self) -> dict[str, Any]:
        with self.cache_store._lock:
            try:
                row = self.cache_store.conn.execute(
                    "SELECT COUNT(*) AS n, COALESCE(SUM(compressed_bytes), 0) AS b, "
                    "COALESCE(SUM(hit_count), 0) AS hits FROM doc_cas_cache"
                ).fetchone()
                idx_row = self.cache_store.conn.execute("SELECT COUNT(*) AS n FROM doc_search_chunks").fetchone()
                return {
                    "cas_entries": int(row["n"]),
                    "compressed_bytes": int(row["b"]),
                    "total_hits": int(row["hits"]),
                    "indexed_chunks": int(idx_row["n"]),
                    "fts_enabled": self.fts_enabled,
                }
            except sqlite3.OperationalError:
                return {
                    "cas_entries": 0,
                    "compressed_bytes": 0,
                    "total_hits": 0,
                    "indexed_chunks": 0,
                    "fts_enabled": self.fts_enabled,
                }
