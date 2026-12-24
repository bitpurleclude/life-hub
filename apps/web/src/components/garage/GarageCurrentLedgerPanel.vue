<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'
import {
  AlertTriangle,
  ArrowUpRight,
  CarFront,
  ChevronDown,
  ChevronUp,
  Droplets,
  EyeOff,
  FileText,
  Fuel,
  Link2,
  Package,
  ParkingSquare,
  Plus,
  ReceiptText,
  RotateCcw,
  Route,
  Search,
  Settings2,
  ShieldCheck,
  Sparkles,
  Trash2,
  Undo2,
  Wrench,
  Zap,
  type LucideIcon,
} from 'lucide-vue-next'
import SurfaceCard from '@/components/ui/SurfaceCard.vue'
import MetricCard from '@/components/ui/MetricCard.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import ModalDialog from '@/framework/components/ModalDialog.vue'
import {
  fetchCarExpenseCandidates,
  getErrorMessage,
} from '@/api'
import type {
  CarExpenseCandidateOut,
  CarExpenseCategoryBreakdownOut,
  CarExpenseConfigIn,
  CarExpenseItemOut,
  CarExpenseOverrideIn,
  CarExpenseRuleSchema,
  CarExpenseWorkspaceOut,
} from '@/types'
import { formatCurrency, formatPercent, formatShortMonth } from '@/utils/format'

export type CarExpenseRange = CarExpenseWorkspaceOut['activeRange']
export type CarExpenseCategory = CarExpenseCategoryBreakdownOut['key']

const props = withDefaults(
  defineProps<{
    data: CarExpenseWorkspaceOut | null
    loading?: boolean
    busy?: boolean
    error?: string
    range: CarExpenseRange
    year: number | null
  }>(),
  {
    loading: false,
    busy: false,
    error: '',
  },
)

const emit = defineEmits<{
  'update:range': [value: CarExpenseRange]
  'update:year': [value: number | null]
  retry: []
  'save-config': [payload: CarExpenseConfigIn]
  'upsert-override': [payload: CarExpenseOverrideIn]
  'delete-override': [overrideId: string]
}>()

const POWER_KIND_LABEL: Record<CarExpenseConfigIn['powerKind'], string> = {
  ice: '燃油',
  phev: '插混增程',
  bev: '纯电',
}

const CATEGORY_STYLE: Record<
  CarExpenseCategory,
  { icon: LucideIcon; bar: string; dot: string; badgeTone: 'pine' | 'amber' | 'rust' | 'indigo' | 'slate' }
> = {
  fuel: { icon: Fuel, bar: 'bg-amber', dot: 'bg-amber', badgeTone: 'amber' },
  charging: { icon: Zap, bar: 'bg-pine', dot: 'bg-pine', badgeTone: 'pine' },
  wash: { icon: Droplets, bar: 'bg-indigo', dot: 'bg-indigo', badgeTone: 'indigo' },
  maintenance: { icon: Wrench, bar: 'bg-pine', dot: 'bg-pine', badgeTone: 'pine' },
  repair: { icon: AlertTriangle, bar: 'bg-rust', dot: 'bg-rust', badgeTone: 'rust' },
  parking: { icon: ParkingSquare, bar: 'bg-slate-500', dot: 'bg-slate-500', badgeTone: 'slate' },
  insurance: { icon: ShieldCheck, bar: 'bg-indigo', dot: 'bg-indigo', badgeTone: 'indigo' },
  toll: { icon: Route, bar: 'bg-amber', dot: 'bg-amber', badgeTone: 'amber' },
  tax_inspection: { icon: FileText, bar: 'bg-slate-500', dot: 'bg-slate-500', badgeTone: 'slate' },
  violation_rescue: { icon: AlertTriangle, bar: 'bg-rust', dot: 'bg-rust', badgeTone: 'rust' },
  supplies: { icon: Package, bar: 'bg-pine', dot: 'bg-pine', badgeTone: 'pine' },
  other: { icon: ReceiptText, bar: 'bg-slate-400', dot: 'bg-slate-400', badgeTone: 'slate' },
}

const RANGE_OPTIONS: Array<{ key: CarExpenseRange; label: string }> = [
  { key: 'all', label: '全部记录' },
  { key: '12m', label: '近 12 个月' },
  { key: 'ytd', label: '今年至今' },
]

// ==================== 筛选与交互状态 ====================
const selectedCategory = ref<CarExpenseCategory | null>(null)
const matchFilter = ref<'all' | 'review' | 'override' | 'auto'>('all')
const searchText = ref('')
const showExcluded = ref(false)

const categoryOptions = computed(() =>
  (props.data?.byCategory ?? []).map((row) => ({ key: row.key, label: row.label })),
)

const filteredItems = computed<CarExpenseItemOut[]>(() => {
  const rows = props.data?.items ?? []
  const kw = searchText.value.trim().toLowerCase()
  return rows.filter((item) => {
    if (selectedCategory.value && item.expenseCategory !== selectedCategory.value) return false
    if (matchFilter.value === 'review' && item.confidence !== 'review') return false
    if (matchFilter.value === 'override' && item.matchSource !== 'override') return false
    if (matchFilter.value === 'auto' && item.matchSource === 'override') return false
    if (kw) {
      const hay = [
        item.counterparty,
        item.item,
        item.summary,
        item.ledgerCategory,
        item.note,
        item.overrideNote,
        item.expenseCategoryLabel,
        item.date,
      ]
        .join(' ')
        .toLowerCase()
      if (!hay.includes(kw)) return false
    }
    return true
  })
})

const monthlyMax = computed(() => {
  const list = props.data?.monthly ?? []
  return Math.max(...list.map((m) => m.totalYuan), 1)
})

const compareMeta = computed(() => {
  const d = props.data
  if (!d || d.compareBaselineYuan <= 0) {
    return { text: '可在「现用车设置」填入月预算做对比', colorClass: 'text-ink-muted' }
  }
  const diff = d.vsCompareDiffYuan
  if (diff > 0.5) {
    return {
      text: `比${d.compareBaselineLabel}(${formatCurrency(d.compareBaselineYuan, { decimals: 0 })})高 ${formatCurrency(diff, { decimals: 0 })}/月`,
      colorClass: 'text-rust',
    }
  }
  if (diff < -0.5) {
    return {
      text: `比${d.compareBaselineLabel}(${formatCurrency(d.compareBaselineYuan, { decimals: 0 })})低 ${formatCurrency(Math.abs(diff), { decimals: 0 })}/月`,
      colorClass: 'text-pine',
    }
  }
  return {
    text: `与${d.compareBaselineLabel}(${formatCurrency(d.compareBaselineYuan, { decimals: 0 })})基本持平`,
    colorClass: 'text-ink-muted',
  }
})

