# -*- coding: utf-8 -*-
"""汽车领域服务：单车金融方案解析、查询覆写校验与主推车型默认方案测算。"""
from __future__ import annotations

from datetime import date
import json

from lifehub.api.common import ApiError
from lifehub.core.finance import (
    CarFinanceOption,
    FinanceMode,
    build_car_finance_options,
    select_car_finance_option,
)
from lifehub.core.tags import resolve_finance_policy
from lifehub.sources import Car, CarBrand, World


def parse_finance_overrides(raw: str | None) -> dict[str, str]:
    """解析查询参数中的单车金融方案覆写 JSON（carId -> optionId），非法格式返回 422。"""
    if raw is None or raw == "":
        return {}
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError) as exc:
        raise ApiError(422, "validation_failed", f"financeOverridesJson 不是合法的 JSON：{exc}") from exc
    if not isinstance(parsed, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in parsed.items()):
        raise ApiError(422, "validation_failed", "financeOverridesJson 必须是字符串键值 JSON 对象")
    return parsed


def resolve_car_finance(
    w: World,
    car: Car,
    brands_by_id: dict[str, CarBrand],
    dp: float,
    plan: str,
    finance_mode: FinanceMode,
    overrides: dict[str, str],
    today: date,
) -> tuple[CarFinanceOption, list[CarFinanceOption], str]:
    """解析单台车在指定首付比例、方案与金融模式下的生效金融选项、全部候选及推荐项 ID。"""
    brand = brands_by_id.get(car.brand_id) if car.brand_id else None
    eff_policy, _ = resolve_finance_policy(car, brand)
    options, rec_id = build_car_finance_options(
        price_yuan=car.price_yuan,
        policy=w.auto_policy,
        income_monthly_yuan=w.profile.income.monthly_net_yuan.value,
        upkeep_monthly_yuan=car.upkeep_monthly_yuan,
        down_payment=dp,
        plan=plan,
        interest_free=car.interest_free,
        months=w.car_rules.display.months,
        finance_policy=eff_policy,
        today=today,
    )
    selected = select_car_finance_option(
        options,
        rec_id,
        finance_mode=finance_mode,
        override_option_id=overrides.get(car.id),
    )
    return selected, options, rec_id


def pick_main_car_finance(
    w: World,
    today: date,
    *,
    down_payment: float | None = None,
    plan: str | None = None,
) -> tuple[Car, CarFinanceOption] | None:
    """选取首台主推车型并按最优金融方案（finance_mode='best'）测算月供与月总成本。

    与 `/car/cars` 共用同一条 `resolve_car_finance` 链路，保证总控台与买车台口径一致。
    """
    if not (w.car_rules and w.auto_policy and w.profile):
        return None
    main = next((c for c in w.cars if c.status == "main"), None)
    if main is None:
        return None
    dp = w.car_rules.display.default_down_payment if down_payment is None else down_payment
    eff_plan = w.car_rules.purchase_ladder.scenario["plan"] if plan is None else plan
    selected, _options, _rec_id = resolve_car_finance(
        w,
        main,
        w.brand_map(),
        dp,
        eff_plan,
        "best",
        {},
        today,
    )
    return main, selected
