import { describe, expect, it } from 'vitest'
import {
  formatCashflowAxisLabel,
  formatCashflowTooltipLabel,
  seriesSpansMultipleYears,
  shouldShowAxisLabel,
} from './cashflowAxis'

describe('cashflowAxis', () => {
  it('detects multi-year spans and formats cross-year short prefixes', () => {
    const singleYear = [{ month: '2026-04' }, { month: '2026-12' }]
    expect(seriesSpansMultipleYears(singleYear)).toBe(false)
    expect(formatCashflowAxisLabel('2026-04', null, false, 9)).toBe('4月')

    const crossYear = [{ month: '2025-10' }, { month: '2025-12' }, { month: '2026-01' }]
    expect(seriesSpansMultipleYears(crossYear)).toBe(true)
    expect(formatCashflowAxisLabel('2025-10', null, true, 10)).toBe('25/10')
    expect(formatCashflowAxisLabel('2025-11', '2025-10', true, 10)).toBe('11月')
    expect(formatCashflowAxisLabel('2026-01', '2025-12', true, 10)).toBe('26/1')
    expect(formatCashflowAxisLabel('2026-02', '2026-01', true, 10)).toBe('2月')
  })

  it('formats yearly keys and tooltips cleanly', () => {
    expect(formatCashflowAxisLabel('2025', '2024', false, 3)).toBe('2025年')
    expect(formatCashflowAxisLabel('2025', '2024', false, 10)).toBe('2025')
    expect(formatCashflowTooltipLabel('2025')).toBe('2025 年')
    expect(formatCashflowTooltipLabel('2025-05')).toBe('2025-05')
  })

  it('thins X-axis labels cleanly when point count exceeds 14', () => {
    expect(shouldShowAxisLabel(3, 12)).toBe(true)
    const shownIndices = Array.from({ length: 18 }, (_, i) => i).filter((i) =>
      shouldShowAxisLabel(i, 18),
    )
    expect(shownIndices[0]).toBe(0)
    expect(shownIndices[shownIndices.length - 1]).toBe(17)
    for (let i = 1; i < shownIndices.length; i += 1) {
      expect(shownIndices[i]! - shownIndices[i - 1]!).toBeGreaterThanOrEqual(2)
    }
  })
})
