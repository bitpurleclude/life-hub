export type CashflowBasis = 'ledger' | 'plan'

export type CostItemAutoRule = 'none' | 'deed_tax' | 'emergency'

export type ScenarioModalMode = 'create' | 'saveAs' | 'edit'
export type ScenarioTemplateKind = 'current' | 'new_home' | 'second_hand'

export interface HouseCostItem {
  key: string
  label: string
  amountYuan: number
  derived?: boolean
  enabled?: boolean
  autoRule?: CostItemAutoRule
}

export const STANDARD_COST_TEMPLATES: readonly HouseCostItem[] = [
  { key: 'deed_tax', label: '契税（首套 1%）', amountYuan: 5000, enabled: true, autoRule: 'deed_tax' },
  { key: 'maintenance', label: '住宅专项维修资金', amountYuan: 5400, enabled: true, autoRule: 'none' },
  { key: 'agency', label: '中介费与交易杂费', amountYuan: 6500, enabled: true, autoRule: 'none' },
  { key: 'fees', label: '登记杂费', amountYuan: 1500, enabled: true, autoRule: 'none' },
  { key: 'renovation', label: '装修硬装', amountYuan: 67500, enabled: true, autoRule: 'none' },
  { key: 'furniture', label: '家具家电', amountYuan: 25000, enabled: true, autoRule: 'none' },
  { key: 'emergency', label: '应急金（至少 6 个月月供）', amountYuan: 20000, enabled: true, autoRule: 'emergency' },
] as const

export interface HouseLoanItem {
  kind: string
  kindLabel: string
  principalYuan: number
  annualRate: number
  years: number
  method: string
  firstPaymentYuan: number
  lastMonthPaymentYuan: number
  totalInterestYuan: number
}

export interface HouseTimelinePoint {
  monthOffset: number
  month: string
  cashYuan: number
  fundBalanceYuan: number
  needYuan: number
  gapYuan: number
  isMilestone: boolean
}

export interface HouseBaselineMeta {
  basis: CashflowBasis
  basisLabel: string
  ledgerConnected: boolean
  cashSourceLabel: string
  cashAsOf?: string | null
  cashYuan: number
  monthlySaveSourceLabel: string
  monthlySaveYuan: number
  ledgerSampleMonths: string[]
  ledgerAvgIncomeYuan?: number | null
  ledgerAvgExpenseYuan?: number | null
  ledgerAvgNetYuan?: number | null
  planCashYuan: number
  planMonthlySaveYuan: number
  fundBalanceYuan: number
  fundMonthlyYuan: number
  fundBalanceAsOf: string
  fundBalanceConfirmed: boolean
  fundBalanceNote: string
  startDate: string
}

export interface HousePolicyMeta {
  minDownRatio: number
  deedTaxRate: number
  fundAnnualRate: number
  commercialAnnualRate: number
  maxYearsNew: number
  maxYearsSecondHand: number
  directDownPaymentNewHome: boolean
  asOf: string
}

export interface HouseScenarioSummary {
  id: string
  name: string
  recommended: boolean
  priceYuan: number
  downYuan: number
  fundDirect: boolean
  note: string
  custom?: boolean
  updatedAt?: string | null
  autoCostItems?: boolean
  result?: {
    monthsToReady?: number | null
    readyMonth?: string | null
    monthlyPaymentYuan: number
  } | null
}

export interface HouseDraftForm {
  priceYuan: number
  cashYuan: number
  monthlySaveYuan: number
  fundBalanceYuan: number
  fundMonthlyYuan: number
  downYuan: number
  fundDirect: boolean
  autoCostItems: boolean
  otherCostsYuan: number
  loanYuan: number
  fundLoanCapYuan: number
  fundRate: number
  commercialRate: number
  years: number
  repayment: 'equal_installment' | 'equal_principal'
  costItems?: HouseCostItem[]
}

import type { CarFinanceOptionItem } from '@/components/car/CarFinanceOptionPicker.vue'

export type { CarFinanceOptionItem }

export type CarFinanceMode = 'best' | 'standard'

export interface CarHousePlanRowView {
  carId: string
  carName: string
  status: string
  priceYuan: number
  firstPaymentYuan: number
  upfrontCashYuan?: number
  netFirstPaymentYuan?: number
  subsidySurplusYuan?: number
  monthlyPaymentYuan?: number
  monthlyTotalYuan: number
  totalInterestYuan?: number
  belowMinDown?: boolean
  minDownPaymentYuan?: number | null
  downPaymentYuan?: number
  downPaymentRatio?: number
  policyDownApplied?: boolean
  activeFinanceOptionId?: string
  recommendedFinanceOptionId?: string
  financeOptions?: CarFinanceOptionItem[]
  monthsToReady?: number | null
  readyMonth?: string | null
  delayMonths?: number | null
}

export interface CarHousePlanOptionView {
  id: string
  label: string
  description: string
}

export interface CarHousePlanView {
  scenarioId: string
  scenarioName: string
  basis?: CashflowBasis
  downPayment?: number
  plan?: string
  financeMode?: CarFinanceMode
  downPaymentOptions?: number[]
  planOptions?: CarHousePlanOptionView[]
  policyWarnings?: string[]
  baseline: {
    monthsToReady?: number | null
    readyMonth?: string | null
  }
  rows: CarHousePlanRowView[]
  assumptions: string[]
}
