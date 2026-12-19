import { describe, expect, it } from 'vitest'
import {
  formatCountdown,
  formatCurrency,
  formatDate,
  formatDateTime,
  formatMonthLabel,
  formatPercent,
  formatShortMonth,
  formatWan,
  getCurrentYearAndMonth,
  getCurrentYearMonth,
} from './format'

describe('format utils', () => {
  it('formats currency with sign, decimals, symbol, and null safety', () => {
    expect(formatCurrency(12345.6)).toBe('¥12,345.60')
    expect(formatCurrency(-38.5)).toBe('-¥38.50')
    expect(formatCurrency(8500, { showSign: true })).toBe('+¥8,500.00')
    expect(formatCurrency(0, { showSign: true, decimals: 0 })).toBe('¥0')
    expect(formatCurrency(1200, { symbol: false, decimals: 0 })).toBe('1,200')
    expect(formatCurrency(null)).toBe('—')
    expect(formatCurrency(undefined)).toBe('—')
    expect(formatCurrency(Number.NaN)).toBe('—')
  })

  it('formats wan amounts', () => {
    expect(formatWan(186000)).toBe('18.60 万')
    expect(formatWan(150000, 1)).toBe('15.0 万')
    expect(formatWan(null)).toBe('—')
  })

  it('formats percentages', () => {
    expect(formatPercent(0.125)).toBe('12.5%')
    expect(formatPercent(0.042, { showSign: true })).toBe('+4.2%')
    expect(formatPercent(-0.031, { showSign: true })).toBe('-3.1%')
    expect(formatPercent(0.0199, { decimals: 2 })).toBe('1.99%')
    expect(formatPercent(undefined)).toBe('—')
  })

  it('formats dates, months, and timestamps', () => {
    expect(formatDate('2026-12-09T10:30:00')).toBe('2026-12-09')
    expect(formatDate(null)).toBe('—')
    expect(formatMonthLabel('2026-09')).toBe('2026 年 9 月')
    expect(formatMonthLabel('invalid')).toBe('invalid')
    expect(formatShortMonth('2026-03')).toBe('3月')
    expect(formatDateTime('2026-12-09T09:45:12')).toBe('2026-12-09 09:45')
    expect(formatDateTime('')).toBe('—')
  })

  it('formats countdowns', () => {
    expect(formatCountdown(-3)).toBe('已逾期 3 天')
    expect(formatCountdown(0)).toBe('今天截止')
    expect(formatCountdown(1)).toBe('明天截止')
    expect(formatCountdown(12)).toBe('剩余 12 天')
  })

  it('computes current year and month from a Date instance', () => {
    const sample = new Date(2026, 11, 10) // 2026-12-10
    expect(getCurrentYearAndMonth(sample)).toEqual({ year: 2026, month: 12 })
    expect(getCurrentYearMonth(sample)).toBe('2026-12')

    const jan = new Date(2027, 0, 5) // 2027-01-05
    expect(getCurrentYearMonth(jan)).toBe('2027-01')
  })
})
