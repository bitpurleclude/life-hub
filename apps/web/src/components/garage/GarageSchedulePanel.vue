<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import {
  AlertCircle,
  CalendarClock,
  CheckCircle2,
  Clock3,
  Gauge,
  Pencil,
  Plus,
  Trash2,
  Wrench,
  X,
} from 'lucide-vue-next'
import SurfaceCard from '@/components/ui/SurfaceCard.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import type { GarageScheduleOut } from '@/types'
import { formatCountdown, formatCurrency, formatDate } from '@/utils/format'

export type ScheduleCategory = GarageScheduleOut['category']
export type ScheduleStatus = GarageScheduleOut['status']

export interface GarageSchedulePayload {
  category: ScheduleCategory
  title: string
  intervalMonths: number | null
  intervalKm: number | null
  lastDate: string
  lastKm: number | null
  nextDueDate: string
  estYuan: number
  status: ScheduleStatus
  note: string
}

const props = withDefaults(
  defineProps<{
    items: GarageScheduleOut[]
    busy?: boolean
  }>(),
  {
    busy: false,
  },
)

const emit = defineEmits<{
  create: [payload: GarageSchedulePayload]
  update: [id: string, payload: GarageSchedulePayload, sortOrder?: number]
  delete: [id: string]
}>()

const CATEGORY_OPTIONS: Array<{ key: ScheduleCategory; label: string }> = [
  { key: 'insurance', label: '车险续保' },
  { key: 'maintenance', label: '定期保养' },
  { key: 'inspection', label: '年检审车' },
  { key: 'tire', label: '轮胎与易损件' },
  { key: 'other', label: '其他提醒' },
]

const CATEGORY_LABEL: Record<ScheduleCategory, string> = {
  insurance: '车险续保',
  maintenance: '定期保养',
  inspection: '年检审车',
  tire: '轮胎与易损件',
  other: '其他提醒',
}

const STATUS_RANK: Record<ScheduleStatus, number> = {
  upcoming: 0,
  planned: 1,
  done: 2,
}

const activeStatus = ref<'all' | ScheduleStatus>('all')
const activeCategory = ref<'all' | ScheduleCategory>('all')

const modalOpen = ref(false)
const editingId = ref<string | null>(null)
const editingSortOrder = ref<number | undefined>(undefined)
const formError = ref('')

const form = reactive<{
  category: ScheduleCategory
  title: string
  intervalMonthsText: string
  intervalKmText: string
  lastDate: string
  lastKmText: string
  nextDueDate: string
  estYuan: number
  status: ScheduleStatus
  note: string
}>({
  category: 'maintenance',
  title: '',
  intervalMonthsText: '12',
  intervalKmText: '',
  lastDate: '',
  lastKmText: '',
  nextDueDate: '',
  estYuan: 0,
  status: 'planned',
  note: '',
})

const stats = computed(() => {
  const total = props.items.length
  const upcoming = props.items.filter((i) => i.status === 'upcoming').length
  const planned = props.items.filter((i) => i.status === 'planned').length
  const done = props.items.filter((i) => i.status === 'done').length
  const totalEst = props.items.reduce((acc, i) => acc + (Number(i.estYuan) || 0), 0)
  return { total, upcoming, planned, done, totalEst }
})

const categoryCounts = computed(() => {
  const counts: Record<string, number> = {}
  for (const item of props.items) {
    counts[item.category] = (counts[item.category] ?? 0) + 1
  }
  return counts
})

const filteredItems = computed(() => {
  return [...props.items]
    .filter((item) => {
      if (activeStatus.value !== 'all' && item.status !== activeStatus.value) return false
      if (activeCategory.value !== 'all' && item.category !== activeCategory.value) return false
      return true
    })
    .sort((a, b) => {
      const sDiff = STATUS_RANK[a.status] - STATUS_RANK[b.status]
      if (sDiff !== 0) return sDiff
      if (a.nextDueDate && b.nextDueDate) {
        const dDiff = a.nextDueDate.localeCompare(b.nextDueDate)
        if (dDiff !== 0) return dDiff
      } else if (a.nextDueDate) {
        return -1
      } else if (b.nextDueDate) {
        return 1
      }
      return a.sortOrder - b.sortOrder
    })
})

