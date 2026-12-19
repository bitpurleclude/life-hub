<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import {
  ExternalLink,
  Layers,
  LayoutGrid,
  Lightbulb,
  Pencil,
  Plus,
  Search,
  Tag,
  Trash2,
  X,
} from 'lucide-vue-next'
import SurfaceCard from '@/components/ui/SurfaceCard.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import { formatCurrency, formatWan } from '@/utils/format'
import type {
  RenovationGroupBudgetOut,
  RenovationProfileOut,
  RenovationSummaryOut,
  RenovationWishlistOut,
} from '@/types'

export interface RenovationWishlistPayload {
  name: string
  category: RenovationWishlistOut['category']
  room: RenovationWishlistOut['room']
  priority: RenovationWishlistOut['priority']
  brandModel: string
  specSize: string
  budgetYuan: number
  actualYuan: number | null
  status: RenovationWishlistOut['status']
  fundingSource: RenovationWishlistOut['fundingSource']
  buyingTips: string
  referenceUrl: string
}

const props = withDefaults(
  defineProps<{
    items: RenovationWishlistOut[]
    summary: RenovationSummaryOut
    activeTier: RenovationProfileOut['activeTier']
    busy?: boolean
  }>(),
  {
    busy: false,
  },
)

const emit = defineEmits<{
  create: [payload: RenovationWishlistPayload]
  update: [id: string, payload: RenovationWishlistPayload]
  delete: [id: string]
}>()

const ROOM_OPTIONS: { key: RenovationWishlistOut['room']; label: string }[] = [
  { key: 'living', label: '客餐厅' },
  { key: 'kitchen', label: '厨房' },
  { key: 'bathroom', label: '卫生间' },
  { key: 'master_bed', label: '主卧' },
  { key: 'second_bed', label: '次卧/书房' },
  { key: 'balcony', label: '阳台' },
  { key: 'entry', label: '玄关' },
  { key: 'whole', label: '全屋通用' },
]

const CATEGORY_OPTIONS: { key: RenovationWishlistOut['category']; label: string }[] = [
  { key: 'hard_fit', label: '基础硬装' },
  { key: 'material', label: '主材与定制' },
  { key: 'appliance', label: '大家电' },
  { key: 'furniture', label: '家具' },
  { key: 'soft_decor', label: '软装与小件' },
  { key: 'other', label: '设计/杂费/备用' },
]

const PRIORITY_OPTIONS: {
  key: RenovationWishlistOut['priority']
  label: string
  shortLabel: string
  tone: 'pine' | 'amber' | 'slate'
}[] = [
  { key: 'minimal', label: '极简必做必买', shortLabel: '极简必买', tone: 'pine' },
  { key: 'standard', label: '简装完善', shortLabel: '简装完善', tone: 'amber' },
  { key: 'optional', label: '入住后补', shortLabel: '入住后补', tone: 'slate' },
]

const STATUS_OPTIONS: {
  key: RenovationWishlistOut['status']
  label: string
  tone: 'slate' | 'amber' | 'indigo' | 'pine'
}[] = [
  { key: 'planning', label: '规划中', tone: 'slate' },
  { key: 'comparing', label: '比价中', tone: 'amber' },
  { key: 'ordered', label: '已下单', tone: 'indigo' },
  { key: 'delivered', label: '已到货', tone: 'indigo' },
  { key: 'accepted', label: '已验收', tone: 'pine' },
]

const FUNDING_OPTIONS: {
  key: RenovationWishlistOut['fundingSource']
  label: string
  tone: 'slate' | 'indigo' | 'amber'
}[] = [
  { key: 'self', label: '自筹', tone: 'slate' },
  { key: 'family', label: '家人支持', tone: 'indigo' },
  { key: 'shared', label: '共同分摊', tone: 'amber' },
]

const BAR_PALETTE = [
  'bg-pine',
  'bg-indigo',
  'bg-amber',
  'bg-rust',
  'bg-chart-5',
  'bg-chart-6',
  'bg-slate',
  'bg-pine/70',
]

