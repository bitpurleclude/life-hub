# -*- coding: utf-8 -*-
"""接口契约测试：每个只读接口都要能返回、且符合它声明的结构；写操作行为正确；错误格式统一。"""
import json
from pathlib import Path

import pytest

from lifehub import contract
from lifehub.api.main import API_PREFIX, create_app
from lifehub.settings import DEMO_ROOT, REPO_ROOT, Settings

CONTRACTS = REPO_ROOT / "contracts"


def _schema_for(client):
    """取接口自己公布的 openapi.json：前端看到的就是这份契约，返回体按它校验。"""
    import jsonschema
    from referencing import Registry, Resource
    from referencing.jsonschema import DRAFT202012

    spec = client.get(f"{API_PREFIX}/openapi.json").json()
    registry = Registry().with_resource("", Resource.from_contents(spec, default_specification=DRAFT202012))

    root = jsonschema.Draft202012Validator(spec, registry=registry)   # 以整份契约为根，$ref 才找得到 components

    def validate(op_schema: dict, payload) -> None:
        root.descend(payload, op_schema)

    return spec, validate


def test_every_read_endpoint_returns_valid_json(client):
    """示例清单里的每个接口：200，并且返回体符合 openapi.json 里声明的结构。"""
    spec, validate = _schema_for(client)
    for name, method, path, url in contract.EXAMPLES:
        r = client.get(API_PREFIX + (url or path))
        assert r.status_code == 200, f"{name}: {r.text[:300]}"
        schema = spec["paths"][API_PREFIX + path][method.lower()]["responses"]["200"]["content"]["application/json"]["schema"]
        validate(schema, r.json())


def test_committed_openapi_is_up_to_date(client):
    """契约文件与代码不分叉：改了接口必须重新导出 contracts/openapi.json。"""
    committed = CONTRACTS / "openapi.json"
    if not committed.is_file():
        pytest.skip("还没导出过契约")
    now = json.dumps(client.app.openapi(), ensure_ascii=False, sort_keys=True)
    assert json.dumps(json.loads(committed.read_text(encoding="utf-8")), ensure_ascii=False, sort_keys=True) == now, (
        "contracts/openapi.json 已经过期，请在 apps/api 下运行 python -m lifehub export-contract")


def test_committed_examples_and_index_match_demo_api():
    """第 14 项：contracts/index.json 与 contracts/examples/*.json 必须与演示接口实时响应一致，且导出可重复。"""
    from fastapi.testclient import TestClient

    idx_path = CONTRACTS / "index.json"
    if not idx_path.is_file():
        pytest.skip("还没导出过契约示例")
    idx = json.loads(idx_path.read_text(encoding="utf-8"))
    assert idx["generatedAt"] == contract.CONTRACT_GENERATED_AT

    app = create_app(Settings(data_root=DEMO_ROOT, demo=True, state_db=None, web_dist=None, fixed_today=contract.CONTRACT_FIXED_DATE))
    c = TestClient(app)
    expected_entries = []
    for name, method, path, url in contract.EXAMPLES:
        expected_entries.append({
            "name": name,
            "method": method,
            "path": API_PREFIX + path,
            "exampleUrl": API_PREFIX + (url or path) if url else None,
            "file": f"examples/{name}.json",
        })
    assert idx["examples"] == expected_entries, "contracts/index.json 已经过期，请运行 python -m lifehub export-contract"

    for item in idx["examples"]:
        req_url = item["exampleUrl"] or item["path"]
        r = c.get(req_url)
        assert r.status_code == 200, f"{item['name']}: {r.text[:200]}"
        committed_example = json.loads((CONTRACTS / item["file"]).read_text(encoding="utf-8"))
        assert r.json() == committed_example, (
            f"contracts/{item['file']} 与当前演示接口输出不一致，请在 apps/api 下运行 python -m lifehub export-contract"
        )


