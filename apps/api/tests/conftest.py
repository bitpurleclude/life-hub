# -*- coding: utf-8 -*-
"""测试公共夹具。接口测试一律跑演示模式：不读真实数据，状态库放内存。"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from lifehub.api.main import create_app
from lifehub.settings import DEMO_ROOT, REPO_ROOT, Settings
from lifehub.sources import World, load_world


@pytest.fixture(scope="session")
def client() -> TestClient:
    app = create_app(Settings(data_root=DEMO_ROOT, demo=True, state_db=None, web_dist=None))
    return TestClient(app)


@pytest.fixture(scope="session")
def demo_world() -> World:
    return load_world(DEMO_ROOT, demo=True)


@pytest.fixture(scope="session")
def real_world() -> World:
    """仓库根目录下的真实数据；换一台没有真实数据的机器上跑则跳过相关用例。"""
    if not (REPO_ROOT / "事实/个人画像.yaml").is_file():
        pytest.skip("没有真实数据")
    return load_world(REPO_ROOT, demo=False)
