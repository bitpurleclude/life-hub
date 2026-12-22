# -*- coding: utf-8 -*-
"""把内核结果翻译成接口模型。接口层只做搬运和取整，不做任何公式。"""
from __future__ import annotations

from datetime import date

from lifehub.api.schemas import (
    CarAffordabilityCheckOut, CarAffordabilityOut, CarBrandOut, CarFinanceOptionOut, CarFinanceOut, CarOut,
    CarRulesOut, CarSpecsOut, CarTagOut, CostItemOut, FinancePolicyOut, HouseBaselineOut, HouseInputsOut,
    HousePolicyMetaOut, HouseResultOut, LoanOut, ScoreOut, TagRulesOut, TaskOut, TimelinePointOut, WarrantyOut,
)
from lifehub.core.finance import (
    CarAffordability, CarAffordabilityCheck, CarFinance, CarFinanceOption, LoanSummary, check_red_lines,
    promo_interest_saving, round_fen, round_yuan,
)
from lifehub.core.house import HouseBaseline, HouseResult, effective_auto_rule
from lifehub.core.scoring import weighted_score
from lifehub.core.tags import (
    HUAWEI_RELATION_LABELS, MARKET_STAGE_LABELS, evaluate_car_tags, has_finance_policy, has_warranty_policy,
    resolve_finance_policy, resolve_warranty,
)
from lifehub.sources import (
    Car, CarBrand, CarRules, CarSpecs, CostItem, FinancePolicy, HouseScenario, HousingPolicy, Loan, TagRules, Task,
    WarrantyPolicy,
)

LOAN_LABELS = {"fund": "公积金贷款", "commercial": "商业贷款"}


def finance_out(fin: CarFinance, rules: CarRules | None = None) -> CarFinanceOut:
    over_pay, over_total = check_red_lines(fin, rules.red_lines if rules else None)
    return CarFinanceOut(
        months=fin.months, fee_rate=fin.fee_rate,
        down_payment_yuan=fin.down_payment_yuan, loan_principal_yuan=fin.loan_principal_yuan,
        purchase_tax_yuan=fin.purchase_tax_yuan, insurance_yuan=fin.insurance_yuan,
        registration_yuan=fin.registration_yuan, upfront_cash_yuan=fin.upfront_cash_yuan,
        subsidy_yuan=fin.subsidy_yuan, first_payment_yuan=fin.first_payment_yuan,
        net_first_payment_yuan=fin.net_first_payment_yuan,
        subsidy_surplus_yuan=fin.subsidy_surplus_yuan,
        total_interest_yuan=round_fen(fin.total_interest_yuan),
        monthly_payment_yuan=round_fen(fin.monthly_payment_yuan),
        monthly_total_yuan=round_fen(fin.monthly_total_yuan),
        income_ratio=fin.income_ratio,
        payment_over_limit=over_pay,
        total_over_limit=over_total,
        option_id=fin.option_id,
        option_label=fin.option_label,
        below_min_down=fin.below_min_down,
        min_down_payment_yuan=fin.min_down_payment_yuan,
        down_payment_ratio=fin.down_payment_ratio,
        policy_down_applied=fin.policy_down_applied,
    )


def finance_option_out(opt: CarFinanceOption) -> CarFinanceOptionOut:
    return CarFinanceOptionOut(
        id=opt.id,
        label=opt.label,
        kind=opt.kind,
        recommended=opt.recommended,
        expired=opt.expired,
        below_min_down=opt.below_min_down,
        min_down_payment_yuan=opt.min_down_payment_yuan,
        down_payment_yuan=opt.finance.down_payment_yuan,
        down_payment_ratio=opt.finance.down_payment_ratio,
        policy_down_applied=opt.finance.policy_down_applied,
        saving_vs_standard_yuan=opt.saving_vs_standard_yuan,
        note=opt.note,
        monthly_payment_yuan=round_fen(opt.finance.monthly_payment_yuan),
        monthly_total_yuan=round_fen(opt.finance.monthly_total_yuan),
        total_interest_yuan=round_fen(opt.finance.total_interest_yuan),
    )