def test_checks_endpoint_respects_task_completion(client):
    """第 10 项：界面上勾掉的逾期待办，/api/v1/checks 不再报 deadline_overdue。"""
    from datetime import date
    from fastapi.testclient import TestClient

    later_app = create_app(Settings(data_root=DEMO_ROOT, demo=True, state_db=None, web_dist=None, fixed_today=date(2027, 9, 1)))
    c = TestClient(later_app)
    before = c.get(f"{API_PREFIX}/checks").json()
    assert any(x["code"] == "deadline_overdue" for x in before["findings"])
    for t in c.get(f"{API_PREFIX}/tasks?status=open").json()["items"]:
        if t.get("deadline"):
            c.patch(f"{API_PREFIX}/tasks/{t['id']}", json={"status": "done"})
    after = c.get(f"{API_PREFIX}/checks").json()
    assert not any(x["code"] == "deadline_overdue" for x in after["findings"])


def test_json_is_camel_case_and_amounts_are_in_yuan(client):
    spec = json.dumps(client.app.openapi(), ensure_ascii=False)
    assert '"downPayment"' in spec and '"down_payment"' not in spec
    car = client.get(f"{API_PREFIX}/car/cars").json()["cars"][0]
    assert car["priceYuan"] > 1000                      # 元，不是万元
    assert set(car) >= {"id", "name", "status", "scores", "weighted", "finance", "note", "asOf"}


def test_meta_and_overview(client):
    meta = client.get(f"{API_PREFIX}/meta").json()
    assert meta["dataMode"] == "demo" and meta["ledgerConnected"] is True
    o = client.get(f"{API_PREFIX}/overview").json()
    assert [m["key"] for m in o["matters"]] == ["car", "house", "ledger"]
    assert {m["status"] for m in o["matters"]} <= {"on_track", "attention", "urgent"}
    assert o["pendingConfirmCount"] > 0 and len(o["decisions"]) >= 2 and o["deadlines"]
    assert o["cashflow"]["recentMonths"] and o["cashflow"]["monthExpenseYuan"] > 0
    assert o["cashflow"]["currentMonth"] == "2026-11"
    assert o["cashflow"]["inProgressMonth"] == "2026-12"
    assert o["cashflow"]["inProgressLastDate"].startswith("2026-12-")
    assert o["cashflow"]["inProgressExpenseYuan"] >= 0
    assert all(f["level"] in {"fresh", "stale"} for f in o["freshness"])


def test_car_scenario_switch(client):
    a = client.get(f"{API_PREFIX}/car/cars?downPayment=0.3&plan=A").json()
    b = client.get(f"{API_PREFIX}/car/cars?downPayment=0.5&plan=B").json()
    ca = {c["id"]: c for c in a["cars"]}
    cb = {c["id"]: c for c in b["cars"]}
    cid = a["cars"][0]["id"]
    assert cb[cid]["finance"]["subsidyYuan"] == 0 and ca[cid]["finance"]["subsidyYuan"] > 0
    assert cb[cid]["finance"]["downPaymentYuan"] > ca[cid]["finance"]["downPaymentYuan"]
    assert cb[cid]["finance"]["monthlyPaymentYuan"] < ca[cid]["finance"]["monthlyPaymentYuan"]
    assert [c["status"] for c in a["cars"]] == sorted((c["status"] for c in a["cars"]),
                                                      key=lambda s: {"main": 0, "danger": 1, "watch": 2, "alt": 3, "budget": 4, "out": 5}[s])
    assert a["downPaymentOptions"] == [0.3, 0.4, 0.5] and [p["id"] for p in a["planOptions"]] == ["A", "B"]
    assert all(p["description"] for p in a["planOptions"])
    assert a["affordability"]["cashSavingsYuan"] > 0 and a["affordability"]["comfortableMonthlyPaymentYuan"] >= 0
    assert a["affordability"]["basis"] == "ledger"
    plan_a = client.get(f"{API_PREFIX}/car/cars?downPayment=0.3&plan=A&cashflowBasis=plan").json()
    assert plan_a["affordability"]["basis"] == "plan"
    assert ca[cid]["highlights"] and ca[cid]["affordability"]["level"] in {"comfortable", "tight", "over_budget"}
    saved = client.put(f"{API_PREFIX}/car/prefs", json={"selectedCarIds": [cid, a["cars"][1]["id"]], "plan": "B", "downPayment": 0.4}).json()
    assert saved["selectedCarIds"] == [cid, a["cars"][1]["id"]] and saved["plan"] == "B" and saved["downPayment"] == 0.4
    loaded = client.get(f"{API_PREFIX}/car/prefs").json()
    assert loaded["selectedCarIds"] == [cid, a["cars"][1]["id"]] and loaded["plan"] == "B"


