import { describe, expect, it } from 'vitest'
import type { CashflowPointOut } from '@/types'
import {
  aggregateMonthlyByYear,
  extractYears,
  resolveCashflowWindow,
  shouldShowRangeControls,
  splitCategories,
  type CategoryGroupItem,
} from './overviewUtils'

function makeMonths(startYear: number, startMonth: number, count: number): CashflowPointOut[] {
  const list: CashflowPointOut[] = []
  let y = startYear
  let m = startMonth
  for (let i = 0; i < count; i += 1) {
    list.push({
      month: `${y}-${String(m).padStart(2, '0')}`,
      incomeYuan: 5000 + i * 100.1,
      expenseYuan: 3000 + i * 50.05,
      netYuan: 2000 + i * 50.05,
      txCount: 20 + i,
    })
    m += 1
    if (m > 12) {
      m = 1
      y += 1
    }
  }
  return list
}

function makeCategories(count: number): CategoryGroupItem[] {
  return Array.from({ length: count }, (_, idx) => ({
    key: `cat_${idx + 1}`,
    label: `分类 ${idx + 1}`,
    count: count - idx,
    amountYuan: 1000 - idx * 10.1,
    ratio: 1 / count,
  }))
}

describe('overviewUtils', () => {
  it('keeps single-year 9-month dataset clean without extra range controls', () => {
    const monthly = makeMonths(2026, 4, 9)
    expect(extractYears(monthly)).toEqual([2026])
    expect(shouldShowRangeControls(monthly)).toBe(false)

    const resolved = resolveCashflowWindow(monthly, { kind: 'recent' })
    expect(resolved.points).toHaveLength(9)
    expect(resolved.isYearly).toBe(false)
    expect(resolved.truncated).toBe(false)
    expect(resolved.rangeLabel).toBe('2026-04 ~ 2026-12')
  })

  it('enables range controls when spanning multiple years', () => {
    const monthly = makeMonths(2025, 10, 10)
    expect(extractYears(monthly)).toEqual([2026, 2025])
    expect(shouldShowRangeControls(monthly)).toBe(true)
  })

  it('caps recent window to 12 months and supports year filter & yearly rollup on multi-year history', () => {
    const monthly = makeMonths(2024, 1, 36)
    expect(shouldShowRangeControls(monthly)).toBe(true)
    expect(extractYears(monthly)).toEqual([2026, 2025, 2024])

    const recent = resolveCashflowWindow(monthly, { kind: 'recent' })
    expect(recent.points).toHaveLength(12)
    expect(recent.truncated).toBe(true)
    expect(recent.points[0]?.month).toBe('2026-01')
    expect(recent.points[11]?.month).toBe('2026-12')
    expect(recent.rangeLabel).toBe('2026-01 ~ 2026-12')

    const year2025 = resolveCashflowWindow(monthly, { kind: 'year', year: 2025 })
    expect(year2025.points).toHaveLength(12)
    expect(year2025.truncated).toBe(true)
    expect(year2025.points[0]?.month).toBe('2025-01')
    expect(year2025.points[11]?.month).toBe('2025-12')

    const yearly = resolveCashflowWindow(monthly, { kind: 'yearly' })
    expect(yearly.isYearly).toBe(true)
    expect(yearly.truncated).toBe(false)
    expect(yearly.points.map((p) => p.month)).toEqual(['2024', '2025', '2026'])
    expect(yearly.rangeLabel).toBe('2024 – 2026')
  })

  it('rounds yearly rollup sums cleanly to avoid floating-point noise', () => {
    const monthly: CashflowPointOut[] = [
      { month: '2026-01', incomeYuan: 0.1, expenseYuan: 0.2, netYuan: -0.1, txCount: 2 },
      { month: '2026-02', incomeYuan: 0.2, expenseYuan: 0.1, netYuan: 0.1, txCount: 3 },
    ]
    const yearly = aggregateMonthlyByYear(monthly)
    expect(yearly).toEqual([
      {
        month: '2026',
        incomeYuan: 0.3,
        expenseYuan: 0.3,
        netYuan: 0,
        txCount: 5,
        monthCount: 2,
      },
    ])
  })

  it('handles empty monthly dataset safely', () => {
    expect(extractYears([])).toEqual([])
    expect(shouldShowRangeControls([])).toBe(false)
    expect(resolveCashflowWindow([], { kind: 'recent' })).toEqual({
      points: [],
      isYearly: false,
      truncated: false,
      totalMonths: 0,
      rangeLabel: '',
    })
    expect(resolveCashflowWindow([], { kind: 'yearly' }).rangeLabel).toBe('')
  })

  it('collapses categories only when at least 2 extra items exist beyond preview limit', () => {
    expect(splitCategories([], false).collapsible).toBe(false)
    expect(splitCategories(makeCategories(6), false).visible).toHaveLength(6)
    expect(splitCategories(makeCategories(8), false).collapsible).toBe(false)
    expect(splitCategories(makeCategories(9), false).collapsible).toBe(false)
    expect(splitCategories(makeCategories(9), false).visible).toHaveLength(9)

    const cats26 = makeCategories(26)
    const collapsed = splitCategories(cats26, false)
    expect(collapsed.collapsible).toBe(true)
    expect(collapsed.visible).toHaveLength(8)
    expect(collapsed.hiddenCount).toBe(18)
    expect(collapsed.hiddenTxCount).toBe(
      cats26.slice(8).reduce((sum, c) => sum + c.count, 0),
    )
    expect(collapsed.hiddenAmountYuan).toBeCloseTo(
      cats26.slice(8).reduce((sum, c) => sum + c.amountYuan, 0),
      2,
    )
    expect(collapsed.hiddenRatio).toBeCloseTo(18 / 26, 5)

    const expanded = splitCategories(cats26, true)
    expect(expanded.collapsible).toBe(true)
    expect(expanded.visible).toHaveLength(26)
    expect(expanded.hiddenCount).toBe(0)
  })
})