def affordability_out(aff: CarAffordability) -> CarAffordabilityOut:
    return CarAffordabilityOut(
        basis=aff.basis, basis_label=aff.basis_label,
        cash_savings_yuan=round(aff.cash_savings_yuan, 2),
        cash_savings_confirmed=aff.cash_savings_confirmed,
        cash_savings_source=aff.cash_savings_source,
        cash_savings_source_label=aff.cash_savings_source_label,
        cash_savings_as_of=aff.cash_savings_as_of,
        emergency_months=aff.emergency_months,
        emergency_reserve_yuan=round(aff.emergency_reserve_yuan, 2),
        available_down_cash_yuan=round(aff.available_down_cash_yuan, 2),
        ledger_connected=aff.ledger_connected,
        ledger_sample_months=list(aff.ledger_sample_months),
        ledger_avg_income_yuan=None if aff.ledger_avg_income_yuan is None else round(aff.ledger_avg_income_yuan, 2),
        ledger_avg_expense_yuan=None if aff.ledger_avg_expense_yuan is None else round(aff.ledger_avg_expense_yuan, 2),
        ledger_avg_net_yuan=None if aff.ledger_avg_net_yuan is None else round(aff.ledger_avg_net_yuan, 2),
        plan_income_yuan=round(aff.plan_income_yuan, 2),
        plan_expense_yuan=round(aff.plan_expense_yuan, 2),
        plan_net_yuan=round(aff.plan_net_yuan, 2),
        effective_monthly_net_yuan=round(aff.effective_monthly_net_yuan, 2),
        avg_upkeep_yuan=round(aff.avg_upkeep_yuan, 2),
        reserve_savings_ratio=aff.reserve_savings_ratio,
        comfortable_monthly_total_yuan=round(aff.comfortable_monthly_total_yuan, 2),
        comfortable_monthly_payment_yuan=round(aff.comfortable_monthly_payment_yuan, 2),
        max_monthly_total_yuan=round(aff.max_monthly_total_yuan, 2),
        max_monthly_payment_yuan=round(aff.max_monthly_payment_yuan, 2),
        red_line_payment_yuan=round(aff.red_line_payment_yuan, 2),
        red_line_total_yuan=round(aff.red_line_total_yuan, 2),
        explanation=aff.explanation,
    )


def affordability_check_out(chk: CarAffordabilityCheck) -> CarAffordabilityCheckOut:
    return CarAffordabilityCheckOut(
        monthly_buffer_yuan=round(chk.monthly_buffer_yuan, 2),
        upfront_gap_yuan=round(chk.upfront_gap_yuan, 2),
        first_payment_gap_yuan=round(chk.first_payment_gap_yuan, 2),
        months_to_save_upfront=chk.months_to_save_upfront,
        level=chk.level,
    )


def finance_policy_out(
    fp: FinancePolicy | None,
    *,
    inherited: bool = False,
    today: date | None = None,
) -> FinancePolicyOut | None:
    if fp is None:
        return None
    today = today or date.today()
    days_left = None if fp.valid_until is None else (fp.valid_until - today).days
    return FinancePolicyOut(
        summary=fp.summary,
        zero_interest_months=fp.zero_interest_months,
        zero_interest_cap_yuan=fp.zero_interest_cap_yuan,
        promo_fee_rate=fp.promo_fee_rate,
        min_down_payment_yuan=fp.min_down_payment_yuan,
        cash_discount_yuan=fp.cash_discount_yuan,
        trade_in_bonus_yuan=fp.trade_in_bonus_yuan,
        adas_voucher_yuan=fp.adas_voucher_yuan,
        valid_until=fp.valid_until,
        is_expired=days_left is not None and days_left < 0,
        days_left=days_left,
        note=fp.note,
        inherited_from_brand=inherited,
    )


def warranty_out(w: WarrantyPolicy | None, *, inherited: bool = False) -> WarrantyOut | None:
    if w is None:
        return None
    return WarrantyOut(
        powertrain_lifetime=w.powertrain_lifetime,
        free_maintenance_years=w.free_maintenance_years,
        summary=w.summary,
        inherited_from_brand=inherited,
    )


