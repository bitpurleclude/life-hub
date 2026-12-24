<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { keepPreviousData, useQuery } from '@tanstack/vue-query'
import { ArrowRight, ArrowUpRight, BarChart3, ChevronDown, ChevronUp, Table2, TrendingDown, TrendingUp } from 'lucide-vue-next'
import { fetchLedgerMonth, fetchLedgerOverview } from '@/api'
import { LEDGER_QUERY_KEYS } from '@/composables/useLedgerMutations'
import { useRouteQueryState } from '@/framework/composables/useRouteQueryState'
import PageFrame from '@/framework/components/PageFrame.vue'
import { MODULE_PATHS } from '@/framework/modules'
import SurfaceCard from '@/components/ui/SurfaceCard.vue'
import MetricCard from '@/components/ui/MetricCard.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import CashflowBarChart from '@/components/charts/CashflowBarChart.vue'
import CategoryDonutChart from '@/components/charts/CategoryDonutChart.vue'
import { formatCurrency, formatMonthLabel, formatPercent, getCurrentYearMonth } from '@/utils/format'
import {
  CATEGORY_PREVIEW_LIMIT,
  DEFAULT_RECENT_MONTHS,
  extractYears,
  resolveCashflowWindow,
  shouldShowRangeControls,
  splitCategories,
  type CashflowRangeMode,
  type YearlyCashflowPoint,
} from './overviewUtils'

const router = useRouter()

const monthlySectionRef = ref<HTMLElement | null>(null)
const {
  state: selectedMonth,
  setState: setSelectedMonthQuery,
  hasInitialQuery,
} = useRouteQueryState('month', {
  defaultValue: getCurrentYearMonth(),
})
const hasUserPicked = ref<boolean>(hasInitialQuery)

watch(selectedMonth, () => {
  if (hasInitialQuery) hasUserPicked.value = true
})

const excludeTrips = ref(false)

const { data, isLoading, error, refetch } = useQuery({
  queryKey: computed(() => LEDGER_QUERY_KEYS.overviewWithTrips(excludeTrips.value)),
  queryFn: () => fetchLedgerOverview({ excludeTrips: excludeTrips.value }),
  placeholderData: keepPreviousData,
})

const {
  data: monthData,
  isLoading: monthLoading,
  isFetching: monthFetching,
  error: monthError,
  refetch: refetchMonth,
} = useQuery({
  queryKey: computed(() => LEDGER_QUERY_KEYS.month(selectedMonth.value, excludeTrips.value)),
  queryFn: () => fetchLedgerMonth(selectedMonth.value, { excludeTrips: excludeTrips.value }),
  placeholderData: keepPreviousData,
})

watch(
  () => data.value?.monthly,
  (monthly) => {
    if (!monthly || monthly.length === 0 || hasUserPicked.value) return
    if (!monthly.some((m) => m.month === selectedMonth.value)) {
      selectedMonth.value = monthly[monthly.length - 1]!.month
    }
  },
  { immediate: true },
)

watch(monthData, (val) => {
  if (!val || hasUserPicked.value) return
  if (val.availableMonths.length > 0 && !val.availableMonths.includes(selectedMonth.value)) {
    selectedMonth.value = val.availableMonths[val.availableMonths.length - 1]!
  }
})

const chartColors = ['--chart-1', '--chart-2', '--chart-3', '--chart-4', '--chart-5', '--chart-6']

const cashflowViewMode = ref<'chart' | 'table'>('chart')
const cashflowRangeMode = ref<CashflowRangeMode>({ kind: 'recent' })
const categoriesExpanded = ref(false)

const netSavings = computed(() => data.value?.totals.netYuan ?? 0)
const savingsRate = computed(() => data.value?.totals.savingsRate ?? null)

const allMonthly = computed(() => data.value?.monthly ?? [])
const availableYears = computed(() => extractYears(allMonthly.value))
const showRangeControls = computed(() => shouldShowRangeControls(allMonthly.value))
const recentLabel = computed(() =>
  allMonthly.value.length > DEFAULT_RECENT_MONTHS ? `近 ${DEFAULT_RECENT_MONTHS} 月` : '全部月份',
)

