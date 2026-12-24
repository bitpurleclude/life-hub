# -*- coding: utf-8 -*-
"""接口契约：/api/v1 的请求与响应模型（按领域分文件组织，此处统一聚合导出保持完全兼容）。

改契约模型后必须重新导出：python -m lifehub export-contract。
字段驼峰命名由 CamelModel 自动生成；这里只写蛇形。
"""
from __future__ import annotations

from lifehub.api.schemas.agent import *  # noqa: F401,F403
from lifehub.api.schemas.car import *  # noqa: F401,F403
from lifehub.api.schemas.common import *  # noqa: F401,F403
from lifehub.api.schemas.house import *  # noqa: F401,F403
from lifehub.api.schemas.ledger import *  # noqa: F401,F403
from lifehub.api.schemas.trips import *  # noqa: F401,F403
from lifehub.api.schemas.workspace import *  # noqa: F401,F403
