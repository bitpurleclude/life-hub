<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import {
  CheckCircle2,
  Circle,
  ExternalLink,
  Package,
  Pencil,
  Plus,
  Search,
  ShoppingBag,
  Trash2,
  X,
} from 'lucide-vue-next'
import SurfaceCard from '@/components/ui/SurfaceCard.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import type { CarGarageSummaryOut, GarageAccessoryOut } from '@/types'
import { formatCurrency } from '@/utils/format'

export type AccessoryCategory = GarageAccessoryOut['category']
export type AccessoryPriority = GarageAccessoryOut['priority']
export type AccessoryStatus = GarageAccessoryOut['status']

export interface GarageAccessoryPayload {
  name: string
  category: AccessoryCategory
  priority: AccessoryPriority
  brandModel: string
  budgetYuan: number
  actualYuan: number | null
  status: AccessoryStatus
  buyingTips: string
  referenceUrl: string
}

const props = withDefaults(
  defineProps<{
    items: GarageAccessoryOut[]
    summary: CarGarageSummaryOut
    busy?: boolean
  }>(),
  {
    busy: false,
  },
)

const emit = defineEmits<{
  create: [payload: GarageAccessoryPayload]
  update: [id: string, payload: GarageAccessoryPayload, sortOrder?: number]
  delete: [id: string]
}>()

const CATEGORY_OPTIONS: Array<{ key: AccessoryCategory; label: string }> = [
  { key: 'protection', label: '防护与膜类' },
  { key: 'charging', label: '充电与补能' },
  { key: 'safety', label: '应急与安全' },
  { key: 'comfort', label: '座舱舒适' },
  { key: 'storage', label: '收纳整理' },
  { key: 'electronics', label: '数码与车机' },
]

const CATEGORY_LABEL: Record<AccessoryCategory, string> = {
  protection: '防护与膜类',
  charging: '充电与补能',
  safety: '应急与安全',
  comfort: '座舱舒适',
  storage: '收纳整理',
  electronics: '数码与车机',
}

const PRIORITY_RANK: Record<AccessoryPriority, number> = {
  essential: 0,
  recommended: 1,
  optional: 2,
}

const searchQuery = ref('')
const activePriority = ref<'all' | AccessoryPriority>('all')
const activeStatus = ref<'all' | AccessoryStatus>('all')
const activeCategory = ref<'all' | AccessoryCategory>('all')

const modalOpen = ref(false)
const editingId = ref<string | null>(null)
const editingSortOrder = ref<number | undefined>(undefined)
const formError = ref('')

const form = reactive<{
  name: string
  category: AccessoryCategory
  priority: AccessoryPriority
  brandModel: string
  budgetYuan: number
  actualYuanText: string
  status: AccessoryStatus
  buyingTips: string
  referenceUrl: string
}>({
  name: '',
  category: 'protection',
  priority: 'recommended',
  brandModel: '',
  budgetYuan: 200,
  actualYuanText: '',
  status: 'planning',
  buyingTips: '',
  referenceUrl: '',
})

const categoryCounts = computed(() => {
  const counts: Record<string, number> = {}
  for (const item of props.items) {
    counts[item.category] = (counts[item.category] ?? 0) + 1
  }
  return counts
})

const filteredItems = computed(() => {
  const q = searchQuery.value.trim().toLowerCase()
  return [...props.items]
    .filter((item) => {
      if (activePriority.value !== 'all' && item.priority !== activePriority.value) return false
      if (activeStatus.value !== 'all' && item.status !== activeStatus.value) return false
      if (activeCategory.value !== 'all' && item.category !== activeCategory.value) return false
      if (!q) return true
      const hay = [
        item.name,
        item.brandModel,
        item.buyingTips,
        CATEGORY_LABEL[item.category],
      ]
        .join(' ')
        .toLowerCase()
      return hay.includes(q)
    })
    .sort((a, b) => {
      const pDiff = PRIORITY_RANK[a.priority] - PRIORITY_RANK[b.priority]
      if (pDiff !== 0) return pDiff
      return a.sortOrder - b.sortOrder
    })
})

