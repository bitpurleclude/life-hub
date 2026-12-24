export type GroupedSelectLayout = 'dual' | 'accordion' | 'tabs'

export type GroupedSelectTone = 'pine' | 'indigo' | 'amber' | 'rust' | 'slate' | 'default'

export interface SelectOption {
  value: string
  label: string
  /** 额外搜索词：拼音全拼、首字母缩写、别名等 */
  keywords?: string
  /** 可选右侧数量/统计 */
  count?: number
  /** 可选角标（覆盖组角标） */
  badge?: string
  disabled?: boolean
}

export interface SelectGroup {
  id: string
  label: string
  /** 组角标（如“支出”“收入”“划转”） */
  badge?: string
  tone?: GroupedSelectTone
  /** 手风琴布局下是否默认展开 */
  defaultOpen?: boolean
  items: SelectOption[]
}

export interface SelectOptionMeta {
  group: SelectGroup
  item: SelectOption
}

export interface HighlightSegment {
  text: string
  match: boolean
}
