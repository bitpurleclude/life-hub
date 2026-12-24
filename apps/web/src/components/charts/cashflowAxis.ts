import { formatShortMonth } from '@/utils/format'

const YEAR_ONLY_RE = /^\d{4}$/
const YEAR_MONTH_RE = /^(\d{4})-(\d{2})$/

/** 判断序列是否跨越多个自然年 */
export function seriesSpansMultipleYears(points: Array<{ month: string }>): boolean {
  const years = new Set<string>()
  for (const p of points) {
    const match = YEAR_MONTH_RE.exec(p.month)
    if (match) years.add(match[1]!)
  }
  return years.size > 1
}

/** 图表 X 轴标签格式化：支持年度键、跨年短前缀、单年短月份 */
export function formatCashflowAxisLabel(
  key: string,
  prevKey: string | null,
  spansMultipleYears: boolean,
  totalPoints: number,
): string {
  if (YEAR_ONLY_RE.test(key)) {
    return totalPoints > 8 ? key : `${key}年`
  }
  const match = YEAR_MONTH_RE.exec(key)
  if (!match) return formatShortMonth(key)

  const year = match[1]!
  const monthNum = Number(match[2])
  const prevMatch = prevKey ? YEAR_MONTH_RE.exec(prevKey) : null
  const prevYear = prevMatch ? prevMatch[1]! : null
  if (spansMultipleYears && (prevYear === null || prevYear !== year)) {
    return `${year.slice(2)}/${monthNum}`
  }
  return `${monthNum}月`
}

/** 图表悬浮提示标题格式化 */
export function formatCashflowTooltipLabel(key: string): string {
  if (YEAR_ONLY_RE.test(key)) return `${key} 年`
  return key
}

/** 数据点数过多时抽稀 X 轴标签，确保首尾可见且互不重叠 */
export function shouldShowAxisLabel(idx: number, total: number): boolean {
  if (total <= 14) return true
  if (idx === 0 || idx === total - 1) return true
  const step = Math.ceil(total / 12)
  if (idx % step !== 0) return false
  return total - 1 - idx >= step
}
