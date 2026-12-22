<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import {
  AlertOctagon,
  Check,
  Info,
  LayoutGrid,
  Radar,
  Sparkles,
  Table2,
} from 'lucide-vue-next'
import DataTable, { type TableColumn } from '@/framework/components/DataTable.vue'
import SurfaceCard from '@/components/ui/SurfaceCard.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import CarFinanceOptionPicker from '@/components/car/CarFinanceOptionPicker.vue'
import CarFirstPaymentText from '@/components/car/CarFirstPaymentText.vue'
import {
  affordabilityMeta,
  alertTagClass,
  positiveTagClass,
  toneForStatus,
} from '@/components/car/carDisplayHelpers'
import type { AxisOut, CarBrandOut, CarOut, CarTagOut, StatusDefOut } from '@/types'
import { formatCurrency, formatWan } from '@/utils/format'

const VIEW_MODE_STORAGE_KEY = 'lifehub.carPrelim.viewMode.v1'
const LEGACY_VIEW_MODE_STORAGE_KEY = 'lifehub:car-prelim-view-mode'

const props = defineProps<{
  allCarsCount: number
  filteredCars: CarOut[]
  orderedStatuses: StatusDefOut[]
  brands: CarBrandOut[]
  bodyTypes: Record<string, string>
  axes: AxisOut[]
  selectedCarIds: string[]
  futureCount: number
  activeGroupFilter: string
  activeBodyFilter: string
  activeBrandFilter: string
  activeStageFilter: string
  onlyPreferredProfile: boolean
  preferredFilterLabel?: string
  selectWarning: string
  radarCountsByCar?: Record<string, number>
}>()

const emit = defineEmits<{
  'update:activeGroupFilter': [val: string]
  'update:activeBodyFilter': [val: string]
  'update:activeBrandFilter': [val: string]
  'update:activeStageFilter': [val: string]
  'update:onlyPreferredProfile': [val: boolean]
  resetFilters: []
  toggleFinalist: [carId: string]
  openDetail: [carId: string]
  openRadarForCar: [carId: string]
  selectCarFinance: [carId: string, optionId: string]
}>()

function loadViewMode(): 'cards' | 'table' {
  if (typeof window === 'undefined') return 'cards'
  try {
    const saved =
      window.localStorage.getItem(VIEW_MODE_STORAGE_KEY) ??
      window.localStorage.getItem(LEGACY_VIEW_MODE_STORAGE_KEY)
    return saved === 'table' ? 'table' : 'cards'
  } catch {
    return 'cards'
  }
}

const viewMode = ref<'cards' | 'table'>(loadViewMode())
watch(viewMode, (next) => {
  if (typeof window === 'undefined') return
  try {
    window.localStorage.setItem(VIEW_MODE_STORAGE_KEY, next)
  } catch {
    /* ignore */
  }
})

const hasAnyFilter = computed(
  () =>
    props.activeGroupFilter !== 'all' ||
    props.activeBodyFilter !== 'all' ||
    props.activeBrandFilter !== 'all' ||
    props.activeStageFilter !== 'all' ||
    props.onlyPreferredProfile,
)

const groupedCandidates = computed(() =>
  props.orderedStatuses
    .map((st) => ({
      key: st.key,
      label: st.label,
      tone: toneForStatus(st.key),
      items: props.filteredCars
        .filter((c) => c.status === st.key)
        .sort((a, b) => b.weighted - a.weighted),
    }))
    .filter((g) => g.items.length > 0),
)

function positiveTags(car: CarOut): CarTagOut[] {
  return (car.autoTags ?? []).filter((t) => t.category === 'positive')
}

function alertTags(car: CarOut): CarTagOut[] {
  return (car.autoTags ?? []).filter((t) => t.category !== 'positive')
}

function isHeroTag(tag: CarTagOut): boolean {
  return tag.key.startsWith('zero_interest') || tag.key.startsWith('warranty_')
}

