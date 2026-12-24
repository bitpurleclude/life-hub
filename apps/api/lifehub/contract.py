# -*- coding: utf-8 -*-
"""契约导出：从演示模式的接口上，把每个只读接口的真实返回存成示例响应。

产出（都进 git）：
  contracts/openapi.json          接口契约
  contracts/examples/*.json       每个只读接口的一份示例响应（全是编造的数字）
  contracts/index.json            mock 服务用的索引
前端只用这三样；写操作的请求体和返回结构看 openapi.json。

用法：python -m lifehub export-contract
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient

from lifehub.api.main import API_PREFIX, create_app
from lifehub.settings import DEMO_ROOT, REPO_ROOT, Settings

CONTRACTS_DIR = REPO_ROOT / "contracts"
CONTRACT_FIXED_DATE = date(2026, 12, 10)
CONTRACT_GENERATED_AT = "2026-12-10T00:00:00"

# (名称, 方法, 契约路径, 取示例时实际请求的地址)
EXAMPLES = [
    ("auth-status", "GET", "/auth/status", None),
    ("meta", "GET", "/meta", None),
    ("checks", "GET", "/checks", None),
    ("overview", "GET", "/overview", None),
    ("tasks", "GET", "/tasks", None),
    ("matter-content", "GET", "/matters/{matter}/content", "/matters/car/content"),
    ("car-cars", "GET", "/car/cars", "/car/cars?downPayment=0.3&plan=A"),
    ("car-prefs", "GET", "/car/prefs", None),
    ("car-rules", "GET", "/car/rules", None),
    ("car-finance", "GET", "/car/finance", "/car/finance?priceYuan=150000&downPayment=0.3&plan=A"),
    ("car-radar", "GET", "/car/radar", "/car/radar?downPayment=0.3&plan=A"),
    ("car-garage", "GET", "/car/garage", None),
    ("car-garage-expenses", "GET", "/car/garage/expenses", "/car/garage/expenses?range=all"),
    ("car-garage-expenses-candidates", "GET", "/car/garage/expenses/candidates", "/car/garage/expenses/candidates?q=示例"),
    ("house-scenarios", "GET", "/house/scenarios", None),
    ("house-calc", "GET", "/house/calc", "/house/calc?cashYuan=100000&monthlySaveYuan=6000"),
    ("house-renovation", "GET", "/house/renovation", None),
    ("plan-car-house", "GET", "/plan/car-house", "/plan/car-house?downPayment=0.3&plan=A"),
    ("ledger-overview", "GET", "/ledger/overview", None),
    ("ledger-calendar", "GET", "/ledger/calendar", "/ledger/calendar?year=2026&month=11"),
    ("ledger-panorama", "GET", "/ledger/panorama", None),
    ("ledger-day", "GET", "/ledger/days/{day}", "/ledger/days/2026-11-15"),
    ("ledger-month", "GET", "/ledger/months/{month}", "/ledger/months/2026-11"),
    ("ledger-transactions", "GET", "/ledger/transactions", "/ledger/transactions?page=1&pageSize=20"),
    ("ledger-transaction", "GET", "/ledger/transactions/{tx_id}", "/ledger/transactions/1"),
    ("ledger-aa-candidates", "GET", "/ledger/transactions/{tx_id}/aa-candidates", "/ledger/transactions/1/aa-candidates"),
    ("ledger-pending", "GET", "/ledger/pending", None),
    ("ledger-transfers", "GET", "/ledger/transfers", None),
    ("ledger-rules", "GET", "/ledger/rules", None),
    ("ledger-categories", "GET", "/ledger/categories", None),
    ("ledger-imports", "GET", "/ledger/imports", None),
    ("ledger-statements", "GET", "/ledger/statements", None),
    ("ledger-bills", "GET", "/ledger/bills", None),
    ("ledger-accounts", "GET", "/ledger/accounts", None),
    ("ledger-secrets", "GET", "/ledger/secrets", None),
    ("ledger-trips", "GET", "/ledger/trips", None),
    ("ledger-trip", "GET", "/ledger/trips/{trip_id}", "/ledger/trips/1"),
    ("ledger-trip-candidates", "GET", "/ledger/trips/{trip_id}/candidates", "/ledger/trips/1/candidates"),
    ("agent-status", "GET", "/agent/status", None),
    ("agent-sessions", "GET", "/agent/sessions", None),
    ("agent-session-messages", "GET", "/agent/sessions/{session_id}/messages", "/agent/sessions/sess_demo_welcome/messages"),
    ("agent-proposals", "GET", "/agent/proposals", None),
    ("agent-observability", "GET", "/agent/observability", None),
    ("agent-proactive", "GET", "/agent/proactive", None),
    ("agent-vault", "GET", "/agent/vault", None),
    ("agent-vault-search", "GET", "/agent/vault/search", "/agent/vault/search?q=血糖"),
    ("agent-evolution", "GET", "/agent/evolution", None),
]


def export(out_dir: Path = CONTRACTS_DIR) -> dict:
    settings = Settings(data_root=DEMO_ROOT, demo=True, state_db=None, web_dist=None, fixed_today=CONTRACT_FIXED_DATE)
    app = create_app(settings)
    client = TestClient(app)
    spec = app.openapi()

    have = {(m.upper(), p) for p, ops in spec["paths"].items() for m in ops}
    missing = [(m, API_PREFIX + p) for _, m, p, _ in EXAMPLES if (m, API_PREFIX + p) not in have]
    if missing:
        raise SystemExit(f"示例清单里有接口不在契约里：{missing}")
    uncovered = sorted(f"{m} {p}" for m, p in have if m == "GET" and (m, p) not in {(mm, API_PREFIX + pp) for _, mm, pp, _ in EXAMPLES})
    if uncovered:
        raise SystemExit(f"这些只读接口没有示例：{uncovered}")

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "openapi.json").write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "examples").mkdir(exist_ok=True)
    index = []
    for name, method, path, url in EXAMPLES:
        r = client.get(API_PREFIX + (url or path))
        if r.status_code != 200:
            raise SystemExit(f"{name} 返回 {r.status_code}：{r.text[:300]}")
        rel = f"examples/{name}.json"
        (out_dir / rel).write_text(json.dumps(r.json(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        index.append({"name": name, "method": method, "path": API_PREFIX + path,
                      "exampleUrl": API_PREFIX + (url or path) if url else None, "file": rel})
    (out_dir / "index.json").write_text(json.dumps({
        "generatedAt": CONTRACT_GENERATED_AT,
        "dataMode": "demo",
        "note": "示例响应来自演示模式，全部是编造的数据。写操作不在示例里，请求体与返回结构看 openapi.json。",
        "openapi": "openapi.json",
        "examples": index,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"openapi": str(out_dir / "openapi.json"), "examples": len(index),
            "paths": len(spec["paths"]), "writes": sum(1 for m, _ in have if m != "GET")}
