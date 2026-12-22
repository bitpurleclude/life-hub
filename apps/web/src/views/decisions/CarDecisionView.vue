<script setup lang="ts">
import { computed, defineAsyncComponent, onScopeDispose, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import {
  ArrowRight,
  Award,
  BookOpen,
  Building2,
  Calculator,
  Filter,
  Radar,
  Scale,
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
import { QUERY_KEYS } from '@/api/queryKeys'
import type { CarOut } from '@/types'
import { selectDefaultCompareIds, useCarPrefsHydration } from '@/composables/useCarPrefsHydration'
import { useNotice } from '@/composables/useNotice'
import { useRouteQueryState } from '@/framework/composables/useRouteQueryState'
import { MODULE_PATHS } from '@/framework/modules'
import PageFrame from '@/framework/components/PageFrame.vue'
import SurfaceCard from '@/components/ui/SurfaceCard.vue'
import PercentRatioControl from '@/components/ui/PercentRatioControl.vue'
import CarCustomCalcPanel from '@/components/car/CarCustomCalcPanel.vue'
import CarAffordabilityPanel from '@/components/car/CarAffordabilityPanel.vue'
import CarPrelimPool from '@/components/car/CarPrelimPool.vue'
import CarTasksAndLogPanel from '@/components/car/CarTasksAndLogPanel.vue'
import FinalistComparePanel from '@/components/car/FinalistComparePanel.vue'
import { formatCurrency, formatDate, formatPercent } from '@/utils/format'

const BrandPolicyDrawer = defineAsyncComponent(() => import('@/components/car/BrandPolicyDrawer.vue'))
const CarRadarDrawer = defineAsyncComponent(() => import('@/components/car/CarRadarDrawer.vue'))
const CarDetailDrawer = defineAsyncComponent(() => import('@/components/car/CarDetailDrawer.vue'))
const CarReferenceDrawers = defineAsyncComponent(() => import('@/components/car/CarReferenceDrawers.vue'))

type CarStageTab = 'prelim' | 'finalist'

function parseCarStageTab(raw: unknown): CarStageTab {
  return raw === 'finalist' ? 'finalist' : 'prelim'
}

const POWERTRAIN_LABELS: Record<string, string> = {
  bev: '纯电',
  phev: '插混',
  reev: '增程',
}

const router = useRouter()
const queryClient = useQueryClient()
const { notice, showNotice, dismissNotice } = useNotice()

const { state: activeStageTab, setState: setActiveStageTab } = useRouteQueryState<CarStageTab>('tab', {
  defaultValue: 'prelim',
  parse: parseCarStageTab,
  omitDefault: true,
})
const onlyPreferredProfile = ref<boolean>(false)

const selectWarning = ref<string>('')
const conclusionOpen = ref<boolean>(false)
const rulesOpen = ref<boolean>(false)
const brandsOpen = ref<boolean>(false)
const radarOpen = ref<boolean>(false)
const radarFocusCarId = ref<string | null>(null)
const customCalcOpen = ref<boolean>(false)
const detailCarId = ref<string | null>(null)

const brandsMounted = ref<boolean>(false)
const detailMounted = ref<boolean>(false)
const referenceMounted = ref<boolean>(false)
const radarMounted = ref<boolean>(false)

watch(brandsOpen, (open) => {
  if (open) brandsMounted.value = true
})
watch(detailCarId, (id) => {
  if (id !== null) detailMounted.value = true
})
watch([conclusionOpen, rulesOpen], ([cOpen, rOpen]) => {
  if (cOpen || rOpen) referenceMounted.value = true
})
watch(radarOpen, (open) => {
  if (open) radarMounted.value = true
})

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
    showNotice('rust', `保存对比与筛选偏好失败：${getErrorMessage(err)}`)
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
    ...QUERY_KEYS.car.carsPrefix,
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
  queryKey: QUERY_KEYS.car.rules,
  queryFn: fetchCarRules,
})

const { data: radarData, refetch: refetchRadar } = useQuery({
  queryKey: computed(() => [...QUERY_KEYS.car.radarPrefix, debouncedDownPayment.value, plan.value]),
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
  queryKey: QUERY_KEYS.matterContent('car'),
  queryFn: () => fetchMatterContent('car'),
})

const { data: tasksData } = useQuery({
  queryKey: QUERY_KEYS.tasks('car'),
  queryFn: () => fetchTasks('car', 'all'),
})

