import { describe, expect, it } from 'vitest'
import type { HouseBaselineOut, HousePolicyMetaOut, HouseScenarioOut } from '@/types'
import {
  applyDownRatio,
  applyDraftFieldUpdate,
  applyPriceSync,
  buildCalcQueryParams,
  buildDraftFromScenario,
  buildScenarioUpsertPayload,
  isDraftDirty,
} from './useHouseWorkspace'

const SAMPLE_BASELINE: HouseBaselineOut = {
  basis: 'ledger',
  basisLabel: '账本实测（近 6 个完整月）',
  ledgerConnected: true,
  cashSourceLabel: '账本银行卡最新余额',
  cashAsOf: '2026-12-15',
  cashYuan: 25000,
  monthlySaveSourceLabel: '账本近 6 个完整月均净结余',
  monthlySaveYuan: 5800,
  ledgerSampleMonths: ['2026-06', '2026-07', '2026-08', '2026-09', '2026-10', '2026-11'],
  ledgerAvgIncomeYuan: 9200,
  ledgerAvgExpenseYuan: 3400,
  ledgerAvgNetYuan: 5800,
  planCashYuan: 20324.07,
  planMonthlySaveYuan: 5300,
  fundBalanceYuan: 16730,
  fundMonthlyYuan: 3346,
  fundBalanceAsOf: '2026-12-17',
  fundBalanceConfirmed: true,
  fundBalanceNote: '截至 2026-12-17 实查余额，12 月尚未入账（已缴 5 个月 × 3346）',
  startDate: '2026-12-01',
}

const SAMPLE_POLICY: HousePolicyMetaOut = {
  minDownRatio: 0.15,
  deedTaxRate: 0.01,
  fundAnnualRate: 0.026,
  commercialAnnualRate: 0.03,
  maxYearsNew: 30,
  maxYearsSecondHand: 20,
  directDownPaymentNewHome: true,
  asOf: '2026-10-22',
}

const SAMPLE_SCENARIO: HouseScenarioOut = {
  id: 'new-home-fund-direct-basic',
  name: '新房毛坯 · 公积金直付 · 极简入住',
  recommended: true,
  custom: false,
  updatedAt: null,
  autoCostItems: true,
  priceYuan: 500000,
  downYuan: 100000,
  fundDirect: true,
  costItems: [
    { key: 'deed_tax', label: '契税（首套 1%）', amountYuan: 5000, derived: true, enabled: true, autoRule: 'deed_tax' },
    { key: 'renovation', label: '基础硬装', amountYuan: 37500, derived: false, enabled: true, autoRule: 'none' },
  ],
  loans: [
    {
      kind: 'fund',
      kindLabel: '公积金贷款',
      principalYuan: 400000,
      annualRate: 0.026,
      years: 30,
      method: 'equal_installment',
      firstPaymentYuan: 1601.36,
      lastMonthPaymentYuan: 1601.36,
      totalInterestYuan: 176489.6,
    },
  ],
  note: '只做水电、厨卫、一房，先住后补。',
  result: null,
}