def test_house_calc_overrides_and_plan(client):
    base = client.get(f"{API_PREFIX}/house/calc").json()
    assert base["monthsToReady"] is not None and base["timeline"][base["monthsToReady"]]["isMilestone"]
    i = base["inputs"]
    assert base["totalNeedYuan"] == i["downYuan"] + base["otherCostsYuan"]
    assert base["otherCostsYuan"] == sum(c["amountYuan"] for c in i["costItems"])
    assert base["monthlyPaymentAfterFundYuan"] == max(0, base["monthlyPaymentYuan"] - i["fundMonthlyYuan"])
    rich = client.get(f"{API_PREFIX}/house/calc?cashYuan=900000").json()
    assert rich["affordableNow"] and rich["monthsToReady"] == 0
    split = client.get(f"{API_PREFIX}/house/calc?loanYuan=480000&fundLoanCapYuan=200000&years=20").json()
    assert [(l["kind"], l["principalYuan"]) for l in split["loans"]] == [("fund", 200000.0), ("commercial", 280000.0)]
    assert all(l["years"] == 20 for l in split["loans"])
    # 改了贷款以后，回显的总价要等于“首付 + 贷款”，不能还是方案里的原价；只改利率或年限时总价不动
    bigger = client.get(f"{API_PREFIX}/house/calc?loanYuan=500000").json()
    assert bigger["inputs"]["priceYuan"] == bigger["inputs"]["downYuan"] + 500000
    assert bigger["inputs"]["priceYuan"] > i["priceYuan"]
    only_years = client.get(f"{API_PREFIX}/house/calc?years=25").json()
    assert only_years["inputs"]["priceYuan"] == i["priceYuan"] and only_years["loans"][0]["years"] == 25
    plan = client.get(f"{API_PREFIX}/plan/car-house").json()
    assert plan["baseline"]["readyMonth"] and plan["assumptions"] and len(plan["rows"]) == 10
    assert any(r["delayMonths"] and r["delayMonths"] > 0 for r in plan["rows"])


def test_tasks_state_round_trip(client):
    tasks = client.get(f"{API_PREFIX}/tasks?kind=decision").json()["items"]
    tid = tasks[0]["id"]
    assert client.patch(f"{API_PREFIX}/tasks/{tid}", json={"status": "done", "resolution": "已拍板"}).json()["status"] == "done"
    assert client.get(f"{API_PREFIX}/tasks?status=done").json()["items"][0]["resolution"] == "已拍板"
    assert tid not in [t["id"] for t in client.get(f"{API_PREFIX}/tasks?status=open").json()["items"]]
    back = client.patch(f"{API_PREFIX}/tasks/{tid}", json={"status": "open"}).json()
    assert back["status"] == "open" and back["resolution"] == "" and back["updatedAt"] is None
    content = client.get(f"{API_PREFIX}/matters/car/content").json()
    assert content["conclusionMarkdown"] and content["changelog"] and content["notes"][0]["title"]


