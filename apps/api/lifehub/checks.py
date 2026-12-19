# -*- coding: utf-8 -*-
"""检查闸门：每次构建前跑一遍。只报告，不替你做决定。

用法：python -m lifehub check（默认查真实数据，加 --demo 查演示数据）。
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from lifehub.core.finance import car_finance, check_red_lines, round_to_0p1w, round_yuan
from lifehub.core.house import house_calc, scenario_inputs
from lifehub.core.scoring import purchase_score, weighted_score
from lifehub.sources import Dated, Freshness as FreshnessCfg, World


@dataclass(frozen=True)
class Finding:
    level: str          # error | warn | info
    code: str
    message: str
    matter: str | None = None
    subject: str | None = None     # 出问题的条目 id，例如某台车


@dataclass(frozen=True)
class Freshness:
    key: str
    label: str
    matter: str | None
    as_of: date | None
    age_days: int | None
    threshold_days: int
    hint: str

    @property
    def level(self) -> str:
        if self.age_days is None:
            return "stale"
        return "fresh" if self.age_days <= self.threshold_days else "stale"


def _age(as_of: date | None, today: date) -> int | None:
    return None if as_of is None else (today - as_of).days


def freshness(w: World, today: date) -> list[Freshness]:
    """各数据源多久没更新了。口径日取各条目里最新的一个；买车规则缺失时回退默认阈值。"""
    fresh = w.car_rules.freshness if w.car_rules else FreshnessCfg()
    out: list[Freshness] = []
    if w.cars:
        price = max((c.price_as_of or c.as_of) for c in w.cars)
        score = max(c.as_of for c in w.cars)
        out.append(Freshness("car.price", "车价与车选", "car", price, _age(price, today), fresh.price_days,
                             "车价或优惠口径可能已变，请刷新候选清单"))
        out.append(Freshness("car.score", "评分与权重", "car", score, _age(score, today), fresh.score_days,
                             "有新车上市或权重调整时请重新评分"))
    if w.auto_policy:
        p = w.auto_policy
        out.append(Freshness("policy.auto", "购车政策", "car", p.as_of, _age(p.as_of, today), fresh.policy_days,
                             "补贴、税率、贷款费率可能已调整"))
    if w.profile:
        out.append(Freshness("profile", "个人画像", None, w.profile.as_of, _age(w.profile.as_of, today), fresh.profile_days,
                             "存款、收入、公积金余额可能已变化"))
    if w.house:
        out.append(Freshness("house", "购房方案", "house", w.house.as_of, _age(w.house.as_of, today), fresh.policy_days,
                             "房价、利率、政策可能已变化"))
    return out


def _check_car(w: World, today: date, add) -> None:
    if not (w.car_rules and w.auto_policy and w.profile):
        return
    rules, policy, profile = w.car_rules, w.auto_policy, w.profile
    income = profile.income.monthly_net_yuan.value
    total_w = sum(a.weight for a in rules.axes)
    if abs(total_w - 1) > 0.001:
        add("error", "weights_sum", f"权重合计是 {total_w:.4f}，不是 1", "car")
    keys = {a.key for a in rules.axes}
    status_keys = {s.key for s in rules.status_definitions}
    seen_brands: set[str] = set()
    for b in w.brands:
        if b.id in seen_brands:
            add("error", "brand_id_duplicate", f"品牌 {b.id} 重复", "car")
        seen_brands.add(b.id)
    seen: set[str] = set()
    ladder = rules.purchase_ladder
    red_line_statuses = {s.key for s in rules.status_definitions if s.key not in {"out", "danger"}}
    for c in w.cars:
        name = f"{c.name}（{c.id}）"
        if c.id in seen:
            add("error", "car_id_duplicate", f"{c.id} 重复", "car")
        seen.add(c.id)
        if c.brand_id and seen_brands and c.brand_id not in seen_brands:
            add("error", "car_brand_unknown", f"{name} 引用的品牌 {c.brand_id} 未在 品牌.yaml 中定义", "car", c.id)
        if c.status not in status_keys:
            add("error", "car_status_unknown", f"{name} 的状态 {c.status} 没有定义", "car", c.id)
        if set(c.scores) != keys:
            add("error", "car_score_keys", f"{name} 的评分维度与规则不一致", "car", c.id)
            continue
        fin = car_finance(price_yuan=c.price_yuan, policy=policy, income_monthly_yuan=income,
                          upkeep_monthly_yuan=c.upkeep_monthly_yuan, down_payment=ladder.scenario["down_payment"],
                          plan=ladder.scenario["plan"], interest_free=c.interest_free,
                          months=rules.display.months)
        a = w.car_anchors.get(c.id)
        if a:
            got = {
                "首期": (round_to_0p1w(fin.first_payment_yuan), a.first_payment_0p1w_yuan),
                "签约垫付": (round_to_0p1w(fin.upfront_cash_yuan), a.upfront_0p1w_yuan),
                "月供": (round_yuan(fin.monthly_payment_yuan), a.monthly_payment_yuan),
                "月总支出": (round_yuan(fin.monthly_total_yuan), a.monthly_total_yuan),
                "支出占比": (round_yuan(fin.income_ratio * 100), a.income_ratio_pct),
            }
            for label, (mine, want) in got.items():
                if want is not None and mine != want:
                    add("error", "anchor_mismatch", f"{name} 的{label}算出 {mine}，锚点是 {want}", "car", c.id)
            if a.weighted is not None and abs(weighted_score(c.scores, rules.axes) - a.weighted) > 0.011:
                add("error", "anchor_mismatch", f"{name} 的加权分算出 {weighted_score(c.scores, rules.axes)}，锚点是 {a.weighted}", "car", c.id)
        elif c.status in {"main", "alt"}:
            add("warn", "missing_anchor", f"{name} 状态为主推/备选（{c.status}）但尚未登记锚点", "car", c.id)
        derived = purchase_score(fin.first_payment_yuan, ladder.steps)
        if derived is not None and derived != c.scores.get("purchase"):
            add("warn", "purchase_score_mismatch",
                f"{name} 的购入分手填 {c.scores.get('purchase')}，按阶梯应是 {derived}"
                f"（首期 {fin.first_payment_yuan / 10000:.2f} 万）—— 以哪个为准待你定", "car", c.id)
        over_p, over_t = check_red_lines(fin, rules.red_lines)
        if (over_p or over_t) and c.status in red_line_statuses:
            level = "warn" if rules.red_lines.status == "active" else "info"
            which = "、".join(x for x, y in (("月供", over_p), ("月总支出", over_t)) if y)
            add(level, "red_line_exceeded",
                f"{name} 的{which}超过红线（红线状态：{rules.red_lines.status}）", "car", c.id)
        age = _age(c.price_as_of or c.as_of, today)
        if age is not None and age > rules.freshness.price_days:
            add("warn", "stale_price", f"{name} 的车价口径已 {age} 天没更新", "car", c.id)
    for orphan_id in sorted(set(w.car_anchors) - seen):
        add("error", "orphan_anchor", f"锚点 {orphan_id} 在车选中不存在", "car", orphan_id)


def _check_house(w: World, today: date, add) -> None:
    if not (w.house and w.profile):
        return
    p = w.profile
    for a in w.house.anchors:
        s = w.scenario(a.scenario_id)
        if s is None:
            add("error", "anchor_mismatch", f"买房锚点引用了不存在的方案 {a.scenario_id}", "house")
            continue
        start = w.house.start_date or w.house.as_of
        inp = scenario_inputs(s, start, p.savings.cash_yuan.value, p.living.cash_save_monthly_yuan.value,
                              p.housing_fund.balance_yuan.value, p.housing_fund.monthly_deposit_yuan.value)
        r = house_calc(inp)
        if a.months_to_ready is not None and r.months_to_ready != a.months_to_ready:
            add("error", "anchor_mismatch",
                f"{s.name} 算出 {r.months_to_ready} 个月，锚点是 {a.months_to_ready} 个月", "house")
        if a.monthly_payment_yuan is not None and abs(r.monthly_payment_yuan - a.monthly_payment_yuan) > 1:
            add("error", "anchor_mismatch",
                f"{s.name} 月供算出 {r.monthly_payment_yuan:.2f}，锚点是 {a.monthly_payment_yuan}", "house")


# 按事项注册的检查函数表：新增事项时在此追加 key -> checker
MATTER_CHECKERS = {
    "car": _check_car,
    "house": _check_house,
}


def run_checks(
    w: World,
    today: date | None = None,
    task_states: dict[str, dict] | None = None,
) -> list[Finding]:
    today = today or date.today()
    states = task_states or {}
    f: list[Finding] = []

    def add(level: str, code: str, message: str, matter: str | None = None, subject: str | None = None) -> None:
        f.append(Finding(level, code, message, matter, subject))

    # ---- 结构：源文件错误
    for e in w.errors:
        add("error", "source_invalid", e)

    # ---- 各事项结构与锚点检查
    for checker in MATTER_CHECKERS.values():
        checker(w, today, add)

    # ---- 事实：未经确认的数字
    if w.profile:
        p = w.profile
        facts: list[tuple[str, Dated]] = [
            ("现有存款", p.savings.cash_yuan), ("公积金余额", p.housing_fund.balance_yuan),
            ("月到手收入", p.income.monthly_net_yuan), ("现金月结余", p.living.cash_save_monthly_yuan),
        ]
        for label, d in facts:
            if not d.confirmed:
                add("warn", "fact_unconfirmed", f"{label}（{d.value:,.0f} 元）还没经你确认：{d.basis}", None)

    # ---- 政策有效期检查（购置税与补贴）
    if w.auto_policy:
        ap = w.auto_policy
        policy_dates = [
            ("购置税减半政策", ap.purchase_tax.valid_until),
            ("报废更新国补", ap.scrappage_subsidy.deadline),
            ("置换更新补贴", ap.trade_in_subsidy.deadline),
        ]
        for label, until in policy_dates:
            if until is not None and today > until:
                add("warn", "policy_expired", f"{label}已于 {until} 到期（已过期 {(today - until).days} 天），请核对最新政策", "car")

    # ---- 新鲜度：画像、政策与各事项（不依赖买车规则是否加载成功）
    for item in freshness(w, today):
        if item.age_days is not None and item.age_days > item.threshold_days:
            add("warn", "stale_data", f"{item.label}已 {item.age_days} 天没更新（阈值 {item.threshold_days} 天）：{item.hint}", item.matter)

    # ---- 截止日（已完成或已忽略的待办不再报逾期/临期）
    for t in w.tasks:
        if t.deadline is None:
            continue
        if (states.get(t.id) or {}).get("status") in {"done", "dismissed"}:
            continue
        left = (t.deadline - today).days
        if left < 0:
            add("error", "deadline_overdue", f"“{t.title}”已逾期 {-left} 天", t.matter, t.id)
        elif left <= 30:
            add("warn", "deadline_soon", f"“{t.title}”还剩 {left} 天（{t.deadline}）", t.matter, t.id)
    return f


def summary(findings: list[Finding]) -> dict[str, int]:
    return {
        "errors": sum(1 for x in findings if x.level == "error"),
        "warnings": sum(1 for x in findings if x.level == "warn"),
    }