const roomLabelMap = Object.fromEntries(ROOM_OPTIONS.map((o) => [o.key, o.label])) as Record<
  RenovationWishlistOut['room'],
  string
>
const categoryLabelMap = Object.fromEntries(CATEGORY_OPTIONS.map((o) => [o.key, o.label])) as Record<
  RenovationWishlistOut['category'],
  string
>

const groupBy = ref<'room' | 'category'>('room')
const activePriority = ref<'all' | RenovationWishlistOut['priority']>('all')
const activeGroupKey = ref<string>('all')
const searchQuery = ref('')

function setGroupBy(mode: 'room' | 'category') {
  if (groupBy.value === mode) return
  groupBy.value = mode
  activeGroupKey.value = 'all'
}

function toggleGroupFilter(key: string) {
  activeGroupKey.value = activeGroupKey.value === key ? 'all' : key
}

function isIncludedInActiveTier(priority: RenovationWishlistOut['priority']): boolean {
  if (props.activeTier === 'full') return true
  if (props.activeTier === 'standard') return priority === 'minimal' || priority === 'standard'
  return priority === 'minimal'
}

const activeTierHint = computed(() => {
  if (props.activeTier === 'minimal') return '当前档位「极简入住」仅计入「极简必做必买」条目'
  if (props.activeTier === 'standard') return '当前档位「正常简装」计入「极简必做必买 + 简装完善」条目'
  return '当前档位「全量愿景」计入全部优先级条目'
})

const groupBudgetList = computed<RenovationGroupBudgetOut[]>(() =>
  groupBy.value === 'room' ? props.summary.byRoom : props.summary.byCategory,
)

const groupBudgetTotal = computed(() =>
  groupBudgetList.value.reduce((acc, g) => acc + g.budgetYuan, 0),
)

const priorityCounts = computed(() => {
  const counts: Record<string, number> = { minimal: 0, standard: 0, optional: 0 }
  for (const it of props.items) {
    counts[it.priority] = (counts[it.priority] ?? 0) + 1
  }
  return counts
})

const filteredItems = computed(() => {
  const q = searchQuery.value.trim().toLowerCase()
  const prioRank: Record<RenovationWishlistOut['priority'], number> = {
    minimal: 0,
    standard: 1,
    optional: 2,
  }
  return props.items
    .filter((it) => {
      if (activePriority.value !== 'all' && it.priority !== activePriority.value) return false
      if (activeGroupKey.value !== 'all') {
        const key = groupBy.value === 'room' ? it.room : it.category
        if (key !== activeGroupKey.value) return false
      }
      if (!q) return true
      const hay = [
        it.name,
        it.brandModel,
        it.specSize,
        it.buyingTips,
        roomLabelMap[it.room] ?? it.room,
        categoryLabelMap[it.category] ?? it.category,
      ]
        .join(' ')
        .toLowerCase()
      return hay.includes(q)
    })
    .sort((a, b) => {
      if (prioRank[a.priority] !== prioRank[b.priority]) {
        return prioRank[a.priority] - prioRank[b.priority]
      }
      return b.budgetYuan - a.budgetYuan
    })
})

const groupedSections = computed(() => {
  const order =
    groupBy.value === 'room'
      ? ROOM_OPTIONS.map((o) => ({ key: o.key as string, label: o.label }))
      : CATEGORY_OPTIONS.map((o) => ({ key: o.key as string, label: o.label }))

  const map = new Map<string, RenovationWishlistOut[]>()
  for (const it of filteredItems.value) {
    const key = groupBy.value === 'room' ? it.room : it.category
    const arr = map.get(key)
    if (arr) arr.push(it)
    else map.set(key, [it])
  }

  const sections: {
    key: string
    label: string
    items: RenovationWishlistOut[]
    subtotalYuan: number
    activeIncludedYuan: number
  }[] = []

  for (const def of order) {
    const list = map.get(def.key)
    if (!list || list.length === 0) continue
    sections.push({
      key: def.key,
      label: def.label,
      items: list,
      subtotalYuan: list.reduce((sum, i) => sum + i.budgetYuan, 0),
      activeIncludedYuan: list
        .filter((i) => isIncludedInActiveTier(i.priority))
        .reduce((sum, i) => sum + i.budgetYuan, 0),
    })
  }
  return sections
})

