# -*- coding: utf-8 -*-
"""装修全案与用车手账接口端到端集成测试。"""
from __future__ import annotations

from datetime import date

from fastapi.testclient import TestClient

from lifehub.api.main import create_app
from lifehub.settings import DEMO_ROOT, Settings


def _make_client(tmp_path) -> TestClient:
    settings = Settings(
        data_root=DEMO_ROOT,
        demo=True,
        state_db=tmp_path / "state.db",
        web_dist=None,
        fixed_today=date(2026, 12, 18),
    )
    return TestClient(create_app(settings))


def test_house_renovation_workspace_crud(tmp_path):
    client = _make_client(tmp_path)

    # 1. 首次访问自动种子化
    r = client.get("/api/v1/house/renovation")
    assert r.status_code == 200
    data = r.json()
    assert data["profile"]["mode"] == "planning"
    assert data["profile"]["activeTier"] == "standard"
    assert len(data["pitfalls"]) >= 16
    assert len(data["wishlist"]) >= 16
    assert len(data["stages"]) == 8
    assert len(data["notes"]) >= 6
    assert data["summary"]["houseRef"] is not None
    assert len(data["houseScenariosRef"]) >= 1

    # 2. 更新风格与档位
    updated_profile = {
        **data["profile"],
        "activeTier": "minimal",
        "grossAreaSqm": 80,
        "styleTags": ["极简实用", "原木风"],
        "familySupportYuan": 20000,
    }
    updated_profile.pop("updatedAt", None)
    r = client.put("/api/v1/house/renovation/profile", json=updated_profile)
    assert r.status_code == 200
    d2 = r.json()
    assert d2["profile"]["activeTier"] == "minimal"
    assert d2["summary"]["activeTier"] == "minimal"
    assert d2["summary"]["familySupportYuan"] == 20000

    # 3. 新增意向家具条目（驼峰输入）
    r = client.post(
        "/api/v1/house/renovation/entries",
        json={
            "kind": "wishlist",
            "payload": {
                "name": "主卧实木床 + 护脊床垫",
                "category": "furniture",
                "room": "master_bed",
                "priority": "minimal",
                "brandModel": "源氏木语 + 喜临门",
                "specSize": "1.8m × 2.0m",
                "budgetYuan": 4200,
                "buyingTips": "床箱选排骨架透气",
            },
        },
    )
    assert r.status_code == 201
    d3 = r.json()
    added = [w for w in d3["wishlist"] if w["name"] == "主卧实木床 + 护脊床垫"]
    assert len(added) == 1
    new_id = added[0]["id"]
    assert d3["summary"]["minimalTotalYuan"] == d2["summary"]["minimalTotalYuan"] + 4200

    # 4. 更新避坑条目为已掌握
    first_pitfall = d3["pitfalls"][0]
    r = client.put(
        f"/api/v1/house/renovation/entries/{first_pitfall['id']}",
        json={
            "kind": "pitfall",
            "payload": {
                "category": first_pitfall["category"],
                "title": first_pitfall["title"],
                "pitfall": first_pitfall["pitfall"],
                "strategy": first_pitfall["strategy"],
                "severity": first_pitfall["severity"],
                "checked": True,
                "tags": first_pitfall["tags"],
                "note": "已记到签约清单",
            },
        },
    )
    assert r.status_code == 200
    assert r.json()["summary"]["pitfallCheckedCount"] == 1

    # 5. 删除新增条目
    r = client.delete(f"/api/v1/house/renovation/entries/{new_id}")
    assert r.status_code == 200
    assert all(w["id"] != new_id for w in r.json()["wishlist"])

    # 6. 非法校验与不存在条目
    assert client.post("/api/v1/house/renovation/entries", json={"kind": "wishlist", "payload": {}}).status_code == 422
    assert client.delete("/api/v1/house/renovation/entries/not-exists").status_code == 404

    # 7. 重置模板
    r = client.post("/api/v1/house/renovation/reset")
    assert r.status_code == 200
    assert r.json()["profile"]["activeTier"] == "standard"
    assert r.json()["summary"]["pitfallCheckedCount"] == 0


def test_car_garage_workspace_crud(tmp_path):
    client = _make_client(tmp_path)

    # 1. 首次访问自动种子化
    r = client.get("/api/v1/car/garage")
    assert r.status_code == 200
    data = r.json()
    assert data["profile"]["mode"] == "planning"
    assert data["profile"]["powerKind"] == "bev"
    assert len(data["pitfalls"]) == 14
    assert len(data["accessories"]) == 12
    assert len(data["checklists"]) == 4
    assert len(data["schedules"]) == 5
    assert data["summary"]["monthlyAvgYuan"] > 0

    # 2. 更新养车沙盘参数
    prof = {**data["profile"], "annualKm": 18000, "homeChargeRatio": 0.9, "annualInsuranceYuan": 4000}
    prof.pop("updatedAt", None)
    r = client.put("/api/v1/car/garage/profile", json=prof)
    assert r.status_code == 200
    d2 = r.json()
    assert d2["profile"]["annualKm"] == 18000
    assert d2["summary"]["annualInsuranceYuan"] == 4000

    # 3. 新增随车配件
    r = client.post(
        "/api/v1/car/garage/entries",
        json={
            "kind": "accessory",
            "payload": {
                "name": "车载吸尘器",
                "category": "comfort",
                "priority": "optional",
                "brandModel": "小米随手吸尘器",
                "budgetYuan": 199,
                "status": "planning",
                "buyingTips": "挑 Type-C 充电款",
            },
        },
    )
    assert r.status_code == 201
    d3 = r.json()
    added = [a for a in d3["accessories"] if a["name"] == "车载吸尘器"]
    assert len(added) == 1
    acc_id = added[0]["id"]

    # 4. 更新周期提醒为即将到期
    sched = d3["schedules"][0]
    r = client.put(
        f"/api/v1/car/garage/entries/{sched['id']}",
        json={
            "kind": "schedule",
            "payload": {
                "category": sched["category"],
                "title": sched["title"],
                "intervalMonths": sched["intervalMonths"],
                "intervalKm": sched["intervalKm"],
                "lastDate": "",
                "lastKm": None,
                "nextDueDate": "2027-01-10",
                "estYuan": sched["estYuan"],
                "status": "upcoming",
                "note": "记得预约",
            },
        },
    )
    assert r.status_code == 200
    assert r.json()["summary"]["upcomingScheduleCount"] >= 1

    # 5. 删除配件 & 404 & 重置
    assert client.delete(f"/api/v1/car/garage/entries/{acc_id}").status_code == 200
    assert client.delete("/api/v1/car/garage/entries/missing-id").status_code == 404
    r = client.post("/api/v1/car/garage/reset")
    assert r.status_code == 200
    assert r.json()["profile"]["annualKm"] == 12000