def brand_out(b: CarBrand, today: date | None = None) -> CarBrandOut:
    fp = b.finance_policy
    war = b.warranty
    return CarBrandOut(
        id=b.id,
        name=b.name,
        parent_group=b.parent_group,
        huawei_relation=b.huawei_relation,
        huawei_relation_label=HUAWEI_RELATION_LABELS.get(b.huawei_relation, b.huawei_relation),
        monthly_sales=b.monthly_sales,
        sales_month=b.sales_month,
        sales_trend=b.sales_trend,
        has_local_store=b.has_local_store,
        dealer_note=b.dealer_note,
        finance_policy=finance_policy_out(fp, inherited=False, today=today) if has_finance_policy(fp) else None,
        warranty=warranty_out(war, inherited=False) if has_warranty_policy(war) else None,
        as_of=b.as_of,
    )


def specs_out(s: CarSpecs | None) -> CarSpecsOut | None:
    if s is None:
        return None
    return CarSpecsOut(
        dimensions_mm=s.dimensions_mm,
        wheelbase_mm=s.wheelbase_mm,
        battery_kwh=s.battery_kwh,
        cltc_km=s.cltc_km,
        voltage_platform=s.voltage_platform,
        charge_rate=s.charge_rate,
        zero_to_hundred_s=s.zero_to_hundred_s,
        cockpit=s.cockpit,
        chassis=s.chassis,
        comfort=s.comfort,
        trunk_l=s.trunk_l,
    )


def tag_rules_out(tr: TagRules) -> TagRulesOut:
    return TagRulesOut(
        preferred_powertrain=tr.preferred_powertrain,
        preferred_seats=tr.preferred_seats,
        prefer_huawei_adas=tr.prefer_huawei_adas,
        require_city_nca=tr.require_city_nca,
        latest_huawei_gen=tr.latest_huawei_gen,
        low_price_threshold_yuan=tr.low_price_threshold_yuan,
        brand_sales_warn=tr.brand_sales_warn,
        model_sales_danger=tr.model_sales_danger,
        model_sales_safe=tr.model_sales_safe,
        promo_expiring_days=tr.promo_expiring_days,
    )