const { data: customFinance } = useQuery({
  queryKey: computed(() => [
    ...QUERY_KEYS.car.financeCustomPrefix,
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

const toggleTaskMutation = useMutation({
  mutationFn: ({ id, nextStatus }: { id: string; nextStatus: 'open' | 'done' }) =>
    patchTask(id, { status: nextStatus }),
  onSuccess: () => {
    showNotice('pine', '已保存待核实状态')
    queryClient.invalidateQueries({ queryKey: QUERY_KEYS.tasks('car') })
    queryClient.invalidateQueries({ queryKey: QUERY_KEYS.overview })
  },
  onError: (err) => {
    showNotice('rust', getErrorMessage(err))
  },
})

const orderedStatuses = computed(() =>
  [...(carsData.value?.statusDefinitions ?? [])].sort((a, b) => a.order - b.order),
)

const preferredFilterLabel = computed(() => {
  const tr = rulesData.value?.tagRules
  if (!tr) return '仅看符合偏好配置'
  const parts: string[] = []
  if (tr.preferredSeats) parts.push(`${tr.preferredSeats}座`)
  const ptLabel = POWERTRAIN_LABELS[tr.preferredPowertrain]
  if (ptLabel) parts.push(ptLabel)
  const formText = parts.join('')
  const hasAdasPref = Boolean(tr.requireCityNca || tr.preferHuaweiAdas)
  if (formText && hasAdasPref) return `仅看${formText} + 偏好智驾`
  if (formText) return `仅看${formText}偏好形态`
  return '仅看符合偏好配置'
})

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
    if (onlyPreferredProfile.value) {
      const tr = rulesData.value?.tagRules
      const tags = c.autoTags ?? []
      const hasAdasMismatchWarning = tags.some(
        (t) => (t.category === 'warning' || t.category === 'danger') && t.key.startsWith('adas_'),
      )
      if (tr) {
        const powerOk = c.powertrainKind === tr.preferredPowertrain
        const seatsOk = c.seats === tr.preferredSeats
        const ncaOk = !tr.requireCityNca || Boolean(c.cityNca)
        const adasOk = ncaOk && !hasAdasMismatchWarning
        if (!powerOk || !seatsOk || !adasOk) return false
      } else {
        const hasPreferredForm = tags.some((t) => t.key === 'form_preferred')
        if (!hasPreferredForm || hasAdasMismatchWarning) return false
      }
    }
    return true
  })
})

const selectedCars = computed(() => {
  if (!carsData.value) return []
  const byId = new Map(carsData.value.cars.map((c) => [c.id, c]))
  return selectedCarIds.value.map((id) => byId.get(id)).filter((c): c is CarOut => Boolean(c))
})

const futureCount = computed(
  () => (carsData.value?.cars ?? []).filter((c) => c.marketStage === 'upcoming' || c.marketStage === 'facelift_expected').length,
)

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
  setActiveStageTab('prelim')
  activeGroupFilter.value = 'all'
  activeBodyFilter.value = 'all'
  activeStageFilter.value = 'all'
  onlyPreferredProfile.value = false
  activeBrandFilter.value = brandId
}

