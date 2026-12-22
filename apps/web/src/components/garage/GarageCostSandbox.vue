<script lang="ts">
import type {
  CarGarageProfileIn,
  CarGarageProfileOut,
  CarGarageSummaryOut,
} from '@/types'

export function toCarGarageProfileIn(p: CarGarageProfileOut): CarGarageProfileIn {
  return {
    mode: p.mode,
    vehicleName: p.vehicleName,
    powerKind: p.powerKind,
    purchasePriceYuan: p.purchasePriceYuan,
    purchaseDate: p.purchaseDate,
    plateRegion: p.plateRegion,
    odometerKm: p.odometerKm,
    annualKm: p.annualKm,
    energyPer100Km: p.energyPer100Km,
    homeChargeRatio: p.homeChargeRatio,
    homeElecPriceYuan: p.homeElecPriceYuan,
    publicElecPriceYuan: p.publicElecPriceYuan,
    fuelPriceYuan: p.fuelPriceYuan,
    phevEvRatio: p.phevEvRatio,
    phevFuelPer100Km: p.phevFuelPer100Km,
    annualInsuranceYuan: p.annualInsuranceYuan,
    monthlyParkingYuan: p.monthlyParkingYuan,
    annualMaintenanceYuan: p.annualMaintenanceYuan,
    annualTollWashYuan: p.annualTollWashYuan,
    decisionUpkeepBaselineYuan: p.decisionUpkeepBaselineYuan,
    warrantyNotes: p.warrantyNotes,
    usageNotes: p.usageNotes,
  }
}
</script>

<script setup lang="ts">
import { computed, reactive, watch } from 'vue'
import {
  BatteryCharging,
  CarFront,
  Fuel,
  RotateCcw,
  Save,
  Sparkles,
  Zap,
} from 'lucide-vue-next'
import SurfaceCard from '@/components/ui/SurfaceCard.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import { formatCurrency, formatDateTime, formatPercent } from '@/utils/format'

const props = withDefaults(
  defineProps<{
    profile: CarGarageProfileOut
    summary: CarGarageSummaryOut
    busy?: boolean
  }>(),
  {
    busy: false,
  },
)

const emit = defineEmits<{
  save: [payload: CarGarageProfileIn]
}>()

const POWER_KIND_OPTIONS: Array<{
  key: CarGarageProfileIn['powerKind']
  label: string
  desc: string
  icon: typeof Zap
}> = [
  { key: 'bev', label: '纯电 BEV', desc: '按电耗与家充/快充比例测算', icon: Zap },
  { key: 'phev', label: '插混 / 增程', desc: '纯电与馈电油耗按占比合并', icon: BatteryCharging },
  { key: 'ice', label: '燃油 ICE', desc: '按百公里油耗与油价测算', icon: Fuel },
]

const ANNUAL_KM_PRESETS = [8000, 12000, 15000, 20000]
const HOME_CHARGE_PRESETS = [0, 0.5, 0.75, 0.9, 1]
const PHEV_EV_PRESETS = [0.5, 0.7, 0.85, 1]

const draft = reactive<CarGarageProfileIn>(toCarGarageProfileIn(props.profile))

function syncFromProps() {
  Object.assign(draft, toCarGarageProfileIn(props.profile))
}

watch(() => props.profile, syncFromProps, { deep: true })

const isDirty = computed(() => {
  const base = toCarGarageProfileIn(props.profile)
  return (Object.keys(base) as Array<keyof CarGarageProfileIn>).some((k) => {
    const a = draft[k]
    const b = base[k]
    if (typeof a === 'number' && typeof b === 'number') {
      return Math.abs(a - b) > 1e-6
    }
    return a !== b
  })
})

const homeChargePct = computed({
  get: () => Math.round((draft.homeChargeRatio || 0) * 100),
  set: (pct: number) => {
    const safe = Math.min(100, Math.max(0, Number(pct) || 0))
    draft.homeChargeRatio = Math.round(safe) / 100
  },
})

const phevEvPct = computed({
  get: () => Math.round((draft.phevEvRatio || 0) * 100),
  set: (pct: number) => {
    const safe = Math.min(100, Math.max(0, Number(pct) || 0))
    draft.phevEvRatio = Math.round(safe) / 100
  },
})

