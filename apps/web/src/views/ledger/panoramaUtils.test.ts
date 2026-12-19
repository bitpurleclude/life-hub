import { describe, expect, it } from 'vitest'
import type { PanoramaMonthOut, PanoramaYearOut } from '@/types'
import {
  activeDays,
  buildAreaCalendarCells,
  buildSparkBars,
  clamp,
  compactMoney,
  dateKey,
  dimOf,
  firstDowOf,
  formatMoney,
  heat,
  monthKey,
  monthMax,
  monthMin,
  pad2,
  peakDay,
  peakMonth,
  sizeFor,
} from './panoramaUtils'

function makeMonth(month: number, expenseYuan: number, days: PanoramaMonthOut['days'] = {}): PanoramaMonthOut {
  return {
    month,
    key: monthKey(2026, month),
    expenseYuan,
    incomeYuan: 0,
    netYuan: -expenseYuan,
    txCount: expenseYuan > 0 ? 3 : 0,
    days,
  }
}

function makeYear(year: number, overrides: Record<number, PanoramaMonthOut> = {}): PanoramaYearOut {
  const months: PanoramaMonthOut[] = Array.from({ length: 12 }, (_, idx) => {
    const m = idx + 1
    return overrides[m] ?? makeMonth(m, 0)
  })
  const expenseYuan = months.reduce((s, m) => s + m.expenseYuan, 0)
  return {
    year,
    expenseYuan,
    incomeYuan: 0,
    netYuan: -expenseYuan,
    txCount: months.reduce((s, m) => s + m.txCount, 0),
    activeMonths: months.filter((m) => m.expenseYuan > 0).length,
    months,
  }
}

describe('panoramaUtils', () => {
  it('formats numbers, keys, and calendar dimensions', () => {
    expect(formatMoney(1234.5)).toBe('¥1,234.50')
    expect(compactMoney(1234.5)).toBe('1,235')
    expect(pad2(4)).toBe('04')
    expect(pad2(12)).toBe('12')
    expect(clamp(15, 0, 10)).toBe(10)
    expect(clamp(-5, 0, 10)).toBe(0)
    expect(monthKey(2026, 3)).toBe('2026-03')
    expect(dateKey(2026, 3, 7)).toBe('2026-03-07')
    expect(dimOf(2024, 2)).toBe(29) // leap year
    expect(dimOf(2026, 2)).toBe(28)
    expect(firstDowOf(2026, 11)).toBe(0) // 2026-11-01 is Sunday
  })

  it('computes heat colors and square-root area sizes', () => {
    expect(heat(0, 1000)).toEqual({ bg: 'transparent', ink: '#b9ae9b', t: 0 })
    const low = heat(100, 1000, 0)
    const high = heat(1000, 1000, 0)
    expect(low.bg).toMatch(/^hsl\(/)
    expect(high.t).toBe(1)
    expect(high.ink).toBe('#fffdf7') // dark bg -> light ink
    expect(low.ink).toBe('#5b3a12') // light bg -> dark ink

    expect(sizeFor(0, 100, 10, 50)).toBe(10)
    expect(sizeFor(25, 100, 10, 50)).toBe(30) // sqrt(0.25) = 0.5 -> 10 + 40 * 0.5
    expect(sizeFor(100, 100, 10, 50)).toBe(50)
  })

  it('finds peak month, min/max months, active days, and peak day', () => {
    const nov = makeMonth(11, 5000, {
      '5': { expenseYuan: 1200, incomeYuan: 0, txCount: 2 },
      '18': { expenseYuan: 3800, incomeYuan: 500, txCount: 5 },
      '20': { expenseYuan: 0, incomeYuan: 8000, txCount: 1 },
    })
    const mar = makeMonth(3, 1800)
    const year = makeYear(2026, { 3: mar, 11: nov })

    expect(peakMonth(year)).toBe(11)
    expect(monthMax(year)).toBe(5000)
    expect(monthMin(year)).toBe(1800)
    expect(activeDays(nov)).toBe(2)
    expect(peakDay(nov)).toEqual({ day: 18, expenseYuan: 3800, count: 5 })

    const emptyYear = makeYear(2025)
    expect(peakMonth(emptyYear)).toBe(1)
    expect(monthMin(emptyYear)).toBe(0)
    expect(peakDay(makeMonth(1, 0))).toBeNull()
  })

  it('builds 12 spark bars and 42-cell fixed area calendar', () => {
    const nov = makeMonth(11, 5000, {
      '1': { expenseYuan: 1000, incomeYuan: 0, txCount: 1 },
      '2': { expenseYuan: 0, incomeYuan: 6000, txCount: 1 },
    })
    const year = makeYear(2026, { 11: nov })

    const bars = buildSparkBars(year)
    expect(bars).toHaveLength(12)
    expect(bars[10]?.empty).toBe(false)
    expect(bars[10]?.height).toBe(26)
    expect(bars[0]?.empty).toBe(true)
    expect(bars[0]?.height).toBe(2)

    const cells = buildAreaCalendarCells(year, nov, { min: 10, max: 36, empty: 7, selectedDay: 1 })
    expect(cells).toHaveLength(42)
    // 2026-11-01 is Sunday -> lead = 6 blank cells
    expect(cells.slice(0, 6).every((c) => c.kind === 'blank')).toBe(true)
    const day1 = cells[6]
    expect(day1?.kind).toBe('day')
    if (day1?.kind === 'day') {
      expect(day1.day).toBe(1)
      expect(day1.selected).toBe(true)
      expect(day1.size).toBe(36)
      expect(day1.tipText).toContain('点击看明细')
    }
    const day2 = cells[7]
    if (day2?.kind === 'day') {
      expect(day2.empty).toBe(true)
      expect(day2.hasActivity).toBe(true)
      expect(day2.tipText).toContain('收入')
    }
  })
})