def car_out(
    car: Car,
    rules: CarRules,
    fin: CarFinance,
    aff_chk: CarAffordabilityCheck | None = None,
    *,
    brand: CarBrand | None = None,
    base_fee_rate: float = 0.0199,
    cash_cap_yuan: float | None = None,
    lowest_active_monthly_total_yuan: float | None = None,
    today: date | None = None,
    finance_options: list[CarFinanceOption] | None = None,
    active_option_id: str | None = None,
    recommended_option_id: str | None = None,
) -> CarOut:
    today = today or date.today()
    label = next((s.label for s in rules.status_definitions if s.key == car.status), car.status)
    eff_fin, fin_inherited = resolve_finance_policy(car, brand)
    eff_war, war_inherited = resolve_warranty(car, brand)
    auto_tags = evaluate_car_tags(
        car=car,
        brand=brand,
        rules=rules,
        fin=fin,
        aff_chk=aff_chk,
        cash_cap_yuan=cash_cap_yuan,
        lowest_active_monthly_total_yuan=lowest_active_monthly_total_yuan,
        today=today,
    )
    saving = (
        promo_interest_saving(
            loan_principal_yuan=fin.loan_principal_yuan,
            months=fin.months,
            base_fee_rate=base_fee_rate,
            zero_interest_months=eff_fin.zero_interest_months,
            zero_interest_cap_yuan=eff_fin.zero_interest_cap_yuan,
        )
        if eff_fin is not None
        else (
            promo_interest_saving(
                loan_principal_yuan=fin.loan_principal_yuan,
                months=fin.months,
                base_fee_rate=base_fee_rate,
                zero_interest_months=fin.months,
            )
            if car.interest_free
            else 0
        )
    )
    # highlights / risks 兼容旧调用方，全部由自动标签派生，不再使用静态硬编码判断词
    derived_highlights = [t.label for t in auto_tags if t.category == "positive"]
    derived_risks = [t.label for t in auto_tags if t.category in {"danger", "warning"}]
    return CarOut(
        id=car.id,
        brand_id=car.brand_id,
        brand_name=brand.name if brand else "",
        name=car.name,
        status=car.status,
        status_label=label,
        market_stage=car.market_stage,
        market_stage_label=MARKET_STAGE_LABELS.get(car.market_stage, car.market_stage),
        launch_window=car.launch_window,
        facelift_note=car.facelift_note,
        body_type=car.body_type,
        seats=car.seats,
        powertrain_kind=car.powertrain_kind,
        powertrain=car.powertrain,
        adas_vendor=car.adas_vendor,
        adas_gen=car.adas_gen,
        adas_level=car.adas_level,
        adas_tier=car.adas_tier,
        adas_desc=car.adas_desc,
        city_nca=car.city_nca,
        lidar=car.lidar,
        guide_price_yuan=car.guide_price_yuan,
        price_yuan=car.price_yuan,
        price_as_of=car.price_as_of,
        interest_free=car.interest_free,
        upkeep_monthly_yuan=car.upkeep_monthly_yuan,
        model_monthly_sales=car.model_monthly_sales,
        sales_month=car.sales_month,
        sales_status=car.sales_status,
        scores=[ScoreOut(key=a.key, name=a.name, weight=a.weight, score=car.scores[a.key],
                         weighted=round(car.scores[a.key] * a.weight, 4)) for a in rules.axes if a.key in car.scores],
        weighted=weighted_score(car.scores, rules.axes),
        finance=finance_out(fin, rules),
        finance_options=[finance_option_out(o) for o in (finance_options or [])],
        active_finance_option_id=active_option_id or fin.option_id,
        recommended_finance_option_id=recommended_option_id or fin.option_id,
        affordability=affordability_check_out(aff_chk) if aff_chk is not None else None,
        effective_finance_policy=finance_policy_out(eff_fin, inherited=fin_inherited, today=today),
        effective_warranty=warranty_out(eff_war, inherited=war_inherited),
        promo_interest_saving_yuan=saving,
        specs=specs_out(car.specs),
        auto_tags=[CarTagOut(key=t.key, label=t.label, category=t.category, source=t.source, reason=t.reason) for t in auto_tags],
        highlights=derived_highlights,
        risks=derived_risks,
        note=car.note,
        as_of=car.as_of,
    )


def loan_out(loan: Loan, s: LoanSummary) -> LoanOut:
    return LoanOut(
        kind=loan.kind, kind_label=LOAN_LABELS.get(loan.kind, loan.kind), principal_yuan=loan.principal_yuan,
        annual_rate=loan.annual_rate, years=loan.years, method=loan.method,
        first_payment_yuan=round(s.first_payment_yuan, 2), last_month_payment_yuan=round(s.last_payment_yuan, 2),
        total_interest_yuan=round(s.total_interest_yuan, 2),
    )


def house_baseline_out(b: HouseBaseline) -> HouseBaselineOut:
    return HouseBaselineOut(
        basis=b.basis,
        basis_label=b.basis_label,
        ledger_connected=b.ledger_connected,
        cash_source_label=b.cash_source_label,
        cash_as_of=b.cash_as_of,
        cash_yuan=round_fen(b.cash_yuan),
        monthly_save_source_label=b.monthly_save_source_label,
        monthly_save_yuan=round_fen(b.monthly_save_yuan),
        ledger_sample_months=list(b.ledger_sample_months),
        ledger_avg_income_yuan=None if b.ledger_avg_income_yuan is None else round_fen(b.ledger_avg_income_yuan),
        ledger_avg_expense_yuan=None if b.ledger_avg_expense_yuan is None else round_fen(b.ledger_avg_expense_yuan),
        ledger_avg_net_yuan=None if b.ledger_avg_net_yuan is None else round_fen(b.ledger_avg_net_yuan),
        plan_cash_yuan=round_fen(b.plan_cash_yuan),
        plan_monthly_save_yuan=round_fen(b.plan_monthly_save_yuan),
        fund_balance_yuan=round_fen(b.fund_balance_yuan),
        fund_monthly_yuan=round_fen(b.fund_monthly_yuan),
        fund_balance_as_of=b.fund_balance_as_of,
        fund_balance_confirmed=b.fund_balance_confirmed,
        fund_balance_note=b.fund_balance_note,
        start_date=b.start_date,
    )


