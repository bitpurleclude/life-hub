import type { HouseCalcParams } from '@/api'
import type {
  CostItemIn,
  HouseBaselineOut,
  HousePolicyMetaOut,
  HouseScenarioOut,
  HouseScenarioUpsertIn,
} from '@/types'
import {
  STANDARD_COST_TEMPLATES,
  formatDeedTaxLabel,
  type CashflowBasis,
  type CostItemAutoRule,
  type HouseCostItem,
  type HouseDraftForm,
  type ScenarioTemplateKind,
} from '@/components/house/types'

export const HOUSE_PREFS_STORAGE_KEY = 'lifehub.houseDecision.prefs.v1'
export const NUMERIC_DEBOUNCE_MS = 150

export interface HouseLocalPrefs {
  scenarioId?: string
  cashflowBasis?: CashflowBasis
  tableDensity?: 'quarterly' | 'monthly'
}

export function loadLocalHousePrefs(): HouseLocalPrefs {
  try {
    const raw = localStorage.getItem(HOUSE_PREFS_STORAGE_KEY)
    if (!raw) return {}
    const parsed = JSON.parse(raw)
    return parsed && typeof parsed === 'object' ? (parsed as HouseLocalPrefs) : {}
  } catch {
    return {}
  }
}

export function saveLocalHousePrefs(prefs: HouseLocalPrefs): void {
  try {
    localStorage.setItem(HOUSE_PREFS_STORAGE_KEY, JSON.stringify(prefs))
  } catch {
    /* ignore storage quota / private mode errors */
  }
}

export function defaultAutoRuleForKey(key: string): CostItemAutoRule {
  if (key === 'deed_tax') return 'deed_tax'
  if (key === 'emergency') return 'emergency'
  return 'none'
}

export function cloneCostItems(items: ReadonlyArray<HouseCostItem> | undefined): HouseCostItem[] {
  return (items ?? []).map((item) => ({
    key: item.key,
    label: item.label,
    amountYuan: Number(item.amountYuan) || 0,
    derived: Boolean(item.derived),
    enabled: item.enabled !== false,
    autoRule: item.autoRule ?? defaultAutoRuleForKey(item.key),
  }))
}

export function createEmptyDraft(): HouseDraftForm {
  return {
    priceYuan: 0,
    cashYuan: 0,
    monthlySaveYuan: 0,
    fundBalanceYuan: 0,
    fundMonthlyYuan: 0,
    downYuan: 0,
    fundDirect: true,
    autoCostItems: true,
    otherCostsYuan: 0,
    costItems: [],
    loanYuan: 0,
    fundLoanCapYuan: 0,
    fundRate: 0.026,
    commercialRate: 0.03,
    years: 30,
    repayment: 'equal_installment',
  }
}

export function buildDraftFromScenario(
  scenario: HouseScenarioOut,
  baseline: HouseBaselineOut,
  policy: HousePolicyMetaOut,
): HouseDraftForm {
  const totalLoan = scenario.loans.reduce((sum, l) => sum + l.principalYuan, 0)
  const fundLoan = scenario.loans.find((l) => l.kind === 'fund')
  const commLoan = scenario.loans.find((l) => l.kind === 'commercial')
  const costItems = cloneCostItems(scenario.costItems)
  const otherCosts =
    scenario.result?.otherCostsYuan ??
    costItems.reduce((sum, c) => (c.enabled !== false ? sum + c.amountYuan : sum), 0)

  return {
    priceYuan: scenario.priceYuan,
    cashYuan: baseline.cashYuan,
    monthlySaveYuan: baseline.monthlySaveYuan,
    fundBalanceYuan: baseline.fundBalanceYuan,
    fundMonthlyYuan: baseline.fundMonthlyYuan,
    downYuan: scenario.downYuan,
    fundDirect: scenario.fundDirect,
    autoCostItems: scenario.autoCostItems !== false,
    otherCostsYuan: otherCosts,
    costItems,
    loanYuan: totalLoan,
    fundLoanCapYuan: fundLoan ? fundLoan.principalYuan : totalLoan,
    fundRate: fundLoan?.annualRate ?? policy.fundAnnualRate,
    commercialRate: commLoan?.annualRate ?? policy.commercialAnnualRate,
    years: scenario.loans[0]?.years ?? policy.maxYearsNew,
    repayment:
      (scenario.loans[0]?.method as 'equal_installment' | 'equal_principal') ??
      'equal_installment',
  }
}