const suggestedEmptyCategories = computed(() =>
  (props.data?.byCategory ?? []).filter((c) => !c.hasData && c.suggestedExtra),
)

const availableYears = computed(() => props.data?.availableYears ?? [])

const windowSubtitle = computed(() => {
  const d = props.data
  if (!d) return ''
  if (!d.windowFrom || !d.windowTo) return '当前时间窗口暂无收支流水'
  return `${d.windowFrom} ~ ${d.windowTo} · 约 ${d.spanMonths} 个月`
})

function toggleCategoryCard(row: CarExpenseCategoryBreakdownOut) {
  if (row.hasData) {
    selectedCategory.value = selectedCategory.value === row.key ? null : row.key
  } else {
    openCandidatesModal(row.key)
  }
}

function handleYearChange(ev: Event) {
  const raw = (ev.target as HTMLSelectElement).value
  if (!raw) {
    emit('update:range', 'all')
    emit('update:year', null)
    return
  }
  emit('update:year', Number(raw))
  emit('update:range', 'year')
}

function onInlineCategoryChange(item: CarExpenseItemOut, ev: Event) {
  const nextCat = (ev.target as HTMLSelectElement).value as CarExpenseCategory
  if (!nextCat || (nextCat === item.expenseCategory && item.matchSource === 'override')) return
  emit('upsert-override', {
    contentKey: item.contentKey,
    action: 'include',
    category: nextCat,
    note: item.overrideNote || '',
  })
}

function excludeItem(item: CarExpenseItemOut) {
  emit('upsert-override', {
    contentKey: item.contentKey,
    action: 'exclude',
    category: null,
    note: '手动排除（非现用车支出）',
  })
}

function confirmReviewItem(item: CarExpenseItemOut) {
  emit('upsert-override', {
    contentKey: item.contentKey,
    action: 'include',
    category: item.expenseCategory,
    note: item.overrideNote || '已核对确认',
  })
}

function matchBadgeMeta(item: CarExpenseItemOut) {
  if (item.matchSource === 'override') return { label: '已人工归类', tone: 'pine' as const }
  if (item.confidence === 'review') return { label: '待复核', tone: 'amber' as const }
  if (item.matchSource === 'auto_category') return { label: '类目识别', tone: 'slate' as const }
  return { label: '关键词识别', tone: 'slate' as const }
}

// ==================== 弹窗 1：搜索并关联账本流水 ====================
const candidatesModalOpen = ref(false)
const candidateQuery = ref('')
const candidateMonth = ref('')
const candidateTargetCat = ref<CarExpenseCategory>('supplies')
const candidateLoading = ref(false)
const candidateError = ref('')
const candidateRows = ref<CarExpenseCandidateOut[]>([])

async function loadCandidates() {
  candidateLoading.value = true
  candidateError.value = ''
  try {
    const res = await fetchCarExpenseCandidates({
      q: candidateQuery.value.trim(),
      month: candidateMonth.value.trim(),
      limit: 40,
    })
    candidateRows.value = res.items ?? []
  } catch (err) {
    candidateError.value = getErrorMessage(err)
  } finally {
    candidateLoading.value = false
  }
}

function openCandidatesModal(presetCategory: CarExpenseCategory = 'supplies') {
  candidateTargetCat.value = presetCategory
  candidateError.value = ''
  candidatesModalOpen.value = true
  loadCandidates()
}

function includeCandidate(row: CarExpenseCandidateOut) {
  emit('upsert-override', {
    contentKey: row.contentKey,
    action: 'include',
    category: candidateTargetCat.value,
    note: '手工从账本关联',
  })
  row.status = 'included'
  row.expenseCategory = candidateTargetCat.value
  row.expenseCategoryLabel =
    categoryOptions.value.find((o) => o.key === candidateTargetCat.value)?.label ?? '其他养车'
}

function restoreExcludedById(overrideId: string | null | undefined, row?: CarExpenseCandidateOut) {
  if (!overrideId) return
  emit('delete-override', overrideId)
  if (row) {
    row.status = 'unmatched'
    row.overrideId = null
  }
}

// ==================== 弹窗 2：现用车设置与自定义识别规则 ====================
const configModalOpen = ref(false)
const configError = ref('')
const configForm = reactive<{
  vehicleName: string
  plateLabel: string
  powerKind: CarExpenseConfigIn['powerKind']
  startDate: string
  odometerStartText: string
  odometerCurrentText: string
  monthlyBudgetYuan: number
  includeCategoriesText: string
  excludeKeywordsText: string
  customRules: CarExpenseRuleSchema[]
}>({
  vehicleName: '当前现用车',
  plateLabel: '',
  powerKind: 'ice',
  startDate: '',
  odometerStartText: '',
  odometerCurrentText: '',
  monthlyBudgetYuan: 0,
  includeCategoriesText: '',
  excludeKeywordsText: '',
  customRules: [],
})

function splitTerms(text: string): string[] {
  return text
    .split(/[,，、;；\n]+/)
    .map((s) => s.trim())
    .filter(Boolean)
}

function openConfigModal() {
  const cfg = props.data?.config
  if (!cfg) return
  configError.value = ''
  configForm.vehicleName = cfg.vehicleName
  configForm.plateLabel = cfg.plateLabel
  configForm.powerKind = cfg.powerKind
  configForm.startDate = cfg.startDate
  configForm.odometerStartText =
    cfg.odometerStartKm !== null && cfg.odometerStartKm !== undefined ? String(cfg.odometerStartKm) : ''
  configForm.odometerCurrentText =
    cfg.odometerCurrentKm !== null && cfg.odometerCurrentKm !== undefined ? String(cfg.odometerCurrentKm) : ''
  configForm.monthlyBudgetYuan = cfg.monthlyBudgetYuan
  configForm.includeCategoriesText = (cfg.includeCategories ?? []).join('，')
  configForm.excludeKeywordsText = (cfg.excludeKeywords ?? []).join('，')
  configForm.customRules = (cfg.customRules ?? []).map((r) => ({ keyword: r.keyword, category: r.category }))
  configModalOpen.value = true
}