const energyFieldLabel = computed(() => {
  if (draft.powerKind === 'ice') return '百公里油耗（L/100km）'
  if (draft.powerKind === 'phev') return '纯电百公里电耗（kWh/100km）'
  return '百公里综合电耗（kWh/100km）'
})

const weightedElecPreview = computed(() => {
  const ratio = Math.min(1, Math.max(0, Number(draft.homeChargeRatio) || 0))
  const home = Math.max(0, Number(draft.homeElecPriceYuan) || 0)
  const pub = Math.max(0, Number(draft.publicElecPriceYuan) || 0)
  return ratio * home + (1 - ratio) * pub
})

function clampNum(val: number, min: number, max: number): number {
  if (!Number.isFinite(val)) return min
  return Math.min(max, Math.max(min, val))
}

function submitProfile() {
  const payload: CarGarageProfileIn = {
    mode: draft.mode,
    vehicleName: draft.vehicleName.trim().slice(0, 120),
    powerKind: draft.powerKind,
    purchasePriceYuan: clampNum(Number(draft.purchasePriceYuan), 0, 100000000),
    purchaseDate: draft.purchaseDate.trim().slice(0, 32),
    plateRegion: draft.plateRegion.trim().slice(0, 64),
    odometerKm: Math.round(clampNum(Number(draft.odometerKm), 0, 5000000)),
    annualKm: Math.round(clampNum(Number(draft.annualKm), 0, 200000)),
    energyPer100Km: clampNum(Number(draft.energyPer100Km), 0, 100),
    homeChargeRatio: clampNum(Number(draft.homeChargeRatio), 0, 1),
    homeElecPriceYuan: clampNum(Number(draft.homeElecPriceYuan), 0, 20),
    publicElecPriceYuan: clampNum(Number(draft.publicElecPriceYuan), 0, 20),
    fuelPriceYuan: clampNum(Number(draft.fuelPriceYuan), 0, 50),
    phevEvRatio: clampNum(Number(draft.phevEvRatio), 0, 1),
    phevFuelPer100Km: clampNum(Number(draft.phevFuelPer100Km), 0, 50),
    annualInsuranceYuan: clampNum(Number(draft.annualInsuranceYuan), 0, 1000000),
    monthlyParkingYuan: clampNum(Number(draft.monthlyParkingYuan), 0, 100000),
    annualMaintenanceYuan: clampNum(Number(draft.annualMaintenanceYuan), 0, 1000000),
    annualTollWashYuan: clampNum(Number(draft.annualTollWashYuan), 0, 1000000),
    decisionUpkeepBaselineYuan: clampNum(Number(draft.decisionUpkeepBaselineYuan), 0, 100000),
    warrantyNotes: draft.warrantyNotes.trim().slice(0, 2000),
    usageNotes: draft.usageNotes.trim().slice(0, 2000),
  }
  emit('save', payload)
}

const BREAKDOWN_COLORS: Record<string, { bar: string; dot: string }> = {
  energy: { bar: 'bg-chart-1', dot: 'bg-chart-1' },
  insurance: { bar: 'bg-chart-2', dot: 'bg-chart-2' },
  parking: { bar: 'bg-chart-3', dot: 'bg-chart-3' },
  maintenance: { bar: 'bg-chart-5', dot: 'bg-chart-5' },
  toll_wash: { bar: 'bg-chart-6', dot: 'bg-chart-6' },
}

function breakdownColor(key: string) {
  return BREAKDOWN_COLORS[key] ?? { bar: 'bg-pine', dot: 'bg-pine' }
}

const rankedBreakdown = computed(() =>
  [...props.summary.costBreakdown].sort((a, b) => b.annualYuan - a.annualYuan),
)

const baselineDiffMeta = computed(() => {
  const diff = props.summary.vsDecisionDiffYuan
  if (diff > 0.5) {
    return {
      tone: 'rust' as const,
      badge: '高于基准',
      headline: `比选车决策基准高 ${formatCurrency(diff, { decimals: 0 })}/月`,
      tip: '可优先检查家充比例、年度车险比价或停车方案，把实际月养车压回预算内。',
    }
  }
  if (diff < -0.5) {
    return {
      tone: 'pine' as const,
      badge: '低于基准',
      headline: `比选车决策基准低 ${formatCurrency(Math.abs(diff), { decimals: 0 })}/月`,
      tip: '实际养车预期低于选车阶段预留口径，月度现金流留有安全缓冲。',
    }
  }
  return {
    tone: 'slate' as const,
    badge: '与基准持平',
    headline: '与选车决策养车基准基本持平',
    tip: '当前养车测算与选车测算口径一致，后续提车后可按真实账单微调。',
  }
})

