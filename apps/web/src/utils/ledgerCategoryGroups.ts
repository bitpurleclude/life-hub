import type { SelectGroup, SelectOption } from '@/framework/types/select'
import type { CategoryOut } from '@/types'

interface GroupRule {
  id: string
  label: string
  badge: string
  tone: 'pine' | 'indigo' | 'amber' | 'rust' | 'slate'
  defaultOpen: boolean
  patterns: string[]
}

const EXPENSE_GROUP_RULES: GroupRule[] = [
  {
    id: 'food',
    label: '餐饮饮食',
    badge: '支出',
    tone: 'amber',
    defaultOpen: true,
    patterns: ['餐饮', '美食', '饭', '零食', '饮料', '奶茶', '咖啡', '食品', '生鲜', '买菜', '水果', '外卖'],
  },
  {
    id: 'transport',
    label: '出行与爱车',
    badge: '支出',
    tone: 'indigo',
    defaultOpen: true,
    patterns: ['交通', '出行', '打车', '地铁', '公交', '高铁', '机票', '加油', '充电', '停车', '爱车', '养车', '保险', '租车', '酒店', '旅游', '差旅', '过路'],
  },
  {
    id: 'shopping',
    label: '购物消费',
    badge: '支出',
    tone: 'pine',
    defaultOpen: true,
    patterns: ['购物', '网购', '百货', '超市', '日用', '服饰', '鞋包', '电商', '拼多多', '京东', '抖音', '淘宝', '支付宝消费', '快递', '物流', '白条消费', '数码', '办公', '运动户外', '家具', '家电'],
  },
  {
    id: 'digital',
    label: '数字订阅与学习',
    badge: '支出',
    tone: 'indigo',
    defaultOpen: true,
    patterns: ['AI', 'ai', '订阅', '数字', '内容', '游戏', '学习', '打印', '书籍', '课程', '软件', '会员', '商业服务'],
  },
  {
    id: 'home',
    label: '居家与缴费',
    badge: '支出',
    tone: 'slate',
    defaultOpen: false,
    patterns: ['房租', '房贷', '物业', '电费', '水费', '燃气', '通讯', '话费', '宽带', '缴费', '家庭生活', '搬家', '货运', '家居', '装修'],
  },
  {
    id: 'health_social',
    label: '健康运动与人情',
    badge: '支出',
    tone: 'rust',
    defaultOpen: false,
    patterns: ['医疗', '医院', '药', '体检', '体育', '健身', '游泳', '球', '人情', '红包', '礼物', '理发', '美发', '美容', '文化', '休闲', '娱乐', '电影', '宠物'],
  },
]

const OFFSET_PATTERNS = ['退款', '净0', '净 0', '冲抵', '关闭订单', '撤销', '退货']

const EXTRA_KEYWORDS: Array<{ match: string; keywords: string }> = [
  { match: '餐饮', keywords: 'chifan waimai jucan canting shitang 吃饭 外卖 聚餐 食堂' },
  { match: '零食', keywords: 'naicha kafei yinpin bianli 奶茶 咖啡 饮品 便利店' },
  { match: '生鲜', keywords: 'maicai shuiguo niunai 买菜 水果 牛奶' },
  { match: '交通', keywords: 'dache ditie gaotie zuche 打车 地铁 高铁 租车' },
  { match: '加油', keywords: 'youfei chongdian 油费 充电' },
  { match: '医疗', keywords: 'yiyuan guahao yaodian tijian 医院 挂号 药店 体检' },
  { match: '体育', keywords: 'jianshen youyong yumaoqiu 健身 游泳 羽毛球' },
  { match: 'AI', keywords: 'openai claude gemini cloud model 模型 订阅' },
  { match: '游戏', keywords: 'steam chongzhi 充值 买断' },
  { match: '人情', keywords: 'hongbao liwu suili 红包 礼物 随礼' },
  { match: '还款', keywords: 'huankuan 信用卡 花呗 白条 月付' },
  { match: '退款', keywords: 'tuikuan tuihuo 退货 撤销' },
]

function buildKeywords(name: string): string {
  const parts: string[] = []
  for (const rule of EXTRA_KEYWORDS) {
    if (name.includes(rule.match)) parts.push(rule.keywords)
  }
  return parts.join(' ')
}

function classifyExpenseGroupId(name: string): string {
  // “其他支出”固定放进兜底组，避免误命中其他规则
  if (name === '其他支出') return 'other_expense'
  // “白条还款 / 月付还款”语义更接近信用付还款或购物账单，保持与后端 kind 一致归入购物消费兜底或还款
  if (name.includes('还款')) return 'shopping'
  for (const rule of EXPENSE_GROUP_RULES) {
    if (rule.patterns.some((p) => name.includes(p))) return rule.id
  }
  return 'other_expense'
}

/**
 * 将平铺的收支类目列表按业务大类自动收纳为 GroupedSelect 可用的 SelectGroup[]。
 * 零侵入后端表结构，所有输入类目 100% 保留不丢失；低频的收入/划转/冲抵默认折叠降噪。
 */
export function buildLedgerCategoryGroups(categories: CategoryOut[]): SelectGroup[] {
  const buckets = new Map<string, SelectOption[]>()
  const push = (groupId: string, opt: SelectOption) => {
    const arr = buckets.get(groupId)
    if (arr) arr.push(opt)
    else buckets.set(groupId, [opt])
  }

  for (const cat of categories) {
    const name = cat.name
    const rawCount = (cat as { count?: number }).count
    const opt: SelectOption = {
      value: name,
      label: name,
      keywords: buildKeywords(name) || undefined,
      count: typeof rawCount === 'number' ? rawCount : undefined,
    }
    if (cat.kind === 'income') {
      push('income', opt)
    } else if (cat.kind === 'transfer') {
      if (OFFSET_PATTERNS.some((p) => name.includes(p))) {
        push('offset', opt)
      } else {
        push('transfer', opt)
      }
    } else {
      push(classifyExpenseGroupId(name), opt)
    }
  }

  const orderedDefs: Array<{
    id: string
    label: string
    badge: string
    tone: 'pine' | 'indigo' | 'amber' | 'rust' | 'slate'
    defaultOpen: boolean
  }> = [
    ...EXPENSE_GROUP_RULES.map(({ id, label, badge, tone, defaultOpen }) => ({
      id,
      label,
      badge,
      tone,
      defaultOpen,
    })),
    { id: 'other_expense', label: '其他支出', badge: '支出', tone: 'slate', defaultOpen: false },
    { id: 'income', label: '收入与补贴', badge: '收入', tone: 'pine', defaultOpen: false },
    { id: 'transfer', label: '还款与划转', badge: '划转', tone: 'slate', defaultOpen: false },
    { id: 'offset', label: '退款与净 0 冲抵', badge: '冲抵', tone: 'slate', defaultOpen: false },
  ]

  const groups: SelectGroup[] = []
  for (const def of orderedDefs) {
    const items = buckets.get(def.id)
    if (!items || items.length === 0) continue
    groups.push({
      id: def.id,
      label: def.label,
      badge: def.badge,
      tone: def.tone,
      defaultOpen: def.defaultOpen,
      items,
    })
  }
  return groups
}