# ---------------------------------------------------------------- 收支（演示账本）
def test_ledger_reads(client):
    o = client.get(f"{API_PREFIX}/ledger/overview").json()
    assert o["totals"]["spendYuan"] > 0 and o["byCategory"] and o["byPlatform"] and len(o["monthly"]) >= 6
    assert abs(o["totals"]["netYuan"] - (o["totals"]["incomeYuan"] - o["totals"]["spendYuan"])) < 0.05
    assert o["totals"]["savingsRate"] is not None
    assert abs(sum(g["ratio"] for g in o["byCategory"]) - 1) < 1e-6
    cal = client.get(f"{API_PREFIX}/ledger/calendar?year=2026&month=11").json()
    assert len(cal["months"]) == 12 and len(cal["days"]) == 30 and cal["availableYears"] == [2026]   # 11 月整天都给
    nov = next(x for x in cal["months"] if x["month"] == "2026-11")
    assert abs(sum(d["expenseYuan"] for d in cal["days"]) - nov["expenseYuan"]) < 0.05      # 逐日加总对得上逐月
    pano = client.get(f"{API_PREFIX}/ledger/panorama").json()
    assert pano["mode"] == "ledger" and len(pano["years"]) == 1 and len(pano["years"][0]["months"]) == 12
    assert abs(pano["totals"]["expenseYuan"] - o["totals"]["spendYuan"]) < 0.05
    assert abs(pano["totals"]["netYuan"] - (pano["totals"]["incomeYuan"] - pano["totals"]["expenseYuan"])) < 0.05
    pano_demo = client.get(f"{API_PREFIX}/ledger/panorama?demo=true").json()
    assert pano_demo["mode"] == "demo" and len(pano_demo["years"]) == 8 and pano_demo["totals"]["peakMonth"]
    demo_y = pano_demo["years"][0]
    demo_m = next(m for m in demo_y["months"] if m["days"])
    demo_d_key = next(iter(demo_m["days"]))
    demo_day = client.get(f"{API_PREFIX}/ledger/days/{demo_y['year']}-{demo_m['month']:02d}-{int(demo_d_key):02d}?demo=true").json()
    assert abs(demo_day["expenseYuan"] - demo_m["days"][demo_d_key]["expenseYuan"]) < 0.05
    day = client.get(f"{API_PREFIX}/ledger/days/2026-11-10").json()
    assert day["items"] and day["incomeYuan"] > 0                     # 发薪日
    m = client.get(f"{API_PREFIX}/ledger/months/2026-11").json()
    assert m["expenseMomRatio"] is not None and m["topExpenses"] and m["prevExpenseYuan"] > 0
    assert m["savingsRate"] is not None
    pend = client.get(f"{API_PREFIX}/ledger/pending").json()
    assert pend["count"] == 8 and all(t["status"] == "pending" for t in pend["items"])
    assert client.get(f"{API_PREFIX}/ledger/transfers").json()["count"] > 0
    # 三种状态筛出来正好是全部交易，且每笔的 status 和筛选条件一致；待确认数和总控台角标同口径
    pages = {s: client.get(f"{API_PREFIX}/ledger/transactions?status={s}&pageSize=500").json() for s in ("confirmed", "pending", "duplicate")}
    assert sum(p["total"] for p in pages.values()) == client.get(f"{API_PREFIX}/ledger/transactions").json()["total"]
    assert all(t["status"] == s for s, p in pages.items() for t in p["items"])
    assert pages["pending"]["total"] == pend["count"] == client.get(f"{API_PREFIX}/overview").json()["pendingConfirmCount"]


def test_ledger_transaction_list_and_detail(client):
    page = client.get(f"{API_PREFIX}/ledger/transactions?page=2&pageSize=10").json()
    assert page["page"] == 2 and len(page["items"]) == 10 and page["items"][0]["id"] != page["items"][1]["id"]
    alipay = client.get(f"{API_PREFIX}/ledger/transactions?platform=alipay&pageSize=500").json()
    assert alipay["items"] and all(t["platform"] == "alipay" for t in alipay["items"])
    search = client.get(f"{API_PREFIX}/ledger/transactions?q=示例超市").json()
    assert search["items"] and all("示例超市" in t["counterparty"] for t in search["items"])
    assert all(t["amountYuan"] < 0 for t in client.get(f"{API_PREFIX}/ledger/transactions?direction=expense").json()["items"])
    tx = client.get(f"{API_PREFIX}/ledger/transactions/1").json()
    assert tx["date"] == tx["txTime"][:10] and tx["time"] and isinstance(tx["links"], list)