function approxEqual(a: number, b: number, eps = 1e-6): boolean {
  return Math.abs(a - b) <= eps
}

export function isCostItemsEqual(
  a: ReadonlyArray<HouseCostItem> | undefined,
  b: ReadonlyArray<HouseCostItem> | undefined,
): boolean {
  const listA = a ?? []
  const listB = b ?? []
  if (listA.length !== listB.length) return false
  for (let i = 0; i < listA.length; i++) {
    const x = listA[i]
    const y = listB[i]
    if (
      x.key !== y.key ||
      x.label !== y.label ||
      !approxEqual(x.amountYuan, y.amountYuan) ||
      (x.enabled !== false) !== (y.enabled !== false) ||
      (x.autoRule ?? defaultAutoRuleForKey(x.key)) !== (y.autoRule ?? defaultAutoRuleForKey(y.key))
    ) {
      return false
    }
  }
  return true
}

export function isDraftDirty(draft: HouseDraftForm, baseline: HouseDraftForm): boolean {
  return (
    !approxEqual(draft.priceYuan, baseline.priceYuan) ||
    !approxEqual(draft.cashYuan, baseline.cashYuan) ||
    !approxEqual(draft.monthlySaveYuan, baseline.monthlySaveYuan) ||
    !approxEqual(draft.fundBalanceYuan, baseline.fundBalanceYuan) ||
    !approxEqual(draft.fundMonthlyYuan, baseline.fundMonthlyYuan) ||
    !approxEqual(draft.downYuan, baseline.downYuan) ||
    draft.fundDirect !== baseline.fundDirect ||
    draft.autoCostItems !== baseline.autoCostItems ||
    (!draft.autoCostItems && !approxEqual(draft.otherCostsYuan, baseline.otherCostsYuan)) ||
    (draft.autoCostItems && !isCostItemsEqual(draft.costItems, baseline.costItems)) ||
    !approxEqual(draft.loanYuan, baseline.loanYuan) ||
    !approxEqual(draft.fundLoanCapYuan, baseline.fundLoanCapYuan) ||
    !approxEqual(draft.fundRate, baseline.fundRate, 1e-7) ||
    !approxEqual(draft.commercialRate, baseline.commercialRate, 1e-7) ||
    draft.years !== baseline.years ||
    draft.repayment !== baseline.repayment
  )
}

export function applyPriceSync(
  draft: HouseDraftForm,
  newPriceYuan: number,
  fallbackRatio = 0.2,
): HouseDraftForm {
  const safePrice = Math.max(0, Math.round(newPriceYuan))
  const currentRatio =
    draft.priceYuan > 0
      ? Math.min(1, Math.max(0, draft.downYuan / draft.priceYuan))
      : fallbackRatio
  const nextDown = Math.min(safePrice, Math.round((safePrice * currentRatio) / 100) * 100)
  const nextLoan = Math.max(0, safePrice - nextDown)
  const capTracksLoan = approxEqual(draft.fundLoanCapYuan, draft.loanYuan)
  return {
    ...draft,
    priceYuan: safePrice,
    downYuan: nextDown,
    loanYuan: nextLoan,
    fundLoanCapYuan: capTracksLoan ? nextLoan : draft.fundLoanCapYuan,
  }
}

export function applyDownRatio(draft: HouseDraftForm, ratio: number): HouseDraftForm {
  const clamped = Math.min(1, Math.max(0, ratio))
  const safePrice = Math.max(0, Math.round(draft.priceYuan))
  const nextDown = Math.min(safePrice, Math.round(safePrice * clamped))
  const nextLoan = Math.max(0, safePrice - nextDown)
  const capTracksLoan = approxEqual(draft.fundLoanCapYuan, draft.loanYuan)
  return {
    ...draft,
    downYuan: nextDown,
    loanYuan: nextLoan,
    fundLoanCapYuan: capTracksLoan ? nextLoan : draft.fundLoanCapYuan,
  }
}