function statusMeta(s: ScheduleStatus) {
  if (s === 'upcoming') return { label: '即将到期', tone: 'amber' as const }
  if (s === 'done') return { label: '已完成', tone: 'pine' as const }
  return { label: '规划中', tone: 'slate' as const }
}

function categoryTone(c: ScheduleCategory) {
  if (c === 'insurance') return 'indigo' as const
  if (c === 'maintenance') return 'pine' as const
  if (c === 'inspection') return 'amber' as const
  if (c === 'tire') return 'rust' as const
  return 'slate' as const
}

function formatInterval(item: GarageScheduleOut): string {
  const parts: string[] = []
  if (item.intervalMonths !== null && item.intervalMonths !== undefined && item.intervalMonths > 0) {
    parts.push(`${item.intervalMonths} 个月`)
  }
  if (item.intervalKm !== null && item.intervalKm !== undefined && item.intervalKm > 0) {
    parts.push(`${item.intervalKm.toLocaleString('zh-CN')} km`)
  }
  if (parts.length === 0) return '按需 / 单次提醒'
  return `每 ${parts.join(' 或 ')}`
}

function dueDaysLeft(dateStr: string): number | null {
  if (!dateStr || dateStr.length < 10) return null
  const [y, m, d] = dateStr.slice(0, 10).split('-').map(Number)
  if (!y || !m || !d) return null
  const target = new Date(y, m - 1, d)
  const now = new Date()
  const todayStart = new Date(now.getFullYear(), now.getMonth(), now.getDate())
  return Math.round((target.getTime() - todayStart.getTime()) / 86400000)
}

function dueBadgeMeta(item: GarageScheduleOut) {
  if (item.status === 'done' || !item.nextDueDate) return null
  const days = dueDaysLeft(item.nextDueDate)
  if (days === null) return null
  if (days < 0) return { text: formatCountdown(days), tone: 'rust' as const }
  if (days <= 60) return { text: formatCountdown(days), tone: 'amber' as const }
  return { text: formatCountdown(days), tone: 'slate' as const }
}

function toPayload(item: GarageScheduleOut): GarageSchedulePayload {
  return {
    category: item.category,
    title: item.title,
    intervalMonths: item.intervalMonths ?? null,
    intervalKm: item.intervalKm ?? null,
    lastDate: item.lastDate,
    lastKm: item.lastKm ?? null,
    nextDueDate: item.nextDueDate,
    estYuan: item.estYuan,
    status: item.status,
    note: item.note,
  }
}

function cycleStatus(item: GarageScheduleOut) {
  const order: ScheduleStatus[] = ['planned', 'upcoming', 'done']
  const nextStatus = order[(order.indexOf(item.status) + 1) % order.length]
  emit('update', item.id, { ...toPayload(item), status: nextStatus }, item.sortOrder)
}

function openCreate() {
  editingId.value = null
  editingSortOrder.value = undefined
  formError.value = ''
  form.category = activeCategory.value !== 'all' ? activeCategory.value : 'maintenance'
  form.title = ''
  form.intervalMonthsText = '12'
  form.intervalKmText = ''
  form.lastDate = ''
  form.lastKmText = ''
  form.nextDueDate = ''
  form.estYuan = 0
  form.status = 'planned'
  form.note = ''
  modalOpen.value = true
}

function openEdit(item: GarageScheduleOut) {
  editingId.value = item.id
  editingSortOrder.value = item.sortOrder
  formError.value = ''
  form.category = item.category
  form.title = item.title
  form.intervalMonthsText =
    item.intervalMonths !== null && item.intervalMonths !== undefined ? String(item.intervalMonths) : ''
  form.intervalKmText =
    item.intervalKm !== null && item.intervalKm !== undefined ? String(item.intervalKm) : ''
  form.lastDate = item.lastDate
  form.lastKmText = item.lastKm !== null && item.lastKm !== undefined ? String(item.lastKm) : ''
  form.nextDueDate = item.nextDueDate
  form.estYuan = item.estYuan
  form.status = item.status
  form.note = item.note
  modalOpen.value = true
}

