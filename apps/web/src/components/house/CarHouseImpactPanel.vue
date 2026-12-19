<script setup lang="ts">
import { computed, ref } from 'vue'
import { AlertTriangle, Car, ChevronDown, ChevronUp, Loader2, RotateCcw } from 'lucide-vue-next'
import SurfaceCard from '@/components/ui/SurfaceCard.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import PercentRatioControl from '@/components/ui/PercentRatioControl.vue'
import CarFinanceOptionPicker from '@/components/car/CarFinanceOptionPicker.vue'
import { formatCurrency, formatWan } from '@/utils/format'
import type {
  CarFinanceMode,
  CarHousePlanOptionView,
  CarHousePlanRowView,
  CarHousePlanView,
} from './types'

const props = withDefaults(
  defineProps<{
    plan?: CarHousePlanView | null
    downPayment: number
    planId: string
    financeMode?: CarFinanceMode
    financeOverrides?: Record<string, string>
    isUpdating?: boolean
    isLoading?: boolean
  }>(),
  {
    plan: null,
    financeMode: 'best',
    financeOverrides: () => ({}),
    isUpdating: false,
    isLoading: false,
  },
)

const emit = defineEmits<{
  'update:downPayment': [val: number]
  'update:planId': [val: string]
  'update:financeMode': [mode: CarFinanceMode]
  selectCarFinance: [carId: string, optionId: string]
  resetFinanceOverrides: []
}>()

const assumptionsOpen = ref(false)

const DEFAULT_DOWN_OPTIONS = [0.3, 0.4, 0.5]
const DEFAULT_PLAN_OPTIONS: CarHousePlanOptionView[] = [
  { id: 'A', label: '方案 A', description: '' },
  { id: 'B', label: '方案 B', description: '' },
]

const FINANCE_MODE_OPTIONS: { id: CarFinanceMode; label: string; title: string }[] = [
  {
    id: 'best',
    label: '各车最佳',
    title: '按每台车适用的 5 年 0 息 / 贴息 / 低息自动择优',
  },
  {
    id: 'standard',
    label: '统一基准',
    title: '全系按统一基准费率横向对比',
  },
]

const downPaymentPresets = computed(() => {
  const fromApi =
    props.plan?.downPaymentOptions && props.plan.downPaymentOptions.length > 0
      ? props.plan.downPaymentOptions
      : DEFAULT_DOWN_OPTIONS
  return Array.from(new Set([0, 0.15, 0.2, ...fromApi, 1].map((v) => Math.round(v * 1000) / 1000))).sort(
    (a, b) => a - b,
  )
})

const planOptions = computed(() =>
  props.plan?.planOptions && props.plan.planOptions.length > 0
    ? props.plan.planOptions
    : DEFAULT_PLAN_OPTIONS,
)

const activePlanOption = computed(() =>
  planOptions.value.find((opt) => opt.id === props.planId) ?? null,
)

const hasFinanceOverrides = computed(
  () => Object.keys(props.financeOverrides ?? {}).length > 0,
)

const activeRows = computed(() =>
  (props.plan?.rows ?? []).filter((r) => r.status !== 'out'),
)

function getSubsidySurplus(row: CarHousePlanRowView): number {
  return row.subsidySurplusYuan ?? Math.max(0, -(row.firstPaymentYuan ?? 0))
}

function getNetFirstPayment(row: CarHousePlanRowView): number {
  return row.netFirstPaymentYuan ?? Math.max(0, row.firstPaymentYuan ?? 0)
}

function delayTone(delayMonths?: number | null): 'pine' | 'amber' | 'rust' | 'slate' {
  if (delayMonths === null || delayMonths === undefined) return 'slate'
  if (delayMonths <= 0) return 'pine'
  if (delayMonths >= 12) return 'rust'
  return 'amber'
}
</script>