function addCustomRuleRow() {
  configForm.customRules.push({ keyword: '', category: 'wash' })
}

function removeCustomRuleRow(index: number) {
  configForm.customRules.splice(index, 1)
}

function submitConfig() {
  const startOdo = configForm.odometerStartText.trim() ? Number(configForm.odometerStartText.trim()) : null
  const curOdo = configForm.odometerCurrentText.trim() ? Number(configForm.odometerCurrentText.trim()) : null
  if (startOdo !== null && (Number.isNaN(startOdo) || startOdo < 0)) {
    configError.value = '起始里程需为非负整数'
    return
  }
  if (curOdo !== null && (Number.isNaN(curOdo) || curOdo < 0)) {
    configError.value = '当前里程需为非负整数'
    return
  }
  if (startOdo !== null && curOdo !== null && curOdo <= startOdo) {
    configError.value = '当前里程需大于起始里程'
    return
  }
  if (configForm.startDate.trim() && !/^\d{4}-\d{2}-\d{2}$/.test(configForm.startDate.trim())) {
    configError.value = '起算日期格式应为 YYYY-MM-DD'
    return
  }

  configError.value = ''
  emit('save-config', {
    vehicleName: configForm.vehicleName.trim() || '当前现用车',
    plateLabel: configForm.plateLabel.trim(),
    powerKind: configForm.powerKind,
    startDate: configForm.startDate.trim(),
    odometerStartKm: startOdo !== null ? Math.round(startOdo) : null,
    odometerCurrentKm: curOdo !== null ? Math.round(curOdo) : null,
    monthlyBudgetYuan: Math.max(0, Number(configForm.monthlyBudgetYuan) || 0),
    includeCategories: splitTerms(configForm.includeCategoriesText),
    excludeKeywords: splitTerms(configForm.excludeKeywordsText),
    customRules: configForm.customRules
      .map((r) => ({ keyword: r.keyword.trim(), category: r.category }))
      .filter((r) => r.keyword.length > 0),
  })
  configModalOpen.value = false
}

// 刷新候选中状态，确保父组件刷新完成后弹窗视图保持一致
watch(
  () => [props.data?.txCount, props.data?.includedOverrideCount, props.data?.excludedOverrideCount],
  () => {
    if (candidatesModalOpen.value) {
      loadCandidates()
    }
  },
)
</script>

