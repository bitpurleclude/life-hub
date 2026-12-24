import { describe, expect, it } from 'vitest'
import {
  countTotalOptions,
  findOptionMeta,
  flattenMatchingItems,
  splitHighlight,
} from '@/framework/composables/useGroupedSelect'
import type { CategoryOut } from '@/types'
import { buildLedgerCategoryGroups } from '@/utils/ledgerCategoryGroups'

const cat = (name: string, kind: CategoryOut['kind']): CategoryOut => ({
  name,
  kind,
  star: false,
  displayOrder: 0,
  note: '',
})

const SAMPLE_CATEGORIES: CategoryOut[] = [
  cat('餐饮美食', 'expense'),
  cat('零食饮料', 'expense'),
  cat('加油', 'expense'),
  cat('交通出行', 'expense'),
  cat('日用百货/超市', 'expense'),
  cat('AI服务', 'expense'),
  cat('电费', 'expense'),
  cat('医疗', 'expense'),
  cat('体育健身', 'expense'),
  cat('其他支出', 'expense'),
  cat('未归类测试项', 'expense'),
  cat('工资收入', 'income'),
  cat('信用卡还款', 'transfer'),
  cat('全额退款对(净0)', 'transfer'),
]

describe('buildLedgerCategoryGroups & useGroupedSelect', () => {
  it('preserves every category without loss and groups them logically', () => {
    const groups = buildLedgerCategoryGroups(SAMPLE_CATEGORIES)
    expect(countTotalOptions(groups)).toBe(SAMPLE_CATEGORIES.length)

    expect(findOptionMeta(groups, '餐饮美食')?.group.id).toBe('food')
    expect(findOptionMeta(groups, '加油')?.group.id).toBe('transport')
    expect(findOptionMeta(groups, '日用百货/超市')?.group.id).toBe('shopping')
    expect(findOptionMeta(groups, 'AI服务')?.group.id).toBe('digital')
    expect(findOptionMeta(groups, '电费')?.group.id).toBe('home')
    expect(findOptionMeta(groups, '医疗')?.group.id).toBe('health_social')
    expect(findOptionMeta(groups, '其他支出')?.group.id).toBe('other_expense')
    expect(findOptionMeta(groups, '未归类测试项')?.group.id).toBe('other_expense')
    expect(findOptionMeta(groups, '工资收入')?.group.id).toBe('income')
    expect(findOptionMeta(groups, '信用卡还款')?.group.id).toBe('transfer')
    expect(findOptionMeta(groups, '全额退款对(净0)')?.group.id).toBe('offset')
  })

  it('folds low-frequency income, transfer, and offset groups by default', () => {
    const groups = buildLedgerCategoryGroups(SAMPLE_CATEGORIES)
    const byId = Object.fromEntries(groups.map((g) => [g.id, g]))
    expect(byId.food.defaultOpen).toBe(true)
    expect(byId.transport.defaultOpen).toBe(true)
    expect(byId.income.defaultOpen).toBe(false)
    expect(byId.transfer.defaultOpen).toBe(false)
    expect(byId.offset.defaultOpen).toBe(false)
  })

  it('supports Chinese, initials, aliases, and group-label matching', () => {
    const groups = buildLedgerCategoryGroups(SAMPLE_CATEGORIES)
    expect(flattenMatchingItems(groups, 'cy').map((x) => x.item.value)).toContain('餐饮美食')
    expect(flattenMatchingItems(groups, 'openai').map((x) => x.item.value)).toContain('AI服务')
    expect(flattenMatchingItems(groups, '医院').map((x) => x.item.value)).toContain('医疗')
    expect(flattenMatchingItems(groups, '出行').map((x) => x.item.value)).toContain('加油')
    expect(flattenMatchingItems(groups, '不存在XYZ')).toHaveLength(0)
  })

  it('splits highlight segments safely without HTML injection', () => {
    const segs = splitHighlight('餐饮美食', '餐饮')
    expect(segs).toEqual([
      { text: '餐饮', match: true },
      { text: '美食', match: false },
    ])
    expect(splitHighlight('AI服务', 'ai')).toEqual([
      { text: 'AI', match: true },
      { text: '服务', match: false },
    ])
  })
})
