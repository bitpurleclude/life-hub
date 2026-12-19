<script setup lang="ts">
import { computed, onScopeDispose, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import {
  AlertOctagon,
  ArrowRight,
  ArrowUpRight,
  Award,
  BookOpen,
  Building2,
  Calculator,
  Check,
  CheckSquare,
  Filter,
  History,
  Info,
  Radar,
  Scale,
  Sparkles,
  Square,
  Wallet,
  X,
} from 'lucide-vue-next'
import {
  fetchCarCars,
  fetchCarFinanceCustom,
  fetchCarRadar,
  fetchCarRules,
  fetchMatterContent,
  fetchTasks,
  getErrorMessage,
  patchTask,
} from '@/api'
import type { CarOut, CarTagOut } from '@/types'
import { selectDefaultCompareIds, useCarPrefsHydration } from '@/composables/useCarPrefsHydration'
import { MODULE_PATHS } from '@/framework/modules'
import PageFrame from '@/framework/components/PageFrame.vue'
import DataTable, { type TableColumn } from '@/framework/components/DataTable.vue'
import SurfaceCard from '@/components/ui/SurfaceCard.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import PercentRatioControl from '@/components/ui/PercentRatioControl.vue'
import FinalistComparePanel from '@/components/car/FinalistComparePanel.vue'
import BrandPolicyDrawer from '@/components/car/BrandPolicyDrawer.vue'
import CarRadarDrawer from '@/components/car/CarRadarDrawer.vue'
import CarFinanceOptionPicker from '@/components/car/CarFinanceOptionPicker.vue'
import CarDetailDrawer from '@/components/car/CarDetailDrawer.vue'
import CarReferenceDrawers from '@/components/car/CarReferenceDrawers.vue'
import {
  affordabilityMeta,
  alertTagClass,
  positiveTagClass,
  toneForStatus,
} from '@/components/car/carDisplayHelpers'
import { formatCurrency, formatDate, formatPercent, formatWan } from '@/utils/format'

const router = useRouter()
const queryClient = useQueryClient()

const activeStageTab = ref<'prelim' | 'finalist'>('prelim')
const onlyHuaweiBev = ref<boolean>(false)

const selectWarning = ref<string>('')
const notice = ref<{ tone: 'pine' | 'rust'; text: string } | null>(null)
const conclusionOpen = ref<boolean>(false)
const rulesOpen = ref<boolean>(false)
const brandsOpen = ref<boolean>(false)
const radarOpen = ref<boolean>(false)
const radarFocusCarId = ref<string | null>(null)
const customCalcOpen = ref<boolean>(false)
const detailCarId = ref<string | null>(null)

const {
  downPayment,
  plan,
  cashflowBasis,
  financeMode,
  financeOverrides,
  selectedCarIds,
  activeGroupFilter,
  activeBodyFilter,
  activeBrandFilter,
  activeStageFilter,
  setCarFinanceOverride,
  resetFinanceOverrides,
  bindCarsData,
} = useCarPrefsHydration({
  onSaveError: (err) => {
    notice.value = { tone: 'rust', text: `保存对比与筛选偏好失败：${getErrorMessage(err)}` }
  },
})

const debouncedDownPayment = ref<number>(downPayment.value)
let downPaymentTimer: ReturnType<typeof setTimeout> | null = null
watch(downPayment, (next) => {
  if (downPaymentTimer !== null) clearTimeout(downPaymentTimer)
  downPaymentTimer = setTimeout(() => {
    downPaymentTimer = null
    debouncedDownPayment.value = next
  }, 120)
})
onScopeDispose(() => {
  if (downPaymentTimer !== null) clearTimeout(downPaymentTimer)
})

const customForm = reactive({
  priceYuan: 150000,
  upkeepMonthlyYuan: 700,
  interestFree: false,
})

const financeOverridesJson = computed(() =>
  Object.keys(financeOverrides.value).length > 0 ? JSON.stringify(financeOverrides.value) : undefined,
)

const hasFinanceOverrides = computed(() => Object.keys(financeOverrides.value).length > 0)

const { data: carsData, isLoading, error, refetch, isFetching: isCarsFetching } = useQuery({
  queryKey: computed(() => [
    'car-cars',
    debouncedDownPayment.value,
    plan.value,
    cashflowBasis.value,
    financeMode.value,
    financeOverridesJson.value,
  ]),
  queryFn: ({ signal }) =>
    fetchCarCars(
      {
        downPayment: debouncedDownPayment.value,
        plan: plan.value,
        cashflowBasis: cashflowBasis.value,
        financeMode: financeMode.value,
        ...(financeOverridesJson.value ? { financeOverridesJson: financeOverridesJson.value } : {}),
      },
      signal,
    ),
  placeholderData: keepPreviousData,
})

bindCarsData(carsData)

const carDownPaymentPresets = computed(() => {
  const base = [0, 0.15, 0.2, ...(carsData.value?.downPaymentOptions ?? [0.3, 0.4, 0.5]), 1]
  return Array.from(new Set(base.map((v) => Math.round(v * 1000) / 1000))).sort((a, b) => a - b)
})

const { data: rulesData } = useQuery({
  queryKey: ['car-rules'],
  queryFn: fetchCarRules,
})

const { data: radarData, refetch: refetchRadar } = useQuery({
  queryKey: computed(() => ['car-radar', debouncedDownPayment.value, plan.value]),
  queryFn: ({ signal }) =>
    fetchCarRadar(
      {
        downPayment: debouncedDownPayment.value,
        plan: plan.value,
      },
      signal,
    ),
  placeholderData: keepPreviousData,
  refetchInterval: (query) => (query.state.data?.status.isRunning ? 4000 : false),
})

const { data: contentData } = useQuery({
  queryKey: ['matter-content', 'car'],
  queryFn: () => fetchMatterContent('car'),
})

const { data: tasksData } = useQuery({
  queryKey: ['tasks', 'car'],
  queryFn: () => fetchTasks('car', 'all'),
})

const { data: customFinance } = useQuery({
  queryKey: computed(() => [
    'car-finance-custom',
    customForm.priceYuan,
    customForm.upkeepMonthlyYuan,
    customForm.interestFree,
    debouncedDownPayment.value,
    plan.value,
  ]),
  queryFn: ({ signal }) =>
    fetchCarFinanceCustom(
      {
        priceYuan: Math.max(10000, customForm.priceYuan || 10000),
        upkeepMonthlyYuan: Math.max(0, customForm.upkeepMonthlyYuan || 0),
        interestFree: customForm.interestFree,
        downPayment: debouncedDownPayment.value,
        plan: plan.value,
      },
      signal,
    ),
  placeholderData: keepPreviousData,
  enabled: customCalcOpen,
})

const affordability = computed(() => carsData.value?.affordability ?? null)
const brands = computed(() => carsData.value?.brands ?? [])

const detailCar = computed<CarOut | null>(() => {
  if (!detailCarId.value || !carsData.value) return null
  return carsData.value.cars.find((c) => c.id === detailCarId.value) ?? null
})

function positiveTags(car: CarOut): CarTagOut[] {
  return (car.autoTags ?? []).filter((t) => t.category === 'positive')
}

function alertTags(car: CarOut): CarTagOut[] {
  return (car.autoTags ?? []).filter((t) => t.category !== 'positive')
}

function isHeroTag(tag: CarTagOut): boolean {
  return tag.key.startsWith('zero_interest') || tag.key.startsWith('warranty_')
}

const toggleTaskMutation = useMutation({
  mutationFn: ({ id, nextStatus }: { id: string; nextStatus: 'open' | 'done' }) =>
    patchTask(id, { status: nextStatus }),
  onSuccess: () => {
    notice.value = { tone: 'pine', text: '已保存待核实状态' }
    queryClient.invalidateQueries({ queryKey: ['tasks', 'car'] })
    queryClient.invalidateQueries({ queryKey: ['overview'] })
  },
  onError: (err) => {
    notice.value = { tone: 'rust', text: getErrorMessage(err) }
  },
})

const orderedStatuses = computed(() =>
  [...(carsData.value?.statusDefinitions ?? [])].sort((a, b) => a.order - b.order),
)

const filteredCars = computed(() => {
  const list = carsData.value?.cars ?? []
  return list.filter((c) => {
    if (activeGroupFilter.value !== 'all' && c.status !== activeGroupFilter.value) return false
    if (activeBodyFilter.value !== 'all' && c.bodyType !== activeBodyFilter.value) return false
    if (activeBrandFilter.value !== 'all' && c.brandId !== activeBrandFilter.value) return false
    if (activeStageFilter.value === 'future') {
      if (c.marketStage !== 'upcoming' && c.marketStage !== 'facelift_expected') return false
    } else if (activeStageFilter.value === 'on_sale') {
      if (c.marketStage !== 'on_sale' && c.marketStage !== 'facelift_expected') return false
    }
    if (onlyHuaweiBev.value) {
      const tr = rulesData.value?.tagRules
      if (tr) {
        const powerOk = c.powertrainKind === tr.preferredPowertrain
        const seatsOk = c.seats === tr.preferredSeats
        const adasOk = !tr.preferHuaweiAdas || c.adasVendor === 'huawei'
        if (!powerOk || !seatsOk || !adasOk) return false
      } else {
        const tagKeys = new Set((c.autoTags ?? []).map((t) => t.key))
        if (!tagKeys.has('form_preferred') || !tagKeys.has('adas_huawei_nca')) return false
      }
    }
    return true
  })
})

const groupedCandidates = computed(() =>
  orderedStatuses.value
    .map((st) => ({
      key: st.key,
      label: st.label,
      tone: toneForStatus(st.key),
      items: filteredCars.value
        .filter((c) => c.status === st.key)
        .sort((a, b) => b.weighted - a.weighted),
    }))
    .filter((g) => g.items.length > 0),
)

const selectedCars = computed(() => {
  if (!carsData.value) return []
  const byId = new Map(carsData.value.cars.map((c) => [c.id, c]))
  return selectedCarIds.value.map((id) => byId.get(id)).filter((c): c is CarOut => Boolean(c))
})

const futureCount = computed(
  () => (carsData.value?.cars ?? []).filter((c) => c.marketStage === 'upcoming' || c.marketStage === 'facelift_expected').length,
)

const tableColumns = computed<TableColumn<CarOut>[]>(() => {
  const base: TableColumn<CarOut>[] = [
    { key: 'name', label: '车型', sortable: true, sortValue: (r) => r.name },
    { key: 'status', label: '状态', nowrap: true },
    { key: 'financeOption', label: '金融方案', nowrap: true },
    { key: 'price', label: '车价', align: 'right', sortable: true, sortValue: (r) => r.priceYuan, nowrap: true },
    {
      key: 'firstPayment',
      label: '补贴后首期',
      align: 'right',
      sortable: true,
      sortValue: (r) => r.finance.firstPaymentYuan,
      nowrap: true,
    },
    {
      key: 'monthlyPayment',
      label: '月供',
      align: 'right',
      sortable: true,
      sortValue: (r) => r.finance.monthlyPaymentYuan,
      nowrap: true,
    },
    {
      key: 'monthlyTotal',
      label: '月总支出',
      align: 'right',
      sortable: true,
      sortValue: (r) => r.finance.monthlyTotalYuan,
      nowrap: true,
    },
  ]
  const axisCols: TableColumn<CarOut>[] = (carsData.value?.axes ?? []).map((axis) => ({
    key: `axis_${axis.key}`,
    label: axis.name.replace(/（.*?）/g, ''),
    headerTitle: axis.rubric,
    align: 'right',
    sortable: true,
    sortValue: (r) => r.scores.find((s) => s.key === axis.key)?.score ?? 0,
    format: (r) => (r.scores.find((s) => s.key === axis.key)?.score ?? 0).toFixed(1),
    cellClass: 'text-ink-secondary',
    nowrap: true,
  }))
  return [
    ...base,
    ...axisCols,
    {
      key: 'weighted',
      label: '加权分',
      align: 'right',
      sortable: true,
      sortValue: (r) => r.weighted,
      format: (r) => r.weighted.toFixed(2),
      cellClass: 'font-semibold text-ink',
      nowrap: true,
    },
  ]
})

const verifyTasks = computed(() => tasksData.value?.items ?? [])
const checklistProgress = computed(() => ({
  done: verifyTasks.value.filter((i) => i.status === 'done').length,
  total: verifyTasks.value.length,
}))

const currentPlanOption = computed(() =>
  carsData.value?.planOptions.find((p) => p.id === plan.value),
)

function toggleFinalistCar(carId: string) {
  selectWarning.value = ''
  const exists = selectedCarIds.value.includes(carId)
  if (exists) {
    selectedCarIds.value = selectedCarIds.value.filter((id) => id !== carId)
  } else {
    if (selectedCarIds.value.length >= 6) {
      selectWarning.value = '决赛圈最多同时深度对比 6 台车型，请先移出 1 台'
      return
    }
    selectedCarIds.value = [...selectedCarIds.value, carId]
  }
}

function pickRecommendedFinalists() {
  if (!carsData.value) return
  const fromApi = carsData.value.defaultCompareIds?.filter((id) =>
    carsData.value!.cars.some((c) => c.id === id),
  )
  selectedCarIds.value =
    fromApi && fromApi.length > 0 ? fromApi : selectDefaultCompareIds(carsData.value.cars)
}

function jumpToBrandFilter(brandId: string) {
  brandsOpen.value = false
  activeStageTab.value = 'prelim'
  activeGroupFilter.value = 'all'
  activeBodyFilter.value = 'all'
  activeStageFilter.value = 'all'
  onlyHuaweiBev.value = false
  activeBrandFilter.value = brandId
}

function resetAllFilters() {
  activeGroupFilter.value = 'all'
  activeBodyFilter.value = 'all'
  activeBrandFilter.value = 'all'
  activeStageFilter.value = 'all'
  onlyHuaweiBev.value = false
}

function openRadarAll() {
  radarFocusCarId.value = null
  radarOpen.value = true
}

function openRadarForCar(carId: string) {
  radarFocusCarId.value = carId
  radarOpen.value = true
}

function openCarDetailFromRadar(carId: string) {
  radarOpen.value = false
  detailCarId.value = carId
}
</script>

<template>
  <PageFrame
    eyebrow="汽车台 · 选车决策"
    title="选车决策"
    :subtitle="
      carsData
        ? `${carsData.axes.length} 维加权评分 · 品牌+车型规则自动判定（${carsData.scenario.months} 期 · 基准费率 ${formatPercent(carsData.scenario.feeRate, { decimals: 2 })}）· 口径日 ${formatDate(carsData.asOf)}`
        : '正在加载购车台账…'
    "
    :loading="isLoading && !carsData"
    :error="error"
    :notice="notice"
    @retry="refetch()"
    @dismiss-notice="notice = null"
  >
    <template v-if="carsData" #actions>
      <button
        type="button"
        class="inline-flex items-center gap-1.5 rounded-lg border px-3 py-2 text-xs font-medium transition-colors cursor-pointer"
        :class="
          (radarData?.counts.unreadHigh ?? 0) > 0
            ? 'border-rust/40 bg-rust-soft/45 text-rust hover:bg-rust-soft/70'
            : 'border-border bg-surface text-ink hover:bg-surface-hover'
        "
        @click="openRadarAll"
      >
        <Radar class="h-3.5 w-3.5" :class="radarData?.status.isRunning ? 'animate-spin text-indigo' : 'text-pine'" />
        <span>车市雷达</span>
        <span
          v-if="(radarData?.counts.unread ?? 0) > 0"
          class="num rounded-full px-1.5 py-0.2 text-[10px] font-semibold text-surface"
          :class="(radarData?.counts.unreadHigh ?? 0) > 0 ? 'bg-rust' : 'bg-pine'"
        >
          {{ radarData?.counts.unread }}
        </span>
      </button>
      <button
        v-if="brands.length > 0"
        type="button"
        class="inline-flex items-center gap-1.5 rounded-lg border border-border bg-surface px-3 py-2 text-xs font-medium text-ink hover:bg-surface-hover cursor-pointer"
        @click="brandsOpen = true"
      >
        <Building2 class="h-3.5 w-3.5 text-pine" />
        品牌政策库（{{ brands.length }}）
      </button>
      <button
        type="button"
        class="inline-flex items-center gap-1.5 rounded-lg border border-border bg-surface px-3 py-2 text-xs font-medium text-ink hover:bg-surface-hover cursor-pointer"
        @click="customCalcOpen = !customCalcOpen"
      >
        <Calculator class="h-3.5 w-3.5 text-pine" />
        {{ customCalcOpen ? '收起自由测算' : '任意车价测算' }}
      </button>
      <button
        v-if="rulesData"
        type="button"
        class="inline-flex items-center gap-1.5 rounded-lg border border-border bg-surface px-3 py-2 text-xs font-medium text-ink hover:bg-surface-hover cursor-pointer"
        @click="rulesOpen = true"
      >
        <Scale class="h-3.5 w-3.5 text-indigo" />
        评分与判定规则
      </button>
      <button
        v-if="contentData"
        type="button"
        class="inline-flex items-center gap-1.5 rounded-lg bg-pine px-3 py-2 text-xs font-medium text-surface hover:bg-pine-hover cursor-pointer"
        @click="conclusionOpen = true"
      >
        <BookOpen class="h-3.5 w-3.5" />
        结论与智驾资料
      </button>
    </template>

    <template v-if="carsData">
      <!-- 0. 自由价格测算器（按需展开） -->
      <SurfaceCard v-if="customCalcOpen">
        <div class="flex flex-wrap items-center justify-between gap-2 mb-3">
          <div>
            <h2 class="text-[15px] font-semibold text-ink">自由车价测算器</h2>
            <p class="text-xs text-ink-muted mt-0.5">
              随下方首付比例（{{ formatPercent(downPayment, { decimals: 0 }) }}）与补贴方案（{{ plan }}）同步计算任意新车
            </p>
          </div>
          <StatusBadge v-if="customFinance?.totalOverLimit" tone="rust">月总支出超红线</StatusBadge>
          <StatusBadge v-else tone="pine">符合预算红线</StatusBadge>
        </div>

        <div class="grid grid-cols-1 lg:grid-cols-12 gap-4 items-end">
          <div class="lg:col-span-5 grid grid-cols-2 sm:grid-cols-3 gap-3 text-xs">
            <label class="space-y-1">
              <span class="text-ink-secondary">车价（元）</span>
              <input
                v-model.number="customForm.priceYuan"
                type="number"
                step="5000"
                class="num w-full rounded-lg border border-border bg-canvas px-2.5 py-2 text-sm text-ink"
              />
            </label>
            <label class="space-y-1">
              <span class="text-ink-secondary">月养车费（元）</span>
              <input
                v-model.number="customForm.upkeepMonthlyYuan"
                type="number"
                step="50"
                class="num w-full rounded-lg border border-border bg-canvas px-2.5 py-2 text-sm text-ink"
              />
            </label>
            <label class="flex items-center gap-2 pb-2 cursor-pointer select-none">
              <input v-model="customForm.interestFree" type="checkbox" class="accent-pine" />
              <span class="text-ink font-medium">厂家 0 息</span>
            </label>
          </div>

          <div v-if="customFinance" class="lg:col-span-7 grid grid-cols-2 sm:grid-cols-4 gap-2.5 text-xs">
            <div class="rounded-lg bg-canvas p-2.5 border border-border">
              <div class="text-ink-muted">签约当天现金</div>
              <div class="num text-sm font-semibold text-ink mt-0.5">{{ formatWan(customFinance.upfrontCashYuan) }}</div>
            </div>
            <div class="rounded-lg bg-canvas p-2.5 border border-border">
              <div class="text-ink-muted">补贴后首期</div>
              <div class="num text-sm font-semibold text-pine mt-0.5">
                <template v-if="(customFinance.subsidySurplusYuan ?? 0) > 0">
                  ¥0
                  <span class="block text-[10.5px] font-normal text-pine">
                    补贴倒盈 +{{ formatCurrency(customFinance.subsidySurplusYuan ?? 0, { decimals: 0 }) }}
                  </span>
                </template>
                <template v-else>
                  {{ formatWan(customFinance.netFirstPaymentYuan ?? Math.max(0, customFinance.firstPaymentYuan)) }}
                </template>
              </div>
            </div>
            <div class="rounded-lg bg-canvas p-2.5 border border-border">
              <div class="text-ink-muted">贷款月供</div>
              <div class="num text-sm font-semibold mt-0.5" :class="customFinance.paymentOverLimit ? 'text-rust' : 'text-ink'">
                {{ formatCurrency(customFinance.monthlyPaymentYuan, { decimals: 0 }) }}
              </div>
            </div>
            <div class="rounded-lg bg-canvas p-2.5 border border-border">
              <div class="text-ink-muted">月总支出（占比）</div>
              <div class="num text-sm font-semibold mt-0.5" :class="customFinance.totalOverLimit ? 'text-rust' : 'text-pine'">
                {{ formatCurrency(customFinance.monthlyTotalYuan, { decimals: 0 }) }}
                <span class="text-[11px] font-normal text-ink-muted">({{ formatPercent(customFinance.incomeRatio) }})</span>
              </div>
            </div>
          </div>
        </div>
      </SurfaceCard>

      <!-- 0.5 存款与流水联动 · 当前可负担月供面板 -->
      <SurfaceCard v-if="affordability">
        <div class="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-3 mb-4">
          <div class="min-w-0">
            <div class="flex flex-wrap items-center gap-2">
              <Wallet class="h-4 w-4 text-pine shrink-0" />
              <h2 class="text-[15px] font-semibold text-ink">存款与流水联动 · 可负担月供</h2>
              <StatusBadge :tone="affordability.basis === 'ledger' ? 'pine' : 'indigo'">
                {{ affordability.basisLabel }}
              </StatusBadge>
              <StatusBadge v-if="!affordability.cashSavingsConfirmed" tone="amber">存款未确认</StatusBadge>
            </div>
            <p class="text-xs text-ink-muted mt-1 break-words">{{ affordability.explanation }}</p>
          </div>

          <div class="flex flex-wrap items-center gap-2 shrink-0">
            <div class="inline-flex rounded-lg border border-border bg-canvas p-0.5 text-xs">
              <button
                type="button"
                class="rounded-md px-2.5 py-1 font-medium transition-colors cursor-pointer"
                :class="cashflowBasis === 'ledger' ? 'bg-pine text-surface' : 'text-ink-secondary hover:text-ink'"
                :disabled="!affordability.ledgerConnected"
                @click="cashflowBasis = 'ledger'"
              >
                按账本实测流水
              </button>
              <button
                type="button"
                class="rounded-md px-2.5 py-1 font-medium transition-colors cursor-pointer"
                :class="cashflowBasis === 'plan' ? 'bg-pine text-surface' : 'text-ink-secondary hover:text-ink'"
                @click="cashflowBasis = 'plan'"
              >
                按画像计划口径
              </button>
            </div>
            <button
              type="button"
              class="inline-flex items-center gap-1 rounded-lg border border-border bg-canvas px-2.5 py-1.5 text-xs font-medium text-pine hover:border-pine cursor-pointer"
              @click="router.push(MODULE_PATHS.ledgerOverview)"
            >
              看收支流水
              <ArrowUpRight class="h-3.5 w-3.5" />
            </button>
          </div>
        </div>

        <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
          <div class="rounded-xl border border-pine/30 bg-pine-soft/45 p-3.5">
            <div class="text-[11.5px] text-pine font-medium">稳健可负担月供</div>
            <div class="num text-2xl font-semibold text-pine mt-1">
              {{ formatCurrency(affordability.comfortableMonthlyPaymentYuan, { decimals: 0 }) }}
              <span class="text-xs font-normal text-ink-secondary">/月</span>
            </div>
            <div class="num text-[11px] text-ink-secondary mt-1">
              含养车月总 ≤ {{ formatCurrency(affordability.comfortableMonthlyTotalYuan, { decimals: 0 }) }} · 仍留
              {{ Math.round(affordability.reserveSavingsRatio * 100) }}% 储蓄
            </div>
          </div>

          <div class="rounded-xl border border-border bg-canvas p-3.5">
            <div class="text-[11.5px] text-ink-secondary font-medium">极限可负担月供</div>
            <div class="num text-2xl font-semibold text-ink mt-1">
              {{ formatCurrency(affordability.maxMonthlyPaymentYuan, { decimals: 0 }) }}
              <span class="text-xs font-normal text-ink-muted">/月</span>
            </div>
            <div class="num text-[11px] text-ink-muted mt-1">
              月总 ≤ {{ formatCurrency(affordability.maxMonthlyTotalYuan, { decimals: 0 }) }} · 红线
              {{ formatCurrency(affordability.redLinePaymentYuan, { decimals: 0 }) }}
            </div>
          </div>

          <div class="rounded-xl border border-border bg-canvas p-3.5">
            <div class="text-[11.5px] text-ink-secondary font-medium">
              {{ affordability.basis === 'ledger' ? '近月实测月均净结余' : '画像保守月结余' }}
            </div>
            <div class="num text-2xl font-semibold text-ink mt-1">
              {{ formatCurrency(affordability.effectiveMonthlyNetYuan, { decimals: 0 }) }}
              <span class="text-xs font-normal text-ink-muted">/月</span>
            </div>
            <div class="num text-[11px] text-ink-muted mt-1">
              <template v-if="affordability.basis === 'ledger' && affordability.ledgerAvgIncomeYuan !== null && affordability.ledgerAvgExpenseYuan !== null">
                收 {{ formatCurrency(affordability.ledgerAvgIncomeYuan, { decimals: 0 }) }} − 支
                {{ formatCurrency(affordability.ledgerAvgExpenseYuan, { decimals: 0 }) }}（画像 {{ formatCurrency(affordability.planNetYuan, { decimals: 0 }) }}）
              </template>
              <template v-else>
                到手 {{ formatCurrency(affordability.planIncomeYuan, { decimals: 0 }) }} · 全口径支
                {{ formatCurrency(affordability.planExpenseYuan, { decimals: 0 }) }}
              </template>
            </div>
          </div>

          <div class="rounded-xl border border-border bg-canvas p-3.5">
            <div class="text-[11.5px] text-ink-secondary font-medium">现有现金存款</div>
            <div class="num text-2xl font-semibold text-ink mt-1">
              {{ formatCurrency(affordability.cashSavingsYuan, { decimals: 0 }) }}
            </div>
            <div class="num text-[11px] text-ink-muted mt-1">
              留 {{ affordability.emergencyMonths }} 月应急垫
              {{ formatCurrency(affordability.emergencyReserveYuan, { decimals: 0 }) }} · 可动用
              {{ formatCurrency(affordability.availableDownCashYuan, { decimals: 0 }) }}
            </div>
          </div>
        </div>
      </SurfaceCard>

      <!-- 1. 首付比例与购车方案切换 -->
      <SurfaceCard>
        <div class="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
          <div class="space-y-2.5 min-w-0">
            <div class="flex flex-wrap items-center gap-x-5 gap-y-2">
              <div class="space-y-1.5">
                <div class="text-xs font-medium text-ink-secondary">购车补贴方案</div>
                <div class="flex flex-wrap gap-1.5">
                  <button
                    v-for="opt in carsData.planOptions"
                    :key="opt.id"
                    type="button"
                    class="rounded-lg px-3 py-1.5 text-xs font-medium border transition-colors cursor-pointer"
                    :class="
                      plan === opt.id
                        ? 'bg-pine text-surface border-pine'
                        : 'bg-canvas text-ink-secondary border-border hover:border-border-strong'
                    "
                    @click="plan = opt.id"
                  >
                    {{ opt.label }}
                  </button>
                </div>
              </div>

              <div class="space-y-1.5">
                <div class="flex items-center gap-2 text-xs font-medium text-ink-secondary">
                  <span>金融贴息口径</span>
                  <button
                    v-if="hasFinanceOverrides"
                    type="button"
                    class="text-[11px] font-normal text-pine hover:underline cursor-pointer"
                    @click="resetFinanceOverrides"
                  >
                    重置单车方案
                  </button>
                </div>
                <div class="inline-flex rounded-lg border border-border bg-canvas p-0.5 text-xs">
                  <button
                    type="button"
                    class="rounded-md px-2.5 py-1 font-medium transition-colors cursor-pointer"
                    :class="financeMode === 'best' ? 'bg-pine text-surface shadow-xs' : 'text-ink-secondary hover:text-ink'"
                    title="按各车适用的 5 年 0 息 / 贴息 / 低息政策自动择优，单车卡片旁仍可单独切换"
                    @click="financeMode = 'best'"
                  >
                    各车最佳
                  </button>
                  <button
                    type="button"
                    class="rounded-md px-2.5 py-1 font-medium transition-colors cursor-pointer"
                    :class="financeMode === 'standard' ? 'bg-ink text-surface shadow-xs' : 'text-ink-secondary hover:text-ink'"
                    title="全系按统一基准年费率横向对比"
                    @click="financeMode = 'standard'"
                  >
                    统一基准
                  </button>
                </div>
              </div>
            </div>
            <p v-if="currentPlanOption" class="text-xs text-ink-muted break-words">
              {{ currentPlanOption.description }}
              <span v-if="rulesData?.redLines" class="ml-1.5">
                · 动态红线：月供 ≤ {{ formatCurrency(rulesData.redLines.monthlyPaymentYuan, { decimals: 0 }) }}，月总 ≤
                {{ formatCurrency(rulesData.redLines.monthlyTotalYuan, { decimals: 0 }) }}（切换首付或金融方案后超红线标签会自动重算）
              </span>
            </p>
          </div>

          <div class="space-y-1.5 lg:w-[340px] shrink-0">
            <div class="flex items-center justify-between gap-2 text-xs font-medium text-ink-secondary">
              <span>{{ financeMode === 'best' ? '参考首付比例' : '统一首付比例' }}</span>
              <span v-if="isCarsFetching" class="text-[11px] font-normal text-pine">实时重算中…</span>
              <span v-else-if="financeMode === 'best'" class="text-[10.5px] font-normal text-pine">贴息车型自动适配政策首付</span>
            </div>
            <PercentRatioControl
              v-model="downPayment"
              :presets="carDownPaymentPresets"
              accent="ink"
              compact
            />
          </div>
        </div>
      </SurfaceCard>

      <!-- 1.5 初赛圈 ↔ 决赛圈 主阶段切换栏 -->
      <div class="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 rounded-xl border border-border bg-surface p-2.5 shadow-[var(--shadow-card)]">
        <div class="inline-flex rounded-lg bg-canvas p-1 border border-border/70">
          <button
            type="button"
            class="inline-flex items-center gap-1.5 rounded-md px-3.5 py-2 text-xs font-semibold transition-colors cursor-pointer"
            :class="activeStageTab === 'prelim' ? 'bg-ink text-surface shadow-xs' : 'text-ink-secondary hover:text-ink'"
            @click="activeStageTab = 'prelim'"
          >
            <Filter class="h-3.5 w-3.5" />
            初赛圈 · 全量海选
            <span class="num rounded-full px-1.5 py-0.2 text-[10.5px]" :class="activeStageTab === 'prelim' ? 'bg-surface/20' : 'bg-surface-muted'">
              {{ carsData.cars.length }}
            </span>
          </button>
          <button
            type="button"
            class="inline-flex items-center gap-1.5 rounded-md px-3.5 py-2 text-xs font-semibold transition-colors cursor-pointer"
            :class="activeStageTab === 'finalist' ? 'bg-pine text-surface shadow-xs' : 'text-ink-secondary hover:text-ink'"
            @click="activeStageTab = 'finalist'"
          >
            <Award class="h-3.5 w-3.5" />
            决赛圈 · 配置与金融全面对比
            <span
              class="num rounded-full px-1.5 py-0.2 text-[10.5px]"
              :class="activeStageTab === 'finalist' ? 'bg-surface/25' : 'bg-pine-soft text-pine'"
            >
              {{ selectedCars.length }}
            </span>
          </button>
        </div>

        <div v-if="activeStageTab === 'prelim'" class="flex flex-wrap items-center gap-2 text-xs">
          <div v-if="selectedCars.length > 0" class="flex flex-wrap items-center gap-1.5">
            <span
              v-for="sc in selectedCars"
              :key="sc.id"
              class="inline-flex items-center gap-1 rounded-full bg-pine-soft/75 border border-pine/25 px-2.5 py-1 text-[11px] font-medium text-pine"
            >
              {{ sc.name }}
              <button
                type="button"
                class="hover:text-rust cursor-pointer"
                title="移出决赛圈"
                @click="toggleFinalistCar(sc.id)"
              >
                <X class="h-3 w-3" />
              </button>
            </span>
            <button
              type="button"
              class="inline-flex items-center gap-1 rounded-lg bg-pine px-3 py-1.5 text-xs font-semibold text-surface hover:bg-pine-hover cursor-pointer"
              @click="activeStageTab = 'finalist'"
            >
              进决赛圈对比
              <ArrowRight class="h-3.5 w-3.5" />
            </button>
          </div>
          <span v-else class="text-ink-muted">点击下方卡片勾选 2–6 台进入决赛圈</span>
        </div>
      </div>

      <!-- ==================== 决赛圈视图 ==================== -->
      <FinalistComparePanel
        v-if="activeStageTab === 'finalist'"
        :cars="selectedCars"
        :axes="carsData.axes"
        :brands="brands"
        :rules="rulesData"
        :down-payment="downPayment"
        :plan="plan"
        :body-types="carsData.bodyTypes"
        @remove="toggleFinalistCar"
        @open-detail="(id) => (detailCarId = id)"
        @back-to-prelim="activeStageTab = 'prelim'"
        @pick-recommended="pickRecommendedFinalists"
        @select-car-finance="setCarFinanceOverride"
      />

      <!-- ==================== 初赛圈视图 ==================== -->
      <template v-else>
        <!-- 2. 候选车筛选与分组卡片 -->
        <section class="space-y-3 min-w-0">
          <SurfaceCard>
            <div class="space-y-3">
              <div class="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
                <div>
                  <h2 class="text-[15px] font-semibold text-ink">初赛圈海选池（命中 {{ filteredCars.length }} / {{ carsData.cars.length }} 台）</h2>
                  <p class="text-xs text-ink-muted mt-0.5">
                    勾选卡片即可送入「决赛圈」进行配置、金融政策、智驾与三电并排对比；悬停任意标签可查看规则触发依据
                  </p>
                </div>

                <!-- 车型系筛选 -->
                <div class="inline-flex items-center gap-1 rounded-lg border border-border bg-canvas p-0.5 text-xs self-start">
                  <button
                    type="button"
                    class="rounded-md px-2.5 py-1 font-medium cursor-pointer"
                    :class="activeBodyFilter === 'all' ? 'bg-pine text-surface' : 'text-ink-secondary'"
                    @click="activeBodyFilter = 'all'"
                  >
                    全部车型
                  </button>
                  <button
                    v-for="(label, key) in carsData.bodyTypes"
                    :key="key"
                    type="button"
                    class="rounded-md px-2.5 py-1 font-medium cursor-pointer"
                    :class="activeBodyFilter === key ? 'bg-pine text-surface' : 'text-ink-secondary'"
                    @click="activeBodyFilter = String(key)"
                  >
                    {{ label }}
                  </button>
                </div>
              </div>

              <!-- 状态分组 + 快捷筛选项 -->
              <div class="flex flex-wrap items-center gap-1.5">
                <button
                  type="button"
                  class="rounded-md px-2.5 py-1 text-xs font-medium transition-colors cursor-pointer"
                  :class="activeGroupFilter === 'all' ? 'bg-ink text-surface' : 'bg-canvas border border-border text-ink-secondary'"
                  @click="activeGroupFilter = 'all'"
                >
                  全部状态
                </button>
                <button
                  v-for="st in orderedStatuses"
                  :key="st.key"
                  type="button"
                  class="rounded-md px-2.5 py-1 text-xs font-medium transition-colors cursor-pointer"
                  :class="activeGroupFilter === st.key ? 'bg-ink text-surface' : 'bg-canvas border border-border text-ink-secondary'"
                  @click="activeGroupFilter = st.key"
                >
                  {{ st.label }}
                </button>

                <span class="mx-1 h-4 w-px bg-border hidden sm:inline-block" />

                <button
                  type="button"
                  class="rounded-md px-2.5 py-1 text-xs font-medium border transition-colors cursor-pointer"
                  :class="onlyHuaweiBev ? 'bg-indigo text-surface border-indigo' : 'bg-canvas border-border text-ink-secondary hover:border-indigo'"
                  @click="onlyHuaweiBev = !onlyHuaweiBev"
                >
                  仅看五座纯电 + 华为智驾
                </button>
                <button
                  type="button"
                  class="rounded-md px-2.5 py-1 text-xs font-medium border transition-colors cursor-pointer"
                  :class="activeStageFilter === 'future' ? 'bg-amber text-surface border-amber' : 'bg-canvas border-border text-ink-secondary hover:border-amber'"
                  @click="activeStageFilter = activeStageFilter === 'future' ? 'all' : 'future'"
                >
                  未来一年新车 / 预计改款（{{ futureCount }}）
                </button>
              </div>

              <!-- 品牌筛选 -->
              <div v-if="brands.length > 0" class="flex flex-wrap items-center gap-1.5 pt-2 border-t border-border/70">
                <span class="text-[11px] text-ink-muted mr-1">品牌：</span>
                <button
                  type="button"
                  class="rounded-md px-2 py-0.5 text-[11.5px] font-medium transition-colors cursor-pointer"
                  :class="activeBrandFilter === 'all' ? 'bg-pine text-surface' : 'bg-canvas border border-border text-ink-secondary hover:border-pine'"
                  @click="activeBrandFilter = 'all'"
                >
                  全部
                </button>
                <button
                  v-for="b in brands"
                  :key="b.id"
                  type="button"
                  class="rounded-md px-2 py-0.5 text-[11.5px] font-medium transition-colors cursor-pointer"
                  :class="activeBrandFilter === b.id ? 'bg-pine text-surface' : 'bg-canvas border border-border text-ink-secondary hover:border-pine'"
                  @click="activeBrandFilter = b.id"
                >
                  {{ b.name }}
                </button>
                <button
                  v-if="activeGroupFilter !== 'all' || activeBodyFilter !== 'all' || activeBrandFilter !== 'all' || activeStageFilter !== 'all' || onlyHuaweiBev"
                  type="button"
                  class="ml-auto text-[11px] text-pine hover:underline cursor-pointer"
                  @click="resetAllFilters"
                >
                  重置全部筛选
                </button>
              </div>
            </div>
          </SurfaceCard>

          <p v-if="selectWarning" class="text-xs text-amber font-medium">{{ selectWarning }}</p>

          <SurfaceCard v-if="groupedCandidates.length === 0">
            <div class="py-8 text-center text-xs text-ink-muted space-y-2">
              <div>当前筛选条件下没有匹配的车型</div>
              <button type="button" class="text-pine font-medium hover:underline cursor-pointer" @click="resetAllFilters">
                清空筛选条件
              </button>
            </div>
          </SurfaceCard>

          <div v-else class="space-y-4">
            <div v-for="group in groupedCandidates" :key="group.key" class="space-y-2">
              <div class="flex items-center gap-2">
                <StatusBadge :tone="group.tone" dot>{{ group.label }}</StatusBadge>
                <span class="num text-xs text-ink-muted">{{ group.items.length }} 台</span>
              </div>

              <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
                <div
                  v-for="car in group.items"
                  :key="car.id"
                  role="button"
                  tabindex="0"
                  class="min-w-0 text-left rounded-xl border p-4 transition-all duration-150 cursor-pointer flex flex-col justify-between gap-3 outline-none focus-visible:ring-2 focus-visible:ring-pine"
                  :class="
                    selectedCarIds.includes(car.id)
                      ? 'border-pine bg-pine-soft/35 shadow-[var(--shadow-card)]'
                      : 'border-border bg-surface hover:border-border-strong'
                  "
                  @click="toggleFinalistCar(car.id)"
                  @keydown.enter.prevent="toggleFinalistCar(car.id)"
                  @keydown.space.prevent="toggleFinalistCar(car.id)"
                >
                  <div class="min-w-0 space-y-2.5">
                    <!-- 顶部：品牌 + 车名 + 价格 + 决赛圈勾选 -->
                    <div class="flex items-start justify-between gap-2">
                      <div class="min-w-0">
                        <div class="flex flex-wrap items-baseline gap-x-1.5 gap-y-0.5">
                          <span v-if="car.brandName" class="rounded bg-surface-muted px-1.5 py-0.5 text-[10px] font-medium text-ink-secondary">
                            {{ car.brandName }}
                          </span>
                          <span class="text-[14.5px] font-semibold text-ink break-words">{{ car.name }}</span>
                          <span class="num text-xs font-medium text-ink-secondary">{{ formatWan(car.priceYuan) }}</span>
                          <button
                            v-if="(radarData?.counts.byCarActive?.[car.id] ?? 0) > 0"
                            type="button"
                            class="inline-flex items-center gap-1 rounded bg-rust-soft/75 px-1.5 py-0.5 text-[10px] font-semibold text-rust hover:bg-rust hover:text-surface transition-colors cursor-pointer"
                            title="点击查看该车型的最新 AI 车市雷达情报"
                            @click.stop="openRadarForCar(car.id)"
                          >
                            <Radar class="h-2.5 w-2.5" />
                            新情报 ×{{ radarData?.counts.byCarActive?.[car.id] }}
                          </button>
                        </div>
                        <div class="text-[11.5px] text-ink-muted mt-0.5 flex flex-wrap items-center gap-1.5">
                          <span>{{ carsData.bodyTypes[car.bodyType] ?? car.bodyType }}</span>
                          <span>·</span>
                          <span>{{ car.powertrain }}</span>
                          <template v-if="car.specs?.cltcKm">
                            <span>·</span>
                            <span class="num">{{ car.specs.cltcKm }}km</span>
                          </template>
                        </div>
                      </div>
                      <span
                        class="inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-[10.5px] font-medium shrink-0 transition-colors mt-0.5"
                        :class="
                          selectedCarIds.includes(car.id)
                            ? 'bg-pine border-pine text-surface'
                            : 'border-border-strong bg-canvas text-ink-secondary hover:border-pine hover:text-pine'
                        "
                      >
                        <Check v-if="selectedCarIds.includes(car.id)" class="h-3 w-3" />
                        {{ selectedCarIds.includes(car.id) ? '已进决赛' : '进决赛圈' }}
                      </span>
                    </div>

                    <!-- 自动判定正向标签（悬停可看触发规则与数值） -->
                    <div v-if="positiveTags(car).length > 0" class="flex flex-wrap gap-1.5">
                      <span
                        v-for="tag in positiveTags(car)"
                        :key="tag.key"
                        :title="tag.reason"
                        class="inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-[11px] leading-4"
                        :class="positiveTagClass(tag)"
                      >
                        <Sparkles v-if="isHeroTag(tag)" class="h-3 w-3 shrink-0" />
                        {{ tag.label }}
                      </span>
                    </div>

                    <!-- 自动判定风险 / 红线 / 周期标签（100% 自动推算，随首付和品牌条件联动） -->
                    <div v-if="alertTags(car).length > 0" class="flex flex-wrap items-center gap-1.5">
                      <span
                        v-for="tag in alertTags(car)"
                        :key="tag.key"
                        :title="tag.reason"
                        class="inline-flex items-center gap-1 rounded-md border px-1.5 py-0.5 text-[10.5px]"
                        :class="alertTagClass(tag)"
                      >
                        <AlertOctagon v-if="tag.category === 'danger'" class="h-3 w-3 shrink-0" />
                        <span v-else-if="tag.category === 'warning'">⚠</span>
                        {{ tag.label }}
                      </span>
                    </div>
                  </div>

                  <!-- 底部：单车金融方案选择器 + 核心财务数字 + 存款流水负担评估 -->
                  <div class="space-y-2.5">
                    <div
                      v-if="(car.financeOptions ?? []).length > 0"
                      class="pt-2 border-t border-border/70 flex items-center justify-between gap-2"
                      @click.stop
                    >
                      <span class="text-[11px] text-ink-muted shrink-0">金融方案</span>
                      <CarFinanceOptionPicker
                        compact
                        :options="car.financeOptions ?? []"
                        :model-value="car.activeFinanceOptionId ?? 'standard'"
                        @update:model-value="setCarFinanceOverride(car.id, $event)"
                      />
                    </div>

                    <div class="pt-2 border-t border-border grid grid-cols-4 gap-1.5 text-xs">
                      <div>
                        <div class="text-[10.5px] text-ink-muted">加权分</div>
                        <div class="num font-semibold text-ink mt-0.5">{{ car.weighted.toFixed(2) }}</div>
                      </div>
                      <div>
                        <div class="text-[10.5px] text-ink-muted">补贴首期</div>
                        <div
                          class="num font-medium mt-0.5"
                          :class="(car.finance.subsidySurplusYuan ?? 0) > 0 ? 'text-pine font-semibold' : 'text-ink'"
                          :title="`签约垫付 ${formatWan(car.finance.upfrontCashYuan)}，国补 ${formatWan(car.finance.subsidyYuan)}`"
                        >
                          <template v-if="(car.finance.subsidySurplusYuan ?? 0) > 0">
                            ¥0
                            <span class="block text-[10px] font-normal text-pine leading-tight">
                              倒盈+{{ formatCurrency(car.finance.subsidySurplusYuan ?? 0, { decimals: 0 }) }}
                            </span>
                          </template>
                          <template v-else>
                            {{ formatWan(car.finance.netFirstPaymentYuan ?? Math.max(0, car.finance.firstPaymentYuan)) }}
                          </template>
                          <span
                            v-if="car.finance.policyDownApplied"
                            class="block text-[9.5px] font-normal text-pine leading-tight"
                          >
                            政策首付{{ Math.round((car.finance.downPaymentRatio ?? 0) * 100) }}%
                          </span>
                        </div>
                      </div>
                      <div>
                        <div class="text-[10.5px] text-ink-muted">月供</div>
                        <div
                          class="num font-semibold mt-0.5"
                          :class="car.finance.paymentOverLimit ? 'text-rust' : 'text-ink'"
                        >
                          {{ formatCurrency(car.finance.monthlyPaymentYuan, { decimals: 0 }) }}
                        </div>
                      </div>
                      <div>
                        <div class="text-[10.5px] text-ink-muted">月总支出</div>
                        <div
                          class="num font-semibold mt-0.5"
                          :class="car.finance.totalOverLimit ? 'text-rust' : 'text-pine'"
                        >
                          {{ formatCurrency(car.finance.monthlyTotalYuan, { decimals: 0 }) }}
                        </div>
                      </div>
                    </div>

                    <div class="flex flex-wrap items-center justify-between gap-1.5 pt-2 border-t border-dashed border-border/80 text-[11px]">
                      <div v-if="car.affordability" class="flex flex-wrap items-center gap-1.5 min-w-0">
                        <StatusBadge :tone="affordabilityMeta(car.affordability.level).tone">
                          {{ affordabilityMeta(car.affordability.level).label }}
                        </StatusBadge>
                        <span
                          class="num"
                          :class="car.affordability.monthlyBufferYuan >= 0 ? 'text-ink-secondary' : 'text-rust font-medium'"
                        >
                          {{ car.affordability.monthlyBufferYuan >= 0 ? '买后月剩 ' : '月缺口 ' }}
                          {{ formatCurrency(car.affordability.monthlyBufferYuan, { decimals: 0, showSign: true }) }}
                        </span>
                        <span v-if="car.affordability.upfrontGapYuan > 0" class="num text-ink-muted">
                          · 垫付差 {{ formatWan(car.affordability.upfrontGapYuan) }}
                          <template v-if="car.affordability.monthsToSaveUpfront !== null">
                            (约{{ car.affordability.monthsToSaveUpfront }}月)
                          </template>
                        </span>
                        <span v-else class="text-pine">· 存款够垫付</span>
                      </div>
                      <span v-else class="text-ink-muted">重连后端可看流水负担</span>

                      <button
                        type="button"
                        class="shrink-0 inline-flex items-center gap-0.5 rounded-md px-1.5 py-0.5 text-[11px] font-medium text-ink-secondary hover:text-pine hover:bg-surface-muted cursor-pointer transition-colors"
                        @click.stop="detailCarId = car.id"
                      >
                        <Info class="h-3 w-3" />
                        详情
                      </button>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </section>

        <!-- 3. 全量数据表 -->
        <DataTable
          title="全量候选数据表"
          subtitle="点击列头可任意排序；金额与标签随首付比例、补贴方案与品牌条件实时重算"
          :columns="tableColumns"
          :rows="filteredCars"
          :row-key="(r) => r.id"
          default-sort-key="weighted"
          default-sort-dir="desc"
          min-width="1080px"
          :row-class="(r) => (r.status === 'out' ? 'opacity-60' : '')"
        >
          <template #cell-name="{ row }">
            <div class="font-medium text-ink">
              <span v-if="row.brandName" class="text-[11px] text-ink-muted mr-1">[{{ row.brandName }}]</span>
              {{ row.name }}
            </div>
            <div class="text-[11px] text-ink-muted">
              {{ row.powertrain }} · {{ row.adasTier }}
              <span v-if="(row.effectiveFinancePolicy?.zeroInterestMonths ?? 0) > 0" class="text-pine">
                · {{ (row.effectiveFinancePolicy?.zeroInterestMonths ?? 0) >= 60 ? '5年0息' : `前${Math.round((row.effectiveFinancePolicy?.zeroInterestMonths ?? 0) / 12)}年0息` }}
              </span>
            </div>
          </template>
          <template #cell-status="{ row }">
            <StatusBadge :tone="toneForStatus(row.status)">{{ row.statusLabel }}</StatusBadge>
          </template>
          <template #cell-financeOption="{ row }">
            <CarFinanceOptionPicker
              compact
              :options="row.financeOptions ?? []"
              :model-value="row.activeFinanceOptionId ?? 'standard'"
              @update:model-value="setCarFinanceOverride(row.id, $event)"
            />
          </template>
          <template #cell-price="{ row }">
            <span class="font-medium text-ink">{{ formatWan(row.priceYuan) }}</span>
          </template>
          <template #cell-firstPayment="{ row }">
            <div :title="`签约当天 ${formatWan(row.finance.upfrontCashYuan)}，补贴 ${formatWan(row.finance.subsidyYuan)}`">
              <template v-if="(row.finance.subsidySurplusYuan ?? 0) > 0">
                <span class="text-pine font-semibold">¥0</span>
                <span class="block text-[10px] text-pine">
                  倒盈+{{ formatCurrency(row.finance.subsidySurplusYuan ?? 0, { decimals: 0 }) }}
                </span>
              </template>
              <template v-else>
                {{ formatWan(row.finance.netFirstPaymentYuan ?? Math.max(0, row.finance.firstPaymentYuan)) }}
              </template>
            </div>
          </template>
          <template #cell-monthlyPayment="{ row }">
            <span :class="row.finance.paymentOverLimit ? 'text-rust font-semibold' : 'text-ink-secondary'">
              {{ formatCurrency(row.finance.monthlyPaymentYuan, { decimals: 0 }) }}
            </span>
          </template>
          <template #cell-monthlyTotal="{ row }">
            <span class="font-semibold" :class="row.finance.totalOverLimit ? 'text-rust' : 'text-pine'">
              {{ formatCurrency(row.finance.monthlyTotalYuan, { decimals: 0 }) }}
            </span>
          </template>
        </DataTable>

        <!-- 4. 待核实与待拍板清单 + 更新日志 -->
        <div class="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start min-w-0">
          <SurfaceCard class="lg:col-span-7 min-w-0">
            <div class="flex items-center justify-between mb-3.5">
              <div>
                <h2 class="text-[15px] font-semibold text-ink">待核实与拍板清单</h2>
                <p class="text-xs text-ink-muted mt-0.5">勾选状态实时写入状态库，刷新页面不丢失</p>
              </div>
              <StatusBadge tone="pine">已完成 {{ checklistProgress.done }} / {{ checklistProgress.total }}</StatusBadge>
            </div>

            <div v-if="verifyTasks.length === 0" class="py-6 text-center text-xs text-ink-muted">暂无买车待办项</div>

            <ul v-else class="divide-y divide-border">
              <li v-for="item in verifyTasks" :key="item.id" class="py-3 first:pt-1 last:pb-1 flex items-start gap-3">
                <button
                  type="button"
                  class="mt-0.5 text-ink-muted hover:text-pine transition-colors shrink-0 cursor-pointer"
                  @click="toggleTaskMutation.mutate({ id: item.id, nextStatus: item.status === 'done' ? 'open' : 'done' })"
                >
                  <CheckSquare v-if="item.status === 'done'" class="h-4.5 w-4.5 text-pine" />
                  <Square v-else class="h-4.5 w-4.5" />
                </button>
                <div class="min-w-0 flex-1">
                  <div class="flex flex-wrap items-center gap-1.5 mb-1">
                    <StatusBadge :tone="item.kind === 'decision' ? 'amber' : 'slate'">
                      {{ item.kind === 'decision' ? '待拍板' : '待核实' }}
                    </StatusBadge>
                    <span v-if="item.deadline" class="num text-xs text-ink-muted">截止 {{ formatDate(item.deadline) }}</span>
                  </div>
                  <div
                    class="text-sm leading-snug break-words"
                    :class="item.status === 'done' ? 'line-through text-ink-muted' : 'text-ink font-medium'"
                  >
                    {{ item.title }}
                  </div>
                  <p v-if="item.detail" class="text-xs text-ink-secondary mt-1 leading-relaxed break-words">{{ item.detail }}</p>
                  <p v-if="item.proposal" class="text-xs text-pine mt-1 break-words">建议：{{ item.proposal }}</p>
                </div>
              </li>
            </ul>
          </SurfaceCard>

          <SurfaceCard class="lg:col-span-5 min-w-0">
            <div class="flex items-center gap-2 mb-3.5">
              <History class="h-4 w-4 text-ink-secondary" />
              <h2 class="text-[15px] font-semibold text-ink">决策更新日志</h2>
            </div>

            <div v-if="!contentData || contentData.changelog.length === 0" class="py-6 text-center text-xs text-ink-muted">
              暂无更新日志
            </div>

            <ol v-else class="relative border-l border-border ml-2 space-y-4">
              <li v-for="(log, idx) in contentData.changelog" :key="`${log.date}-${idx}`" class="pl-4 relative">
                <span class="absolute -left-[5px] top-1.5 h-2.5 w-2.5 rounded-full bg-surface border-2 border-pine" />
                <div class="flex items-center gap-2 mb-1">
                  <span class="num text-xs text-ink-muted">{{ formatDate(log.date) }}</span>
                  <StatusBadge v-if="log.version" tone="slate">{{ log.version }}</StatusBadge>
                </div>
                <div class="text-sm font-medium text-ink leading-snug break-words">{{ log.title }}</div>
                <p class="text-xs text-ink-secondary mt-1 leading-relaxed break-words">{{ log.text }}</p>
              </li>
            </ol>
          </SurfaceCard>
        </div>
      </template>
    </template>

    <!-- 品牌条件与金融政策库抽屉 -->
    <BrandPolicyDrawer
      :open="brandsOpen"
      :brands="brands"
      :cars="carsData?.cars ?? []"
      :rules="rulesData"
      @close="brandsOpen = false"
      @filter-brand="jumpToBrandFilter"
    />

    <!-- 车型详情抽屉 -->
    <CarDetailDrawer
      :car="detailCar"
      :down-payment="downPayment"
      :plan="plan"
      :is-selected="detailCar ? selectedCarIds.includes(detailCar.id) : false"
      @close="detailCarId = null"
      @toggle-finalist="toggleFinalistCar"
      @select-finance-option="setCarFinanceOverride"
    />

    <!-- 结论与评分规则抽屉 -->
    <CarReferenceDrawers
      v-model:conclusion-open="conclusionOpen"
      v-model:rules-open="rulesOpen"
      :content-data="contentData"
      :rules-data="rulesData"
    />

    <!-- 车市 AI 情报雷达抽屉 -->
    <CarRadarDrawer
      :open="radarOpen"
      :radar="radarData"
      :focus-car-id="radarFocusCarId"
      :down-payment="downPayment"
      :plan="plan"
      @close="radarOpen = false"
      @clear-focus-car="radarFocusCarId = null"
      @select-car="openCarDetailFromRadar"
      @refresh="refetchRadar()"
    />
  </PageFrame>
</template>