function closeModal() {
  modalOpen.value = false
  formError.value = ''
}

function calcNextDueFromLast() {
  if (!form.lastDate || !form.intervalMonthsText.trim()) return
  const months = Math.round(Number(form.intervalMonthsText))
  if (!Number.isFinite(months) || months <= 0) return
  const [y, m, d] = form.lastDate.slice(0, 10).split('-').map(Number)
  if (!y || !m || !d) return
  const dt = new Date(y, m - 1 + months, d)
  const yyyy = dt.getFullYear()
  const mm = String(dt.getMonth() + 1).padStart(2, '0')
  const dd = String(dt.getDate()).padStart(2, '0')
  form.nextDueDate = `${yyyy}-${mm}-${dd}`
}

function parseOptionalInt(text: string, min: number, max: number): number | null | 'invalid' {
  const trimmed = text.trim()
  if (trimmed === '') return null
  const num = Number(trimmed)
  if (!Number.isFinite(num) || num < min || num > max) return 'invalid'
  return Math.round(num)
}

function submitForm() {
  const title = form.title.trim()
  if (!title) {
    formError.value = '请填写维保或提醒事项名称'
    return
  }

  const intervalMonths = parseOptionalInt(form.intervalMonthsText, 0, 240)
  if (intervalMonths === 'invalid') {
    formError.value = '周期月数需为 0 - 240 之间的数字'
    return
  }
  const intervalKm = parseOptionalInt(form.intervalKmText, 0, 500000)
  if (intervalKm === 'invalid') {
    formError.value = '周期里程需为 0 - 500000 之间的数字'
    return
  }
  const lastKm = parseOptionalInt(form.lastKmText, 0, 5000000)
  if (lastKm === 'invalid') {
    formError.value = '上次里程需为非负数字'
    return
  }

  const estYuan = Number(form.estYuan)
  if (!Number.isFinite(estYuan) || estYuan < 0) {
    formError.value = '预估费用需为非负数字'
    return
  }

  const payload: GarageSchedulePayload = {
    category: form.category,
    title: title.slice(0, 200),
    intervalMonths,
    intervalKm,
    lastDate: form.lastDate.trim().slice(0, 32),
    lastKm,
    nextDueDate: form.nextDueDate.trim().slice(0, 32),
    estYuan,
    status: form.status,
    note: form.note.trim().slice(0, 1000),
  }

  if (editingId.value) {
    emit('update', editingId.value, payload, editingSortOrder.value)
  } else {
    emit('create', payload)
  }
  modalOpen.value = false
}

function handleDelete(item: GarageScheduleOut) {
  if (!window.confirm(`确定删除提醒「${item.title}」吗？`)) return
  emit('delete', item.id)
}

function resetFilters() {
  activeStatus.value = 'all'
  activeCategory.value = 'all'
}
</script>

