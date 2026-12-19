# -*- coding: utf-8 -*-
"""系统接口：实例信息与检查结果。"""
from __future__ import annotations

from datetime import date, datetime, time

from fastapi import APIRouter, Depends, Request

from lifehub import __version__
from lifehub.api import deps
from lifehub.api.schemas import ChecksOut, FindingOut, MetaOut
from lifehub.checks import run_checks, summary
from lifehub.settings import Settings

router = APIRouter(tags=["system"])


@router.get("/meta", response_model=MetaOut, summary="实例信息：版本、数据模式、账本是否已接入")
def meta(request: Request, w=Depends(deps.world), s: Settings = Depends(deps.settings)):
    dates = [m.as_of for m in w.matters.values()]
    gen_at = datetime.combine(s.fixed_today, time.min) if s.fixed_today is not None else datetime.now()
    return MetaOut(
        version=__version__,
        data_mode="demo" if w.demo else "real",
        snapshot_date=max(dates) if dates else None,
        ledger_connected=request.app.state.ledger is not None,
        generated_at=gen_at,
    )


@router.get("/checks", response_model=ChecksOut, summary="检查闸门的结果：结构、锚点、一致性、新鲜度、截止日")
def checks(w=Depends(deps.world), store=Depends(deps.state), cur_today: date = Depends(deps.today)):
    findings = run_checks(w, cur_today, task_states=store.all())
    s = summary(findings)
    return ChecksOut(errors=s["errors"], warnings=s["warnings"],
                     findings=[FindingOut(level=x.level, code=x.code, message=x.message, matter=x.matter) for x in findings])