function priorityMeta(p: RenovationWishlistOut['priority']) {
  return PRIORITY_OPTIONS.find((o) => o.key === p) ?? PRIORITY_OPTIONS[1]
}

function statusMeta(s: RenovationWishlistOut['status']) {
  return STATUS_OPTIONS.find((o) => o.key === s) ?? STATUS_OPTIONS[0]
}

function fundingMeta(f: RenovationWishlistOut['fundingSource']) {
  return FUNDING_OPTIONS.find((o) => o.key === f) ?? FUNDING_OPTIONS[0]
}

function isSafeHttpUrl(url: string): boolean {
  if (!url) return false
  try {
    const parsed = new URL(url.trim())
    return parsed.protocol === 'http:' || parsed.protocol === 'https:'
  } catch {
    return false
  }
}

// ==================== 新增 / 编辑弹窗 ====================
const modalOpen = ref(false)
const editingId = ref<string | null>(null)
const formError = ref('')

const form = reactive<{
  name: string
  category: RenovationWishlistOut['category']
  room: RenovationWishlistOut['room']
  priority: RenovationWishlistOut['priority']
  brandModel: string
  specSize: string
  budgetYuan: number
  actualYuanText: string
  status: RenovationWishlistOut['status']
  fundingSource: RenovationWishlistOut['fundingSource']
  buyingTips: string
  referenceUrl: string
}>({
  name: '',
  category: 'furniture',
  room: 'living',
  priority: 'standard',
  brandModel: '',
  specSize: '',
  budgetYuan: 0,
  actualYuanText: '',
  status: 'planning',
  fundingSource: 'self',
  buyingTips: '',
  referenceUrl: '',
})

function openCreate(presetGroupKey?: string) {
  editingId.value = null
  formError.value = ''
  form.name = ''
  form.category =
    groupBy.value === 'category' && presetGroupKey
      ? (presetGroupKey as RenovationWishlistOut['category'])
      : 'furniture'
  form.room =
    groupBy.value === 'room' && presetGroupKey
      ? (presetGroupKey as RenovationWishlistOut['room'])
      : 'living'
  form.priority = activePriority.value !== 'all' ? activePriority.value : 'standard'
  form.brandModel = ''
  form.specSize = ''
  form.budgetYuan = 0
  form.actualYuanText = ''
  form.status = 'planning'
  form.fundingSource = 'self'
  form.buyingTips = ''
  form.referenceUrl = ''
  modalOpen.value = true
}

function openEdit(item: RenovationWishlistOut) {
  editingId.value = item.id
  formError.value = ''
  form.name = item.name
  form.category = item.category
  form.room = item.room
  form.priority = item.priority
  form.brandModel = item.brandModel || ''
  form.specSize = item.specSize || ''
  form.budgetYuan = Number(item.budgetYuan || 0)
  form.actualYuanText =
    item.actualYuan !== null && item.actualYuan !== undefined ? String(item.actualYuan) : ''
  form.status = item.status
  form.fundingSource = item.fundingSource
  form.buyingTips = item.buyingTips || ''
  form.referenceUrl = item.referenceUrl || ''
  modalOpen.value = true
}

function closeModal() {
  modalOpen.value = false
  formError.value = ''
}

function submitForm() {
  const name = form.name.trim()
  if (!name) {
    formError.value = '请填写项目 / 家具家电名称'
    return
  }
  const budgetYuan = Number(form.budgetYuan)
  if (Number.isNaN(budgetYuan) || budgetYuan < 0) {
    formError.value = '预估预算需为非负数字'
    return
  }
  let actualYuan: number | null = null
  if (form.actualYuanText.trim() !== '') {
    const parsed = Number(form.actualYuanText.trim())
    if (Number.isNaN(parsed) || parsed < 0) {
      formError.value = '实际成交价需为非负数字（或留空）'
      return
    }
    actualYuan = parsed
  }

  const payload: RenovationWishlistPayload = {
    name,
    category: form.category,
    room: form.room,
    priority: form.priority,
    brandModel: form.brandModel.trim(),
    specSize: form.specSize.trim(),
    budgetYuan,
    actualYuan,
    status: form.status,
    fundingSource: form.fundingSource,
    buyingTips: form.buyingTips.trim(),
    referenceUrl: form.referenceUrl.trim(),
  }

  if (editingId.value) {
    emit('update', editingId.value, payload)
  } else {
    emit('create', payload)
  }
  modalOpen.value = false
}

