# -*- coding: utf-8 -*-
"""Tier 2 权威数据变更提案审批服务：统一 Web 与飞书通道的审批与 data_git 过期校验。"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from lifehub.agent.db import AgentStore
from lifehub.cache.epoch import EpochBus

ProposalDecisionStatus = Literal["not_found", "already_decided", "stale", "decided"]

DEFAULT_STALE_NOTE = "数据仓版本已变更，该提案基于旧版事实，已自动标为过期"


@dataclass(frozen=True)
class ProposalDecisionResult:
    status: ProposalDecisionStatus
    proposal: dict[str, Any] | None = None


def decide_tier2_proposal(
    agent_store: AgentStore,
    epoch_bus: EpochBus,
    proposal_id: str,
    *,
    decision: str,
    note: str = "",
    stale_note: str = DEFAULT_STALE_NOTE,
) -> ProposalDecisionResult:
    """执行 Tier 2 变更提案审批，并在批准前校验 data_git Epoch 防基于旧事实覆盖。"""
    prop = agent_store.get_proposal(proposal_id)
    if prop is None:
        return ProposalDecisionResult(status="not_found", proposal=None)
    if prop["status"] != "pending":
        return ProposalDecisionResult(status="already_decided", proposal=prop)

    if decision == "approved":
        base_epoch = prop.get("base_epoch") or {}
        _, cur_epoch = epoch_bus.digest(("data_git", "ledger", "car", "house"))
        if base_epoch.get("data_git") and cur_epoch.get("data_git") != base_epoch.get("data_git"):
            stale_rec = agent_store.decide_proposal(
                proposal_id,
                decision="stale",
                note=stale_note,
            )
            return ProposalDecisionResult(status="stale", proposal=stale_rec or prop)

    updated = agent_store.decide_proposal(proposal_id, decision=decision, note=note)
    return ProposalDecisionResult(status="decided", proposal=updated or prop)