function priorityMeta(p: AccessoryPriority) {
  if (p === 'essential') return { label: '提车必备', tone: 'rust' as const }
  if (p === 'recommended') return { label: '建议添置', tone: 'amber' as const }
  return { label: '按需选配', tone: 'slate' as const }
}

function statusMeta(s: AccessoryStatus) {
  if (s === 'installed') return { label: '已安装', tone: 'pine' as const }
  if (s === 'bought') return { label: '已购买', tone: 'amber' as const }
  return { label: '规划中', tone: 'slate' as const }
}

function isSafeHttpUrl(url: string): boolean {
  const trimmed = url.trim()
  return trimmed.startsWith('https://') || trimmed.startsWith('http://')
}

function toPayload(item: GarageAccessoryOut): GarageAccessoryPayload {
  return {
    name: item.name,
    category: item.category,
    priority: item.priority,
    brandModel: item.brandModel,
    budgetYuan: item.budgetYuan,
    actualYuan: item.actualYuan ?? null,
    status: item.status,
    buyingTips: item.buyingTips,
    referenceUrl: item.referenceUrl,
  }
}

function cycleStatus(item: GarageAccessoryOut) {
  const order: AccessoryStatus[] = ['planning', 'bought', 'installed']
  const nextStatus = order[(order.indexOf(item.status) + 1) % order.length]
  emit('update', item.id, { ...toPayload(item), status: nextStatus }, item.sortOrder)
}

function openCreate() {
  editingId.value = null
  editingSortOrder.value = undefined
  formError.value = ''
  form.name = ''
  form.category = activeCategory.value !== 'all' ? activeCategory.value : 'protection'
  form.priority = activePriority.value !== 'all' ? activePriority.value : 'recommended'
  form.brandModel = ''
  form.budgetYuan = 200
  form.actualYuanText = ''
  form.status = 'planning'
  form.buyingTips = ''
  form.referenceUrl = ''
  modalOpen.value = true
}

function openEdit(item: GarageAccessoryOut) {
  editingId.value = item.id
  editingSortOrder.value = item.sortOrder
  formError.value = ''
  form.name = item.name
  form.category = item.category
  form.priority = item.priority
  form.brandModel = item.brandModel
  form.budgetYuan = item.budgetYuan
  form.actualYuanText = item.actualYuan !== null && item.actualYuan !== undefined ? String(item.actualYuan) : ''
  form.status = item.status
  form.buyingTips = item.buyingTips
  form.referenceUrl = item.referenceUrl
  modalOpen.value = true
}

function closeModal() {
  modalOpen.value = false
  formError.value = ''
}

function submitForm() {
  const name = form.name.trim()
  if (!name) {
    formError.value = '请填写配件名称'
    return
  }
  const budgetYuan = Number(form.budgetYuan)
  if (!Number.isFinite(budgetYuan) || budgetYuan < 0) {
    formError.value = '预估预算需为非负数字'
    return
  }

  let actualYuan: number | null = null
  const actualText = form.actualYuanText.trim()
  if (actualText !== '') {
    const parsed = Number(actualText)
    if (!Number.isFinite(parsed) || parsed < 0) {
      formError.value = '实际花费需为非负数字或留空'
      return
    }
    actualYuan = parsed
  }

  const payload: GarageAccessoryPayload = {
    name: name.slice(0, 200),
    category: form.category,
    priority: form.priority,
    brandModel: form.brandModel.trim().slice(0, 200),
    budgetYuan,
    actualYuan,
    status: form.status,
    buyingTips: form.buyingTips.trim().slice(0, 2000),
    referenceUrl: form.referenceUrl.trim().slice(0, 500),
  }

  if (editingId.value) {
    emit('update', editingId.value, payload, editingSortOrder.value)
  } else {
    emit('create', payload)
  }
  modalOpen.value = false
}

