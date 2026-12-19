import type { PanoramaMonthOut, PanoramaYearOut } from '@/types'

export const DOWS = ['一', '二', '三', '四', '五', '六', '日'] as const

const nf2 = new Intl.NumberFormat('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
const nf0 = new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 0 })

export function formatMoney(v: number): string {
  return `¥${nf2.format(Number(v) || 0)}`
}

export function compactMoney(v: number): string {
  return nf0.format(Number(v) || 0)
}

export function pad2(n: number): string {
  return n < 10 ? `0${n}` : String(n)
}

export function clamp(n: number, lo: number, hi: number): number {
  return Math.min(hi, Math.max(lo, n))
}

export function monthKey(y: number, m: number): string {
  return `${y}-${pad2(m)}`
}

export function dateKey(y: number, m: number, d: number): string {
  return `${y}-${pad2(m)}-${pad2(d)}`
}

export function dimOf(y: number, m: number): number {
  return new Date(Date.UTC(y, m, 0)).getUTCDate()
}

export function firstDowOf(y: number, m: number): number {
  return new Date(Date.UTC(y, m - 1, 1)).getUTCDay() // 0 = 周日
}

export interface HeatColor {
  bg: string
  ink: string
  t: number
}

/**
 * 原版连续 HSL 暖色热力映射：淡金黄 → 琥珀橙 → 炽热红棕，按明度自动反白。
 */
export function heat(value: number, max: number, min = 0): HeatColor {
  if (!(value > 0)) return { bg: 'transparent', ink: '#b9ae9b', t: 0 }
  const span = max - min
  const ratio = clamp(span > 0 ? (value - min) / span : 0.72, 0, 1)
  const t = clamp(Math.pow(ratio, 0.85), 0.12, 1)
  const h = 46 - 34 * t
  const s = 78 + 10 * t
  const l = 86 - 44 * t
  return {
    bg: `hsl(${h.toFixed(1)} ${s.toFixed(1)}% ${l.toFixed(1)}%)`,
    ink: l < 66 ? '#fffdf7' : '#5b3a12',
    t,
  }
}

/**
 * 面积编码：用金额占比的平方根计算正方形边长，使方块面积与花销成正比。
 */
export function sizeFor(value: number, max: number, min: number, top: number): number {
  const t = max > 0 ? Math.min(1, Math.sqrt(Math.max(0, value) / max)) : 0
  return Math.round(min + (top - min) * t)
}

export function peakMonth(yObj: PanoramaYearOut): number {
  let best: PanoramaMonthOut | null = null
  for (const mo of yObj.months) {
    if (mo.expenseYuan > 0 && (!best || mo.expenseYuan > best.expenseYuan)) best = mo
  }
  return best ? best.month : 1
}

export function monthMax(yObj: PanoramaYearOut): number {
  let max = 0
  for (const mo of yObj.months) max = Math.max(max, mo.expenseYuan || 0)
  return max
}

export function monthMin(yObj: PanoramaYearOut): number {
  let min = Infinity
  for (const mo of yObj.months) {
    const v = mo.expenseYuan || 0
    if (v > 0) min = Math.min(min, v)
  }
  return min === Infinity ? 0 : min
}

export function activeDays(mo: PanoramaMonthOut): number {
  let n = 0
  for (const day of Object.values(mo.days)) {
    if (day.expenseYuan > 0) n += 1
  }
  return n
}

export function peakDay(mo: PanoramaMonthOut): { day: number; expenseYuan: number; count: number } | null {
  let best: { day: number; expenseYuan: number; count: number } | null = null
  for (const [k, v] of Object.entries(mo.days)) {
    if (!(v.expenseYuan > 0)) continue
    const d = Number.parseInt(k, 10)
    if (!best || v.expenseYuan > best.expenseYuan) {
      best = { day: d, expenseYuan: v.expenseYuan, count: v.txCount }
    }
  }
  return best
}

export interface SparkBar {
  month: number
  height: number
  bg: string
  empty: boolean
}

export function buildSparkBars(yObj: PanoramaYearOut): SparkBar[] {
  const mx = Math.max(1, monthMax(yObj))
  const mn = monthMin(yObj)
  return yObj.months.map((mo) => {
    const v = mo.expenseYuan || 0
    return {
      month: mo.month,
      height: v > 0 ? Math.max(3, Math.round(26 * Math.sqrt(v / mx))) : 2,
      bg: v > 0 ? heat(v, mx, mn).bg : 'rgba(255,255,255,.1)',
      empty: !(v > 0),
    }
  })
}

export type MiniCalCell =
  | { kind: 'blank'; key: string }
  | {
      kind: 'day'
      key: string
      day: number
      date: string
      expenseYuan: number
      incomeYuan: number
      txCount: number
      empty: boolean
      hasActivity: boolean
      size: number
      bg: string
      tipText: string
      selected: boolean
    }

/**
 * 构建固定 6 行（42 格）周一至周日面积日历，切换月份时浮层与弹窗高度不跳动。
 */
export function buildAreaCalendarCells(
  yObj: PanoramaYearOut,
  mo: PanoramaMonthOut,
  opts: { min: number; max: number; empty: number; selectedDay?: number | null },
): MiniCalCell[] {
  const y = yObj.year
  const m = mo.month
  const dim = dimOf(y, m)
  const lead = (firstDowOf(y, m) + 6) % 7 // 周一为首列
  let max = 0
  for (const v of Object.values(mo.days)) {
    max = Math.max(max, v.expenseYuan || 0)
  }

  const cells: MiniCalCell[] = []
  for (let i = 0; i < lead; i++) {
    cells.push({ kind: 'blank', key: `lead-${i}` })
  }

  for (let d = 1; d <= dim; d++) {
    const info = mo.days[String(d)]
    const expense = info?.expenseYuan ?? 0
    const income = info?.incomeYuan ?? 0
    const txCount = info?.txCount ?? 0
    const empty = !(expense > 0)
    const hasActivity = txCount > 0
    const size = empty ? opts.empty : sizeFor(expense, max, opts.min, opts.max)
    const bg = empty ? 'transparent' : heat(expense, max).bg
    const date = dateKey(y, m, d)
    const tipParts: string[] = [date]
    if (!empty) {
      tipParts.push(`${formatMoney(expense)} · ${txCount} 笔`)
      if (income > 0) tipParts.push(`另收 ${formatMoney(income)}`)
      tipParts.push('点击看明细')
    } else if (income > 0) {
      tipParts.push(`无支出 · 收入 ${formatMoney(income)} · 点击看明细`)
    } else {
      tipParts.push('没有支出')
    }
    cells.push({
      kind: 'day',
      key: date,
      day: d,
      date,
      expenseYuan: expense,
      incomeYuan: income,
      txCount,
      empty,
      hasActivity,
      size,
      bg,
      tipText: tipParts.join(' · '),
      selected: hasActivity && opts.selectedDay === d,
    })
  }

  while (cells.length < 42) {
    cells.push({ kind: 'blank', key: `tail-${cells.length}` })
  }
  return cells
}
