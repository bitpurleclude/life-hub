# -*- coding: utf-8 -*-
"""买车自动判定引擎：根据品牌条件、车型条件、规则阈值、当前金融测算与日期自动生成所有判断标签。

设计原则：
- 纯函数，不读文件；所有判断逻辑统一收口于 core 层，杜绝 YAML 或前端硬编码过期/固定的判断标签。
- 当首付比例、国补方案、流水口径、红线阈值、品牌月销或日期变化时，所有标签自动实时重算。
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from lifehub.core.finance import CarAffordabilityCheck, CarFinance, check_red_lines
from lifehub.sources import Car, CarBrand, CarRules, FinancePolicy, WarrantyPolicy

HUAWEI_RELATION_LABELS: dict[str, str] = {
    "hima": "鸿蒙智行嫡系",
    "hi_plus": "华为全栈共创",
    "qiankun": "华为乾崑合作",
    "none": "非华为体系",
}

MARKET_STAGE_LABELS: dict[str, str] = {
    "on_sale": "在售",
    "upcoming": "待上市",
    "facelift_expected": "预计改款",
    "discontinued": "已退市/清库",
}

POWERTRAIN_LABELS: dict[str, str] = {
    "bev": "纯电",
    "phev": "插混",
    "reev": "增程",
}

ADAS_LEVEL_LABELS: dict[str, str] = {
    "ultra": "Ultra",
    "max": "Max",
    "pro": "Pro",
    "se": "SE",
    "non_huawei": "非华为",
    "tbd": "待官宣",
}


@dataclass(frozen=True)
class CarTag:
    key: str
    label: str
    category: str       # "positive" | "warning" | "danger" | "info"
    source: str         # "finance" | "brand" | "model" | "policy" | "market" | "manual"
    reason: str


def has_finance_policy(fp: FinancePolicy | None) -> bool:
    """判断金融政策对象是否包含有效内容（唯一定义，供 tags 与 present 共用）。"""
    return bool(
        fp is not None
        and (
            fp.summary
            or fp.zero_interest_months > 0
            or fp.cash_discount_yuan > 0
            or fp.trade_in_bonus_yuan > 0
            or fp.adas_voucher_yuan > 0
            or fp.valid_until is not None
        )
    )


def has_warranty_policy(war: WarrantyPolicy | None) -> bool:
    """判断质保政策对象是否包含有效内容（唯一定义，供 tags 与 present 共用）。"""
    return bool(
        war is not None
        and (war.summary or war.powertrain_lifetime or war.free_maintenance_years > 0)
    )


def resolve_finance_policy(car: Car, brand: CarBrand | None) -> tuple[FinancePolicy | None, bool]:
    """合并品牌级与车型级金融政策；车型专属字段覆盖品牌默认值。返回 (生效政策, 是否完全继承自品牌)。"""
    bp = brand.finance_policy if brand else None
    cp = car.finance_offer
    if cp is not None:
        if bp is None:
            return cp, False
        merged = FinancePolicy(
            summary=cp.summary or bp.summary,
            zero_interest_months=cp.zero_interest_months if cp.zero_interest_months else bp.zero_interest_months,
            zero_interest_cap_yuan=cp.zero_interest_cap_yuan if cp.zero_interest_cap_yuan is not None else bp.zero_interest_cap_yuan,
            promo_fee_rate=cp.promo_fee_rate if cp.promo_fee_rate is not None else bp.promo_fee_rate,
            min_down_payment_yuan=cp.min_down_payment_yuan if cp.min_down_payment_yuan is not None else bp.min_down_payment_yuan,
            cash_discount_yuan=cp.cash_discount_yuan if cp.cash_discount_yuan else bp.cash_discount_yuan,
            trade_in_bonus_yuan=cp.trade_in_bonus_yuan if cp.trade_in_bonus_yuan else bp.trade_in_bonus_yuan,
            adas_voucher_yuan=cp.adas_voucher_yuan if cp.adas_voucher_yuan else bp.adas_voucher_yuan,
            valid_until=cp.valid_until if cp.valid_until is not None else bp.valid_until,
            note=cp.note or bp.note,
        )
        return merged, False
    if has_finance_policy(bp):
        return bp, True
    return None, False


def resolve_warranty(car: Car, brand: CarBrand | None) -> tuple[WarrantyPolicy | None, bool]:
    """合并品牌级与车型级质保政策。返回 (生效质保, 是否完全继承自品牌)。"""
    bw = brand.warranty if brand else None
    cw = car.warranty_override
    if cw is not None:
        if bw is None:
            return cw, False
        merged = WarrantyPolicy(
            powertrain_lifetime=cw.powertrain_lifetime or bw.powertrain_lifetime,
            free_maintenance_years=cw.free_maintenance_years if cw.free_maintenance_years else bw.free_maintenance_years,
            summary=cw.summary or bw.summary,
        )
        return merged, False
    if has_warranty_policy(bw):
        return bw, True
    return None, False


def evaluate_car_tags(
    *,
    car: Car,
    brand: CarBrand | None,
    rules: CarRules,
    fin: CarFinance,
    today: date,
    aff_chk: CarAffordabilityCheck | None = None,
    cash_cap_yuan: float | None = None,
    lowest_active_monthly_total_yuan: float | None = None,
) -> list[CarTag]:
    """根据品牌+车型结构化条件与当前测算方案，自动生成全部判断标签（today 必须由调用方显式传入）。"""
    tr = rules.tag_rules
    lim = rules.red_lines
    eff_fin, _ = resolve_finance_policy(car, brand)
    eff_war, _ = resolve_warranty(car, brand)

    tags: list[CarTag] = []

    def push(key: str, label: str, category: str, source: str, reason: str) -> None:
        tags.append(CarTag(key=key, label=label, category=category, source=source, reason=reason))

    # ================================================================ 1. 财务与红线（随首付/方案实时联动）
    over_pay, over_total = check_red_lines(fin, lim)
    if over_pay:
        push(
            "payment_over_redline",
            "月供超红线",
            "danger",
            "finance",
            f"当前方案月供 ¥{fin.monthly_payment_yuan:,.0f} > 红线 ¥{lim.monthly_payment_yuan:,.0f}（提高首付比例或选择0息方案可重新评估）",
        )
    if over_total:
        push(
            "total_over_redline",
            "月总超红线",
            "danger",
            "finance",
            f"当前方案月总支出 ¥{fin.monthly_total_yuan:,.0f} > 红线 ¥{lim.monthly_total_yuan:,.0f}",
        )
    if cash_cap_yuan is not None and fin.upfront_cash_yuan > cash_cap_yuan:
        push(
            "upfront_over_cash_cap",
            "垫付超现金上限",
            "warning",
            "finance",
            f"当前方案签约垫付 {fin.upfront_cash_yuan / 10000:.2f} 万 > 总现金策略上限 {cash_cap_yuan / 10000:.1f} 万",
        )
    if (
        lowest_active_monthly_total_yuan is not None
        and car.status != "out"
        and abs(fin.monthly_total_yuan - lowest_active_monthly_total_yuan) < 1.0
    ):
        push(
            "lowest_monthly_total",
            "月支出同池最低",
            "positive",
            "finance",
            f"在售/备选池中当前方案月总支出最低（¥{fin.monthly_total_yuan:,.0f}/月）",
        )
    if car.price_yuan <= tr.low_price_threshold_yuan:
        push(
            "low_entry_price",
            "低门槛价位",
            "positive",
            "finance",
            f"当前参考价 {car.price_yuan / 10000:.2f} 万 ≤ {tr.low_price_threshold_yuan / 10000:.0f} 万低门槛线",
        )

    # ================================================================ 2. 金融与权益政策（品牌+车型合并）
    if eff_fin is not None:
        if eff_fin.zero_interest_months >= 60:
            cap_txt = f"（最高 {eff_fin.zero_interest_cap_yuan / 10000:.0f} 万限额）" if eff_fin.zero_interest_cap_yuan else ""
            push("zero_interest_5y", "5年0息", "positive", "policy", f"享受 5 年 0 息金融政策{cap_txt}：{eff_fin.summary}")
        elif eff_fin.zero_interest_months >= 12:
            yrs = eff_fin.zero_interest_months // 12
            push(
                "zero_interest_partial",
                f"前{yrs}年0息",
                "positive",
                "policy",
                f"享受前 {eff_fin.zero_interest_months} 期 0 息金融方案：{eff_fin.summary}",
            )
        if eff_fin.valid_until is not None:
            days_left = (eff_fin.valid_until - today).days
            if days_left < 0:
                push(
                    "promo_expired",
                    "权益已过窗",
                    "warning",
                    "policy",
                    f"当前记录的权益截止日为 {eff_fin.valid_until}，距今天（{today}）已过期 {-days_left} 天，须核实最新政策",
                )
            elif days_left <= tr.promo_expiring_days:
                push(
                    "promo_expiring_soon",
                    f"权益剩{days_left}天",
                    "info",
                    "policy",
                    f"当前限时权益将于 {eff_fin.valid_until} 截止（剩余 {days_left} 天）",
                )
    elif car.interest_free:
        push("zero_interest_5y", "5年0息", "positive", "policy", "车型启用了 5 年 0 息贴息测算")

    if eff_war is not None:
        if eff_war.powertrain_lifetime:
            push("warranty_powertrain_lifetime", "三电终身质保", "positive", "policy", eff_war.summary or "首任非营运车主享三电终身质保")
        if eff_war.free_maintenance_years > 0:
            push(
                "warranty_free_maintenance",
                f"{eff_war.free_maintenance_years}年免费保养",
                "positive",
                "policy",
                eff_war.summary or f"含 {eff_war.free_maintenance_years} 年免费基础保养",
            )

    # ================================================================ 3. 品牌层条件
    if brand is not None:
        if brand.huawei_relation == "hima":
            push("huawei_hima", "鸿蒙智行嫡系", "positive", "brand", f"{brand.name}（{brand.parent_group}）属于鸿蒙智行体系，渠道与智驾优先度最高")
        elif brand.huawei_relation == "hi_plus":
            push("huawei_hi_plus", "华为全栈共创", "positive", "brand", f"{brand.name}（{brand.parent_group}）为华为深度共创/HI 模式品牌")
        if brand.monthly_sales is not None and brand.monthly_sales < tr.brand_sales_warn:
            push(
                "brand_sales_low",
                f"品牌月销<{tr.brand_sales_warn}",
                "warning",
                "brand",
                f"{brand.name} {brand.sales_month or '近期'} 品牌月销 {brand.monthly_sales:,} 台 < 警戒线 {tr.brand_sales_warn:,} 台",
            )
        if brand.has_local_store:
            push("brand_local_store", "本地有店", "positive", "brand", brand.dealer_note or f"{brand.name}在本地设有网点，维保试驾方便")

    # ================================================================ 4. 车型智驾、三电、形态、销量与生命周期
    # 智驾判定
    if car.adas_vendor == "huawei":
        if car.city_nca:
            lvl = ADAS_LEVEL_LABELS.get(car.adas_level, car.adas_level)
            gen_txt = f"ADS {car.adas_gen}" if car.adas_gen and car.adas_gen != "星驰" else (car.adas_gen or "乾崑")
            label = f"华为{gen_txt}·{lvl}" if lvl and lvl != "待官宣" else f"华为{gen_txt}智驾"
            push("adas_huawei_nca", label, "positive", "model", car.adas_desc or f"搭载华为智驾（{car.lidar or '支持城区NCA'}）")
            if car.adas_gen and car.adas_gen not in {tr.latest_huawei_gen, "星驰", "待官宣"}:
                push(
                    "adas_older_gen",
                    f"智驾{car.adas_gen}代际",
                    "info",
                    "model",
                    f"当前标注智驾代际为 {car.adas_gen}，低于最新主推代际 {tr.latest_huawei_gen}（需关注能否 OTA 升级）",
                )
        elif tr.require_city_nca and car.adas_level != "tbd":
            push("adas_no_city_nca", "仅高速NOA", "warning", "model", f"{car.adas_desc or '无城区NCA'}，未达城区领航需求线")
    else:
        if tr.prefer_huawei_adas:
            vendor_name = {"byd": "比亚迪天神之眼", "momenta": "Momenta方案", "self": "车企自研"}.get(car.adas_vendor, "非华为方案")
            push("adas_not_huawei", "非华为智驾", "warning", "model", f"搭载{vendor_name}（{car.adas_desc or '非华为乾崑体系'}）")
        if tr.require_city_nca and not car.city_nca:
            push("adas_no_city_nca", "无城区NCA", "warning", "model", f"{car.adas_desc or '仅支持基础/高速辅助驾驶'}，不支持城区领航")

    # 800V / 5C 超充判定
    if car.specs:
        vp = car.specs.voltage_platform or ""
        cr = car.specs.charge_rate or ""
        if "800V" in vp or "千伏" in vp or "900V" in vp:
            fast_lbl = f"{vp}·5C超充" if "5C" in cr else f"{vp}高压平台"
            push("ev_high_voltage", fast_lbl, "positive", "model", f"平台架构 {vp}，补能规格：{cr or '高压快充'}")

    # 形态与动力判定
    if car.seats != tr.preferred_seats:
        push(
            "seats_mismatch",
            f"{car.seats}座不适配",
            "danger",
            "model",
            f"当前为 {car.seats} 座布局，偏离 {tr.preferred_seats} 座本命需求（九成单人通勤无需付尺寸税）",
        )
    if car.powertrain_kind != tr.preferred_powertrain:
        pt_label = POWERTRAIN_LABELS.get(car.powertrain_kind, car.powertrain_kind)
        pref_label = POWERTRAIN_LABELS.get(tr.preferred_powertrain, tr.preferred_powertrain)
        push(
            "powertrain_mismatch",
            f"{pt_label}非本命",
            "warning",
            "model",
            f"动力形式为{pt_label}，偏离本命形态「{pref_label}」（无家充+月行500km口径下纯电优于插混/增程）",
        )
    elif car.seats == tr.preferred_seats and car.market_stage != "discontinued":
        body_lbl = "SUV" if car.body_type == "suv" else "轿车"
        push("form_preferred", f"五座纯电{body_lbl}", "positive", "model", "完全契合「五座纯电」本命形态要求")

    # 车型级销量判定
    if car.sales_status == "pending_new_model":
        push("sales_pending", "新款销量待验证", "info", "model", "新款刚上市/尚未经历完整交付月，车型级月销待验证")
    elif car.sales_status == "verified" and car.model_monthly_sales is not None:
        if car.model_monthly_sales < tr.model_sales_danger:
            push(
                "model_sales_danger",
                "车型月销踩红线",
                "danger",
                "model",
                f"{car.sales_month or '近期'} 车型月销 {car.model_monthly_sales:,} 台 < 安全红线 {tr.model_sales_danger:,} 台，存在停产或缩减OTA投入风险",
            )
        elif car.model_monthly_sales >= tr.model_sales_safe:
            push(
                "model_sales_hot",
                f"月销{car.model_monthly_sales // 1000}000+热销",
                "positive",
                "model",
                f"{car.sales_month or '近期'} 车型月销 {car.model_monthly_sales:,} 台 ≥ {tr.model_sales_safe:,} 台安全爆款线",
            )

    # 市场生命周期判定（未来一年新车 / 改款 / 退市）
    if car.market_stage == "upcoming":
        win = f"·{car.launch_window}" if car.launch_window else ""
        push("stage_upcoming", f"待上市{win}", "info", "market", car.facelift_note or f"预计上市窗口：{car.launch_window or '未来一年'}")
    elif car.market_stage == "facelift_expected":
        win = f"·{car.launch_window}" if car.launch_window else ""
        push("stage_facelift", f"预计改款{win}", "info", "market", car.facelift_note or f"未来一年预计推出年度改款（{car.launch_window or '2027'}）")
    elif car.market_stage == "discontinued":
        push("stage_discontinued", "已退市/清库", "danger", "market", car.facelift_note or "车型已停产退市或进入清库阶段")

    # 人工特别提醒（仅非可计算合同/核实事项）
    for idx, caveat in enumerate(car.manual_caveats):
        if caveat.strip():
            push(f"manual_caveat_{idx}", caveat.strip(), "warning", "manual", "人工标注的特别核实提醒（非规则自动推算项）")

    return tags