<template>
  <div class="space-y-4">
    <!-- 顶部栏与筛选 -->
    <SurfaceCard>
      <div class="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 class="text-base font-semibold text-ink">周期维保、车险与年检提醒</h2>
          <p class="text-xs text-ink-secondary mt-0.5">
            提前排好首保、年度续保、常规保养、轮胎换位与免检申领周期，提车后填入日期即可自动跟进。
            <span class="num text-ink-muted ml-1">
              （共 {{ stats.total }} 项 · 即将到期 {{ stats.upcoming }} · 规划中 {{ stats.planned }} · 已完成 {{ stats.done }} · 单轮预估合计 {{ formatCurrency(stats.totalEst, { decimals: 0 }) }}）
            </span>
          </p>
        </div>
        <button
          type="button"
          :disabled="busy"
          class="inline-flex items-center justify-center gap-1.5 rounded-lg bg-pine text-surface px-3.5 py-2 text-xs font-medium hover:bg-pine-hover disabled:opacity-50 transition-colors cursor-pointer shrink-0"
          @click="openCreate"
        >
          <Plus class="h-3.5 w-3.5" />
          <span>新增周期提醒</span>
        </button>
      </div>

      <!-- 状态 + 分类筛选 -->
      <div class="mt-4 flex flex-col gap-2.5 lg:flex-row lg:items-center lg:justify-between">
        <div class="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            class="rounded-full px-3 py-1 text-xs transition-colors cursor-pointer border"
            :class="
              activeCategory === 'all'
                ? 'border-pine bg-pine-soft text-pine font-medium'
                : 'border-border bg-surface text-ink-secondary hover:text-ink'
            "
            @click="activeCategory = 'all'"
          >
            全部分类 <span class="num opacity-75">({{ items.length }})</span>
          </button>
          <button
            v-for="cat in CATEGORY_OPTIONS"
            :key="cat.key"
            type="button"
            class="rounded-full px-3 py-1 text-xs transition-colors cursor-pointer border"
            :class="
              activeCategory === cat.key
                ? 'border-pine bg-pine-soft text-pine font-medium'
                : 'border-border bg-surface text-ink-secondary hover:text-ink'
            "
            @click="activeCategory = cat.key"
          >
            {{ cat.label }}
            <span class="num opacity-75">({{ categoryCounts[cat.key] ?? 0 }})</span>
          </button>
        </div>

        <div class="inline-flex rounded-lg border border-border bg-canvas/60 p-0.5 text-xs self-start lg:self-auto">
          <button
            v-for="opt in [
              { key: 'all', label: '全部状态' },
              { key: 'upcoming', label: '即将到期' },
              { key: 'planned', label: '规划中' },
              { key: 'done', label: '已完成' },
            ] as const"
            :key="opt.key"
            type="button"
            class="rounded-md px-2.5 py-1 transition-colors cursor-pointer"
            :class="
              activeStatus === opt.key
                ? 'bg-surface text-ink font-medium shadow-2xs'
                : 'text-ink-secondary hover:text-ink'
            "
            @click="activeStatus = opt.key"
          >
            {{ opt.label }}
          </button>
        </div>
      </div>
    </SurfaceCard>

    <!-- 卡片列表 -->
    <div
      v-if="filteredItems.length === 0"
      class="rounded-xl border border-dashed border-border bg-surface/60 p-8 text-center"
    >
      <p class="text-sm text-ink-secondary">当前筛选条件下没有周期维保提醒</p>
      <button
        type="button"
        class="mt-2 text-xs text-pine hover:underline cursor-pointer"
        @click="resetFilters"
      >
        重置筛选条件
      </button>
    </div>

    <div v-else class="grid grid-cols-1 lg:grid-cols-2 gap-4">
      <article
        v-for="item in filteredItems"
        :key="item.id"
        class="rounded-xl border bg-surface p-4 shadow-[var(--shadow-card)] transition-all flex flex-col justify-between gap-3"
        :class="
          item.status === 'upcoming'
            ? 'border-amber/40'
            : item.status === 'done'
              ? 'border-border/70 opacity-85'
              : 'border-border'
        "
      >
        <div class="space-y-3">
          <!-- 头部标签与编辑 -->
          <div class="flex items-start justify-between gap-2">
            <div class="flex flex-wrap items-center gap-1.5">
              <StatusBadge :tone="categoryTone(item.category)">
                {{ CATEGORY_LABEL[item.category] }}
              </StatusBadge>
              <StatusBadge v-if="dueBadgeMeta(item)" :tone="dueBadgeMeta(item)!.tone" dot>
                {{ dueBadgeMeta(item)!.text }}
              </StatusBadge>
            </div>

            <div class="flex items-center gap-1 shrink-0">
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

          <h3
            class="text-sm font-semibold leading-snug"
            :class="item.status === 'done' ? 'text-ink-secondary line-through' : 'text-ink'"
          >
            {{ item.title }}
          </h3>

          <!-- 周期 / 到期 / 费用三联块 -->
          <div class="grid grid-cols-2 sm:grid-cols-3 gap-2">
            <div class="rounded-lg border border-border/70 bg-canvas/55 px-2.5 py-2">
              <div class="text-[11px] text-ink-muted flex items-center gap-1">
                <Wrench class="h-3 w-3" />
                <span>维保周期</span>
              </div>
              <div class="num text-xs font-medium text-ink mt-0.5">
                {{ formatInterval(item) }}
              </div>
            </div>

            <div class="rounded-lg border border-border/70 bg-canvas/55 px-2.5 py-2">
              <div class="text-[11px] text-ink-muted flex items-center gap-1">
                <CalendarClock class="h-3 w-3" />
                <span>下次到期</span>
              </div>
              <div class="num text-xs font-medium text-ink mt-0.5">
                {{ item.nextDueDate ? formatDate(item.nextDueDate) : '提车后排期' }}
              </div>
            </div>

            <div class="rounded-lg border border-border/70 bg-canvas/55 px-2.5 py-2 col-span-2 sm:col-span-1">
              <div class="text-[11px] text-ink-muted">单次预估</div>
              <div class="num text-xs font-semibold text-ink mt-0.5">
                {{ item.estYuan > 0 ? formatCurrency(item.estYuan, { decimals: 0 }) : '免费 / ¥0' }}
              </div>
            </div>
          </div>

          <!-- 上次记录 -->
          <div
            v-if="item.lastDate || (item.lastKm !== null && item.lastKm !== undefined)"
            class="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11.5px] text-ink-secondary"
          >
            <span class="inline-flex items-center gap-1">
              <Gauge class="h-3.5 w-3.5 text-ink-muted" />
              上次记录：
            </span>
            <span v-if="item.lastDate" class="num">{{ formatDate(item.lastDate) }}</span>
            <span v-if="item.lastKm !== null && item.lastKm !== undefined" class="num">
              {{ item.lastKm.toLocaleString('zh-CN') }} km
            </span>
          </div>

          <!-- 备注说明 -->
          <p v-if="item.note" class="text-xs text-ink-secondary leading-relaxed">
            {{ item.note }}
          </p>
        </div>

        <!-- 底部状态切换 -->
        <div class="pt-2.5 border-t border-border/60 flex items-center justify-between gap-2">
          <span class="text-[11px] text-ink-muted">点击状态可快速流转</span>
          <button
            type="button"
            :disabled="busy"
            class="inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1 text-xs font-medium transition-colors shrink-0 cursor-pointer"
            :class="
              item.status === 'done'
                ? 'bg-pine-soft text-pine'
                : item.status === 'upcoming'
                  ? 'bg-amber-soft text-amber'
                  : 'border border-border bg-canvas/70 text-ink-secondary hover:border-pine/40 hover:text-pine'
            "
            title="点击按「规划中 → 即将到期 → 已完成」切换"
            @click="cycleStatus(item)"
          >
            <CheckCircle2 v-if="item.status === 'done'" class="h-3.5 w-3.5" />
            <AlertCircle v-else-if="item.status === 'upcoming'" class="h-3.5 w-3.5" />
            <Clock3 v-else class="h-3.5 w-3.5" />
            <span>{{ statusMeta(item.status).label }}</span>
          </button>
        </div>
      </article>
    </div>

    <!-- 新增 / 编辑弹窗 -->
    <Teleport to="body">
      <div v-if="modalOpen" class="fixed inset-0 z-50 flex items-center justify-center p-4">
        <div class="fixed inset-0 bg-ink/35 backdrop-blur-[1px]" @click="closeModal" />
        <div class="relative z-10 w-full max-w-lg rounded-2xl border border-border bg-surface shadow-xl overflow-hidden">
          <div class="px-5 py-4 border-b border-border flex items-center justify-between">
            <h3 class="text-base font-semibold text-ink">
              {{ editingId ? '编辑周期维保提醒' : '新增周期维保提醒' }}
            </h3>
            <button
              type="button"
              class="h-8 w-8 rounded-lg flex items-center justify-center text-ink-muted hover:bg-surface-muted cursor-pointer"
              @click="closeModal"
            >
              <X class="h-4 w-4" />
            </button>
          </div>

          <form class="p-5 space-y-3.5 max-h-[75vh] overflow-y-auto" @submit.prevent="submitForm">
            <div v-if="formError" class="rounded-lg bg-rust-soft px-3 py-2 text-xs text-rust">
              {{ formError }}
            </div>

            <label class="block text-xs">
              <span class="font-medium text-ink-secondary">事项名称 *</span>
              <input
                v-model="form.title"
                type="text"
                maxlength="200"
                placeholder="例如：新车首保与底盘复检 / 年度车险续保比价"
                class="mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
              />
            </label>

            <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <label class="block text-xs">
                <span class="font-medium text-ink-secondary">提醒分类</span>
                <select
                  v-model="form.category"
                  class="mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
                >
                  <option v-for="c in CATEGORY_OPTIONS" :key="c.key" :value="c.key">{{ c.label }}</option>
                </select>
              </label>
              <label class="block text-xs">
                <span class="font-medium text-ink-secondary">当前状态</span>
                <select
                  v-model="form.status"
                  class="mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
                >
                  <option value="planned">规划中</option>
                  <option value="upcoming">即将到期</option>
                  <option value="done">已完成</option>
                </select>
              </label>
            </div>

            <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <label class="block text-xs">
                <span class="font-medium text-ink-secondary">周期月数（可选）</span>
                <input
                  v-model="form.intervalMonthsText"
                  type="number"
                  min="0"
                  max="240"
                  placeholder="例如：12"
                  class="num mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
                />
              </label>
              <label class="block text-xs">
                <span class="font-medium text-ink-secondary">周期里程（km，可选）</span>
                <input
                  v-model="form.intervalKmText"
                  type="number"
                  min="0"
                  max="500000"
                  step="1000"
                  placeholder="例如：15000"
                  class="num mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
                />
              </label>
            </div>

            <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <label class="block text-xs">
                <span class="font-medium text-ink-secondary">上次执行日期（可选）</span>
                <input
                  v-model="form.lastDate"
                  type="date"
                  class="num mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
                />
              </label>
              <label class="block text-xs">
                <span class="font-medium text-ink-secondary">上次里程（km，可选）</span>
                <input
                  v-model="form.lastKmText"
                  type="number"
                  min="0"
                  step="100"
                  placeholder="例如：5000"
                  class="num mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
                />
              </label>
            </div>

            <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <label class="block text-xs">
                <div class="flex items-center justify-between gap-2">
                  <span class="font-medium text-ink-secondary">下次到期日期（可选）</span>
                  <button
                    v-if="form.lastDate && form.intervalMonthsText.trim()"
                    type="button"
                    class="text-[11px] text-pine hover:underline cursor-pointer"
                    @click="calcNextDueFromLast"
                  >
                    按周期推算
                  </button>
                </div>
                <input
                  v-model="form.nextDueDate"
                  type="date"
                  class="num mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
                />
              </label>
              <label class="block text-xs">
                <span class="font-medium text-ink-secondary">预估费用（元）</span>
                <input
                  v-model.number="form.estYuan"
                  type="number"
                  min="0"
                  step="50"
                  class="num mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
                />
              </label>
            </div>

            <label class="block text-xs">
              <span class="font-medium text-ink-secondary">注意事项与备注</span>
              <textarea
                v-model="form.note"
                rows="3"
                maxlength="1000"
                placeholder="例如：核对保养手册项目、提前30天比价续保、留存电子凭证等"
                class="mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
              />
            </label>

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
                class="rounded-lg bg-pine text-surface px-4 py-2 text-xs font-medium hover:bg-pine-hover disabled:opacity-50 cursor-pointer"
              >
                保存
              </button>
            </div>
          </form>
        </div>
      </div>
    </Teleport>
  </div>
</template>