const cashflowWindow = computed(() => {
  const mode = cashflowRangeMode.value
  if (mode.kind === 'year' && !availableYears.value.includes(mode.year)) {
    return resolveCashflowWindow(allMonthly.value, { kind: 'recent' })
  }
  return resolveCashflowWindow(allMonthly.value, mode)
})

const selectedYearFilter = computed(() => {
  const mode = cashflowRangeMode.value
  return mode.kind === 'year' && availableYears.value.includes(mode.year) ? String(mode.year) : ''
})

const chartActiveKey = computed(() =>
  cashflowWindow.value.isYearly ? selectedMonth.value.slice(0, 4) : selectedMonth.value,
)

const tableRows = computed(() => [...cashflowWindow.value.points].reverse())

const cashflowFooterNote = computed(() => {
  const win = cashflowWindow.value
  if (win.totalMonths === 0) return ''
  if (win.isYearly) {
    return `按自然年汇总（共 ${win.points.length} 年 / ${win.totalMonths} 个月）· 点击年份可钻取该年逐月`
  }
  if (win.truncated) {
    return `当前展示 ${win.rangeLabel}（共 ${win.totalMonths} 个月），切换「按年汇总」或选年份可回看历史`
  }
  return `当前展示 ${win.rangeLabel} · 共 ${win.points.length} 个月`
})

const categorySplit = computed(() =>
  splitCategories(data.value?.byCategory ?? [], categoriesExpanded.value),
)

const availableMonths = computed(() => {
  if (monthData.value?.availableMonths?.length) return monthData.value.availableMonths
  if (data.value?.monthly?.length) return data.value.monthly.map((m) => m.month)
  return [selectedMonth.value]
})

const donutSlices = computed(() =>
  (monthData.value?.byCategory ?? []).map((c, idx) => ({
    id: c.key,
    label: c.label,
    amount: c.amountYuan,
    ratio: c.ratio,
    colorToken: chartColors[idx % chartColors.length],
  })),
)

function selectMonth(month: string, scrollIntoView = false) {
  hasUserPicked.value = true
  setSelectedMonthQuery(month)
  if (scrollIntoView) {
    monthlySectionRef.value?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }
}

function handleCashflowSelect(key: string) {
  if (cashflowWindow.value.isYearly) {
    const year = Number(key)
    if (Number.isInteger(year)) {
      cashflowRangeMode.value = { kind: 'year', year }
    }
    return
  }
  selectMonth(key, true)
}

function handleYearFilterChange(val: string) {
  if (!val) {
    cashflowRangeMode.value = { kind: 'recent' }
    return
  }
  const year = Number(val)
  if (Number.isInteger(year)) {
    cashflowRangeMode.value = { kind: 'year', year }
  }
}

function rowMonthCount(row: (typeof tableRows.value)[number]): number | null {
  return 'monthCount' in row ? (row as YearlyCashflowPoint).monthCount : null
}
</script>

