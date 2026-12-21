# -*- coding: utf-8 -*-
"""Phase 3 轻量文档域资料库（Vault）、L4 内容寻址解析缓存（CAS）与 Vault 工具单测（100% 虚构演示数据）。"""
from __future__ import annotations

import hashlib
import zlib
from datetime import date
from pathlib import Path
from unittest import mock

import pytest

from lifehub.agent.db import AgentStore
from lifehub.cache import CacheStore, EpochBus, SnapshotManager, SpilloverManager
from lifehub.settings import DEMO_ROOT, Settings
from lifehub.sources import get_world
from lifehub.state import StateStore
from lifehub.tools.domain_vault import register_vault_tools
from lifehub.tools.gateway import ToolGateway
from lifehub.tools.registry import ToolContext, ToolRegistry
from lifehub.vault import (
    PARSER_VERSION,
    VaultCasCache,
    VaultManager,
    chunk_text,
    extract_structured,
    extract_text,
    sanitize_filename,
    validate_domain,
)


def _make_minimal_pdf_with_flate_stream(lines: list[str]) -> bytes:
    """构造一个仅用标准库生成的最小合规 PDF（含 FlateDecode 内容流）供离线单测验证。"""
    ops = ["BT", "/F1 12 Tf", "72 720 Td"]
    for line in lines:
        escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        ops.append(f"({escaped}) Tj")
        ops.append("0 -16 Td")
    ops.append("ET")
    compressed = zlib.compress("\n".join(ops).encode("utf-8"))
    return (
        b"%PDF-1.4\n"
        b"1 0 obj << /Length "
        + str(len(compressed)).encode("ascii")
        + b" /Filter /FlateDecode >>\nstream\n"
        + compressed
        + b"\nendstream\nendobj\n%%EOF\n"
    )


def _build_vault_env(tmp_path: Path):
    state = StateStore(tmp_path / "state.db")
    agent_store = AgentStore(tmp_path / "agent.db")
    cache_store = CacheStore(tmp_path / "cache.db")
    epoch_bus = EpochBus(store=state, data_root=DEMO_ROOT, probe_interval_seconds=0.0)
    vault_dir = tmp_path / "vault_files"
    vm = VaultManager(
        vault_dir=vault_dir,
        agent_store=agent_store,
        cache_store=cache_store,
        epoch_bus=epoch_bus,
    )
    return state, agent_store, cache_store, epoch_bus, vault_dir, vm


# ---------------------------------------------------------------- 1. Parsers tests


def test_extract_text_formats_and_gbk_and_pdf_fallback():
    # UTF-8 Markdown / JSON / YAML / CSV
    assert "标题" in extract_text("note.md", "# 标题\n正文内容".encode("utf-8"))
    assert '"plan"' in extract_text("sub.json", b'{"plan": "pro", "price": 199}')
    assert "name: demo" in extract_text("cfg.yaml", b"name: demo\nvalue: 42")
    assert "item,cost" in extract_text("list.csv", b"item,cost\ncloud,99")

    # GBK 编码兜底
    gbk_bytes = "体检报告：空腹血糖 5.2 mmol/L".encode("gbk")
    decoded = extract_text("gbk_report.txt", gbk_bytes)
    assert "空腹血糖" in decoded and "5.2" in decoded

    # PDF 纯 Python 兜底解析（禁用 pdftotext 以强制验证标准库 FlateDecode 路径）
    pdf_bytes = _make_minimal_pdf_with_flate_stream(
        ["Health Checkup Report 2026-11-15", "Fasting Glucose: 5.1 mmol/L", "LDL-C: 3.65 mmol/L"]
    )
    with mock.patch("shutil.which", return_value=None):
        pdf_text = extract_text("checkup.pdf", pdf_bytes)
    assert "Fasting Glucose: 5.1 mmol/L" in pdf_text
    assert "LDL-C: 3.65 mmol/L" in pdf_text

    # 损坏 PDF 字节不应抛异常
    with mock.patch("shutil.which", return_value=None):
        corrupt = extract_text("broken.pdf", b"%PDF-1.4\x00\xffbroken stream\nendstream")
    assert isinstance(corrupt, str)


