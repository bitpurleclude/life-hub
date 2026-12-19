/**
 * 全站统一数值、金额、日期、百分比格式化工具
 */

export interface CurrencyOptions {
  /** 是否显式显示 + / - 号 */
  showSign?: boolean
  /** 保留小数位，默认 2 */
  decimals?: number
  /** 是否带货币符号，默认 true */
  symbol?: boolean
}

export function formatCurrency(amount: number | null | undefined, options: CurrencyOptions = {}): string {
  if (amount === null || amount === undefined || Number.isNaN(amount)) return '—'
  const { showSign = false, decimals = 2, symbol = true } = options
  const abs = Math.abs(amount)
  const formatted = abs.toLocaleString('zh-CN', {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  })
  const prefix = symbol ? '¥' : ''
  if (amount < 0) return `-${prefix}${formatted}`
  if (showSign && amount > 0) return `+${prefix}${formatted}`
  return `${prefix}${formatted}`
}

/** 大额简写（万元），统一两位小数 */
export function formatWan(amountInYuan: number | null | undefined, decimals = 2): string {
  if (amountInYuan === null || amountInYuan === undefined || Number.isNaN(amountInYuan)) return '—'
  const wan = amountInYuan / 10000
  return `${wan.toLocaleString('zh-CN', {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  })} 万`
}

/** 百分比格式化（传入小数，如 0.125 -> 12.5%） */
export function formatPercent(ratio: number | null | undefined, options: { showSign?: boolean; decimals?: number } = {}): string {
  if (ratio === null || ratio === undefined || Number.isNaN(ratio)) return '—'
  const { showSign = false, decimals = 1 } = options
  const pct = ratio * 100
  const abs = Math.abs(pct).toFixed(decimals)
  if (pct < 0) return `-${abs}%`
  if (showSign && pct > 0) return `+${abs}%`
  return `${abs}%`
}

/** 日期格式化：YYYY-MM-DD */
export function formatDate(isoOrDate: string | null | undefined): string {
  if (!isoOrDate) return '—'
  return isoOrDate.slice(0, 10)
}

/** 月份格式化：2026-10 -> 2026 年 10 月 */
export function formatMonthLabel(ym: string): string {
  const [y, m] = ym.split('-')
  if (!y || !m) return ym
  return `${y} 年 ${Number(m)} 月`
}

/** 短月份：2026-10 -> 10月 */
export function formatShortMonth(ym: string): string {
  const parts = ym.split('-')
  if (parts.length < 2) return ym
  return `${Number(parts[1])}月`
}

/** 时间戳格式化：YYYY-MM-DD HH:mm */
export function formatDateTime(iso: string): string {
  if (!iso) return '—'
  return iso.replace('T', ' ').slice(0, 16)
}

/** 距今天数格式化 */
export function formatCountdown(daysLeft: number): string {
  if (daysLeft < 0) return `已逾期 ${Math.abs(daysLeft)} 天`
  if (daysLeft === 0) return '今天截止'
  if (daysLeft === 1) return '明天截止'
  return `剩余 ${daysLeft} 天`
}

/** 获取指定时间对应的本地年份与月份（1~12） */
export function getCurrentYearAndMonth(now: Date = new Date()): { year: number; month: number } {
  return {
    year: now.getFullYear(),
    month: now.getMonth() + 1,
  }
}

/** 获取指定时间对应的本地年月字符串（YYYY-MM） */
export function getCurrentYearMonth(now: Date = new Date()): string {
  const { year, month } = getCurrentYearAndMonth(now)
  return `${year}-${String(month).padStart(2, '0')}`
}
