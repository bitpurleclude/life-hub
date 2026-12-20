# -*- coding: utf-8 -*-
"""可插拔 IM 通道适配层（Phase 2：飞书私信对话与 Tier 2 交互审批卡片）。"""
from __future__ import annotations

from lifehub.im.feishu import FeishuAdapter, FeishuClient, build_proposal_card

__all__ = [
    "FeishuAdapter",
    "FeishuClient",
    "build_proposal_card",
]