export function applyDraftFieldUpdate(
  draft: HouseDraftForm,
  field: keyof HouseDraftForm,
  value: number | boolean | string,
  latestDerivedOtherCosts?: number,
): HouseDraftForm {
  const next: HouseDraftForm = {
    ...draft,
    costItems: cloneCostItems(draft.costItems),
  }

  if (field === 'downYuan' && typeof value === 'number') {
    const safeDown = Math.max(0, Math.round(value))
    next.downYuan = safeDown
    if (safeDown > next.priceYuan) {
      next.priceYuan = safeDown
      next.loanYuan = 0
    } else {
      next.loanYuan = Math.max(0, Math.round(next.priceYuan - safeDown))
    }
    return next
  }

  if (field === 'loanYuan' && typeof value === 'number') {
    const safeLoan = Math.max(0, Math.round(value))
    next.loanYuan = safeLoan
    next.priceYuan = Math.round(next.downYuan + safeLoan)
    return next
  }

  if (field === 'autoCostItems' && typeof value === 'boolean') {
    next.autoCostItems = value
    if (!value && latestDerivedOtherCosts !== undefined) {
      next.otherCostsYuan = Math.round(latestDerivedOtherCosts)
    }
    return next
  }

  if (field === 'fundDirect' && typeof value === 'boolean') {
    next.fundDirect = value
    return next
  }

  if (field === 'repayment' && (value === 'equal_installment' || value === 'equal_principal')) {
    next.repayment = value
    return next
  }

  if (typeof value === 'number') {
    switch (field) {
      case 'fundRate':
      case 'commercialRate':
        next[field] = Math.min(1, Math.max(0, value))
        break
      case 'years':
        next.years = Math.min(40, Math.max(1, Math.round(value)))
        break
      case 'priceYuan':
      case 'cashYuan':
      case 'monthlySaveYuan':
      case 'fundBalanceYuan':
      case 'fundMonthlyYuan':
      case 'otherCostsYuan':
      case 'fundLoanCapYuan':
        next[field] = Math.max(0, value)
        break
    }
  }
  return next
}

export function serializeCostItemsPayload(items: ReadonlyArray<HouseCostItem>): CostItemIn[] {
  return items.map((item) => ({
    key: item.key,
    label: item.label,
    amountYuan: Math.max(0, Number(item.amountYuan) || 0),
    enabled: item.enabled !== false,
    autoRule: item.autoRule ?? defaultAutoRuleForKey(item.key),
  }))
}

export function buildCalcQueryParams(
  scenarioId: string | undefined,
  basis: CashflowBasis,
  draft: HouseDraftForm,
  baseline: HouseDraftForm,
): HouseCalcParams {
  if (!isDraftDirty(draft, baseline)) {
    return {
      scenarioId,
      cashflowBasis: basis,
      autoCostItems: draft.autoCostItems,
    }
  }
  const params: HouseCalcParams = {
    scenarioId,
    cashflowBasis: basis,
    cashYuan: Math.max(0, draft.cashYuan),
    monthlySaveYuan: Math.max(0, draft.monthlySaveYuan),
    fundBalanceYuan: Math.max(0, draft.fundBalanceYuan),
    fundMonthlyYuan: Math.max(0, draft.fundMonthlyYuan),
    downYuan: Math.max(0, draft.downYuan),
    fundDirect: draft.fundDirect,
    autoCostItems: draft.autoCostItems,
    loanYuan: Math.max(0, draft.loanYuan),
    fundLoanCapYuan: Math.max(0, draft.fundLoanCapYuan),
    fundRate: Math.min(1, Math.max(0, draft.fundRate)),
    commercialRate: Math.min(1, Math.max(0, draft.commercialRate)),
    years: Math.min(40, Math.max(1, Math.round(draft.years))),
    repayment: draft.repayment,
  }
  if (!draft.autoCostItems) {
    params.otherCostsYuan = Math.max(0, draft.otherCostsYuan)
  } else if (!isCostItemsEqual(draft.costItems, baseline.costItems)) {
    params.costItemsJson = JSON.stringify(serializeCostItemsPayload(draft.costItems ?? []))
  }
  return params
}