function handleDelete(item: GarageAccessoryOut) {
  if (!window.confirm(`确定删除配件「${item.name}」吗？`)) return
  emit('delete', item.id)
}

function resetFilters() {
  searchQuery.value = ''
  activePriority.value = 'all'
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
          <h2 class="text-base font-semibold text-ink">提车必备与随车配件清单</h2>
          <p class="text-xs text-ink-secondary mt-0.5">
            提前列清膜类、脚垫、应急与补能装备，避免提车现场被捆绑加价。
          </p>
        </div>
        <button
          type="button"
          :disabled="busy"
          class="inline-flex items-center justify-center gap-1.5 rounded-lg bg-pine text-surface px-3.5 py-2 text-xs font-medium hover:bg-pine-hover disabled:opacity-50 transition-colors cursor-pointer shrink-0"
          @click="openCreate"
        >
          <Plus class="h-3.5 w-3.5" />
          <span>新增配件</span>
        </button>
      </div>

      <!-- 预算汇总条 -->
      <div class="mt-4 grid grid-cols-2 lg:grid-cols-4 gap-2.5">
        <div class="rounded-lg border border-border/80 bg-canvas/55 px-3 py-2">
          <div class="text-[11px] text-ink-muted">提车必备预算</div>
          <div class="num text-sm font-semibold text-rust mt-0.5">
            {{ formatCurrency(summary.accessoriesEssentialYuan, { decimals: 0 }) }}
          </div>
        </div>
        <div class="rounded-lg border border-border/80 bg-canvas/55 px-3 py-2">
          <div class="text-[11px] text-ink-muted">必备 + 建议合计</div>
          <div class="num text-sm font-semibold text-ink mt-0.5">
            {{ formatCurrency(summary.accessoriesRecommendedYuan, { decimals: 0 }) }}
          </div>
        </div>
        <div class="rounded-lg border border-border/80 bg-canvas/55 px-3 py-2">
          <div class="text-[11px] text-ink-muted">全部清单预算</div>
          <div class="num text-sm font-semibold text-ink-secondary mt-0.5">
            {{ formatCurrency(summary.accessoriesTotalYuan, { decimals: 0 }) }}
          </div>
        </div>
        <div class="rounded-lg border border-border/80 bg-canvas/55 px-3 py-2">
          <div class="text-[11px] text-ink-muted">采购落地进度</div>
          <div class="num text-sm font-semibold text-pine mt-0.5">
            {{ summary.accessoriesBoughtCount }} / {{ summary.accessoriesCount }} 件已购
          </div>
        </div>
      </div>

      <!-- 搜索 + 优先级 + 状态 -->
      <div class="mt-4 flex flex-col gap-2.5 lg:flex-row lg:items-center lg:justify-between">
        <div class="relative flex-1 max-w-md">
          <Search class="h-4 w-4 text-ink-muted absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
          <input
            v-model="searchQuery"
            type="text"
            placeholder="搜索配件名称、推荐型号或选购要点…"
            class="w-full rounded-lg border border-border bg-canvas/60 pl-9 pr-3 py-1.5 text-xs text-ink placeholder:text-ink-muted focus:outline-none focus:border-pine"
          />
        </div>

        <div class="flex flex-wrap items-center gap-2">
          <div class="inline-flex rounded-lg border border-border bg-canvas/60 p-0.5 text-xs">
            <button
              v-for="opt in [
                { key: 'all', label: '全部优先级' },
                { key: 'essential', label: '提车必备' },
                { key: 'recommended', label: '建议添置' },
                { key: 'optional', label: '按需选配' },
              ] as const"
              :key="opt.key"
              type="button"
              class="rounded-md px-2.5 py-1 transition-colors cursor-pointer"
              :class="
                activePriority === opt.key
                  ? 'bg-surface text-ink font-medium shadow-2xs'
                  : 'text-ink-secondary hover:text-ink'
              "
              @click="activePriority = opt.key"
            >
              {{ opt.label }}
            </button>
          </div>

          <div class="inline-flex rounded-lg border border-border bg-canvas/60 p-0.5 text-xs">
            <button
              v-for="opt in [
                { key: 'all', label: '全部' },
                { key: 'planning', label: '规划中' },
                { key: 'bought', label: '已购买' },
                { key: 'installed', label: '已安装' },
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
      </div>

      <!-- 分类胶囊 -->
      <div class="mt-3 flex flex-wrap items-center gap-1.5">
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
    </SurfaceCard>

    <!-- 列表 -->
    <div
      v-if="filteredItems.length === 0"
      class="rounded-xl border border-dashed border-border bg-surface/60 p-8 text-center"
    >
      <p class="text-sm text-ink-secondary">当前筛选条件下没有匹配的随车配件</p>
      <button
        type="button"
        class="mt-2 text-xs text-pine hover:underline cursor-pointer"
        @click="resetFilters"
      >
        重置筛选条件
      </button>
    </div>

    <div v-else class="grid grid-cols-1 md:grid-cols-2 gap-4">
      <article
        v-for="item in filteredItems"
        :key="item.id"
        class="rounded-xl border bg-surface p-4 shadow-[var(--shadow-card)] transition-all flex flex-col justify-between gap-3"
        :class="
          item.status === 'installed'
            ? 'border-pine/30 bg-surface/90'
            : item.priority === 'essential'
              ? 'border-rust/30'
              : 'border-border'
        "
      >
        <div class="space-y-2.5">
          <!-- 标签与操作 -->
          <div class="flex items-start justify-between gap-2">
            <div class="flex flex-wrap items-center gap-1.5">
              <StatusBadge :tone="priorityMeta(item.priority).tone" dot>
                {{ priorityMeta(item.priority).label }}
              </StatusBadge>
              <StatusBadge tone="slate">{{ CATEGORY_LABEL[item.category] }}</StatusBadge>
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

          <!-- 名称与预算 -->
          <div class="flex items-start justify-between gap-3">
            <div class="min-w-0">
              <h3
                class="text-sm font-semibold leading-snug"
                :class="item.status === 'installed' ? 'text-ink-secondary' : 'text-ink'"
              >
                {{ item.name }}
              </h3>
              <p v-if="item.brandModel" class="text-xs text-ink-secondary mt-0.5 flex items-center gap-1">
                <Package class="h-3.5 w-3.5 text-ink-muted shrink-0" />
                <span class="truncate">{{ item.brandModel }}</span>
              </p>
            </div>
            <div class="text-right shrink-0">
              <div class="num text-sm font-semibold text-ink">
                {{ formatCurrency(item.actualYuan ?? item.budgetYuan, { decimals: 0 }) }}
              </div>
              <div class="num text-[11px] text-ink-muted">
                <template v-if="item.actualYuan !== null && item.actualYuan !== undefined">
                  实付 · 预算 {{ formatCurrency(item.budgetYuan, { decimals: 0 }) }}
                </template>
                <template v-else>预估预算</template>
              </div>
            </div>
          </div>

          <!-- 选购建议 -->
          <div
            v-if="item.buyingTips"
            class="rounded-lg border border-border/70 bg-canvas/55 px-3 py-2 text-xs text-ink-secondary leading-relaxed"
          >
            {{ item.buyingTips }}
          </div>
        </div>

        <!-- 底部：参考链接 + 状态快速切换 -->
        <div class="pt-2.5 border-t border-border/60 flex items-center justify-between gap-2">
          <a
            v-if="item.referenceUrl && isSafeHttpUrl(item.referenceUrl)"
            :href="item.referenceUrl"
            target="_blank"
            rel="noopener noreferrer"
            class="inline-flex items-center gap-1 text-xs text-pine hover:underline truncate"
          >
            <ExternalLink class="h-3 w-3 shrink-0" />
            <span>参考链接</span>
          </a>
          <span v-else class="text-[11px] text-ink-muted">点击右侧切换进度</span>

          <button
            type="button"
            :disabled="busy"
            class="inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1 text-xs font-medium transition-colors shrink-0 cursor-pointer"
            :class="
              item.status === 'installed'
                ? 'bg-pine-soft text-pine'
                : item.status === 'bought'
                  ? 'bg-amber-soft text-amber'
                  : 'border border-border bg-canvas/70 text-ink-secondary hover:border-pine/40 hover:text-pine'
            "
            title="点击按「规划中 → 已购买 → 已安装」轮换"
            @click="cycleStatus(item)"
          >
            <CheckCircle2 v-if="item.status === 'installed'" class="h-3.5 w-3.5" />
            <ShoppingBag v-else-if="item.status === 'bought'" class="h-3.5 w-3.5" />
            <Circle v-else class="h-3.5 w-3.5" />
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
            <h3 class="text-base font-semibold text-ink">{{ editingId ? '编辑随车配件' : '新增随车配件' }}</h3>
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
              <span class="font-medium text-ink-secondary">配件名称 *</span>
              <input
                v-model="form.name"
                type="text"
                maxlength="200"
                placeholder="例如：全车陶瓷隔热窗膜 / TPE 全包围脚垫"
                class="mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
              />
            </label>

            <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <label class="block text-xs">
                <span class="font-medium text-ink-secondary">所属分类</span>
                <select
                  v-model="form.category"
                  class="mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
                >
                  <option v-for="c in CATEGORY_OPTIONS" :key="c.key" :value="c.key">{{ c.label }}</option>
                </select>
              </label>
              <label class="block text-xs">
                <span class="font-medium text-ink-secondary">优先级</span>
                <select
                  v-model="form.priority"
                  class="mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
                >
                  <option value="essential">提车必备</option>
                  <option value="recommended">建议添置</option>
                  <option value="optional">按需选配</option>
                </select>
              </label>
              <label class="block text-xs">
                <span class="font-medium text-ink-secondary">当前状态</span>
                <select
                  v-model="form.status"
                  class="mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
                >
                  <option value="planning">规划中</option>
                  <option value="bought">已购买</option>
                  <option value="installed">已安装</option>
                </select>
              </label>
            </div>

            <label class="block text-xs">
              <span class="font-medium text-ink-secondary">参考品牌 / 型号</span>
              <input
                v-model="form.brandModel"
                type="text"
                maxlength="200"
                placeholder="例如：3M / 龙膜陶瓷系列 / 3W 专车定制"
                class="mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
              />
            </label>

            <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <label class="block text-xs">
                <span class="font-medium text-ink-secondary">预估预算（元）</span>
                <input
                  v-model.number="form.budgetYuan"
                  type="number"
                  min="0"
                  step="10"
                  class="num mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
                />
              </label>
              <label class="block text-xs">
                <span class="font-medium text-ink-secondary">实际花费（元，可选）</span>
                <input
                  v-model="form.actualYuanText"
                  type="number"
                  min="0"
                  step="10"
                  placeholder="购买后填写实付金额"
                  class="num mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
                />
              </label>
            </div>

            <label class="block text-xs">
              <span class="font-medium text-ink-secondary">选购要点与避坑提示</span>
              <textarea
                v-model="form.buyingTips"
                rows="3"
                maxlength="2000"
                placeholder="记录避坑参数、尺码要求、安装注意事项等"
                class="mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
              />
            </label>

            <label class="block text-xs">
              <span class="font-medium text-ink-secondary">参考链接（可选）</span>
              <input
                v-model="form.referenceUrl"
                type="url"
                maxlength="500"
                placeholder="https://..."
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
