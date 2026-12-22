export type PaginationItem = number | 'ellipsis'

/**
 * 生成带省略号的页码序列，始终保留首页与末页。
 * 总页数 <= 7 时完整展开；更多页数时保持固定长度（7 项）以防翻页按钮左右跳动。
 */
export function buildPaginationItems(currentPage: number, totalPages: number): PaginationItem[] {
  const safeTotal = Math.max(1, Math.floor(totalPages))
  const safeCurrent = Math.min(safeTotal, Math.max(1, Math.floor(currentPage)))

  if (safeTotal <= 7) {
    return Array.from({ length: safeTotal }, (_, i) => i + 1)
  }

  if (safeCurrent <= 4) {
    return [1, 2, 3, 4, 5, 'ellipsis', safeTotal]
  }

  if (safeCurrent >= safeTotal - 3) {
    return [1, 'ellipsis', safeTotal - 4, safeTotal - 3, safeTotal - 2, safeTotal - 1, safeTotal]
  }

  return [1, 'ellipsis', safeCurrent - 1, safeCurrent, safeCurrent + 1, 'ellipsis', safeTotal]
}

/**
 * 计算当前页展示的起止序号（1-based），无数据时返回 { start: 0, end: 0 }。
 */
export function getPageRange(page: number, pageSize: number, total: number): { start: number; end: number } {
  const safeTotal = Math.max(0, Math.floor(total))
  const safeSize = Math.max(1, Math.floor(pageSize))
  if (safeTotal === 0) {
    return { start: 0, end: 0 }
  }
  const maxPage = Math.max(1, Math.ceil(safeTotal / safeSize))
  const safePage = Math.min(maxPage, Math.max(1, Math.floor(page)))
  const start = (safePage - 1) * safeSize + 1
  const end = Math.min(safeTotal, safePage * safeSize)
  return { start, end }
}