<template>
  <SurfaceCard :padded="false">
    <!-- 头部与车贷/补贴联动控制条 -->
    <div class="p-4 sm:p-5 border-b border-border space-y-3">
      <div class="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
        <div class="flex items-center gap-2">
          <Car class="h-4 w-4 text-pine shrink-0" />
          <div>
            <h2 class="text-[15px] font-semibold text-ink">车房联动测算：买车会让买房推后多久？</h2>
            <p class="num text-xs text-ink-muted mt-0.5">
              不买车基线：{{ plan?.baseline.monthsToReady ?? '—' }} 个月（{{ plan?.baseline.readyMonth ?? '—' }}）
            </p>
          </div>
        </div>

        <div class="flex items-center gap-2">
          <span
            v-if="isUpdating"
            class="inline-flex items-center gap-1 rounded-md bg-surface-muted px-2 py-0.5 text-[11px] text-ink-muted"
          >
            <Loader2 class="h-3 w-3 animate-spin" />
            测算中
          </span>
          <StatusBadge v-if="plan?.scenarioName" tone="indigo">{{ plan.scenarioName }}</StatusBadge>
        </div>
      </div>

      <!-- 原地车贷首付比例、金融口径 & 补贴方案切换（固定网格防挤压） -->
      <div class="space-y-2.5 text-xs">
        <div class="grid grid-cols-1 lg:grid-cols-12 gap-3 items-start">
          <div class="lg:col-span-5 min-w-0 rounded-lg border border-border/70 bg-canvas/60 px-3 py-2 space-y-1">
            <div class="flex items-center justify-between gap-2">
              <span class="font-medium text-ink-secondary">
                {{ financeMode === 'best' ? '参考购车首付' : '统一购车首付' }}
              </span>
              <span v-if="financeMode === 'best'" class="text-[10.5px] text-pine">
                贴息车型自动适配政策首付
              </span>
            </div>
            <PercentRatioControl
              :model-value="downPayment"
              :presets="downPaymentPresets"
              compact
              @update:model-value="emit('update:downPayment', $event)"
            />
          </div>

          <div class="lg:col-span-7 min-w-0 flex flex-wrap items-center gap-x-4 gap-y-2.5 lg:pt-1">
            <div class="flex flex-wrap items-center gap-1.5">
              <span class="text-ink-muted shrink-0">金融口径：</span>
              <div class="inline-flex rounded-lg border border-border bg-canvas p-0.5">
                <button
                  v-for="modeOpt in FINANCE_MODE_OPTIONS"
                  :key="modeOpt.id"
                  type="button"
                  class="rounded-md px-2.5 py-0.5 font-medium transition-colors cursor-pointer"
                  :class="
                    financeMode === modeOpt.id
                      ? 'bg-surface text-pine shadow-xs'
                      : 'text-ink-secondary hover:text-ink'
                  "
                  :title="modeOpt.title"
                  @click="emit('update:financeMode', modeOpt.id)"
                >
                  {{ modeOpt.label }}
                </button>
              </div>
              <button
                v-if="hasFinanceOverrides"
                type="button"
                class="inline-flex items-center gap-1 text-[11px] font-medium text-pine hover:text-pine-hover underline underline-offset-2 transition-colors cursor-pointer"
                @click="emit('resetFinanceOverrides')"
              >
                <RotateCcw class="h-3 w-3" />
                重置单车方案
              </button>
            </div>

            <div class="flex flex-wrap items-center gap-1.5">
              <span class="text-ink-muted shrink-0">补贴口径：</span>
              <div class="inline-flex rounded-lg border border-border bg-canvas p-0.5">
                <button
                  v-for="opt in planOptions"
                  :key="opt.id"
                  type="button"
                  class="rounded-md px-2.5 py-0.5 font-medium transition-colors cursor-pointer"
                  :class="
                    planId === opt.id
                      ? 'bg-surface text-pine shadow-xs'
                      : 'text-ink-secondary hover:text-ink'
                  "
                  :title="opt.description || undefined"
                  @click="emit('update:planId', opt.id)"
                >
                  {{ opt.label }}
                </button>
              </div>
            </div>

            <p v-if="activePlanOption?.description" class="w-full text-[11px] text-ink-muted leading-relaxed">
              {{ activePlanOption.description }}
            </p>
          </div>
        </div>
      </div>
    </div>

    <!-- 政策风险提示横幅（如跨年补贴到期等） -->
    <div
      v-if="plan?.policyWarnings && plan.policyWarnings.length > 0"
      class="bg-amber-soft/75 border-b border-amber/20 px-4 sm:px-5 py-2.5 flex items-start gap-2 text-xs text-amber"
    >
      <AlertTriangle class="h-4 w-4 shrink-0 mt-0.5" />
      <ul class="space-y-0.5 list-none m-0 p-0">
        <li v-for="(warning, idx) in plan.policyWarnings" :key="idx">
          {{ warning }}
        </li>
      </ul>
    </div>

    <!-- 主体表格 -->
    <div v-if="isLoading && !plan" class="py-10 text-center text-xs text-ink-muted">
      正在计算车房联动影响…
    </div>

    <div
      v-else-if="plan"
      class="overflow-x-auto transition-opacity duration-200"
      :class="isUpdating ? 'opacity-70' : 'opacity-100'"
    >
      <table class="w-full min-w-[780px] border-collapse text-left text-[13px]">
        <thead>
          <tr class="bg-surface-muted/80 text-xs font-medium text-ink-secondary border-b border-border">
            <th class="py-2.5 pl-4 pr-3">若选购车型</th>
            <th class="py-2.5 px-3">金融方案</th>
            <th class="py-2.5 px-3 text-right">车价</th>
            <th class="py-2.5 px-3 text-right">买车首期</th>
            <th class="py-2.5 px-3 text-right">买车月总支出</th>
            <th class="py-2.5 px-3 text-right">买房预计节点</th>
            <th class="py-2.5 pl-3 pr-4 text-right">相比不买车推后</th>
          </tr>
        </thead>
        <tbody class="divide-y divide-border">
          <tr v-if="activeRows.length === 0">
            <td colspan="7" class="py-8 text-center text-xs text-ink-muted">
              暂无在选车型数据
            </td>
          </tr>
          <tr v-for="row in activeRows" :key="row.carId" class="hover:bg-surface-hover">
            <td class="py-2.5 pl-4 pr-3 font-medium text-ink whitespace-nowrap">{{ row.carName }}</td>
            <td class="py-2.5 px-3 align-middle">
              <CarFinanceOptionPicker
                compact
                :options="row.financeOptions ?? []"
                :model-value="row.activeFinanceOptionId ?? 'standard'"
                @update:model-value="emit('selectCarFinance', row.carId, $event)"
              />
            </td>
            <td class="py-2.5 px-3 text-right num text-ink-secondary whitespace-nowrap">
              {{ formatWan(row.priceYuan) }}
            </td>
            <td class="py-2.5 px-3 text-right num text-ink-secondary whitespace-nowrap">
              <template v-if="getSubsidySurplus(row) > 0">
                <span class="text-pine font-semibold">¥0</span>
                <span class="block text-[10.5px] text-pine">
                  补贴倒盈 +{{ formatCurrency(getSubsidySurplus(row), { decimals: 0 }) }}
                </span>
                <span
                  v-if="row.upfrontCashYuan"
                  class="block text-[10px] text-ink-muted"
                >
                  签约垫付 {{ formatWan(row.upfrontCashYuan) }}
                </span>
              </template>
              <template v-else>
                <span>{{ formatWan(getNetFirstPayment(row)) }}</span>
                <span
                  v-if="row.upfrontCashYuan && row.upfrontCashYuan !== getNetFirstPayment(row)"
                  class="block text-[10px] text-ink-muted"
                >
                  垫付 {{ formatWan(row.upfrontCashYuan) }}
                </span>
              </template>
              <span
                v-if="row.policyDownApplied"
                class="inline-block mt-0.5 rounded bg-pine-soft/70 px-1 py-0.2 text-[9.5px] font-medium text-pine"
              >
                政策首付 {{ Math.round((row.downPaymentRatio ?? 0) * 100) }}%
              </span>
            </td>
            <td class="py-2.5 px-3 text-right num text-ink-secondary whitespace-nowrap">
              <span>{{ formatCurrency(row.monthlyTotalYuan, { decimals: 0 }) }}</span>
              <span
                v-if="row.monthlyPaymentYuan !== undefined"
                class="block text-[10.5px]"
                :class="row.monthlyPaymentYuan <= 0 ? 'text-pine' : 'text-ink-muted'"
              >
                {{
                  row.monthlyPaymentYuan <= 0
                    ? '全款免月供'
                    : `月供 ${formatCurrency(row.monthlyPaymentYuan, { decimals: 0 })}`
                }}
              </span>
            </td>
            <td class="py-2.5 px-3 text-right num font-medium text-ink whitespace-nowrap">
              {{ row.readyMonth ?? '未达标' }}
            </td>
            <td class="py-2.5 pl-3 pr-4 text-right num whitespace-nowrap">
              <StatusBadge :tone="delayTone(row.delayMonths)">
                {{
                  row.delayMonths !== null && row.delayMonths !== undefined
                    ? row.delayMonths <= 0
                      ? '无推后'
                      : `+${row.delayMonths} 个月`
                    : '—'
                }}
              </StatusBadge>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- 可折叠测算假设页脚 -->
    <div
      v-if="plan?.assumptions && plan.assumptions.length > 0"
      class="border-t border-border bg-canvas/55 px-4 sm:px-5 py-2.5 text-xs text-ink-muted"
    >
      <button
        type="button"
        class="inline-flex items-center gap-1.5 text-xs font-medium text-ink-secondary hover:text-ink transition-colors cursor-pointer"
        @click="assumptionsOpen = !assumptionsOpen"
      >
        <span>测算口径与假设说明（{{ plan.assumptions.length }} 条）</span>
        <ChevronUp v-if="assumptionsOpen" class="h-3.5 w-3.5" />
        <ChevronDown v-else class="h-3.5 w-3.5" />
      </button>

      <ul v-if="assumptionsOpen" class="mt-2 space-y-1 pl-4 list-disc text-[11px] leading-relaxed text-ink-muted">
        <li v-for="(item, idx) in plan.assumptions" :key="idx">{{ item }}</li>
      </ul>
    </div>
  </SurfaceCard>
</template>