<template>
  <PageFrame
    eyebrow="收支账本 · 总览与月度分析"
    title="收支总览与月度分析"
    :subtitle="
      data
        ? `统计区间：${data.fromMonth ?? '—'} 至 ${data.toMonth ?? '—'}${
            (data.excludedTripCount ?? 0) > 0
              ? excludeTrips
                ? ` · 已剔除旅行 ${data.excludedTripCount} 笔 / ${formatCurrency(data.excludedTripExpenseYuan ?? 0)}（日常稳态口径）`
                : ` · 含旅行 ${data.excludedTripCount} 笔 / ${formatCurrency(data.excludedTripExpenseYuan ?? 0)}`
              : ''
          } · 点击任意月份柱状图或表格行即可原地切换下方单月深度分析`
        : '正在加载收支总览…'
    "
    :loading="isLoading && !data"
    :error="error"
    @retry="refetch()"
  >
    <template #actions>
      <div
        class="inline-flex items-center rounded-lg border border-border bg-surface p-0.5 text-xs"
        role="group"
        aria-label="旅行口径切换"
      >
        <button
          type="button"
          class="rounded-md px-2.5 py-1.5 font-medium transition-colors cursor-pointer"
          :class="!excludeTrips ? 'bg-pine text-surface' : 'text-ink-secondary hover:text-ink'"
          @click="excludeTrips = false"
        >
          含旅行
        </button>
        <button
          type="button"
          class="rounded-md px-2.5 py-1.5 font-medium transition-colors cursor-pointer"
          :class="excludeTrips ? 'bg-pine text-surface' : 'text-ink-secondary hover:text-ink'"
          @click="excludeTrips = true"
        >
          剔除旅行
        </button>
      </div>
      <button
        type="button"
        class="rounded-lg border border-border bg-surface px-3 py-2 text-xs font-medium text-ink hover:bg-surface-hover cursor-pointer"
        @click="router.push(MODULE_PATHS.ledgerTrips)"
      >
        旅行账本
      </button>
      <button
        type="button"
        class="rounded-lg border border-border bg-surface px-3 py-2 text-xs font-medium text-ink hover:bg-surface-hover cursor-pointer"
        @click="router.push(MODULE_PATHS.ledgerTransactions)"
      >
        查看交易明细
      </button>
      <button
        type="button"
        class="rounded-lg bg-pine px-3.5 py-2 text-xs font-medium text-surface hover:bg-pine-hover cursor-pointer"
        @click="router.push(MODULE_PATHS.ledgerImport)"
      >
        导入账单
      </button>
    </template>

    <template v-if="data">
      <!-- 1. 全区间核心 KPI -->
      <div class="grid grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4">
        <MetricCard
          label="区间总收入"
          :value="formatCurrency(data.totals.incomeYuan)"
          value-class="text-pine"
          :hint="
            data.totals.balanceClosingYuan !== null && data.totals.balanceClosingYuan !== undefined
              ? `期末参考余额 ${formatCurrency(data.totals.balanceClosingYuan)}`
              : '不含内部划转'
          "
        />
        <MetricCard
          label="区间总支出"
          :value="formatCurrency(data.totals.spendYuan)"
          value-class="text-rust"
          :hint="`划转对冲 ${formatCurrency(data.totals.transferOutYuan, { decimals: 0 })}`"
        />
        <MetricCard
          label="区间净结余"
          :value="formatCurrency(netSavings, { showSign: true })"
          :hint="savingsRate !== null ? `综合储蓄率 ${formatPercent(savingsRate)}` : '暂无收入记录'"
        />
        <MetricCard
          label="待确认归类"
          :value="`${data.pendingCount} 笔`"
          :value-class="data.pendingCount > 0 ? 'text-amber' : 'text-pine'"
        >
          <template #footer>
            <button
              type="button"
              class="inline-flex items-center gap-1 text-pine font-medium hover:underline cursor-pointer"
              @click="router.push(MODULE_PATHS.ledgerPending)"
            >
              前往逐条确认
              <ArrowRight class="h-3 w-3" />
            </button>
          </template>
        </MetricCard>
      </div>

      <!-- 2. 全区间月度趋势 + 分类汇总（items-start 避免单侧展开拉空另一侧） -->
      <div class="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        <SurfaceCard class="lg:col-span-7">
          <div class="flex flex-wrap items-start justify-between gap-2 mb-3">
            <div>
              <h2 class="text-[15px] font-semibold text-ink">月度收支对照</h2>
              <p class="text-xs text-ink-muted mt-0.5">
                {{ cashflowWindow.isYearly ? '点击年份柱或行，钻取该年逐月对照' : '点击任意月份柱子或行，原地联动下方单月分析' }}
              </p>
            </div>
            <StatusBadge tone="pine">当前：{{ selectedMonth }}</StatusBadge>
          </div>

          <div class="flex flex-wrap items-center justify-between gap-2 mb-3">
            <div v-if="showRangeControls" class="flex flex-wrap items-center gap-1.5">
              <div class="inline-flex rounded-lg bg-surface-muted p-0.5 text-xs">
                <button
                  type="button"
                  class="rounded-md px-2.5 py-1 font-medium transition-colors cursor-pointer"
                  :class="cashflowRangeMode.kind === 'recent' ? 'bg-surface text-ink shadow-xs' : 'text-ink-secondary hover:text-ink'"
                  :aria-pressed="cashflowRangeMode.kind === 'recent'"
                  @click="cashflowRangeMode = { kind: 'recent' }"
                >
                  {{ recentLabel }}
                </button>
                <button
                  type="button"
                  class="rounded-md px-2.5 py-1 font-medium transition-colors cursor-pointer"
                  :class="cashflowRangeMode.kind === 'yearly' ? 'bg-surface text-ink shadow-xs' : 'text-ink-secondary hover:text-ink'"
                  :aria-pressed="cashflowRangeMode.kind === 'yearly'"
                  @click="cashflowRangeMode = { kind: 'yearly' }"
                >
                  按年汇总
                </button>
              </div>
              <select
                :value="selectedYearFilter"
                aria-label="按年份筛选"
                class="num rounded-lg border px-2 py-1 text-xs font-medium focus:outline-none focus:border-pine cursor-pointer transition-colors"
                :class="selectedYearFilter ? 'border-pine bg-pine-soft/45 text-pine' : 'border-border bg-surface text-ink-secondary hover:text-ink'"
                @change="handleYearFilterChange(($event.target as HTMLSelectElement).value)"
              >
                <option value="">按年份…</option>
                <option v-for="y in availableYears" :key="y" :value="String(y)">
                  {{ y }} 年
                </option>
              </select>
            </div>
            <div v-else class="num text-xs text-ink-muted">
              {{ availableYears[0] ? `${availableYears[0]} 年 · ` : '' }}共 {{ allMonthly.length }} 个月
            </div>

            <div class="inline-flex rounded-lg bg-surface-muted p-0.5 text-xs shrink-0">
              <button
                type="button"
                class="inline-flex items-center gap-1 rounded-md px-2.5 py-1 font-medium transition-colors cursor-pointer"
                :class="cashflowViewMode === 'chart' ? 'bg-surface text-ink shadow-xs' : 'text-ink-secondary hover:text-ink'"
                :aria-pressed="cashflowViewMode === 'chart'"
                @click="cashflowViewMode = 'chart'"
              >
                <BarChart3 class="h-3.5 w-3.5" />
                柱图
              </button>
              <button
                type="button"
                class="inline-flex items-center gap-1 rounded-md px-2.5 py-1 font-medium transition-colors cursor-pointer"
                :class="cashflowViewMode === 'table' ? 'bg-surface text-ink shadow-xs' : 'text-ink-secondary hover:text-ink'"
                :aria-pressed="cashflowViewMode === 'table'"
                @click="cashflowViewMode = 'table'"
              >
                <Table2 class="h-3.5 w-3.5" />
                明细
              </button>
            </div>
          </div>

          <CashflowBarChart
            v-if="cashflowViewMode === 'chart'"
            :data="cashflowWindow.points"
            :height="240"
            :active-month="chartActiveKey"
            :click-hint="cashflowWindow.isYearly ? '点击年份柱查看该年各月' : '点击月份柱可钻取月度分析'"
            clickable
            @select-month="handleCashflowSelect"
          />

          <div v-else class="max-h-[288px] overflow-auto rounded-lg border border-border/70">
            <table class="w-full min-w-[440px] text-xs border-collapse">
              <thead class="sticky top-0 z-10 bg-surface-muted/95 text-ink-muted border-b border-border">
                <tr>
                  <th class="py-2 pl-3 pr-2 text-left font-medium">{{ cashflowWindow.isYearly ? '年份' : '月份' }}</th>
                  <th class="py-2 px-2 text-right font-medium">收入</th>
                  <th class="py-2 px-2 text-right font-medium">支出</th>
                  <th class="py-2 px-2 text-right font-medium">净结余</th>
                  <th class="py-2 pl-2 pr-3 text-right font-medium">笔数</th>
                </tr>
              </thead>
              <tbody class="divide-y divide-border/70">
                <tr
                  v-for="row in tableRows"
                  :key="row.month"
                  class="cursor-pointer transition-colors"
                  :class="row.month === chartActiveKey ? 'bg-pine-soft/45' : 'hover:bg-surface-hover'"
                  @click="handleCashflowSelect(row.month)"
                >
                  <td class="py-2.5 pl-3 pr-2 num font-medium text-ink">
                    {{ cashflowWindow.isYearly ? `${row.month} 年` : row.month }}
                    <span v-if="rowMonthCount(row) !== null" class="ml-1 text-[10px] font-normal text-ink-muted">
                      {{ rowMonthCount(row) }} 月
                    </span>
                    <span v-if="row.month === chartActiveKey" class="ml-1 text-[10px] text-pine">●</span>
                  </td>
                  <td class="py-2.5 px-2 num text-right text-pine">{{ formatCurrency(row.incomeYuan, { decimals: 0 }) }}</td>
                  <td class="py-2.5 px-2 num text-right text-rust">{{ formatCurrency(row.expenseYuan, { decimals: 0 }) }}</td>
                  <td class="py-2.5 px-2 num text-right font-medium text-ink">{{ formatCurrency(row.netYuan, { decimals: 0, showSign: true }) }}</td>
                  <td class="py-2.5 pl-2 pr-3 num text-right text-ink-muted">{{ row.txCount }}</td>
                </tr>
              </tbody>
            </table>
          </div>

          <p v-if="cashflowFooterNote" class="num mt-3 pt-2.5 border-t border-border/70 text-[11px] text-ink-muted">
            {{ cashflowFooterNote }}
          </p>
        </SurfaceCard>

        <SurfaceCard class="lg:col-span-5">
          <div class="flex items-start justify-between gap-2 mb-4">
            <div>
              <h2 class="text-[15px] font-semibold text-ink">区间分类支出汇总</h2>
              <p class="text-xs text-ink-muted mt-0.5">按支出金额降序，点击可筛选该类明细</p>
            </div>
            <span class="num text-xs text-ink-muted shrink-0">共 {{ data.byCategory.length }} 类</span>
          </div>

          <ul
            class="space-y-2.5"
            :class="categoriesExpanded && categorySplit.collapsible ? 'max-h-[460px] overflow-y-auto pr-1' : ''"
          >
            <li
              v-for="(cat, idx) in categorySplit.visible"
              :key="cat.key"
              class="group cursor-pointer"
              @click="router.push({ path: MODULE_PATHS.ledgerTransactions, query: { category: cat.key } })"
            >
              <div class="flex items-center justify-between gap-2 text-xs mb-1">
                <div class="flex items-center gap-2 min-w-0">
                  <span
                    class="h-2.5 w-2.5 rounded-xs shrink-0"
                    :style="{ backgroundColor: `var(${chartColors[idx % chartColors.length]})` }"
                  />
                  <span class="font-medium text-ink group-hover:text-pine transition-colors truncate">{{ cat.label }}</span>
                  <span class="num text-ink-muted shrink-0">{{ cat.count }} 笔</span>
                </div>
                <div class="num flex items-center gap-2.5 shrink-0">
                  <span class="text-ink-muted">{{ formatPercent(cat.ratio) }}</span>
                  <span class="font-semibold text-ink">{{ formatCurrency(cat.amountYuan) }}</span>
                </div>
              </div>
              <div class="h-1.5 w-full rounded-full bg-surface-muted overflow-hidden">
                <div
                  class="h-full rounded-full transition-all duration-200"
                  :style="{
                    width: `${Math.max(2, cat.ratio * 100)}%`,
                    backgroundColor: `var(${chartColors[idx % chartColors.length]})`,
                  }"
                />
              </div>
            </li>
          </ul>

          <button
            v-if="categorySplit.collapsible && !categoriesExpanded"
            type="button"
            class="mt-3 pt-2.5 border-t border-dashed border-border w-full text-left group cursor-pointer"
            :aria-expanded="categoriesExpanded"
            @click="categoriesExpanded = true"
          >
            <div class="flex items-center justify-between gap-2 text-xs mb-1">
              <div class="flex items-center gap-2 min-w-0">
                <span class="h-2.5 w-2.5 rounded-xs shrink-0 bg-ink-muted/50" />
                <span class="font-medium text-ink-secondary group-hover:text-pine transition-colors truncate">
                  其余 {{ categorySplit.hiddenCount }} 类
                </span>
                <span class="num text-ink-muted shrink-0">{{ categorySplit.hiddenTxCount }} 笔</span>
              </div>
              <div class="num flex items-center gap-2.5 shrink-0">
                <span class="text-ink-muted">{{ formatPercent(categorySplit.hiddenRatio) }}</span>
                <span class="font-medium text-ink-secondary">{{ formatCurrency(categorySplit.hiddenAmountYuan) }}</span>
              </div>
            </div>
            <div class="h-1.5 w-full rounded-full bg-surface-muted overflow-hidden">
              <div
                class="h-full rounded-full bg-ink-muted/45 transition-all duration-200"
                :style="{ width: `${Math.max(2, categorySplit.hiddenRatio * 100)}%` }"
              />
            </div>
            <div class="mt-2 inline-flex items-center gap-1 text-[11px] font-medium text-pine group-hover:underline">
              展开全部 {{ data.byCategory.length }} 类
              <ChevronDown class="h-3.5 w-3.5" />
            </div>
          </button>

          <button
            v-else-if="categorySplit.collapsible"
            type="button"
            class="mt-3 pt-2.5 border-t border-border/70 w-full flex items-center justify-center gap-1 text-xs font-medium text-pine hover:underline cursor-pointer"
            :aria-expanded="categoriesExpanded"
            @click="categoriesExpanded = false"
          >
            收起至前 {{ CATEGORY_PREVIEW_LIMIT }} 类
            <ChevronUp class="h-3.5 w-3.5" />
          </button>
        </SurfaceCard>
      </div>

      <!-- 3. 单月深度分析（原地联动，无需跳页） -->
      <section ref="monthlySectionRef" class="pt-2 space-y-5 scroll-mt-4">
        <div class="flex flex-wrap items-center justify-between gap-3 pb-3 border-b border-border">
          <div>
            <h2 class="font-editorial text-lg font-semibold text-ink">
              单月深度分析 · {{ formatMonthLabel(selectedMonth) }}
            </h2>
            <p class="text-xs text-ink-muted mt-0.5">
              环比变化、支出分类构成、支付渠道构成与当月大额消费 Top 5
            </p>
          </div>
          <div class="flex flex-wrap items-center gap-2">
            <select
              :value="selectedMonth"
              aria-label="选择分析月份"
              class="num rounded-lg border border-border bg-surface px-3 py-1.5 text-xs font-medium text-ink focus:outline-none focus:border-pine cursor-pointer"
              @change="selectMonth(($event.target as HTMLSelectElement).value)"
            >
              <option v-for="m in [...availableMonths].reverse()" :key="m" :value="m">
                {{ formatMonthLabel(m) }}
              </option>
            </select>
            <button
              type="button"
              class="inline-flex items-center gap-1 rounded-lg border border-border bg-surface px-3 py-1.5 text-xs font-medium text-pine hover:border-pine cursor-pointer"
              @click="router.push({ path: MODULE_PATHS.ledgerTransactions, query: { month: selectedMonth } })"
            >
              看当月流水
              <ArrowUpRight class="h-3.5 w-3.5" />
            </button>
          </div>
        </div>

        <div v-if="monthError" class="rounded-xl border border-rust/30 bg-rust-soft/60 p-4 flex items-center justify-between gap-3 text-xs text-rust">
          <span>加载 {{ formatMonthLabel(selectedMonth) }} 详情失败</span>
          <button type="button" class="underline cursor-pointer" @click="refetchMonth()">重试</button>
        </div>

        <div v-else-if="monthLoading && !monthData" class="grid grid-cols-1 sm:grid-cols-3 gap-4">
          <div v-for="i in 3" :key="i" class="h-24 rounded-xl bg-surface-muted animate-pulse" />
        </div>

        <div
          v-else-if="monthData"
          class="space-y-5 transition-opacity duration-150"
          :class="monthFetching ? 'opacity-70' : 'opacity-100'"
        >
          <div class="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <MetricCard
              label="本月收入"
              :value="formatCurrency(monthData.incomeYuan)"
              value-class="text-pine"
              :hint="monthData.prevIncomeYuan !== null && monthData.prevIncomeYuan !== undefined ? `上月 ${formatCurrency(monthData.prevIncomeYuan)}` : undefined"
            >
              <template v-if="monthData.incomeMomRatio !== null && monthData.incomeMomRatio !== undefined" #badge>
                <StatusBadge :tone="monthData.incomeMomRatio >= 0 ? 'pine' : 'amber'">
                  环比 {{ formatPercent(monthData.incomeMomRatio, { showSign: true }) }}
                </StatusBadge>
              </template>
            </MetricCard>

            <MetricCard
              label="本月支出"
              :value="formatCurrency(monthData.expenseYuan)"
              value-class="text-rust"
              :hint="monthData.prevExpenseYuan !== null && monthData.prevExpenseYuan !== undefined ? `上月 ${formatCurrency(monthData.prevExpenseYuan)}` : undefined"
            >
              <template v-if="monthData.expenseMomRatio !== null && monthData.expenseMomRatio !== undefined" #badge>
                <StatusBadge :tone="monthData.expenseMomRatio <= 0 ? 'pine' : 'rust'">
                  <component :is="monthData.expenseMomRatio <= 0 ? TrendingDown : TrendingUp" class="h-3 w-3" />
                  环比 {{ formatPercent(monthData.expenseMomRatio, { showSign: true }) }}
                </StatusBadge>
              </template>
            </MetricCard>

            <MetricCard
              label="本月净结余"
              :value="formatCurrency(monthData.netYuan, { showSign: true })"
              :hint="monthData.savingsRate !== null && monthData.savingsRate !== undefined ? `储蓄率 ${formatPercent(monthData.savingsRate)}` : undefined"
            />
          </div>

          <div class="grid grid-cols-1 lg:grid-cols-12 gap-5">
            <SurfaceCard class="lg:col-span-7">
              <div class="mb-4">
                <h3 class="text-[15px] font-semibold text-ink">当月支出分类构成</h3>
                <p class="text-xs text-ink-muted mt-0.5">悬停扇区或图例查看单类金额与占比</p>
              </div>
              <CategoryDonutChart
                :slices="donutSlices"
                :total-amount="monthData.expenseYuan"
                center-label="本月支出"
              />
            </SurfaceCard>

            <SurfaceCard class="lg:col-span-5">
              <div class="mb-4">
                <h3 class="text-[15px] font-semibold text-ink">支付平台构成</h3>
                <p class="text-xs text-ink-muted mt-0.5">各渠道消费占比与笔数</p>
              </div>
              <ul class="space-y-4">
                <li v-for="p in monthData.byPlatform" :key="p.key">
                  <div class="flex items-center justify-between text-xs mb-1.5">
                    <span class="font-medium text-ink">
                      {{ p.label }}
                      <span class="num text-ink-muted font-normal ml-1">{{ p.count }} 笔</span>
                    </span>
                    <span class="num">
                      <span class="text-ink-muted mr-2">{{ formatPercent(p.ratio) }}</span>
                      <strong class="text-ink">{{ formatCurrency(p.amountYuan) }}</strong>
                    </span>
                  </div>
                  <div class="h-2 w-full rounded-full bg-surface-muted overflow-hidden">
                    <div
                      class="h-full rounded-full bg-indigo/80"
                      :style="{ width: `${Math.max(3, p.ratio * 100)}%` }"
                    />
                  </div>
                </li>
              </ul>
            </SurfaceCard>
          </div>

          <div class="grid grid-cols-1 lg:grid-cols-12 gap-5">
            <SurfaceCard :padded="false" class="lg:col-span-7">
              <div class="p-4 sm:p-5 border-b border-border">
                <h3 class="text-[15px] font-semibold text-ink">分类环比对照表</h3>
              </div>
              <div class="overflow-x-auto">
                <table class="w-full min-w-[480px] border-collapse text-left text-[13px]">
                  <thead>
                    <tr class="bg-surface-muted/80 text-xs font-medium text-ink-secondary border-b border-border">
                      <th class="py-2.5 pl-4 pr-3">分类</th>
                      <th class="py-2.5 px-3 text-right">本月</th>
                      <th class="py-2.5 px-3 text-right">上月</th>
                      <th class="py-2.5 px-3 text-right">环比</th>
                      <th class="py-2.5 pl-3 pr-4 text-right">占比</th>
                    </tr>
                  </thead>
                  <tbody class="divide-y divide-border">
                    <tr
                      v-for="(c, idx) in monthData.byCategory"
                      :key="c.key"
                      class="hover:bg-surface-hover cursor-pointer"
                      @click="router.push({ path: MODULE_PATHS.ledgerTransactions, query: { month: selectedMonth, category: c.key } })"
                    >
                      <td class="py-2.5 pl-4 pr-3 font-medium text-ink flex items-center gap-2">
                        <span class="h-2.5 w-2.5 rounded-xs" :style="{ backgroundColor: `var(${chartColors[idx % chartColors.length]})` }" />
                        {{ c.label }}
                      </td>
                      <td class="py-2.5 px-3 text-right num font-semibold text-ink">{{ formatCurrency(c.amountYuan) }}</td>
                      <td class="py-2.5 px-3 text-right num text-ink-secondary">
                        {{ c.prevAmountYuan !== null && c.prevAmountYuan !== undefined ? formatCurrency(c.prevAmountYuan) : '—' }}
                      </td>
                      <td class="py-2.5 px-3 text-right num">
                        <StatusBadge v-if="c.momRatio !== null && c.momRatio !== undefined" :tone="c.momRatio <= 0 ? 'pine' : 'rust'">
                          {{ formatPercent(c.momRatio, { showSign: true }) }}
                        </StatusBadge>
                        <span v-else class="text-ink-muted">—</span>
                      </td>
                      <td class="py-2.5 pl-3 pr-4 text-right num text-ink-secondary">{{ formatPercent(c.ratio) }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </SurfaceCard>

            <SurfaceCard class="lg:col-span-5">
              <div class="mb-3.5">
                <h3 class="text-[15px] font-semibold text-ink">当月大额支出 Top 5</h3>
                <p class="text-xs text-ink-muted mt-0.5">单笔金额最高的消费记录</p>
              </div>
              <ul class="divide-y divide-border">
                <li
                  v-for="tx in monthData.topExpenses"
                  :key="tx.id"
                  class="py-3 first:pt-1 last:pb-1 flex items-start justify-between gap-3 text-xs"
                >
                  <div class="min-w-0">
                    <div class="text-sm font-medium text-ink truncate">{{ tx.counterparty || tx.summary }}</div>
                    <div class="text-ink-secondary truncate mt-0.5">{{ tx.item || tx.summary }}</div>
                    <div class="num text-[11px] text-ink-muted mt-0.5">
                      {{ tx.date }} · {{ tx.category || '未分类' }} · {{ tx.platformLabel }}
                    </div>
                  </div>
                  <div class="num text-sm font-semibold text-rust shrink-0 text-right">
                    <template v-if="tx.netAmountYuan !== null && tx.netAmountYuan !== undefined">
                      <div>{{ formatCurrency(tx.netAmountYuan) }}</div>
                      <div class="text-[11px] font-normal text-ink-muted line-through">
                        {{ formatCurrency(tx.amountYuan) }}
                      </div>
                    </template>
                    <template v-else>
                      {{ formatCurrency(tx.amountYuan) }}
                    </template>
                  </div>
                </li>
              </ul>
            </SurfaceCard>
          </div>
        </div>
      </section>
    </template>
  </PageFrame>
</template>