def test_ledger_edit_rules(client):
    tx = client.get(f"{API_PREFIX}/ledger/pending").json()["items"][0]
    tid = tx["id"]
    assert tx["category"] == "其他支出"
    r = client.patch(f"{API_PREFIX}/ledger/transactions/{tid}", json={"category": "餐饮美食", "note": "按类目定义改餐食"})
    assert r.status_code == 200 and r.json()["categoryUser"] == "餐饮美食" and r.json()["category"] == "餐饮美食"
    assert r.json()["categoryAuto"] == "其他支出"                       # 自动位不被覆盖
    assert r.json()["amountYuan"] == tx["amountYuan"]                  # 金额不可改
    r = client.patch(f"{API_PREFIX}/ledger/transactions/{tid}", json={"category": "不存在的类目"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_change"
    assert r.json()["error"]["requestId"]
    confirmed = client.post(f"{API_PREFIX}/ledger/transactions/{tid}/confirm").json()
    assert confirmed["status"] == "confirmed" and confirmed["manuallyConfirmed"]
    spend = client.get(f"{API_PREFIX}/ledger/overview").json()["totals"]["spendYuan"]
    other = next(t["id"] for t in client.get(f"{API_PREFIX}/ledger/transactions?pageSize=50").json()["items"] if t["id"] != tid)
    dup = client.patch(f"{API_PREFIX}/ledger/transactions/{tid}", json={"duplicate_of": other}).json()
    assert dup["direction"] == "excluded" and dup["status"] == "duplicate" and dup["duplicateOf"] == other
    assert client.get(f"{API_PREFIX}/ledger/transactions?status=duplicate").json()["total"] == 1
    # 标成重复以后，总支出里立刻不再有这一笔
    after = client.get(f"{API_PREFIX}/ledger/overview").json()["totals"]["spendYuan"]
    assert abs(spend - after + tx["amountYuan"]) < 0.01
    back = client.patch(f"{API_PREFIX}/ledger/transactions/{tid}", json={"clear_dup": True}).json()
    assert back["direction"] == "expense" and back["status"] == "confirmed" and back["duplicateOf"] is None
    assert client.get(f"{API_PREFIX}/ledger/overview").json()["totals"]["spendYuan"] == spend
    assert client.get(f"{API_PREFIX}/ledger/transactions?status=duplicate").json()["total"] == 0


def test_ledger_imports_rules_and_categories(client):
    before = client.get(f"{API_PREFIX}/ledger/imports").json()
    assert before["inbox"] and before["lastRecon"]["findings"] and before["history"] and before["capabilities"]["excel_report"]
    up = client.post(f"{API_PREFIX}/ledger/imports", files=[("files", ("示例银行流水.pdf", b"%PDF-1.4 demo", "application/pdf"))])
    assert up.status_code == 200 and up.json()["stored"][0]["platform"] == "bank"
    run = client.post(f"{API_PREFIX}/ledger/imports/run")
    assert run.status_code == 200 and run.json()["rowsNew"] > 0
    assert client.post(f"{API_PREFIX}/ledger/imports/run").status_code == 400            # 已清空
    after = client.get(f"{API_PREFIX}/ledger/imports").json()
    assert after["inbox"] == [] and len(after["history"]) == len(before["history"]) + 1
    assert client.post(f"{API_PREFIX}/ledger/recon").json()["ok"] is True
    assert client.post(f"{API_PREFIX}/ledger/reports/review-pack").json()["kind"] == "review_pack"
    assert client.post(f"{API_PREFIX}/ledger/reports/nope").status_code == 404

    cats = client.get(f"{API_PREFIX}/ledger/categories").json()["items"]
    assert any(c["kind"] == "income" for c in cats) and all("示例" not in c["name"] for c in cats)
    rule = client.post(f"{API_PREFIX}/ledger/rules", json={"platform": "jd", "scope": "counterparty", "pattern": "示例书店",
                                                           "category": "教育学习", "priority": 50})
    assert rule.status_code == 400 and rule.json()["error"]["code"] == "invalid_rule"    # 类目不存在
    rule = client.post(f"{API_PREFIX}/ledger/rules", json={"platform": "jd", "scope": "counterparty", "pattern": "示例书店",
                                                           "category": "其他支出", "priority": 50})
    rid = rule.json()["id"]
    assert rule.status_code == 201 and rule.json()["enabled"] is True and rule.json()["builtin"] is False
    assert client.patch(f"{API_PREFIX}/ledger/rules/{rid}", json={"enabled": False}).json()["enabled"] is False
    assert client.delete(f"{API_PREFIX}/ledger/rules/{rid}").status_code == 204
    builtin = next(r["id"] for r in client.get(f"{API_PREFIX}/ledger/rules").json()["items"] if r["builtin"])
    assert client.delete(f"{API_PREFIX}/ledger/rules/{builtin}").status_code == 400


# ---------------------------------------------------------------- 错误格式与模式
@pytest.mark.parametrize("method,path", [
    ("GET", "/api/v1/definitely-not-a-route"), ("GET", "/api/v1/matters/nope/content"), ("GET", "/api/v1/ledger/transactions/999999"),
    ("GET", "/api/v1/house/calc?scenarioId=nope"), ("GET", "/api/v1/car/cars?plan=Z"),
    ("GET", "/api/v1/car/cars?downpayment=0.5"), ("GET", "/api/v1/car/cars?downPayment=7"),
    ("GET", "/api/v1/ledger/transactions?page=abc"), ("GET", "/api/v1/ledger/months/2026-13"),
    ("GET", "/api/v1/ledger/days/20261101"), ("GET", "/api/v1/ledger/calendar?year=2026&month=13"),
    ("GET", "/api/v1/ledger/calendar?year=2031"), ("PATCH", "/api/v1/tasks/nope"),
])
def test_errors_share_one_shape(client, method, path):
    r = client.request(method, path, json={} if method == "PATCH" else None)
    assert r.status_code in {400, 404, 422}, f"{path} -> {r.status_code}"
    body = r.json()
    assert set(body) == {"error"} and {"code", "message", "requestId"} <= set(body["error"])
    assert body["error"]["code"] != ""


def test_request_id_is_echoed(client):
    r = client.get(f"{API_PREFIX}/nope", headers={"X-Request-ID": "abc123"})
    assert r.status_code == 404 and r.json()["error"]["requestId"] == "abc123"


def test_real_mode_refuses_ledger_until_merged():
    from fastapi.testclient import TestClient

    if not (REPO_ROOT / "事实/个人画像.yaml").is_file():
        pytest.skip("没有真实数据")
    c = TestClient(create_app(Settings(data_root=REPO_ROOT, demo=False, state_db=None, web_dist=None)))
    assert c.get(f"{API_PREFIX}/meta").json()["dataMode"] == "real"
    assert c.get(f"{API_PREFIX}/meta").json()["ledgerConnected"] is False
    r = c.get(f"{API_PREFIX}/ledger/overview")
    assert r.status_code == 501 and r.json()["error"]["code"] == "ledger_not_connected"
    assert c.get(f"{API_PREFIX}/overview").status_code == 200


def test_default_settings_never_touch_real_data(monkeypatch):
    monkeypatch.delenv("LIFEHUB_DATA", raising=False)
    from lifehub.settings import load_settings

    s = load_settings()
    assert s.demo is True and s.data_root == DEMO_ROOT and s.state_db is None


def test_spa_fallback_serves_index_for_unknown_routes(tmp_path: Path):
    from fastapi.testclient import TestClient

    (tmp_path / "index.html").write_text("<html>life-hub</html>", encoding="utf-8")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app.js").write_text("console.log(1)", encoding="utf-8")
    c = TestClient(create_app(Settings(data_root=DEMO_ROOT, demo=True, state_db=None, web_dist=tmp_path)))
    assert c.get("/decisions/car").status_code == 200 and "life-hub" in c.get("/").text
    assert c.get("/assets/app.js").status_code == 200
    r = c.get("/api/v1/nope")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"    # 接口的 404 不能被首页吞掉