describe('useHouseWorkspace pure helpers', () => {
  it('uses policy commercial rate (0.03) instead of hardcoded 0.033 when scenario is fund-only', () => {
    const draft = buildDraftFromScenario(SAMPLE_SCENARIO, SAMPLE_BASELINE, SAMPLE_POLICY)
    expect(draft.commercialRate).toBe(0.03)
    expect(draft.fundRate).toBe(0.026)
    expect(draft.cashYuan).toBe(25000)
    expect(draft.monthlySaveYuan).toBe(5800)
    expect(draft.fundBalanceYuan).toBe(16730)
    expect(draft.fundMonthlyYuan).toBe(3346)
    expect(draft.otherCostsYuan).toBe(42500)
    expect(draft.autoCostItems).toBe(true)
    expect(draft.costItems).toHaveLength(2)
  })

  it('keeps clean params minimal when draft equals baseline, and emits costItemsJson when cost items toggled', () => {
    const base = buildDraftFromScenario(SAMPLE_SCENARIO, SAMPLE_BASELINE, SAMPLE_POLICY)
    expect(isDraftDirty(base, base)).toBe(false)
    expect(buildCalcQueryParams(SAMPLE_SCENARIO.id, 'ledger', base, base)).toEqual({
      scenarioId: SAMPLE_SCENARIO.id,
      cashflowBasis: 'ledger',
      autoCostItems: true,
    })

    const toggled = {
      ...base,
      costItems: (base.costItems ?? []).map((item) =>
        item.key === 'renovation' ? { ...item, enabled: false } : item,
      ),
    }
    expect(isDraftDirty(toggled, base)).toBe(true)
    const params = buildCalcQueryParams(SAMPLE_SCENARIO.id, 'ledger', toggled, base)
    expect(params.costItemsJson).toBeTruthy()
    const parsed = JSON.parse(params.costItemsJson!)
    expect(parsed.find((c: { key: string }) => c.key === 'renovation').enabled).toBe(false)
    expect(params.otherCostsYuan).toBeUndefined()

    const manual = applyDraftFieldUpdate(base, 'autoCostItems', false, 68000)
    expect(manual.otherCostsYuan).toBe(68000)
    const manualParams = buildCalcQueryParams(SAMPLE_SCENARIO.id, 'ledger', manual, base)
    expect(manualParams.autoCostItems).toBe(false)
    expect(manualParams.otherCostsYuan).toBe(68000)
    expect(manualParams.costItemsJson).toBeUndefined()
  })

  it('syncs down payment & loan when property price or down ratio changes', () => {
    const base = buildDraftFromScenario(SAMPLE_SCENARIO, SAMPLE_BASELINE, SAMPLE_POLICY)
    const raised = applyPriceSync(base, 600000)
    expect(raised.priceYuan).toBe(600000)
    expect(raised.downYuan).toBe(120000)
    expect(raised.loanYuan).toBe(480000)
    expect(raised.fundLoanCapYuan).toBe(480000)

    const ratio15 = applyDownRatio(raised, 0.15)
    expect(ratio15.downYuan).toBe(90000)
    expect(ratio15.loanYuan).toBe(510000)
  })

  it('keeps fundLoanCapYuan intact when user directly increases loanYuan so commercial loan splits naturally', () => {
    const base = buildDraftFromScenario(SAMPLE_SCENARIO, SAMPLE_BASELINE, SAMPLE_POLICY)
    const biggerLoan = applyDraftFieldUpdate(base, 'loanYuan', 550000)
    expect(biggerLoan.loanYuan).toBe(550000)
    expect(biggerLoan.priceYuan).toBe(650000)
    expect(biggerLoan.fundLoanCapYuan).toBe(400000)
  })

  it('builds custom scenario payloads for current draft, new_home, and second_hand templates', () => {
    const base = buildDraftFromScenario(SAMPLE_SCENARIO, SAMPLE_BASELINE, SAMPLE_POLICY)
    const curPayload = buildScenarioUpsertPayload({
      name: ' 家里出装修 ',
      note: ' 去掉硬装 ',
      templateKind: 'current',
      draft: base,
      policy: SAMPLE_POLICY,
    })
    expect(curPayload.name).toBe('家里出装修')
    expect(curPayload.priceYuan).toBe(500000)
    expect(curPayload.costItems).toHaveLength(2)

    const secondHand = buildScenarioUpsertPayload({
      name: '标准二手房示例',
      note: '',
      templateKind: 'second_hand',
      draft: base,
      policy: SAMPLE_POLICY,
    })
    expect(secondHand.fundDirect).toBe(false)
    expect(secondHand.years).toBe(20)
    expect(secondHand.priceYuan).toBe(500000)
    expect(secondHand.downYuan).toBe(75000)
    expect(secondHand.costItems?.find((i) => i.key === 'deed_tax')?.label).toBe('契税（首套 1%）')
    expect(secondHand.costItems?.some((i) => i.key === 'agency')).toBe(true)
    expect(secondHand.costItems?.some((i) => i.key === 'renovation')).toBe(false)

    const customPolicy: HousePolicyMetaOut = {
      ...SAMPLE_POLICY,
      minDownRatio: 0.25,
      deedTaxRate: 0.015,
      maxYearsNew: 25,
      maxYearsSecondHand: 15,
    }
    const newHome = buildScenarioUpsertPayload({
      name: '标准新房示例',
      note: '',
      templateKind: 'new_home',
      draft: { ...base, priceYuan: 1000000 },
      policy: customPolicy,
    })
    expect(newHome.priceYuan).toBe(1000000)
    expect(newHome.downYuan).toBe(250000)
    expect(newHome.loanYuan).toBe(750000)
    expect(newHome.years).toBe(25)
    expect(newHome.costItems?.find((i) => i.key === 'deed_tax')?.label).toBe('契税（首套 1.5%）')
    expect(newHome.costItems?.find((i) => i.key === 'deed_tax')?.amountYuan).toBe(15000)
  })
})