function handleDelete(item: RenovationWishlistOut) {
  if (!window.confirm(`确定从意向清单中删除「${item.name}」吗？`)) return
  emit('delete', item.id)
}
</script>

<template>
  <div class="space-y-4">
    <!-- 顶部预算分布可视化 + 筛选工具栏 -->
    <SurfaceCard>
      <div class="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 class="text-base font-semibold text-ink">意向硬装、家具与家电清单</h2>
          <p class="text-xs text-ink-secondary mt-0.5">
            {{ activeTierHint }}
            <span class="num text-ink-muted ml-1">（共 {{ items.length }} 项）</span>
          </p>
        </div>

        <div class="flex flex-wrap items-center gap-2 shrink-0">
          <!-- 分组模式切换 -->
          <div class="inline-flex rounded-lg border border-border bg-canvas/70 p-0.5 text-xs">
            <button
              type="button"
              class="inline-flex items-center gap-1 rounded-md px-2.5 py-1 transition-colors cursor-pointer"
              :class="
                groupBy === 'room'
                  ? 'bg-surface text-ink font-medium shadow-2xs'
                  : 'text-ink-secondary hover:text-ink'
              "
              @click="setGroupBy('room')"
            >
              <LayoutGrid class="h-3.5 w-3.5" />
              <span>按空间</span>
            </button>
            <button
              type="button"
              class="inline-flex items-center gap-1 rounded-md px-2.5 py-1 transition-colors cursor-pointer"
              :class="
                groupBy === 'category'
                  ? 'bg-surface text-ink font-medium shadow-2xs'
                  : 'text-ink-secondary hover:text-ink'
              "
              @click="setGroupBy('category')"
            >
              <Layers class="h-3.5 w-3.5" />
              <span>按大类</span>
            </button>
          </div>

          <button
            type="button"
            :disabled="busy"
            class="inline-flex items-center justify-center gap-1.5 rounded-lg bg-pine text-surface px-3.5 py-1.5 text-xs font-medium hover:bg-pine/90 disabled:opacity-50 transition-colors cursor-pointer"
            @click="openCreate(activeGroupKey !== 'all' ? activeGroupKey : undefined)"
          >
            <Plus class="h-3.5 w-3.5" />
            <span>新增意向项</span>
          </button>
        </div>
      </div>

      <!-- 预算构成分布条（当前档位口径） -->
      <div v-if="groupBudgetList.length > 0 && groupBudgetTotal > 0" class="mt-4 space-y-2.5">
        <div class="flex items-center justify-between text-[11px] text-ink-muted">
          <span>
            当前档位{{ groupBy === 'room' ? '各空间' : '各大类' }}预算占比（点击卡片快速筛选）
          </span>
          <span class="num font-medium text-ink-secondary">
            不含备用金小计：{{ formatWan(groupBudgetTotal) }}
          </span>
        </div>

        <!-- 堆叠比例条 -->
        <div class="h-2.5 w-full rounded-full bg-surface-muted overflow-hidden flex gap-0.5">
          <button
            v-for="(g, idx) in groupBudgetList"
            :key="g.key"
            type="button"
            class="h-full transition-opacity cursor-pointer"
            :class="[
              BAR_PALETTE[idx % BAR_PALETTE.length],
              activeGroupKey !== 'all' && activeGroupKey !== g.key ? 'opacity-30' : 'opacity-90 hover:opacity-100',
            ]"
            :style="{ width: `${Math.max(2, (g.budgetYuan / groupBudgetTotal) * 100)}%` }"
            :title="`${g.label}：${formatCurrency(g.budgetYuan, { decimals: 0 })}（${Math.round((g.budgetYuan / groupBudgetTotal) * 100)}%）`"
            @click="toggleGroupFilter(g.key)"
          />
        </div>

        <!-- 紧凑分布卡片 -->
        <div class="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2">
          <button
            v-for="(g, idx) in groupBudgetList"
            :key="g.key"
            type="button"
            class="rounded-lg border px-2.5 py-2 text-left transition-colors cursor-pointer"
            :class="
              activeGroupKey === g.key
                ? 'border-pine bg-pine-soft/70'
                : 'border-border/80 bg-canvas/50 hover:border-border-strong hover:bg-surface-hover'
            "
            @click="toggleGroupFilter(g.key)"
          >
            <div class="flex items-center justify-between gap-1">
              <span class="inline-flex items-center gap-1.5 text-xs font-medium text-ink truncate">
                <span class="h-2 w-2 rounded-full shrink-0" :class="BAR_PALETTE[idx % BAR_PALETTE.length]" />
                <span class="truncate">{{ g.label }}</span>
              </span>
              <span class="num text-[10.5px] text-ink-muted shrink-0">{{ g.count }}项</span>
            </div>
            <div class="mt-1 flex items-baseline justify-between gap-1">
              <span class="num text-xs font-semibold text-ink">
                {{ g.budgetYuan >= 10000 ? formatWan(g.budgetYuan, 2) : formatCurrency(g.budgetYuan, { decimals: 0 }) }}
              </span>
              <span class="num text-[10.5px] text-ink-muted">
                {{ Math.round((g.budgetYuan / groupBudgetTotal) * 100) }}%
              </span>
            </div>
          </button>
        </div>
      </div>

      <!-- 优先级筛选 + 搜索 -->
      <div class="mt-4 pt-3.5 border-t border-border/70 flex flex-col gap-2.5 lg:flex-row lg:items-center lg:justify-between">
        <div class="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            class="rounded-full px-3 py-1 text-xs border transition-colors cursor-pointer"
            :class="
              activePriority === 'all'
                ? 'border-pine bg-pine-soft text-pine font-medium'
                : 'border-border bg-surface text-ink-secondary hover:text-ink'
            "
            @click="activePriority = 'all'"
          >
            全部优先级 <span class="num opacity-75">({{ items.length }})</span>
          </button>
          <button
            v-for="opt in PRIORITY_OPTIONS"
            :key="opt.key"
            type="button"
            class="rounded-full px-3 py-1 text-xs border transition-colors cursor-pointer"
            :class="
              activePriority === opt.key
                ? 'border-pine bg-pine-soft text-pine font-medium'
                : 'border-border bg-surface text-ink-secondary hover:text-ink'
            "
            @click="activePriority = opt.key"
          >
            {{ opt.label }} <span class="num opacity-75">({{ priorityCounts[opt.key] ?? 0 }})</span>
          </button>

          <button
            v-if="activeGroupKey !== 'all'"
            type="button"
            class="inline-flex items-center gap-1 rounded-full border border-amber/40 bg-amber-soft px-2.5 py-1 text-xs font-medium text-amber cursor-pointer"
            @click="activeGroupKey = 'all'"
          >
            <span>
              仅看：{{
                groupBy === 'room'
                  ? roomLabelMap[activeGroupKey as RenovationWishlistOut['room']]
                  : categoryLabelMap[activeGroupKey as RenovationWishlistOut['category']]
              }}
            </span>
            <X class="h-3 w-3" />
          </button>
        </div>

        <div class="relative w-full lg:w-72">
          <Search class="h-3.5 w-3.5 text-ink-muted absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
          <input
            v-model="searchQuery"
            type="text"
            placeholder="搜索名称、意向品牌型号、尺寸或选购建议…"
            class="w-full rounded-lg border border-border bg-canvas/60 pl-8 pr-3 py-1.5 text-xs text-ink placeholder:text-ink-muted focus:outline-none focus:border-pine"
          />
        </div>
      </div>
    </SurfaceCard>

    <!-- 分组清单展示 -->
    <div
      v-if="groupedSections.length === 0"
      class="rounded-xl border border-dashed border-border bg-surface/60 p-8 text-center"
    >
      <p class="text-sm text-ink-secondary">当前筛选条件下没有匹配的意向清单条目</p>
      <button
        type="button"
        class="mt-2 text-xs text-pine hover:underline cursor-pointer"
        @click="activePriority = 'all'; activeGroupKey = 'all'; searchQuery = ''"
      >
        重置筛选条件
      </button>
    </div>

    <div v-else class="space-y-4">
      <SurfaceCard v-for="section in groupedSections" :key="section.key" :padded="false">
        <!-- 分组头 -->
        <div class="px-4 sm:px-5 py-3 border-b border-border/70 bg-canvas/55 flex flex-wrap items-center justify-between gap-2">
          <div class="flex items-center gap-2">
            <h3 class="text-sm font-semibold text-ink">{{ section.label }}</h3>
            <span class="rounded-full bg-surface-muted px-2 py-0.5 text-[11px] text-ink-secondary num">
              {{ section.items.length }} 项
            </span>
          </div>
          <div class="flex items-center gap-3 text-xs">
            <span class="text-ink-secondary">
              本组预估：
              <strong class="num text-ink">{{ formatCurrency(section.subtotalYuan, { decimals: 0 }) }}</strong>
            </span>
            <button
              type="button"
              :disabled="busy"
              class="inline-flex items-center gap-1 text-pine hover:underline cursor-pointer"
              @click="openCreate(section.key)"
            >
              <Plus class="h-3.5 w-3.5" />
              <span>加一项</span>
            </button>
          </div>
        </div>

        <!-- 条目列表 -->
        <div class="divide-y divide-border/60">
          <article
            v-for="item in section.items"
            :key="item.id"
            class="px-4 sm:px-5 py-3.5 transition-colors hover:bg-surface-hover/60"
            :class="isIncludedInActiveTier(item.priority) ? '' : 'opacity-70 bg-canvas/25'"
          >
            <div class="flex flex-col gap-2.5 sm:flex-row sm:items-start sm:justify-between">
              <!-- 左侧信息主体 -->
              <div class="min-w-0 flex-1 space-y-1.5">
                <div class="flex flex-wrap items-center gap-1.5">
                  <h4 class="text-sm font-semibold text-ink">{{ item.name }}</h4>
                  <StatusBadge :tone="priorityMeta(item.priority).tone" dot>
                    {{ priorityMeta(item.priority).shortLabel }}
                  </StatusBadge>
                  <StatusBadge tone="slate">
                    {{ groupBy === 'room' ? categoryLabelMap[item.category] : roomLabelMap[item.room] }}
                  </StatusBadge>
                  <StatusBadge
                    v-if="item.fundingSource !== 'self'"
                    :tone="fundingMeta(item.fundingSource).tone"
                  >
                    {{ fundingMeta(item.fundingSource).label }}
                  </StatusBadge>
                  <StatusBadge
                    v-if="item.status !== 'planning'"
                    :tone="statusMeta(item.status).tone"
                  >
                    {{ statusMeta(item.status).label }}
                  </StatusBadge>
                  <span
                    v-if="!isIncludedInActiveTier(item.priority)"
                    class="rounded border border-dashed border-border-strong px-1.5 py-0.5 text-[10.5px] text-ink-muted"
                  >
                    当前档位未计入
                  </span>
                </div>

                <!-- 品牌型号 + 尺寸规格 -->
                <div
                  v-if="item.brandModel || item.specSize"
                  class="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-ink-secondary"
                >
                  <span v-if="item.brandModel" class="inline-flex items-center gap-1">
                    <Tag class="h-3 w-3 text-ink-muted shrink-0" />
                    <span>意向品牌/型号：</span>
                    <span class="text-ink font-medium">{{ item.brandModel }}</span>
                  </span>
                  <span v-if="item.specSize" class="text-ink-secondary">
                    规格/尺寸：<span class="text-ink">{{ item.specSize }}</span>
                  </span>
                </div>

                <!-- 选购建议 / 避坑要点 -->
                <div
                  v-if="item.buyingTips"
                  class="rounded-lg bg-canvas/75 border border-border/65 px-3 py-1.5 text-xs text-ink-secondary leading-relaxed flex items-start gap-1.5"
                >
                  <Lightbulb class="h-3.5 w-3.5 text-amber shrink-0 mt-0.5" />
                  <span>{{ item.buyingTips }}</span>
                </div>

                <!-- 参考链接 -->
                <div v-if="isSafeHttpUrl(item.referenceUrl)">
                  <a
                    :href="item.referenceUrl.trim()"
                    target="_blank"
                    rel="noopener noreferrer"
                    class="inline-flex items-center gap-1 text-xs font-medium text-pine hover:underline"
                  >
                    <ExternalLink class="h-3 w-3" />
                    <span>查看参考商品 / 帖子</span>
                  </a>
                </div>
              </div>

              <!-- 右侧预算与操作 -->
              <div class="flex items-center justify-between sm:flex-col sm:items-end gap-2 shrink-0 sm:pl-4">
                <div class="text-left sm:text-right">
                  <div class="num text-base font-semibold text-ink">
                    {{ formatCurrency(item.budgetYuan, { decimals: 0 }) }}
                  </div>
                  <div
                    v-if="item.actualYuan !== null && item.actualYuan !== undefined"
                    class="num text-[11px] text-pine"
                  >
                    实付 {{ formatCurrency(item.actualYuan, { decimals: 0 }) }}
                  </div>
                  <div v-else class="text-[11px] text-ink-muted">预估预算</div>
                </div>

                <div class="flex items-center gap-1">
                  <button
                    type="button"
                    class="h-7 w-7 rounded-md flex items-center justify-center text-ink-muted hover:text-ink hover:bg-surface-muted transition-colors cursor-pointer"
                    title="编辑"
                    @click="openEdit(item)"
                  >
                    <Pencil class="h-3.5 w-3.5" />
                  </button>
                  <button
                    type="button"
                    class="h-7 w-7 rounded-md flex items-center justify-center text-ink-muted hover:text-rust hover:bg-rust-soft transition-colors cursor-pointer"
                    title="删除"
                    @click="handleDelete(item)"
                  >
                    <Trash2 class="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            </div>
          </article>
        </div>
      </SurfaceCard>
    </div>

    <!-- 新增 / 编辑弹窗 -->
    <Teleport to="body">
      <div v-if="modalOpen" class="fixed inset-0 z-50 flex items-center justify-center p-4">
        <div class="fixed inset-0 bg-ink/35 backdrop-blur-[1px]" @click="closeModal" />
        <div class="relative z-10 w-full max-w-xl rounded-2xl border border-border bg-surface shadow-xl overflow-hidden">
          <div class="px-5 py-4 border-b border-border flex items-center justify-between">
            <h3 class="text-base font-semibold text-ink">
              {{ editingId ? '编辑意向清单项' : '新增意向家具 / 硬装项' }}
            </h3>
            <button
              type="button"
              class="h-8 w-8 rounded-lg flex items-center justify-center text-ink-muted hover:bg-surface-muted cursor-pointer"
              @click="closeModal"
            >
              <X class="h-4 w-4" />
            </button>
          </div>

          <form class="p-5 space-y-3.5 max-h-[78vh] overflow-y-auto" @submit.prevent="submitForm">
            <div v-if="formError" class="rounded-lg bg-rust-soft px-3 py-2 text-xs text-rust">
              {{ formError }}
            </div>

            <label class="block text-xs">
              <span class="font-medium text-ink-secondary">项目 / 家具家电名称 *</span>
              <input
                v-model="form.name"
                type="text"
                placeholder="例如：零嵌双系统十字门冰箱、全屋定制柜体、客厅直排沙发"
                class="mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
              />
            </label>

            <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <label class="block text-xs">
                <span class="font-medium text-ink-secondary">所属空间</span>
                <select
                  v-model="form.room"
                  class="mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
                >
                  <option v-for="r in ROOM_OPTIONS" :key="r.key" :value="r.key">{{ r.label }}</option>
                </select>
              </label>

              <label class="block text-xs">
                <span class="font-medium text-ink-secondary">所属大类</span>
                <select
                  v-model="form.category"
                  class="mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
                >
                  <option v-for="c in CATEGORY_OPTIONS" :key="c.key" :value="c.key">{{ c.label }}</option>
                </select>
              </label>

              <label class="block text-xs">
                <span class="font-medium text-ink-secondary">档位优先级</span>
                <select
                  v-model="form.priority"
                  class="mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
                >
                  <option v-for="p in PRIORITY_OPTIONS" :key="p.key" :value="p.key">{{ p.label }}</option>
                </select>
              </label>
            </div>

            <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <label class="block text-xs">
                <span class="font-medium text-ink-secondary">预估预算（元）*</span>
                <input
                  v-model.number="form.budgetYuan"
                  type="number"
                  min="0"
                  step="100"
                  class="mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink num focus:outline-none focus:border-pine"
                />
              </label>

              <label class="block text-xs">
                <span class="font-medium text-ink-secondary">出资来源</span>
                <select
                  v-model="form.fundingSource"
                  class="mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
                >
                  <option v-for="f in FUNDING_OPTIONS" :key="f.key" :value="f.key">{{ f.label }}</option>
                </select>
              </label>

              <label class="block text-xs">
                <span class="font-medium text-ink-secondary">当前状态</span>
                <select
                  v-model="form.status"
                  class="mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
                >
                  <option v-for="s in STATUS_OPTIONS" :key="s.key" :value="s.key">{{ s.label }}</option>
                </select>
              </label>
            </div>

            <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <label class="block text-xs">
                <span class="font-medium text-ink-secondary">意向品牌 / 型号</span>
                <input
                  v-model="form.brandModel"
                  type="text"
                  placeholder="例如：容声 509 零嵌 / 美的 / 源氏木语"
                  class="mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
                />
              </label>

              <label class="block text-xs">
                <span class="font-medium text-ink-secondary">尺寸 / 规格备注</span>
                <input
                  v-model="form.specSize"
                  type="text"
                  placeholder="例如：宽 83cm × 深 60cm，或 2.8m 直排离地 15cm"
                  class="mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
                />
              </label>
            </div>

            <label class="block text-xs">
              <span class="font-medium text-ink-secondary">选购要点 / 避坑提醒</span>
              <textarea
                v-model="form.buyingTips"
                rows="3"
                placeholder="记录选品关键参数、材质偏好、质保要求或水电预留注意点…"
                class="mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs leading-relaxed text-ink focus:outline-none focus:border-pine"
              />
            </label>

            <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <label class="block text-xs">
                <span class="font-medium text-ink-secondary">参考链接（可选）</span>
                <input
                  v-model="form.referenceUrl"
                  type="url"
                  placeholder="https://..."
                  class="mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
                />
              </label>

              <label class="block text-xs">
                <span class="font-medium text-ink-secondary">实际成交价（元，未来采购后再填）</span>
                <input
                  v-model="form.actualYuanText"
                  type="number"
                  min="0"
                  step="1"
                  placeholder="规划阶段留空即可"
                  class="mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink num focus:outline-none focus:border-pine"
                />
              </label>
            </div>

            <div class="pt-2 flex items-center justify-end gap-2">
              <button
                type="button"
                class="rounded-lg border border-border px-3.5 py-2 text-xs text-ink-secondary hover:bg-surface-muted cursor-pointer"
                @click="closeModal"
              >
                取消
              </button>
              <button
                type="submit"
                :disabled="busy"
                class="rounded-lg bg-pine text-surface px-4 py-2 text-xs font-medium hover:bg-pine/90 disabled:opacity-50 cursor-pointer"
              >
                保存条目
              </button>
            </div>
          </form>
        </div>
      </div>
    </Teleport>
  </div>
</template>
