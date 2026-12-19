# -*- coding: utf-8 -*-
"""评分：加权分与“首期 → 购入分”的阶梯。纯函数。"""
from __future__ import annotations

import math
from fractions import Fraction

from lifehub.sources import Axis, LadderStep


def weighted_score(scores: dict[str, float], axes: list[Axis]) -> float:
    """加权分，保留两位小数。

    用精确分数运算再四舍五入：7.505 这种恰好卡在进位点上的数，任何语言算出来都一样。
    """
    total = sum((Fraction(str(scores[a.key])) * Fraction(str(a.weight)) for a in axes if a.key in scores), Fraction(0))
    return math.floor(total * 100 + Fraction(1, 2)) / 100


def purchase_score(first_payment_yuan: float, steps: list[LadderStep]) -> float | None:
    """按购入阶梯，由首期得出购入分。max 为 None 的一档是兜底。"""
    for step in steps:
        if step.max_first_payment_yuan is None or first_payment_yuan <= step.max_first_payment_yuan:
            return step.score
    return None