def test_extract_structured_health_insurance_and_general():
    health_text = (
        "体检日期：2026年11月18日\n"
        "空腹血糖：6.5 mmol/L\n"
        "总胆固醇：5.6 mmol/L\n"
        "甘油三酯：1.2 mmol/L\n"
        "低密度脂蛋白 (LDL-C)：3.8 mmol/L\n"
        "高密度脂蛋白 (HDL-C)：0.85 mmol/L\n"
        "尿酸：450 umol/L\n"
        "谷丙转氨酶 (ALT)：35 U/L\n"
        "血压：142/86 mmHg\n"
        "BMI：17.9 kg/m2\n"
    )
    h = extract_structured("health", health_text)
    assert h["report_date"] == "2026-11-18"
    by_key = {m["key"]: m for m in h["metrics"]}
    assert len(by_key) == 10
    assert by_key["fasting_glucose"]["flag"] == "high"
    assert by_key["total_cholesterol"]["flag"] == "high"
    assert by_key["triglycerides"]["flag"] == "normal"
    assert by_key["ldl_c"]["flag"] == "high"
    assert by_key["hdl_c"]["flag"] == "low"
    assert by_key["uric_acid"]["flag"] == "high"
    assert by_key["alt"]["flag"] == "normal"
    assert by_key["systolic_bp"]["value"] == 142.0 and by_key["systolic_bp"]["flag"] == "high"
    assert by_key["diastolic_bp"]["value"] == 86.0 and by_key["diastolic_bp"]["flag"] == "normal"
    assert by_key["bmi"]["flag"] == "low"
    assert h["abnormal_count"] == 7

    ins_text = (
        "保单名称：示例重疾守护计划\n"
        "基本保额：50万元\n"
        "年缴保费：4200元\n"
        "生效日期：2026-02-01\n"
        "续保日期：2027-02-01\n"
        "等待期：90天\n"
        "年免赔额：1万元\n"
        "保障亮点：重疾单次赔付、轻症豁免保费、含绿通服务\n"
    )
    ins = extract_structured("insurance", ins_text)
    assert ins["policy_name"] == "示例重疾守护计划"
    assert ins["coverage_yuan"] == 500000.0
    assert ins["annual_premium_yuan"] == 4200.0
    assert ins["effective_date"] == "2026-02-01"
    assert ins["renewal_date"] == "2027-02-01"
    assert ins["waiting_days"] == 90
    assert ins["deductible_yuan"] == 10000.0
    assert len(ins["highlights"]) >= 3

    sub_text = "演示云盘年度订阅\n续费日期：2026-08-15\n年费 ¥198.00，扩容包 50元\n"
    sub = extract_structured("subscription", sub_text)
    assert "2026-08-15" in sub["dates"]
    vals = [a["value_yuan"] for a in sub["amounts"]]
    assert 198.0 in vals and 50.0 in vals
    assert len(sub["summary_lines"]) >= 2


def test_chunk_text_respects_max_chars():
    long_text = "\n\n".join([f"段落{i}：" + ("测试内容" * 40) for i in range(5)])
    chunks = chunk_text(long_text, max_chars=200)
    assert len(chunks) >= 5
    assert all(0 < len(c) <= 200 for c in chunks)
    assert chunk_text("   ") == []


# ---------------------------------------------------------------- 2. L4 CAS & Search tests


def test_l4_cas_hit_miss_versioning_metrics_and_fts_fallback(tmp_path: Path):
    cache = CacheStore(tmp_path / "cache.db")
    try:
        cas = VaultCasCache(cache)
        raw = b"Fasting Glucose: 5.1 mmol/L\nLDL-C: 3.1 mmol/L"
        sha = hashlib.sha256(raw).hexdigest()
        parse_calls = 0

        def _counting_parse(domain: str, filename: str, data: bytes):
            nonlocal parse_calls
            parse_calls += 1
            return {
                "text": data.decode("utf-8"),
                "structured": {"domain": domain, "metrics": []},
                "chunks": [data.decode("utf-8")],
                "summary": f"{filename} ok",
            }

        # 首次未命中 -> 调用 parse_fn
        b1, hit1 = cas.get_or_parse(sha, "health", "r1.txt", raw, parser_version=PARSER_VERSION, parse_fn=_counting_parse)
        assert hit1 is False
        assert parse_calls == 1

        # 相同字节 + 相同版本 -> 命中 L4 CAS，绝不重复调用 parse_fn
        b2, hit2 = cas.get_or_parse(sha, "health", "r1_renamed.txt", raw, parser_version=PARSER_VERSION, parse_fn=_counting_parse)
        assert hit2 is True
        assert parse_calls == 1
        assert b2 == b1

        # 升级 parser_version -> 触发重新解析
        _, hit3 = cas.get_or_parse(sha, "health", "r1.txt", raw, parser_version="v2", parse_fn=_counting_parse)
        assert hit3 is False
        assert parse_calls == 2

        # 核对 L4_DOC_CAS 指标写入 cache_metrics_daily
        metrics = [m for m in cache.get_metrics(days=7) if m["layer"] == "L4_DOC_CAS"]
        assert len(metrics) == 1
        assert metrics[0]["hits"] == 1
        assert metrics[0]["misses"] == 2

        # 索引检索与删除
        cas.index_document("doc_a", "health", "体检2026", ["低密度脂蛋白略有上升，建议复查血脂"])
        cas.index_document("doc_b", "insurance", "保单2026", ["百万医疗险年免赔额一万元，含质子重离子"])
        assert len(cas.search("低密度脂蛋白", domain="health")) == 1
        assert cas.search("质子重离子", domain="health") == []
        assert len(cas.search("质子重离子", domain="insurance")) == 1

        cas.delete_index("doc_a")
        assert cas.search("低密度脂蛋白") == []

        # 验证关闭 FTS5 时自动降级到标准表 doc_search_chunks 依然可检索
        cas_no_fts = VaultCasCache(cache, enable_fts=False)
        assert cas_no_fts.fts_enabled is False
        cas_no_fts.index_document("doc_c", "general", "备忘", ["自定义设备保修截止至2028年"])
        fb_hits = cas_no_fts.search("设备保修", domain="general")
        assert len(fb_hits) == 1
        assert fb_hits[0]["doc_id"] == "doc_c"
        assert fb_hits[0]["match_mode"] == "fallback_like"
    finally:
        cache.close()


