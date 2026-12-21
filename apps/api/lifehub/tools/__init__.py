# -*- coding: utf-8 -*-
"""Unified Tool Registry & Gateway 包入口。"""
from __future__ import annotations

from lifehub.tools.domain_car import register_car_tools
from lifehub.tools.domain_evolution import register_evolution_tools
from lifehub.tools.domain_facts import register_facts_tools
from lifehub.tools.domain_house import register_house_tools
from lifehub.tools.domain_ledger import register_ledger_tools
from lifehub.tools.domain_proactive import register_proactive_tools
from lifehub.tools.domain_system import register_system_tools
from lifehub.tools.domain_vault import register_vault_tools
from lifehub.tools.gateway import ToolExecutionError, ToolExecutionResult, ToolGateway
from lifehub.tools.privacy import OutboundDLPFilter, PrivacyProjector
from lifehub.tools.registry import ToolContext, ToolRegistry, ToolSpec


def build_default_registry() -> ToolRegistry:
    reg = ToolRegistry()
    register_facts_tools(reg)
    register_ledger_tools(reg)
    register_car_tools(reg)
    register_house_tools(reg)
    register_proactive_tools(reg)
    register_vault_tools(reg)
    register_evolution_tools(reg)
    register_system_tools(reg)
    return reg


__all__ = [
    "OutboundDLPFilter",
    "PrivacyProjector",
    "ToolContext",
    "ToolExecutionError",
    "ToolExecutionResult",
    "ToolGateway",
    "ToolRegistry",
    "ToolSpec",
    "build_default_registry",
]