const tableColumns = computed<TableColumn<CarOut>[]>(() => {
  const base: TableColumn<CarOut>[] = [
    { key: 'finalist', label: '对比', nowrap: true },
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
  const axisCols: TableColumn<CarOut>[] = props.axes.map((axis) => ({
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
</script>

<template>
  <section class="space-y-3 min-w-0">
    <!-- 筛选与视图切换栏 -->
    <SurfaceCard>
      <div class="space-y-3">
        <div class="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
          <div>
            <h2 class="text-[15px] font-semibold text-ink">
              初赛圈海选池（命中 {{ filteredCars.length }} / {{ allCarsCount }} 台）
            </h2>
            <p class="text-xs text-ink-muted mt-0.5">
              勾选进入「决赛圈」进行深度对比；可按需切换卡片浏览或全维排序表
            </p>
          </div>

          <div class="flex flex-wrap items-center gap-2 self-start">
            <!-- 视图切换：卡片 / 表格（避免同屏堆叠两份完整列表） -->
            <div class="inline-flex items-center rounded-lg border border-border bg-canvas p-0.5 text-xs">
              <button
                type="button"
                class="inline-flex items-center gap-1 rounded-md px-2.5 py-1 font-medium cursor-pointer transition-colors"
                :class="viewMode === 'cards' ? 'bg-ink text-surface' : 'text-ink-secondary hover:text-ink'"
                @click="viewMode = 'cards'"
              >
                <LayoutGrid class="h-3.5 w-3.5" />
                卡片视图
              </button>
              <button
                type="button"
                class="inline-flex items-center gap-1 rounded-md px-2.5 py-1 font-medium cursor-pointer transition-colors"
                :class="viewMode === 'table' ? 'bg-ink text-surface' : 'text-ink-secondary hover:text-ink'"
                @click="viewMode = 'table'"
              >
                <Table2 class="h-3.5 w-3.5" />
                排序数据表
              </button>
            </div>

            <!-- 车型系筛选 -->
            <div class="inline-flex items-center gap-1 rounded-lg border border-border bg-canvas p-0.5 text-xs">
              <button
                type="button"
                class="rounded-md px-2.5 py-1 font-medium cursor-pointer"
                :class="activeBodyFilter === 'all' ? 'bg-pine text-surface' : 'text-ink-secondary'"
                @click="emit('update:activeBodyFilter', 'all')"
              >
                全部车型
              </button>
              <button
                v-for="(label, key) in bodyTypes"
                :key="key"
                type="button"
                class="rounded-md px-2.5 py-1 font-medium cursor-pointer"
                :class="activeBodyFilter === key ? 'bg-pine text-surface' : 'text-ink-secondary'"
                @click="emit('update:activeBodyFilter', String(key))"
              >
                {{ label }}
              </button>
            </div>
          </div>
        </div>

        <!-- 状态分组 + 快捷筛选项 -->
        <div class="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            class="rounded-md px-2.5 py-1 text-xs font-medium transition-colors cursor-pointer"
            :class="activeGroupFilter === 'all' ? 'bg-ink text-surface' : 'bg-canvas border border-border text-ink-secondary'"
            @click="emit('update:activeGroupFilter', 'all')"
          >
            全部状态
          </button>
          <button
            v-for="st in orderedStatuses"
            :key="st.key"
            type="button"
            class="rounded-md px-2.5 py-1 text-xs font-medium transition-colors cursor-pointer"
            :class="activeGroupFilter === st.key ? 'bg-ink text-surface' : 'bg-canvas border border-border text-ink-secondary'"
            @click="emit('update:activeGroupFilter', st.key)"
          >
            {{ st.label }}
          </button>

          <span class="mx-1 h-4 w-px bg-border hidden sm:inline-block" />

          <button
            type="button"
            class="rounded-md px-2.5 py-1 text-xs font-medium border transition-colors cursor-pointer"
            :class="onlyPreferredProfile ? 'bg-indigo text-surface border-indigo' : 'bg-canvas border-border text-ink-secondary hover:border-indigo'"
            @click="emit('update:onlyPreferredProfile', !onlyPreferredProfile)"
          >
            {{ preferredFilterLabel || '仅看符合偏好配置' }}
          </button>
          <button
            type="button"
            class="rounded-md px-2.5 py-1 text-xs font-medium border transition-colors cursor-pointer"
            :class="activeStageFilter === 'future' ? 'bg-amber text-surface border-amber' : 'bg-canvas border-border text-ink-secondary hover:border-amber'"
            @click="emit('update:activeStageFilter', activeStageFilter === 'future' ? 'all' : 'future')"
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
            @click="emit('update:activeBrandFilter', 'all')"
          >
            全部
          </button>
          <button
            v-for="b in brands"
            :key="b.id"
            type="button"
            class="rounded-md px-2 py-0.5 text-[11.5px] font-medium transition-colors cursor-pointer"
            :class="activeBrandFilter === b.id ? 'bg-pine text-surface' : 'bg-canvas border border-border text-ink-secondary hover:border-pine'"
            @click="emit('update:activeBrandFilter', b.id)"
          >
            {{ b.name }}
          </button>
          <button
            v-if="hasAnyFilter"
            type="button"
            class="ml-auto text-[11px] text-pine hover:underline cursor-pointer"
            @click="emit('resetFilters')"
          >
            重置全部筛选
          </button>
        </div>
      </div>
    </SurfaceCard>

    <p v-if="selectWarning" class="text-xs text-amber font-medium">{{ selectWarning }}</p>

    <SurfaceCard v-if="filteredCars.length === 0">
      <div class="py-8 text-center text-xs text-ink-muted space-y-2">
        <div>当前筛选条件下没有匹配的车型</div>
        <button type="button" class="text-pine font-medium hover:underline cursor-pointer" @click="emit('resetFilters')">
          清空筛选条件
        </button>
      </div>
    </SurfaceCard>

    <!-- 视图 A：分组车型卡片 -->
    <div v-else-if="viewMode === 'cards'" class="space-y-4">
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
            @click="emit('toggleFinalist', car.id)"
            @keydown.enter.prevent="emit('toggleFinalist', car.id)"
            @keydown.space.prevent="emit('toggleFinalist', car.id)"
          >
            <div class="min-w-0 space-y-2.5">
              <div class="flex items-start justify-between gap-2">
                <div class="min-w-0">
                  <div class="flex flex-wrap items-baseline gap-x-1.5 gap-y-0.5">
                    <span v-if="car.brandName" class="rounded bg-surface-muted px-1.5 py-0.5 text-[10px] font-medium text-ink-secondary">
                      {{ car.brandName }}
                    </span>
                    <span class="text-[14.5px] font-semibold text-ink break-words">{{ car.name }}</span>
                    <span class="num text-xs font-medium text-ink-secondary">{{ formatWan(car.priceYuan) }}</span>
                    <button
                      v-if="(radarCountsByCar?.[car.id] ?? 0) > 0"
                      type="button"
                      class="inline-flex items-center gap-1 rounded bg-rust-soft/75 px-1.5 py-0.5 text-[10px] font-semibold text-rust hover:bg-rust hover:text-surface transition-colors cursor-pointer"
                      title="点击查看该车型的最新 AI 车市雷达情报"
                      @click.stop="emit('openRadarForCar', car.id)"
                    >
                      <Radar class="h-2.5 w-2.5" />
                      新情报 ×{{ radarCountsByCar?.[car.id] }}
                    </button>
                  </div>
                  <div class="text-[11.5px] text-ink-muted mt-0.5 flex flex-wrap items-center gap-1.5">
                    <span>{{ bodyTypes[car.bodyType] ?? car.bodyType }}</span>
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
                  @update:model-value="emit('selectCarFinance', car.id, $event)"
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
                    class="font-medium mt-0.5 text-ink"
                    :title="`签约垫付 ${formatWan(car.finance.upfrontCashYuan)}，国补 ${formatWan(car.finance.subsidyYuan)}`"
                  >
                    <CarFirstPaymentText
                      :first-payment-yuan="car.finance.firstPaymentYuan"
                      :net-first-payment-yuan="car.finance.netFirstPaymentYuan"
                      :subsidy-surplus-yuan="car.finance.subsidySurplusYuan"
                      :policy-down-applied="car.finance.policyDownApplied"
                      :down-payment-ratio="car.finance.downPaymentRatio"
                    />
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
                  @click.stop="emit('openDetail', car.id)"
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

    <!-- 视图 B：全量排序数据表 -->
    <DataTable
      v-else
      title="全量候选排序表"
      subtitle="点击列头任意排序；金额与标签随首付比例、补贴方案与单车金融方案实时重算"
      :columns="tableColumns"
      :rows="filteredCars"
      :row-key="(r) => r.id"
      default-sort-key="weighted"
      default-sort-dir="desc"
      min-width="1120px"
      :row-class="(r) => (r.status === 'out' ? 'opacity-60' : '')"
    >
      <template #cell-finalist="{ row }">
        <button
          type="button"
          class="inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-[11px] font-medium cursor-pointer transition-colors"
          :class="
            selectedCarIds.includes(row.id)
              ? 'bg-pine border-pine text-surface'
              : 'border-border bg-canvas text-ink-secondary hover:border-pine hover:text-pine'
          "
          @click="emit('toggleFinalist', row.id)"
        >
          <Check v-if="selectedCarIds.includes(row.id)" class="h-3 w-3" />
          {{ selectedCarIds.includes(row.id) ? '已选' : '对比' }}
        </button>
      </template>
      <template #cell-name="{ row }">
        <button
          type="button"
          class="text-left group cursor-pointer"
          @click="emit('openDetail', row.id)"
        >
          <div class="font-medium text-ink group-hover:text-pine transition-colors">
            <span v-if="row.brandName" class="text-[11px] text-ink-muted mr-1">[{{ row.brandName }}]</span>
            {{ row.name }}
          </div>
          <div class="text-[11px] text-ink-muted">
            {{ row.powertrain }} · {{ row.adasTier }}
            <span v-if="(row.effectiveFinancePolicy?.zeroInterestMonths ?? 0) > 0" class="text-pine">
              · {{ (row.effectiveFinancePolicy?.zeroInterestMonths ?? 0) >= 60 ? '5年0息' : `前${Math.round((row.effectiveFinancePolicy?.zeroInterestMonths ?? 0) / 12)}年0息` }}
            </span>
          </div>
        </button>
      </template>
      <template #cell-status="{ row }">
        <StatusBadge :tone="toneForStatus(row.status)">{{ row.statusLabel }}</StatusBadge>
      </template>
      <template #cell-financeOption="{ row }">
        <CarFinanceOptionPicker
          compact
          :options="row.financeOptions ?? []"
          :model-value="row.activeFinanceOptionId ?? 'standard'"
          @update:model-value="emit('selectCarFinance', row.id, $event)"
        />
      </template>
      <template #cell-price="{ row }">
        <span class="font-medium text-ink">{{ formatWan(row.priceYuan) }}</span>
      </template>
      <template #cell-firstPayment="{ row }">
        <div :title="`签约当天 ${formatWan(row.finance.upfrontCashYuan)}，补贴 ${formatWan(row.finance.subsidyYuan)}`">
          <CarFirstPaymentText
            :first-payment-yuan="row.finance.firstPaymentYuan"
            :net-first-payment-yuan="row.finance.netFirstPaymentYuan"
            :subsidy-surplus-yuan="row.finance.subsidySurplusYuan"
          />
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
  </section>
</template>