# ---------------------------------------------------------------- 3. VaultManager tests


def test_vault_manager_ingest_security_cas_delete_and_trends(tmp_path: Path):
    state, agent_store, cache_store, epoch_bus, vault_dir, vm = _build_vault_env(tmp_path)
    try:
        # 域校验与路径净化
        assert validate_domain("health") == "health"
        assert validate_domain("宠物档案") == "宠物档案"
        with pytest.raises(ValueError):
            validate_domain("../bad/domain")
        safe = sanitize_filename("../../etc/passwd")
        assert ".." not in safe and "/" not in safe and "\\" not in safe

        ep_before = epoch_bus.digest(["vault"])[0]

        report_2025 = (
            "体检日期：2025-10-10\n"
            "空腹血糖：5.0 mmol/L\n"
            "低密度脂蛋白：2.95 mmol/L\n"
            "尿酸：435 umol/L\n"
        ).encode("utf-8")
        doc1 = vm.ingest_bytes("health", "../../../恶意路径/2025体检.md", report_2025, tags=["年度体检"])
        assert doc1["cas_hit"] is False
        assert ".." not in doc1["safe_rel_path"]
        stored_file = (vault_dir / doc1["safe_rel_path"]).resolve()
        assert stored_file.is_file()
        assert vault_dir.resolve() in stored_file.parents

        ep_after_1 = epoch_bus.digest(["vault"])[0]
        assert ep_after_1 != ep_before

        # 重复入库相同字节：命中 L4 CAS，不重复调用解析器
        called = 0

        def _should_not_run(*args, **kwargs):
            nonlocal called
            called += 1
            return {}

        doc1_again = vm.ingest_bytes("health", "2025体检副本.md", report_2025, parse_fn=_should_not_run)
        assert doc1_again["id"] == doc1["id"]
        assert doc1_again["cas_hit"] is True
        assert called == 0

        # 第二份更晚日期的体检报告（LDL 上升偏高、尿酸下降恢复正常、血糖平稳）
        report_2026 = (
            "体检日期：2026-10-10\n"
            "空腹血糖：5.0 mmol/L\n"
            "低密度脂蛋白：3.65 mmol/L\n"
            "尿酸：380 umol/L\n"
        ).encode("utf-8")
        doc2 = vm.ingest_bytes("health", "2026体检.md", report_2026, tags=["年度体检"])
        assert doc2["cas_hit"] is False

        # list / get / search
        docs = vm.list_documents(domain="health")
        assert len(docs) == 2
        assert docs[0]["doc_date"] == "2026-10-10"
        fetched = vm.get_document(doc2["id"])
        assert fetched is not None and len(fetched["metrics"]) == 3
        hits = vm.search("低密度脂蛋白", domain="health")
        assert len(hits) >= 1 and hits[0]["filename"] in {"2025体检副本.md", "2026体检.md"}

        # health_trends 聚合校验
        trends = vm.health_trends()
        assert trends["report_dates"] == ["2025-10-10", "2026-10-10"]
        tmap = {m["metric_key"]: m for m in trends["metrics"]}
        assert tmap["ldl_c"]["trend"] == "up"
        assert tmap["ldl_c"]["delta"] == pytest.approx(0.7, abs=1e-4)
        assert tmap["ldl_c"]["is_abnormal"] is True
        assert tmap["uric_acid"]["trend"] == "down"
        assert tmap["uric_acid"]["delta"] == pytest.approx(-55.0, abs=1e-4)
        assert tmap["uric_acid"]["is_abnormal"] is False
        assert tmap["fasting_glucose"]["trend"] == "stable"
        assert len(trends["abnormal_alerts"]) == 1
        assert trends["abnormal_alerts"][0]["metric_key"] == "ldl_c"

        # 单项过滤
        only_ldl = vm.health_trends(metric_key="ldl_c")
        assert only_ldl["metric_count"] == 1
        assert only_ldl["metrics"][0]["metric_key"] == "ldl_c"

        # 删除文档清理 DB、磁盘文件与检索索引，并推进 epoch
        ep_pre_del = epoch_bus.digest(["vault"])[0]
        assert vm.delete_document(doc2["id"]) is True
        assert vm.get_document(doc2["id"]) is None
        assert vm.delete_document(doc2["id"]) is False
        assert epoch_bus.digest(["vault"])[0] != ep_pre_del
    finally:
        cache_store.close()
        agent_store.close()
        state.conn.close()