function resetAllFilters() {
  activeGroupFilter.value = 'all'
  activeBodyFilter.value = 'all'
  activeBrandFilter.value = 'all'
  activeStageFilter.value = 'all'
  onlyPreferredProfile.value = false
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
    @dismiss-notice="dismissNotice"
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
        type="button"
        class="inline-flex items-center gap-1.5 rounded-lg border px-3 py-2 text-xs font-medium transition-colors cursor-pointer"
        :class="customCalcOpen ? 'border-pine bg-pine-soft/60 text-pine' : 'border-border bg-surface text-ink hover:bg-surface-hover'"
        @click="customCalcOpen = !customCalcOpen"
      >
        <Calculator class="h-3.5 w-3.5 text-pine" />
        {{ customCalcOpen ? '收起测算' : '任意车价' }}
      </button>

      <!-- 参考资料与规则收纳胶囊组 -->
      <div class="inline-flex items-center rounded-lg border border-border bg-surface p-0.5 text-xs">
        <button
          v-if="brands.length > 0"
          type="button"
          class="inline-flex items-center gap-1 rounded-md px-2.5 py-1.5 font-medium text-ink-secondary hover:text-ink hover:bg-surface-hover cursor-pointer"
          @click="brandsOpen = true"
        >
          <Building2 class="h-3.5 w-3.5 text-pine" />
          品牌({{ brands.length }})
        </button>
        <button
          v-if="rulesData"
          type="button"
          class="inline-flex items-center gap-1 rounded-md px-2.5 py-1.5 font-medium text-ink-secondary hover:text-ink hover:bg-surface-hover cursor-pointer"
          @click="rulesOpen = true"
        >
          <Scale class="h-3.5 w-3.5 text-indigo" />
          规则
        </button>
        <button
          v-if="contentData"
          type="button"
          class="inline-flex items-center gap-1 rounded-md px-2.5 py-1.5 font-medium text-pine hover:bg-pine-soft/50 cursor-pointer"
          @click="conclusionOpen = true"
        >
          <BookOpen class="h-3.5 w-3.5" />
          结论资料
        </button>
      </div>
    </template>

    <template v-if="carsData">
      <!-- 0. 自由价格测算器（按需展开） -->
      <CarCustomCalcPanel
        v-if="customCalcOpen"
        v-model:price-yuan="customForm.priceYuan"
        v-model:upkeep-monthly-yuan="customForm.upkeepMonthlyYuan"
        v-model:interest-free="customForm.interestFree"
        :down-payment="downPayment"
        :plan="plan"
        :finance="customFinance"
      />

      <!-- 0.5 存款与流水联动 · 当前可负担月供面板 -->
      <CarAffordabilityPanel
        v-if="affordability"
        v-model:cashflow-basis="cashflowBasis"
        :affordability="affordability"
        @go-ledger="router.push(MODULE_PATHS.ledgerOverview)"
      />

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
            @click="setActiveStageTab('prelim')"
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
            @click="setActiveStageTab('finalist')"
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
              @click="setActiveStageTab('finalist')"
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
        @back-to-prelim="setActiveStageTab('prelim')"
        @pick-recommended="pickRecommendedFinalists"
        @select-car-finance="setCarFinanceOverride"
      />

      <!-- ==================== 初赛圈视图 ==================== -->
      <template v-else>
        <CarPrelimPool
          v-model:active-group-filter="activeGroupFilter"
          v-model:active-body-filter="activeBodyFilter"
          v-model:active-brand-filter="activeBrandFilter"
          v-model:active-stage-filter="activeStageFilter"
          v-model:only-preferred-profile="onlyPreferredProfile"
          :preferred-filter-label="preferredFilterLabel"
          :all-cars-count="carsData.cars.length"
          :filtered-cars="filteredCars"
          :ordered-statuses="orderedStatuses"
          :brands="brands"
          :body-types="carsData.bodyTypes"
          :axes="carsData.axes"
          :selected-car-ids="selectedCarIds"
          :future-count="futureCount"
          :select-warning="selectWarning"
          :radar-counts-by-car="radarData?.counts.byCarActive"
          @reset-filters="resetAllFilters"
          @toggle-finalist="toggleFinalistCar"
          @open-detail="(id) => (detailCarId = id)"
          @open-radar-for-car="openRadarForCar"
          @select-car-finance="setCarFinanceOverride"
        />

        <CarTasksAndLogPanel
          :tasks="tasksData?.items ?? []"
          :changelog="contentData?.changelog ?? []"
          @toggle-task="(id, nextStatus) => toggleTaskMutation.mutate({ id, nextStatus })"
        />
      </template>
    </template>

    <!-- 品牌条件与金融政策库抽屉（按需懒加载） -->
    <BrandPolicyDrawer
      v-if="brandsMounted"
      :open="brandsOpen"
      :brands="brands"
      :cars="carsData?.cars ?? []"
      :rules="rulesData"
      @close="brandsOpen = false"
      @filter-brand="jumpToBrandFilter"
    />

    <!-- 车型详情抽屉（按需懒加载） -->
    <CarDetailDrawer
      v-if="detailMounted"
      :car="detailCar"
      :down-payment="downPayment"
      :plan="plan"
      :is-selected="detailCar ? selectedCarIds.includes(detailCar.id) : false"
      @close="detailCarId = null"
      @toggle-finalist="toggleFinalistCar"
      @select-finance-option="setCarFinanceOverride"
    />

    <!-- 结论与评分规则抽屉（按需懒加载） -->
    <CarReferenceDrawers
      v-if="referenceMounted"
      v-model:conclusion-open="conclusionOpen"
      v-model:rules-open="rulesOpen"
      :content-data="contentData"
      :rules-data="rulesData"
    />

    <!-- 车市 AI 情报雷达抽屉（按需懒加载） -->
    <CarRadarDrawer
      v-if="radarMounted"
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
