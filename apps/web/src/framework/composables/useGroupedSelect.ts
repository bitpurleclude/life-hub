import type { HighlightSegment, SelectGroup, SelectOption, SelectOptionMeta } from '@/framework/types/select'

const STORAGE_PREFIX = 'lifehub:grouped-select:recent:'

/**
 * 常用财务/生活汉字首字母索引（零依赖轻量版，覆盖高频检索场景）。
 */
const CHAR_INITIALS: Record<string, string> = {
  餐: 'c', 饮: 'y', 美: 'm', 食: 's', 零: 'l', 喝: 'h', 奶: 'n', 茶: 'c', 咖: 'k', 啡: 'f',
  生: 's', 鲜: 'x', 果: 'g', 菜: 'c', 肉: 'r', 外: 'w', 卖: 'm', 堂: 't', 聚: 'j', 饭: 'f',
  交: 'j', 通: 't', 出: 'c', 行: 'x', 打: 'd', 车: 'c', 地: 'd', 铁: 't', 公: 'g', 高: 'g',
  加: 'j', 油: 'y', 充: 'c', 电: 'd', 停: 't', 位: 'w', 养: 'y', 爱: 'a', 修: 'x', 洗: 'x',
  保: 'b', 险: 'x', 酒: 'j', 店: 'd', 旅: 'l', 游: 'y', 住: 'z', 宿: 's', 租: 'z', 票: 'p',
  购: 'g', 物: 'w', 网: 'w', 拼: 'p', 多: 'd', 京: 'j', 东: 'd', 淘: 't', 宝: 'b', 抖: 'd',
  音: 'y', 商: 's', 超: 'c', 市: 's', 日: 'r', 用: 'y', 百: 'b', 货: 'h', 服: 'f', 饰: 's',
  鞋: 'x', 包: 'b', 数: 's', 码: 'm', 办: 'b', 运: 'y', 动: 'd', 户: 'h', 快: 'k', 递: 'd',
  流: 'l', 白: 'b', 条: 't', 订: 'd', 阅: 'y', 内: 'n', 容: 'r', 戏: 'x', 学: 'x',
  习: 'x', 印: 'y', 书: 's', 课: 'k', 会: 'h', 员: 'y', 软: 'r', 件: 'j', 务: 'w',
  家: 'j', 庭: 't', 活: 'h', 费: 'f', 房: 'f', 贷: 'd', 管: 'g', 业: 'y', 水: 's', 燃: 'r',
  气: 'q', 讯: 'x', 话: 'h', 宽: 'k', 带: 'd', 缴: 'j', 搬: 'b', 装: 'z', 具: 'j', 居: 'j',
  医: 'y', 疗: 'l', 院: 'y', 药: 'y', 体: 't', 育: 'y', 健: 'j', 身: 's', 泳: 'y', 球: 'q',
  人: 'r', 情: 'q', 往: 'w', 来: 'l', 红: 'h', 礼: 'l', 理: 'l', 发: 'f', 文: 'w', 化: 'h',
  休: 'x', 闲: 'x', 娱: 'y', 乐: 'l', 影: 'y', 其: 'q', 他: 't', 支: 'z', 杂: 'z', 项: 'x',
  工: 'g', 资: 'z', 收: 's', 入: 'r', 社: 's', 补: 'b', 贴: 't', 薪: 'x', 奖: 'j', 金: 'j',
  银: 'y', 利: 'l', 息: 'x', 退: 't', 款: 'k', 部: 'b', 分: 'f', 差: 'c', 价: 'j', 转: 'z',
  信: 'x', 卡: 'k', 还: 'h', 花: 'h', 呗: 'b', 月: 'y', 付: 'f', 划: 'h', 本: 'b', 账: 'z',
  投: 't', 币: 'b', 兑: 'd', 荷: 'h', 全: 'q', 额: 'e', 对: 'd', 净: 'j', 关: 'g', 闭: 'b',
  单: 'd', 冲: 'c', 抵: 'd', 撤: 'c', 销: 'x', 取: 'q', 消: 'x', 微: 'w', 客: 'k',
  厅: 't', 卧: 'w', 室: 's', 厨: 'c', 卫: 'w', 阳: 'y', 台: 't', 沙: 's', 桌: 'z', 椅: 'y',
  膜: 'm', 垫: 'd', 脚: 'j', 桩: 'z', 记: 'j', 录: 'l', 仪: 'y', 泵: 'b',
}