def house_policy_out(p: HousingPolicy) -> HousePolicyMetaOut:
    return HousePolicyMetaOut(
        min_down_ratio=p.first_home.min_down_ratio,
        deed_tax_rate=p.first_home.deed_tax_rate,
        fund_annual_rate=p.housing_fund_loan.annual_rate,
        commercial_annual_rate=p.commercial_loan.annual_rate,
        max_years_new=p.housing_fund_loan.max_years_new,
        max_years_second_hand=p.housing_fund_loan.max_years_second_hand,
        direct_down_payment_new_home=p.housing_fund_loan.direct_down_payment_new_home,
        as_of=p.as_of,
    )


def cost_item_out(c: CostItem, *, derived: bool = False) -> CostItemOut:
    return CostItemOut(
        key=c.key,
        label=c.label,
        amount_yuan=c.amount_yuan,
        derived=derived,
        enabled=c.enabled,
        auto_rule=effective_auto_rule(c),
    )


def house_result_out(
    r: HouseResult,
    scenario: HouseScenario | None = None,
    *,
    baseline: HouseBaseline,
    policy: HousingPolicy,
) -> HouseResultOut:
    i = r.inputs
    derived_keys = i.derived_cost_keys
    return HouseResultOut(
        inputs=HouseInputsOut(
            scenario_id=scenario.id if scenario else None, scenario_name=scenario.name if scenario else None,
            price_yuan=i.price_yuan, down_yuan=i.down_yuan, fund_direct=i.fund_direct,
            cost_items=[cost_item_out(c, derived=(c.key in derived_keys)) for c in i.cost_items],
            cash_yuan=i.cash_yuan, monthly_save_yuan=i.monthly_save_yuan, fund_balance_yuan=i.fund_balance_yuan,
            fund_monthly_yuan=i.fund_monthly_yuan, start_date=i.start_date,
        ),
        baseline=house_baseline_out(baseline),
        policy=house_policy_out(policy),
        auto_cost_items=i.auto_cost_items,
        months_to_ready=r.months_to_ready, ready_month=r.ready_month, affordable_now=r.affordable_now,
        total_need_yuan=round_yuan(i.total_need_yuan), other_costs_yuan=i.other_costs_yuan,
        cash_needed_yuan=round_yuan(r.cash_needed_yuan), down_cash_yuan=r.down_cash_yuan,
        fund_balance_at_ready_yuan=r.fund_balance_at_ready_yuan,
        loans=[loan_out(loan, s) for loan, s in r.loans],
        monthly_payment_yuan=round(r.monthly_payment_yuan, 2), last_month_payment_yuan=round(r.last_month_payment_yuan, 2),
        monthly_payment_after_fund_yuan=round(r.monthly_payment_after_fund_yuan, 2),
        total_interest_yuan=round(r.total_interest_yuan, 2),
        timeline=[TimelinePointOut(month_offset=p.month_offset, month=p.month, cash_yuan=p.cash_yuan,
                                   fund_balance_yuan=p.fund_balance_yuan, need_yuan=p.need_yuan, gap_yuan=p.gap_yuan,
                                   is_milestone=p.is_milestone) for p in r.timeline],
    )


def task_out(t: Task, states: dict[str, dict], today: date) -> TaskOut:
    st = states.get(t.id)
    return TaskOut(
        id=t.id, matter=t.matter, kind=t.kind, title=t.title, detail=t.detail, proposal=t.proposal,
        deadline=t.deadline, days_left=None if t.deadline is None else (t.deadline - today).days,
        status=st["status"] if st else "open", resolution=st["resolution"] if st else "",
        updated_at=date.fromisoformat(st["updated_at"]) if st else None, as_of=t.as_of,
    )


__all__ = [
    "CarRulesOut", "car_out", "cost_item_out", "finance_option_out", "finance_out", "house_baseline_out",
    "house_policy_out", "house_result_out", "loan_out", "task_out",
]