def test_seed_demo_vault_and_vault_tools_via_gateway(tmp_path: Path):
    state, agent_store, cache_store, epoch_bus, _vault_dir, vm = _build_vault_env(tmp_path)
    try:
        res1 = vm.seed_demo_vault(fixed_today=date(2026, 12, 10))
        assert res1["seeded"] == 3
        # 幂等重跑命中 CAS 且文档总数仍为 3
        res2 = vm.seed_demo_vault(fixed_today=date(2026, 12, 10))
        assert all(d["cas_hit"] is True for d in res2["documents"])
        assert len(vm.list_documents()) == 3
        assert len(vm.list_documents(domain="health")) == 2
        assert len(vm.list_documents(domain="insurance")) == 1

        # 注册 3 个 Vault 工具并验证契约属性
        reg = ToolRegistry()
        register_vault_tools(reg)
        for name in ("vault.list_documents", "vault.search_documents", "vault.get_health_trends"):
            spec = reg.get(name)
            assert spec is not None
            assert spec.tier == "T0"
            assert spec.privacy_level == "P1"
            assert spec.cache_policy == "DOMAIN_READ"
            assert spec.epoch_deps == ("vault",)

        snaps = SnapshotManager(cache=cache_store, epoch_bus=epoch_bus)
        spill = SpilloverManager(cache_store)
        settings = Settings(data_root=DEMO_ROOT, demo=True, state_db=None, web_dist=None)
        world = get_world(DEMO_ROOT, True)

        ctx = ToolContext(
            world_provider=lambda: world,
            state=state,
            ledger_provider=lambda: None,
            settings=settings,
            today_provider=lambda: date(2026, 12, 10),
            epoch_bus=epoch_bus,
            cache=cache_store,
            snapshots=snaps,
            spillover=spill,
            agent_store=agent_store,
        )

        # 未挂载 vault_manager 时优雅降级
        gw = ToolGateway(reg)
        r_missing = gw.execute("vault.list_documents", {}, ctx=ctx)
        assert r_missing.data["available"] is False
        assert r_missing.data["count"] == 0

        # 挂载 vault_manager 后通过 Gateway 完整调用，并验证 L3 缓存命中与 vault epoch 失效
        setattr(ctx, "vault_manager", vm)
        epoch_bus.bump("vault")

        r_list_1 = gw.execute("vault.list_documents", {"domain": "health"}, ctx=ctx)
        assert r_list_1.cache_outcome == "miss"
        assert r_list_1.data["available"] is True
        assert r_list_1.data["count"] == 2

        r_list_2 = gw.execute("vault.list_documents", {"domain": "health"}, ctx=ctx)
        assert r_list_2.cache_outcome == "l3_hit"

        r_search = gw.execute("vault.search_documents", {"query": "百万医疗"}, ctx=ctx)
        assert r_search.data["available"] is True
        assert r_search.data["count"] >= 1
        assert r_search.data["hits"][0]["domain"] == "insurance"

        r_trends = gw.execute("vault.get_health_trends", {}, ctx=ctx)
        assert r_trends.data["available"] is True
        assert r_trends.data["report_dates"] == ["2025-11-15", "2026-11-15"]
        tmap = {m["metric_key"]: m for m in r_trends.data["metrics"]}
        assert tmap["ldl_c"]["trend"] == "up"
        assert tmap["ldl_c"]["latest"]["flag"] == "high"
        assert tmap["fasting_glucose"]["latest"]["flag"] == "normal"

        # 写入新文档推进 vault epoch -> 之前的 list_documents 缓存自动失效
        vm.ingest_bytes("health", "2026复查.md", "体检日期：2026-12-01\n空腹血糖：4.9 mmol/L\n".encode("utf-8"))
        r_list_3 = gw.execute("vault.list_documents", {"domain": "health"}, ctx=ctx)
        assert r_list_3.cache_outcome == "miss"
        assert r_list_3.data["count"] == 3
    finally:
        cache_store.close()
        agent_store.close()
        state.conn.close()