<template>
  <div class="space-y-5">
    <!-- 加载中骨架 -->
    <SurfaceCard v-if="loading && !data" class="py-12 text-center text-xs text-ink-muted">
      正在从收支账本汇总现用车支出…
    </SurfaceCard>

    <!-- 加载失败 -->
    <SurfaceCard v-else-if="error && !data" class="py-10 text-center space-y-3">
      <p class="text-sm font-medium text-rust">{{ error }}</p>
      <button
        type="button"
        class="inline-flex items-center gap-1.5 rounded-lg border border-border bg-surface px-3 py-1.5 text-xs font-medium text-ink-secondary hover:text-ink cursor-pointer"
        @click="emit('retry')"
      >
        <RotateCcw class="h-3.5 w-3.5" />
        重试
      </button>
    </SurfaceCard>

    <!-- 未接入账本 -->
    <SurfaceCard v-else-if="data && !data.ledgerConnected" class="py-12 text-center space-y-3">
      <div class="mx-auto flex h-11 w-11 items-center justify-center rounded-full bg-surface-muted text-ink-muted">
        <ReceiptText class="h-5 w-5" />
      </div>
      <div class="space-y-1">
        <h3 class="text-sm font-semibold text-ink">尚未接入收支账本</h3>
        <p class="text-xs text-ink-secondary max-w-md mx-auto">
          接入账本并导入消费流水后，现用车手账会自动识别加油、充电、洗车美容、保养、维修、停车、车险、高速过路、年检税费、违章代驾救援与用品配件等实际开销。
        </p>
      </div>
      <RouterLink
        to="/ledger/manage?tab=import"
        class="inline-flex items-center gap-1.5 rounded-lg bg-pine px-3.5 py-2 text-xs font-medium text-surface hover:opacity-90 transition-opacity"
      >
        前往收支账本导入
        <ArrowUpRight class="h-3.5 w-3.5" />
      </RouterLink>
    </SurfaceCard>

    <!-- 主内容 -->
    <template v-else-if="data">
      <!-- 顶部控制条 -->
      <SurfaceCard>
        <div class="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-3">
          <div class="flex flex-wrap items-center gap-2.5 min-w-0">
            <div class="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-pine-soft text-pine">
              <CarFront class="h-4.5 w-4.5" />
            </div>
            <div class="min-w-0">
              <div class="flex flex-wrap items-center gap-2">
                <h2 class="text-base font-semibold text-ink truncate">
                  {{ data.config.vehicleName || '当前现用车' }}
                </h2>
                <StatusBadge v-if="data.config.plateLabel" tone="slate">{{ data.config.plateLabel }}</StatusBadge>
                <StatusBadge tone="pine">{{ POWER_KIND_LABEL[data.config.powerKind] }}</StatusBadge>
              </div>
              <p class="text-xs text-ink-muted mt-0.5 num">
                {{ windowSubtitle }}
                <template v-if="data.config.startDate"> · 起算 {{ data.config.startDate }}</template>
              </p>
            </div>
          </div>

          <div class="flex flex-wrap items-center gap-2">
            <!-- 时间范围胶囊 -->
            <div
              class="inline-flex items-center rounded-lg border border-border bg-canvas/70 p-0.5 text-xs"
              role="group"
              aria-label="统计时间范围"
            >
              <button
                v-for="opt in RANGE_OPTIONS"
                :key="opt.key"
                type="button"
                class="rounded-md px-2.5 py-1 font-medium transition-colors cursor-pointer"
                :class="
                  range === opt.key
                    ? 'bg-surface text-ink shadow-2xs border border-border/70'
                    : 'text-ink-secondary hover:text-ink'
                "
                @click="emit('update:range', opt.key); emit('update:year', null)"
              >
                {{ opt.label }}
              </button>
              <select
                v-if="availableYears.length > 0"
                :value="range === 'year' && year ? String(year) : ''"
                aria-label="按年份筛选"
                class="ml-0.5 rounded-md bg-transparent px-2 py-1 text-xs font-medium text-ink-secondary hover:text-ink outline-none cursor-pointer"
                @change="handleYearChange"
              >
                <option value="">按年</option>
                <option v-for="y in availableYears" :key="y" :value="String(y)">{{ y }} 年</option>
              </select>
            </div>

            <button
              type="button"
              :disabled="busy"
              class="inline-flex items-center gap-1.5 rounded-lg border border-border bg-surface px-3 py-1.5 text-xs font-medium text-ink-secondary hover:text-ink hover:bg-surface-hover cursor-pointer disabled:opacity-50"
              @click="openCandidatesModal('supplies')"
            >
              <Link2 class="h-3.5 w-3.5" />
              关联账本流水
            </button>

            <button
              type="button"
              :disabled="busy"
              class="inline-flex items-center gap-1.5 rounded-lg border border-border bg-surface px-3 py-1.5 text-xs font-medium text-ink-secondary hover:text-ink hover:bg-surface-hover cursor-pointer disabled:opacity-50"
              @click="openConfigModal"
            >
              <Settings2 class="h-3.5 w-3.5" />
              现用车设置
            </button>
          </div>
        </div>
      </SurfaceCard>

      <!-- 4 枚核心实付指标卡 -->
      <section class="grid grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4">
        <MetricCard
          label="区间实付总计"
          :value="formatCurrency(data.totalYuan, { decimals: 2 })"
          :hint="`共 ${data.txCount} 笔现用车支出 · 跨度约 ${data.spanMonths} 个月`"
          hint-class="num"
        >
          <template #badge>
            <StatusBadge tone="slate">来自账本</StatusBadge>
          </template>
        </MetricCard>

        <MetricCard
          label="折算月均养车"
          :hint="compareMeta.text"
          :hint-class="`num font-medium ${compareMeta.colorClass}`"
        >
          <template #badge>
            <StatusBadge v-if="data.isPartialYear" tone="amber">不足1年</StatusBadge>
            <StatusBadge v-else tone="pine">年化 {{ formatCurrency(data.annualizedYuan, { decimals: 0 }) }}</StatusBadge>
          </template>
          <template #value>
            {{ formatCurrency(data.monthlyAvgYuan, { decimals: 0 }) }}
            <span class="text-xs font-normal text-ink-muted">/月</span>
          </template>
        </MetricCard>

        <MetricCard
          label="补能支出（油/电）"
          :value="formatCurrency(data.fuelAndChargingYuan, { decimals: 0 })"
          :hint="
            data.drivenKm && data.costPerKmYuan != null && data.energyCostPerKmYuan != null
              ? `实测 ${data.drivenKm.toLocaleString('zh-CN')} km · 综合 ¥${data.costPerKmYuan.toFixed(2)}/km · 补能 ¥${data.energyCostPerKmYuan.toFixed(2)}/km`
              : '在「现用车设置」填入起止里程即可算单公里成本'
          "
          hint-class="num"
        >
          <template #badge>
            <StatusBadge tone="amber">{{ POWER_KIND_LABEL[data.config.powerKind] }}</StatusBadge>
          </template>
        </MetricCard>

        <MetricCard
          label="类目覆盖与复核"
          :hint="`已人工归类 ${data.includedOverrideCount} 笔 · 已排除 ${data.excludedOverrideCount} 笔`"
          hint-class="num"
        >
          <template #badge>
            <StatusBadge v-if="data.reviewCount > 0" tone="amber" dot>待复核 {{ data.reviewCount }}</StatusBadge>
            <StatusBadge v-else tone="pine">已清晰</StatusBadge>
          </template>
          <template #value>
            {{ data.coveredCategoryCount }}/{{ data.totalCategoryCount }}
            <span class="text-xs font-normal text-ink-muted">类</span>
          </template>
        </MetricCard>
      </section>

      <!-- 不足一年折算提醒 + 待复核提示 -->
      <div
        v-if="data.isPartialYear || data.reviewCount > 0"
        class="grid grid-cols-1 lg:grid-cols-2 gap-3"
      >
        <div
          v-if="data.isPartialYear"
          class="rounded-xl border border-amber/25 bg-amber-soft/50 px-3.5 py-2.5 text-xs text-ink-secondary flex items-start gap-2"
        >
          <Sparkles class="h-4 w-4 text-amber shrink-0 mt-0.5" />
          <span>
            当前统计窗口约 <strong class="num text-ink">{{ data.spanMonths }}</strong> 个月（不足 1 年），折算月均与年化金额可能受车险、车位年费等年度大额一次性扣款影响而偏高或尚未入账。
          </span>
        </div>

        <button
          v-if="data.reviewCount > 0"
          type="button"
          class="text-left rounded-xl border border-amber/30 bg-amber-soft/65 px-3.5 py-2.5 text-xs text-ink-secondary hover:border-amber/60 transition-colors flex items-center justify-between gap-2 cursor-pointer"
          @click="matchFilter = matchFilter === 'review' ? 'all' : 'review'; selectedCategory = null"
        >
          <div class="flex items-start gap-2">
            <AlertTriangle class="h-4 w-4 text-amber shrink-0 mt-0.5" />
            <span>
              有 <strong class="num text-amber">{{ data.reviewCount }}</strong> 笔流水命中宽泛类目或缩写（如「爱车养车」未写明具体项目），点击一键筛选核对归类。
            </span>
          </div>
          <span class="text-[11px] font-medium text-amber shrink-0">
            {{ matchFilter === 'review' ? '显示全部' : '去复核' }}
          </span>
        </button>
      </div>

      <!-- 12 类费用结构卡片 -->
      <SurfaceCard>
        <div class="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-2">
          <div>
            <h3 class="text-base font-semibold text-ink">12 类用车费用拆分</h3>
            <p class="text-xs text-ink-muted mt-0.5">
              除常规 6 项（加油、洗车美容、保养、维修、停车、保险）外，已补齐容易漏记的 6 项（充电、高速过路、年检税费、违章/代驾/救援、用品配件、其他养车）。点击有数据卡片可筛选明细，点击未检出卡片可手动关联流水。
            </p>
          </div>
          <button
            v-if="selectedCategory"
            type="button"
            class="inline-flex items-center gap-1 rounded-md border border-border px-2.5 py-1 text-[11px] font-medium text-ink-secondary hover:text-ink cursor-pointer shrink-0"
            @click="selectedCategory = null"
          >
            取消筛选
          </button>
        </div>

        <div class="mt-4 grid grid-cols-2 md:grid-cols-3 xl:grid-cols-4 gap-3">
          <button
            v-for="row in data.byCategory"
            :key="row.key"
            type="button"
            class="text-left rounded-xl border p-3 transition-all cursor-pointer flex flex-col gap-2"
            :class="[
              selectedCategory === row.key
                ? 'border-pine ring-1 ring-pine/30 bg-pine-soft/25'
                : row.hasData
                  ? 'border-border bg-surface hover:border-border-strong'
                  : 'border-dashed border-border/80 bg-canvas/45 hover:border-border-strong hover:bg-canvas/80',
            ]"
            :title="row.hint"
            @click="toggleCategoryCard(row)"
          >
            <div class="flex items-start justify-between gap-2">
              <div class="flex items-center gap-1.5 min-w-0">
                <component
                  :is="CATEGORY_STYLE[row.key].icon"
                  class="h-3.5 w-3.5 shrink-0"
                  :class="row.hasData ? 'text-ink-secondary' : 'text-ink-muted'"
                />
                <span class="text-xs font-semibold truncate" :class="row.hasData ? 'text-ink' : 'text-ink-secondary'">
                  {{ row.label }}
                </span>
              </div>
              <StatusBadge v-if="!row.hasData && row.suggestedExtra" tone="slate">易漏</StatusBadge>
              <span v-else-if="row.hasData" class="num text-[11px] text-ink-muted shrink-0">
                {{ row.count }} 笔
              </span>
            </div>

            <div v-if="row.hasData" class="space-y-1.5 mt-auto">
              <div class="flex items-baseline justify-between gap-2">
                <span class="num text-base font-semibold text-ink">
                  {{ formatCurrency(row.amountYuan, { decimals: 0 }) }}
                </span>
                <span class="num text-[11px] text-ink-muted">
                  {{ formatPercent(row.ratio) }}
                </span>
              </div>
              <div class="h-1.5 w-full rounded-full bg-surface-muted overflow-hidden">
                <div
                  class="h-full rounded-full transition-all duration-300"
                  :class="CATEGORY_STYLE[row.key].bar"
                  :style="{ width: `${Math.max(row.ratio * 100, 3)}%` }"
                />
              </div>
              <div class="flex items-center justify-between gap-1 text-[10.5px] text-ink-muted num">
                <span>均 {{ formatCurrency(row.monthlyYuan, { decimals: 0 }) }}/月</span>
                <span v-if="row.lastDate">近 {{ row.lastDate.slice(5) }}</span>
              </div>
            </div>

            <div v-else class="mt-auto space-y-1">
              <div class="text-xs font-medium text-ink-muted">未检出记录</div>
              <p class="text-[10.5px] leading-snug text-ink-muted/90 line-clamp-2">{{ row.hint }}</p>
            </div>
          </button>
        </div>

        <div
          v-if="suggestedEmptyCategories.length > 0"
          class="mt-3.5 text-[11px] text-ink-muted flex flex-wrap items-center gap-x-2 gap-y-1"
        >
          <span>尚未检出的易漏项：</span>
          <span
            v-for="c in suggestedEmptyCategories"
            :key="c.key"
            class="rounded-md bg-canvas px-1.5 py-0.5 text-ink-secondary border border-border/70"
          >
            {{ c.label }}
          </span>
          <span>（如曾在网购或转账中支付，可点「关联账本流水」补入）</span>
        </div>
      </SurfaceCard>

      <!-- 月度实付趋势 -->
      <SurfaceCard v-if="data.monthly.length > 0">
        <div class="flex items-center justify-between gap-2">
          <div>
            <h3 class="text-base font-semibold text-ink">月度现用车实付趋势</h3>
            <p class="text-xs text-ink-muted mt-0.5">点击任意月份柱条可跳转查看该月全部收支明细。</p>
          </div>
          <span class="num text-xs text-ink-muted">峰值 {{ formatCurrency(monthlyMax, { decimals: 0 }) }}</span>
        </div>

        <div class="mt-4 overflow-x-auto pb-1">
          <div class="flex items-end gap-2 sm:gap-3 min-w-max h-40 pt-6 px-1">
            <RouterLink
              v-for="m in data.monthly"
              :key="m.month"
              :to="{ path: '/ledger/transactions', query: { month: m.month } }"
              class="group flex flex-col items-center justify-end h-full w-11 sm:w-14 shrink-0"
              :title="`${m.month}：${formatCurrency(m.totalYuan, { decimals: 2 })}（${m.txCount} 笔）`"
            >
              <span
                class="num text-[10px] mb-1 transition-colors"
                :class="m.totalYuan > 0 ? 'text-ink-secondary group-hover:text-pine font-medium' : 'text-ink-muted/50'"
              >
                {{ m.totalYuan > 0 ? `¥${Math.round(m.totalYuan)}` : '0' }}
              </span>
              <div class="w-full max-w-8 flex-1 flex items-end rounded-t-md bg-canvas/55 overflow-hidden">
                <div
                  class="w-full rounded-t-md transition-all duration-300"
                  :class="m.totalYuan > 0 ? 'bg-pine/80 group-hover:bg-pine' : 'bg-border/50'"
                  :style="{ height: m.totalYuan > 0 ? `${Math.max((m.totalYuan / monthlyMax) * 100, 5)}%` : '2px' }"
                />
              </div>
              <span class="num text-[10.5px] text-ink-muted mt-1.5 group-hover:text-ink">
                {{ formatShortMonth(m.month) }}
              </span>
            </RouterLink>
          </div>
        </div>
      </SurfaceCard>

      <!-- 流水明细列表 -->
      <SurfaceCard>
        <div class="flex flex-col md:flex-row md:items-center md:justify-between gap-3">
          <div class="flex flex-wrap items-center gap-2">
            <h3 class="text-base font-semibold text-ink">账本命中明细</h3>
            <span class="num text-xs text-ink-muted">{{ filteredItems.length }} 笔</span>
            <StatusBadge v-if="selectedCategory" tone="pine">
              {{ data.byCategory.find((c) => c.key === selectedCategory)?.label }}
            </StatusBadge>
          </div>

          <div class="flex flex-wrap items-center gap-2">
            <div class="relative">
              <Search class="h-3.5 w-3.5 text-ink-muted absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
              <input
                v-model="searchText"
                type="text"
                placeholder="搜商户、说明、类目…"
                class="rounded-lg border border-border bg-canvas/60 pl-8 pr-3 py-1.5 text-xs text-ink outline-none focus:border-pine w-44 sm:w-52"
              />
            </div>

            <div class="inline-flex rounded-lg border border-border bg-canvas/60 p-0.5 text-[11px]">
              <button
                v-for="opt in [
                  { key: 'all', label: '全部' },
                  { key: 'review', label: '待复核' },
                  { key: 'override', label: '人工' },
                  { key: 'auto', label: '自动' },
                ] as const"
                :key="opt.key"
                type="button"
                class="rounded-md px-2 py-1 font-medium cursor-pointer transition-colors"
                :class="matchFilter === opt.key ? 'bg-surface text-ink shadow-2xs' : 'text-ink-secondary hover:text-ink'"
                @click="matchFilter = opt.key"
              >
                {{ opt.label }}
              </button>
            </div>
          </div>
        </div>

        <div v-if="filteredItems.length === 0" class="py-10 text-center text-xs text-ink-muted">
          当前筛选下没有现用车支出流水。如果账单里有漏识别的网购配件或转账，可点击右上角「关联账本流水」手动纳入。
        </div>

        <div v-else class="mt-4 divide-y divide-border/80">
          <div
            v-for="item in filteredItems"
            :key="`${item.txId}-${item.contentKey}`"
            class="py-3 flex flex-col lg:flex-row lg:items-center gap-3"
          >
            <div class="flex-1 min-w-0 space-y-1">
              <div class="flex flex-wrap items-center gap-1.5">
                <span class="num text-xs font-medium text-ink-secondary">{{ item.date }}</span>
                <span v-if="item.time" class="num text-[11px] text-ink-muted">{{ item.time }}</span>
                <span class="rounded bg-surface-muted px-1.5 py-0.5 text-[10.5px] text-ink-secondary">
                  {{ item.platformLabel }}
                </span>
                <span class="rounded bg-canvas border border-border/70 px-1.5 py-0.5 text-[10.5px] text-ink-muted">
                  {{ item.ledgerCategory }}
                </span>
                <StatusBadge :tone="matchBadgeMeta(item).tone">
                  {{ matchBadgeMeta(item).label }}
                </StatusBadge>
              </div>
              <div class="text-sm font-medium text-ink truncate">
                {{ item.counterparty || item.summary || item.item || '未命名交易' }}
              </div>
              <div class="text-xs text-ink-muted break-words">
                <template v-if="item.item && item.item !== item.counterparty">{{ item.item }}</template>
                <template v-if="item.note">
                  <span v-if="item.item && item.item !== item.counterparty"> · </span>
                  备注：{{ item.note }}
                </template>
                <template v-if="item.matchReason">
                  <span v-if="(item.item && item.item !== item.counterparty) || item.note"> · </span>
                  <span>{{ item.matchReason }}</span>
                </template>
              </div>
            </div>

            <div class="flex flex-wrap items-center justify-between lg:justify-end gap-2.5 shrink-0">
              <!-- 快速改分类 -->
              <select
                :value="item.expenseCategory"
                :disabled="busy"
                aria-label="调整用车支出分类"
                class="rounded-lg border border-border bg-surface px-2.5 py-1.5 text-xs font-medium text-ink outline-none focus:border-pine cursor-pointer disabled:opacity-50"
                @change="onInlineCategoryChange(item, $event)"
              >
                <option v-for="opt in categoryOptions" :key="opt.key" :value="opt.key">
                  {{ opt.label }}
                </option>
              </select>

              <div class="text-right min-w-[92px]">
                <div class="num text-sm font-semibold text-ink">
                  {{ formatCurrency(item.amountYuan, { decimals: 2 }) }}
                </div>
                <div v-if="item.aaOffsetYuan > 0" class="num text-[10.5px] text-pine">
                  原 ¥{{ item.grossAmountYuan.toFixed(2) }} · AA冲抵 ¥{{ item.aaOffsetYuan.toFixed(2) }}
                </div>
              </div>

              <div class="flex items-center gap-1">
                <button
                  v-if="item.confidence === 'review'"
                  type="button"
                  :disabled="busy"
                  class="rounded-md border border-pine/30 bg-pine-soft/50 px-2 py-1 text-[11px] font-medium text-pine hover:bg-pine-soft cursor-pointer disabled:opacity-50"
                  title="确认当前分类"
                  @click="confirmReviewItem(item)"
                >
                  确认
                </button>
                <button
                  v-if="item.overrideId"
                  type="button"
                  :disabled="busy"
                  class="inline-flex h-7 w-7 items-center justify-center rounded-md border border-border text-ink-muted hover:text-ink hover:bg-surface-hover cursor-pointer disabled:opacity-50"
                  title="恢复自动识别"
                  @click="restoreExcludedById(item.overrideId)"
                >
                  <Undo2 class="h-3.5 w-3.5" />
                </button>
                <button
                  type="button"
                  :disabled="busy"
                  class="inline-flex h-7 w-7 items-center justify-center rounded-md border border-border text-ink-muted hover:text-rust hover:border-rust/40 cursor-pointer disabled:opacity-50"
                  title="排除（不计入现用车）"
                  @click="excludeItem(item)"
                >
                  <EyeOff class="h-3.5 w-3.5" />
                </button>
                <RouterLink
                  :to="{ path: '/ledger/transactions', query: { date: item.date } }"
                  class="inline-flex h-7 w-7 items-center justify-center rounded-md border border-border text-ink-muted hover:text-ink hover:bg-surface-hover"
                  title="在收支账本查看当日流水"
                >
                  <ArrowUpRight class="h-3.5 w-3.5" />
                </RouterLink>
              </div>
            </div>
          </div>
        </div>
      </SurfaceCard>

      <!-- 已手动排除折叠区 -->
      <SurfaceCard v-if="data.excludedItems.length > 0">
        <button
          type="button"
          class="w-full flex items-center justify-between gap-2 text-left cursor-pointer"
          @click="showExcluded = !showExcluded"
        >
          <div class="flex items-center gap-2">
            <EyeOff class="h-4 w-4 text-ink-muted" />
            <span class="text-sm font-semibold text-ink">已手动排除的流水</span>
            <span class="num text-xs text-ink-muted">{{ data.excludedItems.length }} 笔</span>
          </div>
          <component :is="showExcluded ? ChevronUp : ChevronDown" class="h-4 w-4 text-ink-muted" />
        </button>

        <div v-if="showExcluded" class="mt-3 pt-3 border-t border-border/70 divide-y divide-border/70">
          <div
            v-for="ex in data.excludedItems"
            :key="`ex-${ex.txId}-${ex.contentKey}`"
            class="py-2.5 flex items-center justify-between gap-3 text-xs"
          >
            <div class="min-w-0">
              <div class="flex items-center gap-2">
                <span class="num text-ink-secondary">{{ ex.date }}</span>
                <span class="font-medium text-ink truncate">{{ ex.counterparty || ex.item || ex.summary }}</span>
              </div>
              <div class="text-ink-muted truncate mt-0.5">{{ ex.ledgerCategory }} · {{ ex.item }}</div>
            </div>
            <div class="flex items-center gap-2 shrink-0">
              <span class="num text-ink-secondary">{{ formatCurrency(ex.amountYuan, { decimals: 2 }) }}</span>
              <button
                type="button"
                :disabled="busy"
                class="rounded-md border border-border px-2 py-1 text-[11px] font-medium text-pine hover:bg-pine-soft/50 cursor-pointer disabled:opacity-50"
                @click="restoreExcludedById(ex.overrideId)"
              >
                恢复纳入
              </button>
            </div>
          </div>
        </div>
      </SurfaceCard>
    </template>

    <!-- 弹窗 1：搜索并关联账本流水 -->
    <ModalDialog
      :open="candidatesModalOpen"
      title="从收支账本关联现用车流水"
      subtitle="适用于网购汽车用品、转账付车险或备注未含关键词的消费；关联后按内容键稳定留存，重导报表不丢失。"
      max-width-class="max-w-[720px]"
      @close="candidatesModalOpen = false"
    >
      <div class="space-y-4">
        <div class="grid grid-cols-1 sm:grid-cols-12 gap-2.5">
          <div class="sm:col-span-5">
            <label class="block text-[11px] font-medium text-ink-muted mb-1">关键词检索</label>
            <input
              v-model="candidateQuery"
              type="text"
              placeholder="商户名 / 商品 / 备注…"
              class="w-full rounded-lg border border-border bg-surface px-3 py-1.5 text-xs text-ink outline-none focus:border-pine"
              @keyup.enter="loadCandidates"
            />
          </div>
          <div class="sm:col-span-3">
            <label class="block text-[11px] font-medium text-ink-muted mb-1">月份（可选）</label>
            <input
              v-model="candidateMonth"
              type="text"
              placeholder="YYYY-MM"
              class="w-full rounded-lg border border-border bg-surface px-3 py-1.5 text-xs text-ink outline-none focus:border-pine num"
              @keyup.enter="loadCandidates"
            />
          </div>
          <div class="sm:col-span-4">
            <label class="block text-[11px] font-medium text-ink-muted mb-1">纳入时归入分类</label>
            <select
              v-model="candidateTargetCat"
              class="w-full rounded-lg border border-border bg-surface px-2.5 py-1.5 text-xs text-ink outline-none focus:border-pine"
            >
              <option v-for="opt in categoryOptions" :key="opt.key" :value="opt.key">
                {{ opt.label }}
              </option>
            </select>
          </div>
        </div>

        <div class="flex items-center justify-between gap-2">
          <span class="text-[11px] text-ink-muted">最多展示 40 条匹配支出</span>
          <button
            type="button"
            class="inline-flex items-center gap-1.5 rounded-lg bg-pine px-3 py-1.5 text-xs font-medium text-surface hover:opacity-90 cursor-pointer"
            @click="loadCandidates"
          >
            <Search class="h-3.5 w-3.5" />
            搜索流水
          </button>
        </div>

        <div v-if="candidateError" class="rounded-lg border border-rust/30 bg-rust-soft/50 px-3 py-2 text-xs text-rust">
          {{ candidateError }}
        </div>
        <div v-else-if="candidateLoading" class="py-8 text-center text-xs text-ink-muted">检索中…</div>
        <div v-else-if="candidateRows.length === 0" class="py-8 text-center text-xs text-ink-muted">
          没有匹配的支出流水，换个关键词或清空月份试试。
        </div>
        <div v-else class="divide-y divide-border/80 border border-border rounded-xl overflow-hidden">
          <div
            v-for="row in candidateRows"
            :key="`${row.txId}-${row.contentKey}`"
            class="px-3.5 py-2.5 flex items-center justify-between gap-3 bg-surface hover:bg-canvas/50"
          >
            <div class="min-w-0 flex-1">
              <div class="flex flex-wrap items-center gap-1.5">
                <span class="num text-[11px] text-ink-secondary">{{ row.date }}</span>
                <span class="text-[10.5px] rounded bg-surface-muted px-1.5 py-0.5 text-ink-muted">
                  {{ row.ledgerCategory }}
                </span>
                <StatusBadge v-if="row.status === 'included'" tone="pine">
                  已在：{{ row.expenseCategoryLabel }}
                </StatusBadge>
                <StatusBadge v-else-if="row.status === 'excluded'" tone="rust">已排除</StatusBadge>
              </div>
              <div class="text-xs font-medium text-ink truncate mt-0.5">
                {{ row.counterparty || row.summary || row.item }}
              </div>
              <div v-if="row.item" class="text-[11px] text-ink-muted truncate">{{ row.item }}</div>
            </div>

            <div class="flex items-center gap-2 shrink-0">
              <span class="num text-xs font-semibold text-ink">{{ formatCurrency(row.amountYuan, { decimals: 2 }) }}</span>
              <button
                v-if="row.status === 'excluded' && row.overrideId"
                type="button"
                class="rounded-md border border-border px-2.5 py-1 text-[11px] font-medium text-pine hover:bg-pine-soft/50 cursor-pointer"
                @click="restoreExcludedById(row.overrideId, row)"
              >
                恢复
              </button>
              <button
                v-else
                type="button"
                class="rounded-md border border-pine/30 bg-pine-soft/50 px-2.5 py-1 text-[11px] font-medium text-pine hover:bg-pine-soft cursor-pointer"
                @click="includeCandidate(row)"
              >
                {{ row.status === 'included' ? '改类' : '纳入' }}
              </button>
            </div>
          </div>
        </div>
      </div>
    </ModalDialog>

    <!-- 弹窗 2：现用车设置与自定义识别规则 -->
    <ModalDialog
      :open="configModalOpen"
      title="现用车手账设置"
      subtitle="配置当前车辆档案、起算日期与里程口径，并按需补充你账本里的自定义类目或识别关键词。"
      max-width-class="max-w-[640px]"
      @close="configModalOpen = false"
    >
      <div class="space-y-4">
        <div v-if="configError" class="rounded-lg border border-rust/30 bg-rust-soft/50 px-3 py-2 text-xs text-rust">
          {{ configError }}
        </div>

        <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <label class="space-y-1 text-xs">
            <span class="font-medium text-ink-secondary">现用车名称</span>
            <input
              v-model="configForm.vehicleName"
              type="text"
              placeholder="如：现役代步燃油车"
              class="w-full rounded-lg border border-border bg-surface px-3 py-1.5 text-ink outline-none focus:border-pine"
            />
          </label>
          <label class="space-y-1 text-xs">
            <span class="font-medium text-ink-secondary">车牌/简称（仅本机保存，可选）</span>
            <input
              v-model="configForm.plateLabel"
              type="text"
              placeholder="如：主力车"
              class="w-full rounded-lg border border-border bg-surface px-3 py-1.5 text-ink outline-none focus:border-pine"
            />
          </label>
          <label class="space-y-1 text-xs">
            <span class="font-medium text-ink-secondary">动力类型</span>
            <select
              v-model="configForm.powerKind"
              class="w-full rounded-lg border border-border bg-surface px-3 py-1.5 text-ink outline-none focus:border-pine"
            >
              <option value="ice">燃油 ICE</option>
              <option value="phev">插混 / 增程 PHEV</option>
              <option value="bev">纯电 BEV</option>
            </select>
          </label>
          <label class="space-y-1 text-xs">
            <span class="font-medium text-ink-secondary">起算日期（避免混入旧车）</span>
            <input
              v-model="configForm.startDate"
              type="text"
              placeholder="YYYY-MM-DD（留空则不限）"
              class="w-full rounded-lg border border-border bg-surface px-3 py-1.5 text-ink outline-none focus:border-pine num"
            />
          </label>
          <label class="space-y-1 text-xs">
            <span class="font-medium text-ink-secondary">区间起始里程（km，可选）</span>
            <input
              v-model="configForm.odometerStartText"
              type="text"
              inputmode="numeric"
              placeholder="如：32000"
              class="w-full rounded-lg border border-border bg-surface px-3 py-1.5 text-ink outline-none focus:border-pine num"
            />
          </label>
          <label class="space-y-1 text-xs">
            <span class="font-medium text-ink-secondary">当前表显里程（km，可选）</span>
            <input
              v-model="configForm.odometerCurrentText"
              type="text"
              inputmode="numeric"
              placeholder="如：40500"
              class="w-full rounded-lg border border-border bg-surface px-3 py-1.5 text-ink outline-none focus:border-pine num"
            />
          </label>
          <label class="space-y-1 text-xs sm:col-span-2">
            <span class="font-medium text-ink-secondary">现用车月预算（元/月，0 表示直接对比沙盘预估月均）</span>
            <input
              v-model.number="configForm.monthlyBudgetYuan"
              type="number"
              min="0"
              step="50"
              class="w-full rounded-lg border border-border bg-surface px-3 py-1.5 text-ink outline-none focus:border-pine num"
            />
          </label>
        </div>

        <div class="pt-3 border-t border-border/70 space-y-3">
          <label class="block space-y-1 text-xs">
            <span class="font-medium text-ink-secondary">额外直接纳入的账本类目（逗号分隔）</span>
            <input
              v-model="configForm.includeCategoriesText"
              type="text"
              placeholder="如：车辆保养，车务杂费"
              class="w-full rounded-lg border border-border bg-surface px-3 py-1.5 text-ink outline-none focus:border-pine"
            />
          </label>
          <label class="block space-y-1 text-xs">
            <span class="font-medium text-ink-secondary">自定义排除关键词（逗号分隔）</span>
            <input
              v-model="configForm.excludeKeywordsText"
              type="text"
              placeholder="如：公司报销，帮朋友垫付"
              class="w-full rounded-lg border border-border bg-surface px-3 py-1.5 text-ink outline-none focus:border-pine"
            />
          </label>

          <div class="space-y-2">
            <div class="flex items-center justify-between gap-2">
              <span class="text-xs font-medium text-ink-secondary">自定义关键词归类规则</span>
              <button
                type="button"
                class="inline-flex items-center gap-1 rounded-md border border-border px-2 py-1 text-[11px] font-medium text-pine hover:bg-pine-soft/50 cursor-pointer"
                @click="addCustomRuleRow"
              >
                <Plus class="h-3 w-3" />
                新增规则
              </button>
            </div>
            <div v-if="configForm.customRules.length === 0" class="text-[11px] text-ink-muted">
              暂无自定义规则。内置已覆盖加油、充电、洗车美容、保养、维修、停车、保险、高速过路、年检税费、违章/代驾/救援、用品配件。
            </div>
            <div
              v-for="(rule, idx) in configForm.customRules"
              :key="idx"
              class="flex items-center gap-2"
            >
              <input
                v-model="rule.keyword"
                type="text"
                placeholder="关键词（如：某洗车店）"
                class="flex-1 rounded-lg border border-border bg-surface px-2.5 py-1.5 text-xs text-ink outline-none focus:border-pine"
              />
              <select
                v-model="rule.category"
                class="w-36 rounded-lg border border-border bg-surface px-2 py-1.5 text-xs text-ink outline-none focus:border-pine"
              >
                <option v-for="opt in categoryOptions" :key="opt.key" :value="opt.key">
                  {{ opt.label }}
                </option>
              </select>
              <button
                type="button"
                class="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-border text-ink-muted hover:text-rust cursor-pointer"
                aria-label="删除规则"
                @click="removeCustomRuleRow(idx)"
              >
                <Trash2 class="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        </div>
      </div>

      <template #footer>
        <button
          type="button"
          class="rounded-lg border border-border px-3.5 py-1.5 text-xs font-medium text-ink-secondary hover:text-ink cursor-pointer"
          @click="configModalOpen = false"
        >
          取消
        </button>
        <button
          type="button"
          :disabled="busy"
          class="rounded-lg bg-pine px-4 py-1.5 text-xs font-medium text-surface hover:opacity-90 cursor-pointer disabled:opacity-50"
          @click="submitConfig"
        >
          保存设置
        </button>
      </template>
    </ModalDialog>
  </div>
</template>
