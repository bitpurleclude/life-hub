import type { CashflowPointOut, LedgerOverviewOut } from '@/types'

export type CategoryGroupItem = LedgerOverviewOut['byCategory'][number]

export type CashflowRangeMode =
  | { kind: 'recent' }
  | { kind: 'yearly' }
  | { kind: 'year'; year: number }

export interface YearlyCashflowPoint extends CashflowPointOut {
  monthCount: number
}

export interface ResolvedCashflowWindow {
  points: Array<CashflowPointOut | YearlyCashflowPoint>
  isYearly: boolean
  truncated: boolean
  totalMonths: number
  rangeLabel: string
}

export interface SplitCategoriesResult {
  visible: CategoryGroupItem[]
  hiddenCount: number
  hiddenAmountYuan: number
  hiddenRatio: number
  hiddenTxCount: number
  collapsible: boolean
}

export const DEFAULT_RECENT_MONTHS = 12
export const CATEGORY_PREVIEW_LIMIT = 8
export const CATEGORY_COLLAPSE_MIN_EXTRA = 2

const YEAR_MONTH_RE = /^(\d{4})-(\d{2})$/

function roundFen(val: number): number {
  return Math.round(val * 100) / 100
}

/** 从月度序列中提取不重复年份（降序，最新年份在前） */
export function extractYears(monthly: CashflowPointOut[]): number[] {
  const years = new Set<number>()
  for (const item of monthly) {
    const match = YEAR_MONTH_RE.exec(item.month)
    if (match) years.add(Number(match[1]))
  }
  return Array.from(years).sort((a, b) => b - a)
}

/** 是否需要展示区间/按年切换控件（超过 12 个月或跨多个自然年） */
export function shouldShowRangeControls(monthly: CashflowPointOut[]): boolean {
  return monthly.length > DEFAULT_RECENT_MONTHS || extractYears(monthly).length > 1
}

/** 将已返回的月度序列按自然年归并（仅做展示分桶汇总，不改动业务口径） */
export function aggregateMonthlyByYear(monthly: CashflowPointOut[]): YearlyCashflowPoint[] {
  const buckets = new Map<string, YearlyCashflowPoint>()
  for (const item of monthly) {
    const match = YEAR_MONTH_RE.exec(item.month)
    const year = match ? match[1]! : item.month.slice(0, 4)
    const existing = buckets.get(year)
    if (!existing) {
      buckets.set(year, {
        month: year,
        incomeYuan: item.incomeYuan,
        expenseYuan: item.expenseYuan,
        netYuan: item.netYuan,
        txCount: item.txCount,
        monthCount: 1,
      })
      continue
    }
    existing.incomeYuan += item.incomeYuan
    existing.expenseYuan += item.expenseYuan
    existing.netYuan += item.netYuan
    existing.txCount += item.txCount
    existing.monthCount += 1
  }
  return Array.from(buckets.values())
    .sort((a, b) => a.month.localeCompare(b.month))
    .map((b) => ({
      ...b,
      incomeYuan: roundFen(b.incomeYuan),
      expenseYuan: roundFen(b.expenseYuan),
      netYuan: roundFen(b.netYuan),
    }))
}

/** 根据当前区间模式解析要渲染的柱图/表格序列 */
export function resolveCashflowWindow(
  monthly: CashflowPointOut[],
  mode: CashflowRangeMode,
  recentLimit = DEFAULT_RECENT_MONTHS,
): ResolvedCashflowWindow {
  const sorted = [...monthly].sort((a, b) => a.month.localeCompare(b.month))
  const totalMonths = sorted.length

  if (mode.kind === 'yearly') {
    const yearly = aggregateMonthlyByYear(sorted)
    const rangeLabel =
      yearly.length === 0
        ? ''
        : yearly.length === 1
          ? `${yearly[0]!.month} 年`
          : `${yearly[0]!.month} – ${yearly[yearly.length - 1]!.month}`
    return {
      points: yearly,
      isYearly: true,
      truncated: false,
      totalMonths,
      rangeLabel,
    }
  }

  if (mode.kind === 'year') {
    const prefix = `${mode.year}-`
    const points = sorted.filter((m) => m.month.startsWith(prefix))
    const rangeLabel =
      points.length === 0
        ? `${mode.year} 年`
        : `${points[0]!.month} ~ ${points[points.length - 1]!.month}`
    return {
      points,
      isYearly: false,
      truncated: points.length < totalMonths,
      totalMonths,
      rangeLabel,
    }
  }

  const truncated = totalMonths > recentLimit
  const points = truncated ? sorted.slice(totalMonths - recentLimit) : sorted
  const rangeLabel =
    points.length === 0
      ? ''
      : points.length === 1
        ? points[0]!.month
        : `${points[0]!.month} ~ ${points[points.length - 1]!.month}`
  return {
    points,
    isYearly: false,
    truncated,
    totalMonths,
    rangeLabel,
  }
}

/** 折叠区间分类列表：仅当剩余项 >= 2 时默认折叠为 Top N + 其余汇总 */
export function splitCategories(
  categories: CategoryGroupItem[],
  expanded: boolean,
  limit = CATEGORY_PREVIEW_LIMIT,
  minExtra = CATEGORY_COLLAPSE_MIN_EXTRA,
): SplitCategoriesResult {
  const collapsible = categories.length >= limit + minExtra
  if (!collapsible || expanded) {
    return {
      visible: categories,
      hiddenCount: 0,
      hiddenAmountYuan: 0,
      hiddenRatio: 0,
      hiddenTxCount: 0,
      collapsible,
    }
  }
  const visible = categories.slice(0, limit)
  const hidden = categories.slice(limit)
  const hiddenAmountYuan = roundFen(hidden.reduce((sum, c) => sum + c.amountYuan, 0))
  const hiddenRatio = hidden.reduce((sum, c) => sum + c.ratio, 0)
  const hiddenTxCount = hidden.reduce((sum, c) => sum + c.count, 0)
  return {
    visible,
    hiddenCount: hidden.length,
    hiddenAmountYuan,
    hiddenRatio,
    hiddenTxCount,
    collapsible,
  }
}