export function buildScenarioUpsertPayload(options: {
  name: string
  note: string
  templateKind: ScenarioTemplateKind
  draft: HouseDraftForm
  policy?: HousePolicyMetaOut | null
}): HouseScenarioUpsertIn {
  const { name, note, templateKind, draft, policy } = options
  const fundRate = policy?.fundAnnualRate ?? 0.026
  const commRate = policy?.commercialAnnualRate ?? 0.03
  const basePrice = Math.max(100000, Math.round(draft.priceYuan > 0 ? draft.priceYuan : 1000000))
  const downRatio = policy?.minDownRatio ?? 0.2
  const deedTaxRate = policy?.deedTaxRate ?? 0.01
  const deedTaxLabel = formatDeedTaxLabel(policy?.deedTaxRate)
  const deedTaxYuan = Math.round(basePrice * deedTaxRate)
  const templateDownYuan = Math.min(basePrice, Math.round((basePrice * downRatio) / 100) * 100)
  const templateLoanYuan = Math.max(0, basePrice - templateDownYuan)

  if (templateKind === 'new_home') {
    const newHomeKeys = new Set(['deed_tax', 'maintenance', 'fees', 'renovation', 'furniture', 'emergency'])
    const items = STANDARD_COST_TEMPLATES.filter((t) => newHomeKeys.has(t.key)).map((t) =>
      t.key === 'deed_tax' ? { ...t, label: deedTaxLabel, amountYuan: deedTaxYuan } : t,
    )
    return {
      name: name.trim(),
      note: note.trim(),
      priceYuan: basePrice,
      downYuan: templateDownYuan,
      fundDirect: policy?.directDownPaymentNewHome ?? true,
      loanYuan: templateLoanYuan,
      fundLoanCapYuan: templateLoanYuan,
      fundRate,
      commercialRate: commRate,
      years: policy?.maxYearsNew ?? 30,
      repayment: 'equal_installment',
      autoCostItems: true,
      costItems: serializeCostItemsPayload(items),
    }
  }

  if (templateKind === 'second_hand') {
    const secondHandKeys = new Set(['deed_tax', 'agency', 'fees', 'furniture', 'emergency'])
    const items = STANDARD_COST_TEMPLATES.filter((t) => secondHandKeys.has(t.key)).map((t) => {
      if (t.key === 'deed_tax') return { ...t, label: deedTaxLabel, amountYuan: deedTaxYuan }
      if (t.key === 'furniture') return { ...t, label: '家具家电补充', amountYuan: 10000 }
      return t
    })
    return {
      name: name.trim(),
      note: note.trim(),
      priceYuan: basePrice,
      downYuan: templateDownYuan,
      fundDirect: false,
      loanYuan: templateLoanYuan,
      fundLoanCapYuan: templateLoanYuan,
      fundRate,
      commercialRate: commRate,
      years: policy?.maxYearsSecondHand ?? 20,
      repayment: 'equal_installment',
      autoCostItems: true,
      costItems: serializeCostItemsPayload(items),
    }
  }

  const safePrice = Math.max(1, Math.round(draft.priceYuan || draft.downYuan + draft.loanYuan))
  const costItems: CostItemIn[] = draft.autoCostItems
    ? serializeCostItemsPayload(draft.costItems ?? [])
    : [
        {
          key: 'other',
          label: '首付外费用（一口价）',
          amountYuan: Math.max(0, Math.round(draft.otherCostsYuan)),
          enabled: true,
          autoRule: 'none',
        },
      ]

  return {
    name: name.trim(),
    note: note.trim(),
    priceYuan: safePrice,
    downYuan: Math.max(0, Math.round(draft.downYuan)),
    fundDirect: draft.fundDirect,
    loanYuan: Math.max(0, Math.round(draft.loanYuan)),
    fundLoanCapYuan: Math.max(0, Math.round(draft.fundLoanCapYuan)),
    fundRate: Math.min(1, Math.max(0, draft.fundRate)),
    commercialRate: Math.min(1, Math.max(0, draft.commercialRate)),
    years: Math.min(40, Math.max(1, Math.round(draft.years))),
    repayment: draft.repayment,
    autoCostItems: draft.autoCostItems,
    costItems,
  }
}

export function assignDraft(target: HouseDraftForm, source: HouseDraftForm) {
  target.priceYuan = source.priceYuan
  target.cashYuan = source.cashYuan
  target.monthlySaveYuan = source.monthlySaveYuan
  target.fundBalanceYuan = source.fundBalanceYuan
  target.fundMonthlyYuan = source.fundMonthlyYuan
  target.downYuan = source.downYuan
  target.fundDirect = source.fundDirect
  target.autoCostItems = source.autoCostItems
  target.otherCostsYuan = source.otherCostsYuan
  target.costItems = cloneCostItems(source.costItems)
  target.loanYuan = source.loanYuan
  target.fundLoanCapYuan = source.fundLoanCapYuan
  target.fundRate = source.fundRate
  target.commercialRate = source.commercialRate
  target.years = source.years
  target.repayment = source.repayment
}

export const IMMEDIATE_FIELDS = new Set<keyof HouseDraftForm>([
  'fundDirect',
  'autoCostItems',
  'years',
  'repayment',
])