export function extractChineseInitials(text: string): string {
  let out = ''
  for (const ch of text) {
    if (/[a-zA-Z0-9]/.test(ch)) {
      out += ch.toLowerCase()
    } else if (CHAR_INITIALS[ch]) {
      out += CHAR_INITIALS[ch]
    }
  }
  return out
}

export function matchGroupedOption(item: SelectOption, groupLabel: string, query: string): boolean {
  const q = query.trim().toLowerCase()
  if (!q) return true
  const initials = extractChineseInitials(item.label)
  const groupInitials = extractChineseInitials(groupLabel)
  const haystack = `${item.label} ${item.value} ${item.keywords ?? ''} ${groupLabel} ${initials} ${groupInitials}`.toLowerCase()
  return q.split(/\s+/).every((token) => haystack.includes(token))
}

export function flattenMatchingItems(groups: SelectGroup[], query: string): SelectOptionMeta[] {
  const hits: SelectOptionMeta[] = []
  for (const group of groups) {
    for (const item of group.items) {
      if (item.disabled) continue
      if (matchGroupedOption(item, group.label, query)) {
        hits.push({ group, item })
      }
    }
  }
  return hits
}

export function findOptionMeta(groups: SelectGroup[], value: string): SelectOptionMeta | null {
  if (!value) return null
  for (const group of groups) {
    for (const item of group.items) {
      if (item.value === value) return { group, item }
    }
  }
  return null
}

export function countTotalOptions(groups: SelectGroup[]): number {
  return groups.reduce((acc, g) => acc + g.items.length, 0)
}

export function splitHighlight(text: string, query: string): HighlightSegment[] {
  const q = query.trim()
  if (!q) return [{ text, match: false }]
  const lowerText = text.toLowerCase()
  const lowerQuery = q.toLowerCase()
  const idx = lowerText.indexOf(lowerQuery)
  if (idx === -1) return [{ text, match: false }]
  const segments: HighlightSegment[] = []
  if (idx > 0) segments.push({ text: text.slice(0, idx), match: false })
  segments.push({ text: text.slice(idx, idx + q.length), match: true })
  if (idx + q.length < text.length) segments.push({ text: text.slice(idx + q.length), match: false })
  return segments
}

export function readRecentValues(recentKey: string | undefined, limit = 6): string[] {
  if (!recentKey || typeof window === 'undefined' || !window.localStorage) return []
  try {
    const raw = window.localStorage.getItem(`${STORAGE_PREFIX}${recentKey}`)
    if (!raw) return []
    const parsed = JSON.parse(raw)
    if (!Array.isArray(parsed)) return []
    return parsed.filter((v): v is string => typeof v === 'string' && v.trim().length > 0).slice(0, limit)
  } catch {
    return []
  }
}

export function pushRecentValue(recentKey: string | undefined, value: string, limit = 6): string[] {
  const trimmed = value.trim()
  if (!recentKey || !trimmed) return []
  const next = [trimmed, ...readRecentValues(recentKey, limit).filter((v) => v !== trimmed)].slice(0, limit)
  if (typeof window !== 'undefined' && window.localStorage) {
    try {
      window.localStorage.setItem(`${STORAGE_PREFIX}${recentKey}`, JSON.stringify(next))
    } catch {
      // 隐私模式或存储配额满时静默忽略
    }
  }
  return next
}