const powerKindBadgeLabel = computed(() => {
  if (props.profile.powerKind === 'phev') return '插混/增程'
  if (props.profile.powerKind === 'ice') return '燃油'
  return '纯电'
})
</script>

<template>
  <div class="grid grid-cols-1 xl:grid-cols-12 gap-5 items-start">
    <!-- 左列：养车成本沙盘 + 车辆档案表单 -->
    <SurfaceCard class="xl:col-span-7">
      <form class="space-y-6" @submit.prevent="submitProfile">
        <!-- 顶部栏 -->
        <div class="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between border-b border-border/70 pb-4">
          <div class="min-w-0">
            <div class="flex flex-wrap items-center gap-2">
              <h2 class="text-base font-semibold text-ink">养车成本沙盘与车辆档案</h2>
              <StatusBadge v-if="isDirty" tone="amber" dot>有未保存修改</StatusBadge>
              <StatusBadge v-else tone="pine">已同步</StatusBadge>
            </div>
            <p class="text-xs text-ink-secondary mt-1">
              调整动力类型、行驶里程、补能电价与固定支出，点击「保存并重算」后同步更新全部养车指标。
            </p>
          </div>
          <div class="flex items-center gap-2 shrink-0">
            <button
              v-if="isDirty"
              type="button"
              :disabled="busy"
              class="inline-flex items-center gap-1 rounded-lg border border-border px-2.5 py-1.5 text-xs text-ink-secondary hover:bg-surface-muted disabled:opacity-50 cursor-pointer"
              @click="syncFromProps"
            >
              <RotateCcw class="h-3.5 w-3.5" />
              <span>撤销</span>
            </button>
            <button
              type="submit"
              :disabled="busy || !isDirty"
              class="inline-flex items-center gap-1.5 rounded-lg bg-pine text-surface px-3.5 py-1.5 text-xs font-medium hover:bg-pine-hover disabled:opacity-45 transition-colors cursor-pointer"
            >
              <Save class="h-3.5 w-3.5" />
              <span>{{ busy ? '保存中…' : '保存并重算' }}</span>
            </button>
          </div>
        </div>

        <!-- 1. 动力类型与行驶补能 -->
        <section class="space-y-4">
          <div class="flex items-center justify-between gap-2">
            <h3 class="text-xs font-semibold uppercase tracking-wider text-ink-muted">
              一、动力形式与补能参数
            </h3>
            <span
              v-if="!isDirty"
              class="num text-[11px] text-ink-muted"
            >
              已同步纯补能：¥{{ summary.energyCostPerKmYuan.toFixed(2) }}/km
            </span>
            <span
              v-else-if="draft.powerKind !== 'ice'"
              class="num text-[11px] text-amber"
            >
              未保存预览 · 加权电价约 ¥{{ weightedElecPreview.toFixed(2) }}/度
            </span>
          </div>

          <div class="grid grid-cols-1 sm:grid-cols-3 gap-2">
            <button
              v-for="opt in POWER_KIND_OPTIONS"
              :key="opt.key"
              type="button"
              class="rounded-xl border p-3 text-left transition-all cursor-pointer"
              :class="
                draft.powerKind === opt.key
                  ? 'border-pine bg-pine-soft/70 text-ink shadow-2xs'
                  : 'border-border bg-canvas/45 text-ink-secondary hover:border-border-strong hover:text-ink'
              "
              @click="draft.powerKind = opt.key"
            >
              <div class="flex items-center gap-1.5 text-xs font-semibold">
                <component
                  :is="opt.icon"
                  class="h-3.5 w-3.5"
                  :class="draft.powerKind === opt.key ? 'text-pine' : 'text-ink-muted'"
                />
                <span>{{ opt.label }}</span>
              </div>
              <p class="text-[11px] text-ink-muted mt-1 leading-snug">{{ opt.desc }}</p>
            </button>
          </div>

          <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <!-- 年行驶里程 -->
            <div class="space-y-1.5">
              <label class="block text-xs">
                <span class="font-medium text-ink-secondary">年行驶里程（km/年）</span>
                <input
                  v-model.number="draft.annualKm"
                  type="number"
                  min="0"
                  max="200000"
                  step="500"
                  class="num mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
                />
              </label>
              <div class="flex flex-wrap gap-1.5">
                <button
                  v-for="km in ANNUAL_KM_PRESETS"
                  :key="km"
                  type="button"
                  class="num rounded-md border px-2 py-0.5 text-[11px] transition-colors cursor-pointer"
                  :class="
                    draft.annualKm === km
                      ? 'border-pine bg-pine-soft text-pine font-medium'
                      : 'border-border bg-canvas text-ink-secondary hover:text-ink'
                  "
                  @click="draft.annualKm = km"
                >
                  {{ (km / 1000).toFixed(0) }}k km
                </button>
              </div>
            </div>

            <!-- 百公里能耗 -->
            <label class="block text-xs">
              <span class="font-medium text-ink-secondary">{{ energyFieldLabel }}</span>
              <input
                v-model.number="draft.energyPer100Km"
                type="number"
                min="0"
                max="100"
                step="0.5"
                class="num mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
              />
              <span class="block text-[11px] text-ink-muted mt-1">
                {{
                  draft.powerKind === 'ice'
                    ? '常见家用紧凑/中型油车综合约 6.5 - 8.5 L/100km'
                    : '常见家用纯电/混动纯电综合约 13 - 17 kWh/100km'
                }}
              </span>
            </label>
          </div>

          <!-- 纯电 / 插混 充电参数 -->
          <div
            v-if="draft.powerKind === 'bev' || draft.powerKind === 'phev'"
            class="rounded-xl border border-border/80 bg-canvas/45 p-3.5 space-y-3.5"
          >
            <!-- 家充比例滑块 -->
            <div class="space-y-1.5">
              <div class="flex items-center justify-between gap-2 text-xs">
                <span class="font-medium text-ink-secondary">家充桩充电比例</span>
                <span class="num font-semibold text-pine">
                  家充 {{ homeChargePct }}% · 公共快充 {{ 100 - homeChargePct }}%
                </span>
              </div>
              <div class="flex items-center gap-3">
                <input
                  v-model.number="homeChargePct"
                  type="range"
                  min="0"
                  max="100"
                  step="5"
                  class="w-full h-1.5 rounded-lg bg-border accent-pine cursor-pointer"
                />
                <div class="inline-flex items-center rounded-lg border border-border bg-surface px-2 py-1 shrink-0">
                  <input
                    v-model.number="homeChargePct"
                    type="number"
                    min="0"
                    max="100"
                    step="1"
                    class="num w-10 bg-transparent text-right text-xs font-semibold text-ink focus:outline-none"
                  />
                  <span class="num text-[11px] text-ink-muted ml-0.5">%</span>
                </div>
              </div>
              <div class="flex flex-wrap gap-1.5">
                <button
                  v-for="r in HOME_CHARGE_PRESETS"
                  :key="r"
                  type="button"
                  class="num rounded-md border px-2 py-0.5 text-[11px] transition-colors cursor-pointer"
                  :class="
                    Math.abs(draft.homeChargeRatio - r) < 0.005
                      ? 'border-pine bg-pine-soft text-pine font-medium'
                      : 'border-border bg-surface text-ink-secondary hover:text-ink'
                  "
                  @click="draft.homeChargeRatio = r"
                >
                  {{ Math.round(r * 100) }}%
                </button>
              </div>
            </div>

            <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <label class="block text-xs">
                <span class="font-medium text-ink-secondary">家充谷电/平电价（元/度）</span>
                <input
                  v-model.number="draft.homeElecPriceYuan"
                  type="number"
                  min="0"
                  max="20"
                  step="0.05"
                  class="num mt-1 w-full rounded-lg border border-border bg-surface px-3 py-1.5 text-xs text-ink focus:outline-none focus:border-pine"
                />
              </label>
              <label class="block text-xs">
                <span class="font-medium text-ink-secondary">公共快充均价（元/度）</span>
                <input
                  v-model.number="draft.publicElecPriceYuan"
                  type="number"
                  min="0"
                  max="20"
                  step="0.05"
                  class="num mt-1 w-full rounded-lg border border-border bg-surface px-3 py-1.5 text-xs text-ink focus:outline-none focus:border-pine"
                />
              </label>
            </div>
          </div>

          <!-- 插混 / 增程专属油电占比与油耗 -->
          <div
            v-if="draft.powerKind === 'phev'"
            class="rounded-xl border border-amber/25 bg-amber-soft/35 p-3.5 space-y-3.5"
          >
            <div class="space-y-1.5">
              <div class="flex items-center justify-between gap-2 text-xs">
                <span class="font-medium text-ink-secondary">插混纯电行驶里程占比</span>
                <span class="num font-semibold text-amber">
                  纯电 {{ phevEvPct }}% · 用油 {{ 100 - phevEvPct }}%
                </span>
              </div>
              <div class="flex items-center gap-3">
                <input
                  v-model.number="phevEvPct"
                  type="range"
                  min="0"
                  max="100"
                  step="5"
                  class="w-full h-1.5 rounded-lg bg-border accent-amber cursor-pointer"
                />
                <div class="inline-flex items-center rounded-lg border border-border bg-surface px-2 py-1 shrink-0">
                  <input
                    v-model.number="phevEvPct"
                    type="number"
                    min="0"
                    max="100"
                    step="1"
                    class="num w-10 bg-transparent text-right text-xs font-semibold text-ink focus:outline-none"
                  />
                  <span class="num text-[11px] text-ink-muted ml-0.5">%</span>
                </div>
              </div>
              <div class="flex flex-wrap gap-1.5">
                <button
                  v-for="r in PHEV_EV_PRESETS"
                  :key="r"
                  type="button"
                  class="num rounded-md border px-2 py-0.5 text-[11px] transition-colors cursor-pointer"
                  :class="
                    Math.abs(draft.phevEvRatio - r) < 0.005
                      ? 'border-amber bg-amber-soft text-amber font-medium'
                      : 'border-border bg-surface text-ink-secondary hover:text-ink'
                  "
                  @click="draft.phevEvRatio = r"
                >
                  {{ Math.round(r * 100) }}%
                </button>
              </div>
            </div>

            <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <label class="block text-xs">
                <span class="font-medium text-ink-secondary">馈电百公里油耗（L/100km）</span>
                <input
                  v-model.number="draft.phevFuelPer100Km"
                  type="number"
                  min="0"
                  max="50"
                  step="0.2"
                  class="num mt-1 w-full rounded-lg border border-border bg-surface px-3 py-1.5 text-xs text-ink focus:outline-none focus:border-pine"
                />
              </label>
              <label class="block text-xs">
                <span class="font-medium text-ink-secondary">汽油参考单价（元/L）</span>
                <input
                  v-model.number="draft.fuelPriceYuan"
                  type="number"
                  min="0"
                  max="50"
                  step="0.1"
                  class="num mt-1 w-full rounded-lg border border-border bg-surface px-3 py-1.5 text-xs text-ink focus:outline-none focus:border-pine"
                />
              </label>
            </div>
          </div>

          <!-- 燃油专属油价 -->
          <div v-if="draft.powerKind === 'ice'" class="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <label class="block text-xs">
              <span class="font-medium text-ink-secondary">汽油参考单价（元/L）</span>
              <input
                v-model.number="draft.fuelPriceYuan"
                type="number"
                min="0"
                max="50"
                step="0.1"
                class="num mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
              />
            </label>
          </div>
        </section>

        <!-- 2. 固定与周期养车支出 -->
        <section class="space-y-3.5 pt-4 border-t border-border/70">
          <h3 class="text-xs font-semibold uppercase tracking-wider text-ink-muted">
            二、固定与周期养车支出
          </h3>
          <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3.5">
            <label class="block text-xs">
              <span class="font-medium text-ink-secondary">年度车险（元/年）</span>
              <input
                v-model.number="draft.annualInsuranceYuan"
                type="number"
                min="0"
                step="100"
                class="num mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
              />
            </label>
            <label class="block text-xs">
              <span class="font-medium text-ink-secondary">月度停车费（元/月）</span>
              <input
                v-model.number="draft.monthlyParkingYuan"
                type="number"
                min="0"
                step="50"
                class="num mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
              />
            </label>
            <label class="block text-xs">
              <span class="font-medium text-ink-secondary">年度常规保养（元/年）</span>
              <input
                v-model.number="draft.annualMaintenanceYuan"
                type="number"
                min="0"
                step="100"
                class="num mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
              />
            </label>
            <label class="block text-xs">
              <span class="font-medium text-ink-secondary">年度过路与洗车（元/年）</span>
              <input
                v-model.number="draft.annualTollWashYuan"
                type="number"
                min="0"
                step="100"
                class="num mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
              />
            </label>
            <label class="block text-xs sm:col-span-2">
              <span class="font-medium text-ink-secondary">选车决策月养车基准（元/月）</span>
              <input
                v-model.number="draft.decisionUpkeepBaselineYuan"
                type="number"
                min="0"
                step="50"
                class="num mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
              />
              <span class="block text-[11px] text-ink-muted mt-1">
                用于与购车决策测算的月度养车假设对比，识别潜在超支。
              </span>
            </label>
          </div>
        </section>

        <!-- 3. 车辆档案与质保备注 -->
        <section class="space-y-3.5 pt-4 border-t border-border/70">
          <div class="flex items-center justify-between gap-2">
            <h3 class="text-xs font-semibold uppercase tracking-wider text-ink-muted">
              三、车辆档案与权益备忘
            </h3>
            <span class="text-[11px] text-ink-muted">
              {{ draft.mode === 'owned' ? '已提车持有模式' : '购车筹备模式' }}
            </span>
          </div>

          <div class="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
            <label class="block text-xs sm:col-span-2">
              <span class="font-medium text-ink-secondary">车辆名称 / 拟购车型</span>
              <input
                v-model="draft.vehicleName"
                type="text"
                maxlength="120"
                placeholder="例如：拟购 15 万级纯电五座 SUV / 具体车型配置"
                class="mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
              />
            </label>
            <label class="block text-xs">
              <span class="font-medium text-ink-secondary">购车价 / 预算（元）</span>
              <input
                v-model.number="draft.purchasePriceYuan"
                type="number"
                min="0"
                step="1000"
                class="num mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
              />
            </label>
            <label class="block text-xs">
              <span class="font-medium text-ink-secondary">
                {{ draft.mode === 'owned' ? '实际提车日期' : '预计提车日期（可选）' }}
              </span>
              <input
                v-model="draft.purchaseDate"
                type="date"
                class="num mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
              />
            </label>
            <label class="block text-xs">
              <span class="font-medium text-ink-secondary">上牌地区 / 号牌类型</span>
              <input
                v-model="draft.plateRegion"
                type="text"
                maxlength="64"
                placeholder="例如：本地新能源绿牌"
                class="mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
              />
            </label>
            <label class="block text-xs">
              <span class="font-medium text-ink-secondary">当前表显里程（km）</span>
              <input
                v-model.number="draft.odometerKm"
                type="number"
                min="0"
                step="100"
                class="num mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
              />
            </label>
          </div>

          <div class="grid grid-cols-1 gap-3">
            <label class="block text-xs">
              <span class="font-medium text-ink-secondary">质保与首任车主权益备注</span>
              <textarea
                v-model="draft.warrantyNotes"
                rows="2"
                maxlength="2000"
                placeholder="记录三电终身质保条款、免费保养次数、家充桩权益与免责红线…"
                class="mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
              />
            </label>
            <label class="block text-xs">
              <span class="font-medium text-ink-secondary">日常用车场景与筹备备注</span>
              <textarea
                v-model="draft.usageNotes"
                rows="2"
                maxlength="2000"
                placeholder="记录通勤距离、车位充电条件、周末长途频率等…"
                class="mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
              />
            </label>
          </div>
        </section>

        <!-- 底部提交条 -->
        <div class="pt-3 border-t border-border/70 flex flex-wrap items-center justify-between gap-2">
          <span class="text-[11px] text-ink-muted">
            <template v-if="isDirty">参数已变更，点击右侧按钮保存并重算年度养车账单。</template>
            <template v-else-if="profile.updatedAt">
              上次更新：<span class="num">{{ formatDateTime(profile.updatedAt) }}</span>
            </template>
            <template v-else>当前参数已与服务器同步。</template>
          </span>
          <button
            type="submit"
            :disabled="busy || !isDirty"
            class="inline-flex items-center gap-1.5 rounded-lg bg-pine text-surface px-4 py-2 text-xs font-medium hover:bg-pine-hover disabled:opacity-45 transition-colors cursor-pointer"
          >
            <Save class="h-3.5 w-3.5" />
            <span>{{ busy ? '保存中…' : '保存并重算' }}</span>
          </button>
        </div>
      </form>
    </SurfaceCard>

    <!-- 右列：年度养车费用结构拆分 + 选车基准对比 -->
    <div class="xl:col-span-5 space-y-5">
      <SurfaceCard>
        <div class="flex items-start justify-between gap-2">
          <div>
            <h2 class="text-base font-semibold text-ink">年度养车费用结构拆分</h2>
            <p class="text-xs text-ink-secondary mt-0.5">
              按年行 <span class="num font-medium text-ink">{{ profile.annualKm.toLocaleString('zh-CN') }}</span> km 口径测算
            </p>
          </div>
          <StatusBadge tone="indigo">{{ powerKindBadgeLabel }}</StatusBadge>
        </div>

        <div
          v-if="isDirty"
          class="mt-3 rounded-lg border border-amber/25 bg-amber-soft/60 px-3 py-2 text-[11.5px] text-amber"
        >
          左侧沙盘有未保存修改；点击「保存并重算」后右侧图表将更新为最新测算值。
        </div>

        <!-- 核心汇总卡片 -->
        <div class="mt-4 grid grid-cols-2 gap-3">
          <div class="rounded-xl border border-border/80 bg-canvas/55 p-3">
            <div class="text-[11px] text-ink-muted">年度养车总计</div>
            <div class="num text-xl font-semibold text-ink mt-1">
              {{ formatCurrency(summary.annualTotalYuan, { decimals: 0 }) }}
            </div>
            <div class="num text-[11px] text-ink-secondary mt-0.5">
              月均 {{ formatCurrency(summary.monthlyAvgYuan, { decimals: 0 }) }}/月
            </div>
          </div>
          <div class="rounded-xl border border-border/80 bg-canvas/55 p-3">
            <div class="text-[11px] text-ink-muted">单公里养车成本</div>
            <div class="num text-xl font-semibold text-pine mt-1">
              ¥{{ summary.costPerKmYuan.toFixed(2) }}<span class="text-xs font-normal text-ink-muted">/km</span>
            </div>
            <div class="num text-[11px] text-ink-secondary mt-0.5">
              其中纯补能 ¥{{ summary.energyCostPerKmYuan.toFixed(2) }}/km
            </div>
          </div>
        </div>

        <!-- 水平堆叠比例条 -->
        <div class="mt-4">
          <div class="h-3 w-full rounded-full bg-surface-muted overflow-hidden flex gap-0.5">
            <div
              v-for="row in rankedBreakdown"
              :key="row.key"
              class="h-full transition-all duration-300 first:rounded-l-full last:rounded-r-full"
              :class="breakdownColor(row.key).bar"
              :style="{ width: `${Math.max(row.ratio * 100, row.annualYuan > 0 ? 1.5 : 0)}%` }"
              :title="`${row.label}：${formatCurrency(row.annualYuan, { decimals: 0 })}/年（${formatPercent(row.ratio)}）`"
            />
          </div>
        </div>

        <!-- 各项排行进度条 -->
        <div class="mt-4 space-y-3.5">
          <div v-for="row in rankedBreakdown" :key="row.key" class="space-y-1">
            <div class="flex items-baseline justify-between gap-2 text-xs">
              <div class="flex items-center gap-2 min-w-0">
                <span class="h-2.5 w-2.5 rounded-full shrink-0" :class="breakdownColor(row.key).dot" />
                <span class="font-medium text-ink truncate">{{ row.label }}</span>
                <span class="num text-[11px] text-ink-muted">{{ formatPercent(row.ratio) }}</span>
              </div>
              <div class="num text-right shrink-0">
                <span class="font-semibold text-ink">{{ formatCurrency(row.annualYuan, { decimals: 0 }) }}</span>
                <span class="text-[11px] text-ink-muted ml-1">
                  ({{ formatCurrency(row.monthlyYuan, { decimals: 0 }) }}/月)
                </span>
              </div>
            </div>
            <div class="h-1.5 w-full rounded-full bg-surface-muted overflow-hidden">
              <div
                class="h-full rounded-full transition-all duration-300"
                :class="breakdownColor(row.key).bar"
                :style="{ width: `${Math.min(100, Math.round(row.ratio * 1000) / 10)}%` }"
              />
            </div>
          </div>
        </div>

        <!-- 选车决策基准对比 -->
        <div
          class="mt-5 rounded-xl border p-3.5 space-y-2"
          :class="
            baselineDiffMeta.tone === 'rust'
              ? 'border-rust/25 bg-rust-soft/45'
              : baselineDiffMeta.tone === 'pine'
                ? 'border-pine/25 bg-pine-soft/50'
                : 'border-border bg-canvas/60'
          "
        >
          <div class="flex items-center justify-between gap-2">
            <span class="text-xs font-semibold text-ink inline-flex items-center gap-1.5">
              <Sparkles class="h-3.5 w-3.5 text-ink-secondary" />
              对比选车决策基准
            </span>
            <StatusBadge :tone="baselineDiffMeta.tone" dot>{{ baselineDiffMeta.badge }}</StatusBadge>
          </div>
          <p
            class="text-xs font-medium"
            :class="
              baselineDiffMeta.tone === 'rust'
                ? 'text-rust'
                : baselineDiffMeta.tone === 'pine'
                  ? 'text-pine'
                  : 'text-ink'
            "
          >
            {{ baselineDiffMeta.headline }}
          </p>
          <div class="num flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] text-ink-secondary">
            <span>当前月均：{{ formatCurrency(summary.monthlyAvgYuan, { decimals: 0 }) }}</span>
            <span>选车基准：{{ formatCurrency(summary.decisionUpkeepBaselineYuan, { decimals: 0 }) }}</span>
          </div>
          <p class="text-[11px] text-ink-secondary leading-relaxed">{{ baselineDiffMeta.tip }}</p>
        </div>
      </SurfaceCard>

      <!-- 车辆档案速览卡 -->
      <SurfaceCard>
        <div class="flex items-center gap-2">
          <CarFront class="h-4 w-4 text-pine shrink-0" />
          <h3 class="text-sm font-semibold text-ink">车辆档案速览</h3>
        </div>
        <dl class="mt-3 grid grid-cols-2 gap-x-4 gap-y-2.5 text-xs">
          <div class="col-span-2">
            <dt class="text-[11px] text-ink-muted">车型 / 筹备目标</dt>
            <dd class="font-medium text-ink mt-0.5">{{ profile.vehicleName || '未填写' }}</dd>
          </div>
          <div>
            <dt class="text-[11px] text-ink-muted">购车预算 / 车价</dt>
            <dd class="num font-medium text-ink mt-0.5">
              {{ formatCurrency(profile.purchasePriceYuan, { decimals: 0 }) }}
            </dd>
          </div>
          <div>
            <dt class="text-[11px] text-ink-muted">上牌区域</dt>
            <dd class="font-medium text-ink mt-0.5">{{ profile.plateRegion || '待定' }}</dd>
          </div>
          <div>
            <dt class="text-[11px] text-ink-muted">提车日期</dt>
            <dd class="num font-medium text-ink mt-0.5">{{ profile.purchaseDate || '尚未提车' }}</dd>
          </div>
          <div>
            <dt class="text-[11px] text-ink-muted">当前表显里程</dt>
            <dd class="num font-medium text-ink mt-0.5">
              {{ profile.odometerKm.toLocaleString('zh-CN') }} km
            </dd>
          </div>
        </dl>

        <div v-if="profile.warrantyNotes" class="mt-3 pt-3 border-t border-border/70 text-xs">
          <div class="text-[11px] font-medium text-ink-muted">质保与三电权益备忘</div>
          <p class="text-ink-secondary mt-1 leading-relaxed whitespace-pre-line">
            {{ profile.warrantyNotes }}
          </p>
        </div>
        <div v-if="profile.usageNotes" class="mt-3 pt-3 border-t border-border/70 text-xs">
          <div class="text-[11px] font-medium text-ink-muted">用车场景备注</div>
          <p class="text-ink-secondary mt-1 leading-relaxed whitespace-pre-line">
            {{ profile.usageNotes }}
          </p>
        </div>
      </SurfaceCard>
    </div>
  </div>
</template>
