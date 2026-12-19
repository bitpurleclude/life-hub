<script setup lang="ts">
import { computed, ref } from 'vue'
import {
  Calculator,
  ChevronDown,
  ChevronUp,
  CopyPlus,
  Link2,
  Loader2,
  Plus,
  RotateCcw,
  Save,
  X,
} from 'lucide-vue-next'
import SurfaceCard from '@/components/ui/SurfaceCard.vue'
import PercentRatioControl from '@/components/ui/PercentRatioControl.vue'
import { formatCurrency, formatPercent, formatWan } from '@/utils/format'
import {
  STANDARD_COST_TEMPLATES,
  type CostItemAutoRule,
  type HouseBaselineMeta,
  type HouseCostItem,
  type HouseDraftForm,
  type HousePolicyMeta,
} from './types'

const props = withDefaults(
  defineProps<{
    draft: HouseDraftForm
    costItems: HouseCostItem[]
    otherCostsYuan: number
    policy?: HousePolicyMeta | null
    baseline?: HouseBaselineMeta | null
    isDirty: boolean
    isUpdating?: boolean
    isCustomScenario?: boolean
    isSavingScenario?: boolean
    editableCostItems?: HouseCostItem[]
  }>(),
  {
    isUpdating: false,
    isCustomScenario: false,
    isSavingScenario: false,
    editableCostItems: undefined,
  },
)

const emit = defineEmits<{
  updateField: [field: keyof HouseDraftForm, value: number | boolean | string]
  setPriceAndSync: [priceYuan: number]
  setDownRatio: [ratio: number]
  reset: []
  toggleCostItem: [key: string, enabled: boolean]
  updateCostItemAmount: [key: string, amountYuan: number]
  toggleCostItemAuto: [key: string, autoRule: CostItemAutoRule]
  addCostItem: [item: { key: string; label: string; amountYuan: number; autoRule?: CostItemAutoRule }]
  removeCostItem: [key: string]
  saveAsScenario: []
  saveCurrentScenario: []
}>()

const DOWN_RATIOS = [0.15, 0.2, 0.3, 0.5]
const CORE_AUTO_KEYS = new Set(['deed_tax', 'emergency'])
const SHORT_TEMPLATE_LABELS: Record<string, string> = {
  deed_tax: '契税',
  maintenance: '维修资金',
  agency: '中介费',
  fees: '登记杂费',
  renovation: '装修硬装',
  furniture: '家具家电',
  emergency: '应急金',
}

const costsExpanded = ref(true)
const addPanelOpen = ref(false)
const customLabel = ref('')
const customAmount = ref<string>('')
let customSeq = 1

const currentDownRatio = computed(() => {
  if (!props.draft.priceYuan || props.draft.priceYuan <= 0) return 0
  return Math.min(1, Math.max(0, props.draft.downYuan / props.draft.priceYuan))
})

const deedTaxLabel = computed(() => {
  const rate = props.policy?.deedTaxRate ?? 0.01
  return formatPercent(rate, { decimals: (rate * 100) % 1 === 0 ? 0 : 1 })
})

const displayCostItems = computed<HouseCostItem[]>(() =>
  props.editableCostItems !== undefined ? props.editableCostItems : props.costItems,
)

const liveCostAmountByKey = computed(() => {
  const map = new Map<string, number>()
  for (const item of props.costItems) {
    map.set(item.key, item.amountYuan)
  }
  return map
})

const enabledCostCount = computed(
  () => displayCostItems.value.filter((item) => item.enabled !== false).length,
)

const missingStandardTemplates = computed(() => {
  const existing = new Set(displayCostItems.value.map((item) => item.key))
  return STANDARD_COST_TEMPLATES.filter((tpl) => !existing.has(tpl.key))
})

function supportsAutoRule(key: string): boolean {
  return CORE_AUTO_KEYS.has(key)
}

function resolveAutoRule(item: HouseCostItem): CostItemAutoRule {
  if (item.autoRule !== undefined) return item.autoRule
  if (item.derived) {
    if (item.key === 'deed_tax') return 'deed_tax'
    if (item.key === 'emergency') return 'emergency'
  }
  return 'none'
}

function getDerivedAmount(item: HouseCostItem): number {
  const live = liveCostAmountByKey.value.get(item.key)
  return live !== undefined ? live : item.amountYuan
}

function parseSafeNumber(event: Event): number | null {
  const raw = (event.target as HTMLInputElement).value.trim()
  if (raw === '' || raw === '-' || raw === '.' || raw === '-.') return null
  const num = Number(raw)
  if (!Number.isFinite(num)) return null
  return num
}

function onNumericFieldInput(field: keyof HouseDraftForm, event: Event) {
  const num = parseSafeNumber(event)
  if (num === null) return
  emit('updateField', field, num)
}

function onPriceInput(event: Event) {
  const num = parseSafeNumber(event)
  if (num === null) return
  emit('setPriceAndSync', num)
}

function onCheckboxChange(field: keyof HouseDraftForm, event: Event) {
  const checked = (event.target as HTMLInputElement).checked
  emit('updateField', field, checked)
}

function onYearsChange(event: Event) {
  const num = Number((event.target as HTMLSelectElement).value)
  if (!Number.isFinite(num)) return
  emit('updateField', 'years', num)
}

function onRepaymentChange(event: Event) {
  const val = (event.target as HTMLSelectElement).value
  emit('updateField', 'repayment', val)
}

function onCostItemToggle(key: string, event: Event) {
  const checked = (event.target as HTMLInputElement).checked
  emit('toggleCostItem', key, checked)
}

function onCostItemAmountInput(key: string, event: Event) {
  const num = parseSafeNumber(event)
  if (num === null) return
  emit('updateCostItemAmount', key, Math.max(0, Math.round(num)))
}

function onToggleCostItemAuto(item: HouseCostItem) {
  if (!supportsAutoRule(item.key)) return
  const current = resolveAutoRule(item)
  const nextRule: CostItemAutoRule =
    current === 'none'
      ? item.key === 'deed_tax'
        ? 'deed_tax'
        : 'emergency'
      : 'none'
  emit('toggleCostItemAuto', item.key, nextRule)
}

function onQuickAddStandard(tpl: HouseCostItem) {
  emit('addCostItem', {
    key: tpl.key,
    label: tpl.label,
    amountYuan: tpl.amountYuan,
    autoRule: tpl.autoRule ?? 'none',
  })
}

function onPrefillOther() {
  customLabel.value = '车位 / 其他费用'
  if (!customAmount.value) customAmount.value = '10000'
}

function onAddCustomCostItem() {
  const label = customLabel.value.trim()
  if (!label) return
  const parsed = Number(customAmount.value)
  const amountYuan = Number.isFinite(parsed) && parsed >= 0 ? Math.round(parsed) : 0
  const key = `custom_${Date.now().toString(36)}_${customSeq++}`
  emit('addCostItem', {
    key,
    label,
    amountYuan,
    autoRule: 'none',
  })
  customLabel.value = ''
  customAmount.value = ''
}
</script>

<template>
  <SurfaceCard>
    <!-- 头部：标题 + 实时联动状态 + 恢复/保存操作 -->
    <div class="flex flex-wrap items-center justify-between gap-2 mb-4">
      <div class="flex items-center gap-2">
        <Calculator class="h-4 w-4 text-pine shrink-0" />
        <h2 class="text-[15px] font-semibold text-ink">购房与储蓄参数</h2>
      </div>

      <div class="flex flex-wrap items-center gap-1.5">
        <span
          v-if="isUpdating"
          class="inline-flex items-center gap-1.5 rounded-md bg-amber-soft px-2 py-1 text-[11px] font-medium text-amber"
        >
          <Loader2 class="h-3 w-3 animate-spin" />
          同步中…
        </span>
        <span
          v-else
          class="inline-flex items-center gap-1.5 rounded-md bg-pine-soft px-2 py-1 text-[11px] font-medium text-pine"
        >
          <span class="h-1.5 w-1.5 rounded-full bg-pine" />
          实时联动
        </span>

        <button
          v-if="isDirty"
          type="button"
          class="inline-flex items-center gap-1 rounded-md border border-border bg-canvas px-2 py-1 text-[11px] font-medium text-ink-secondary hover:border-border-strong hover:text-ink transition-colors cursor-pointer"
          @click="emit('reset')"
        >
          <RotateCcw class="h-3 w-3" />
          恢复默认
        </button>

        <!-- 自建方案已修改：保存修改 + 另存新方案 -->
        <template v-if="isCustomScenario && isDirty">
          <button
            type="button"
            class="inline-flex items-center gap-1 rounded-md bg-pine px-2.5 py-1 text-[11px] font-medium text-white hover:bg-pine-hover transition-colors disabled:opacity-55"
            :class="isSavingScenario ? 'cursor-not-allowed' : 'cursor-pointer'"
            :disabled="isSavingScenario"
            @click="emit('saveCurrentScenario')"
          >
            <Loader2 v-if="isSavingScenario" class="h-3 w-3 animate-spin" />
            <Save v-else class="h-3 w-3" />
            保存修改
          </button>
          <button
            type="button"
            class="inline-flex items-center gap-1 rounded-md border border-pine/45 bg-pine-soft/45 px-2 py-1 text-[11px] font-medium text-pine hover:bg-pine-soft transition-colors cursor-pointer"
            :disabled="isSavingScenario"
            @click="emit('saveAsScenario')"
          >
            <CopyPlus class="h-3 w-3" />
            另存新方案
          </button>
        </template>

        <!-- 预设方案已修改：另存为方案 -->
        <button
          v-else-if="!isCustomScenario && isDirty"
          type="button"
          class="inline-flex items-center gap-1 rounded-md bg-pine px-2.5 py-1 text-[11px] font-medium text-white hover:bg-pine-hover transition-colors disabled:opacity-55"
          :class="isSavingScenario ? 'cursor-not-allowed' : 'cursor-pointer'"
          :disabled="isSavingScenario"
          @click="emit('saveAsScenario')"
        >
          <CopyPlus class="h-3 w-3" />
          另存为方案
        </button>
      </div>
    </div>

    <div class="space-y-3 text-xs">
      <!-- 1. 现金与月存 -->
      <div class="grid grid-cols-2 gap-3">
        <label class="space-y-1 min-w-0">
          <span class="block text-ink-secondary">现有可用现金（元）</span>
          <input
            :value="draft.cashYuan"
            type="number"
            step="5000"
            class="num w-full rounded-lg border border-border bg-canvas px-2.5 py-2 text-sm text-ink focus:outline-none focus:border-pine"
            @input="onNumericFieldInput('cashYuan', $event)"
          />
          <span v-if="baseline?.cashSourceLabel" class="block truncate text-[11px] text-ink-muted">
            来源：{{ baseline.cashSourceLabel }}
          </span>
        </label>

        <label class="space-y-1 min-w-0">
          <span class="block text-ink-secondary">每月可存现金（元）</span>
          <input
            :value="draft.monthlySaveYuan"
            type="number"
            step="200"
            class="num w-full rounded-lg border border-border bg-canvas px-2.5 py-2 text-sm text-ink focus:outline-none focus:border-pine"
            @input="onNumericFieldInput('monthlySaveYuan', $event)"
          />
          <span v-if="baseline?.monthlySaveSourceLabel" class="block truncate text-[11px] text-ink-muted">
            来源：{{ baseline.monthlySaveSourceLabel }}
          </span>
        </label>
      </div>

      <!-- 2. 公积金余额与月入账 -->
      <div class="grid grid-cols-2 gap-3">
        <label class="space-y-1 min-w-0">
          <span class="block text-ink-secondary">现有公积金余额（元）</span>
          <input
            :value="draft.fundBalanceYuan"
            type="number"
            step="2000"
            class="num w-full rounded-lg border border-border bg-canvas px-2.5 py-2 text-sm text-ink focus:outline-none focus:border-pine"
            @input="onNumericFieldInput('fundBalanceYuan', $event)"
          />
          <span v-if="baseline?.fundBalanceNote" class="block truncate text-[11px] text-amber">
            {{ baseline.fundBalanceNote }}
          </span>
        </label>

        <label class="space-y-1 min-w-0">
          <span class="block text-ink-secondary">每月公积金入账（元）</span>
          <input
            :value="draft.fundMonthlyYuan"
            type="number"
            step="100"
            class="num w-full rounded-lg border border-border bg-canvas px-2.5 py-2 text-sm text-ink focus:outline-none focus:border-pine"
            @input="onNumericFieldInput('fundMonthlyYuan', $event)"
          />
        </label>
      </div>

      <!-- 3. 房价总价 + 首付比例滑块/直填 -->
      <div class="pt-1 border-t border-border/70 space-y-2.5">
        <label class="space-y-1 block">
          <span class="block text-ink-secondary">目标房屋总价（元）</span>
          <input
            :value="draft.priceYuan"
            type="number"
            step="50000"
            class="num w-full rounded-lg border border-border bg-canvas px-2.5 py-2 text-sm text-ink focus:outline-none focus:border-pine"
            @input="onPriceInput($event)"
          />
        </label>

        <PercentRatioControl
          label="首付比例"
          :model-value="currentDownRatio"
          :presets="DOWN_RATIOS"
          :min-policy-hint="policy?.minDownRatio ?? 0.15"
          compact
          @update:model-value="emit('setDownRatio', $event)"
        />
      </div>

      <!-- 4. 首付、贷款总额、公积金贷款上限 -->
      <div class="grid grid-cols-2 gap-3">
        <label class="space-y-1 min-w-0">
          <span class="block text-ink-secondary">首付金额（元）</span>
          <input
            :value="draft.downYuan"
            type="number"
            step="10000"
            class="num w-full rounded-lg border border-border bg-canvas px-2.5 py-2 text-sm text-ink focus:outline-none focus:border-pine"
            @input="onNumericFieldInput('downYuan', $event)"
          />
        </label>

        <label class="space-y-1 min-w-0">
          <span class="block text-ink-secondary">贷款总额（元）</span>
          <input
            :value="draft.loanYuan"
            type="number"
            step="10000"
            class="num w-full rounded-lg border border-border bg-canvas px-2.5 py-2 text-sm text-ink focus:outline-none focus:border-pine"
            @input="onNumericFieldInput('loanYuan', $event)"
          />
        </label>
      </div>

      <div class="grid grid-cols-1 sm:grid-cols-2 gap-3 items-end">
        <label class="space-y-1 min-w-0">
          <span class="block text-ink-secondary">公积金贷款上限（元）</span>
          <input
            :value="draft.fundLoanCapYuan"
            type="number"
            step="10000"
            class="num w-full rounded-lg border border-border bg-canvas px-2.5 py-2 text-sm text-ink focus:outline-none focus:border-pine"
            @input="onNumericFieldInput('fundLoanCapYuan', $event)"
          />
        </label>

        <label class="flex items-center gap-2 py-2 cursor-pointer select-none">
          <input
            :checked="draft.fundDirect"
            type="checkbox"
            class="rounded border-border accent-pine"
            @change="onCheckboxChange('fundDirect', $event)"
          />
          <span class="text-ink leading-snug">允许公积金余额直付首付</span>
        </label>
      </div>

      <!-- 5. 首付外费用合计（可折叠 + 逐项勾选配置 / 手动一口价） -->
      <div class="rounded-lg border border-border bg-canvas/70 p-3 space-y-2.5">
        <div class="flex items-center justify-between gap-2">
          <button
            type="button"
            class="inline-flex items-center gap-1.5 text-xs font-medium text-ink cursor-pointer"
            @click="costsExpanded = !costsExpanded"
          >
            <span>首付外费用合计</span>
            <span
              v-if="draft.autoCostItems && displayCostItems.length > 0"
              class="num rounded bg-surface-muted px-1.5 py-0.5 text-[10px] font-normal text-ink-muted"
            >
              已选 {{ enabledCostCount }}/{{ displayCostItems.length }}
            </span>
            <ChevronUp v-if="costsExpanded" class="h-3.5 w-3.5 text-ink-muted" />
            <ChevronDown v-else class="h-3.5 w-3.5 text-ink-muted" />
          </button>
          <span class="num text-xs font-semibold text-ink">
            {{ formatWan(otherCostsYuan) }}
          </span>
        </div>

        <div v-if="costsExpanded" class="space-y-2.5">
          <!-- Mode tabs -->
          <div class="grid grid-cols-2 gap-1 rounded-lg border border-border bg-surface p-0.5 text-[11px]">
            <button
              type="button"
              class="rounded-md px-2 py-1 font-medium transition-colors cursor-pointer text-center"
              :class="
                draft.autoCostItems
                  ? 'bg-pine-soft/75 text-pine'
                  : 'text-ink-secondary hover:text-ink'
              "
              @click="emit('updateField', 'autoCostItems', true)"
            >
              逐项勾选配置
            </button>
            <button
              type="button"
              class="rounded-md px-2 py-1 font-medium transition-colors cursor-pointer text-center"
              :class="
                !draft.autoCostItems
                  ? 'bg-pine-soft/75 text-pine'
                  : 'text-ink-secondary hover:text-ink'
              "
              @click="emit('updateField', 'autoCostItems', false)"
            >
              手动一口价
            </button>
          </div>

          <template v-if="draft.autoCostItems">
            <p class="text-[11px] text-ink-muted">
              可按需勾选与修改各项费用（契税默认 {{ deedTaxLabel }}、应急金默认 ≥ 6 月供联动）
            </p>

            <!-- Interactive per-item rows -->
            <div v-if="displayCostItems.length > 0" class="space-y-1.5">
              <div
                v-for="item in displayCostItems"
                :key="item.key"
                class="flex items-center justify-between gap-2 rounded-md border px-2.5 py-1.5 text-[11px] transition-colors"
                :class="
                  item.enabled === false
                    ? 'border-border/55 bg-surface/55 opacity-65'
                    : 'border-border/80 bg-surface'
                "
              >
                <!-- Left: checkbox + label -->
                <label class="flex items-center gap-2 min-w-0 flex-1 cursor-pointer select-none">
                  <input
                    :checked="item.enabled !== false"
                    type="checkbox"
                    class="rounded border-border accent-pine shrink-0 cursor-pointer"
                    @change="onCostItemToggle(item.key, $event)"
                  />
                  <span
                    class="truncate"
                    :class="item.enabled === false ? 'line-through text-ink-muted' : 'text-ink'"
                    :title="item.label"
                  >
                    {{ item.label }}
                  </span>
                </label>

                <!-- Right: auto/manual pill + amount display/input + remove -->
                <div class="flex items-center gap-1.5 shrink-0">
                  <template v-if="supportsAutoRule(item.key)">
                    <button
                      type="button"
                      class="inline-flex items-center gap-0.5 rounded px-1.5 py-0.5 text-[10px] font-medium transition-colors cursor-pointer"
                      :class="
                        resolveAutoRule(item) !== 'none'
                          ? 'bg-pine-soft text-pine hover:bg-pine-soft/80'
                          : 'bg-surface-muted text-ink-secondary hover:text-ink'
                      "
                      :title="
                        resolveAutoRule(item) !== 'none'
                          ? '当前按政策/月供自动联动，点击切换为手动填写'
                          : '当前为手动金额，点击恢复自动联动'
                      "
                      @click="onToggleCostItemAuto(item)"
                    >
                      <Link2 v-if="resolveAutoRule(item) !== 'none'" class="h-2.5 w-2.5" />
                      <span>{{ resolveAutoRule(item) !== 'none' ? '联动' : '手动' }}</span>
                    </button>

                    <span
                      v-if="resolveAutoRule(item) !== 'none'"
                      class="num inline-flex min-w-[74px] justify-end rounded bg-canvas px-2 py-1 text-[11px] font-medium"
                      :class="item.enabled === false ? 'line-through text-ink-muted' : 'text-ink'"
                    >
                      {{ formatCurrency(getDerivedAmount(item), { decimals: 0 }) }}
                    </span>

                    <input
                      v-else
                      :value="item.amountYuan"
                      :disabled="item.enabled === false"
                      type="number"
                      min="0"
                      step="500"
                      :aria-label="`${item.label}金额`"
                      class="num w-24 rounded border border-border bg-canvas px-2 py-0.5 text-right text-[11px] text-ink focus:outline-none focus:border-pine disabled:opacity-50 disabled:cursor-not-allowed"
                      @input="onCostItemAmountInput(item.key, $event)"
                    />
                  </template>

                  <template v-else>
                    <input
                      :value="item.amountYuan"
                      :disabled="item.enabled === false"
                      type="number"
                      min="0"
                      step="500"
                      :aria-label="`${item.label}金额`"
                      class="num w-24 rounded border border-border bg-canvas px-2 py-0.5 text-right text-[11px] text-ink focus:outline-none focus:border-pine disabled:opacity-50 disabled:cursor-not-allowed"
                      @input="onCostItemAmountInput(item.key, $event)"
                    />
                    <button
                      type="button"
                      class="inline-flex h-5 w-5 items-center justify-center rounded text-ink-muted hover:bg-rust-soft hover:text-rust transition-colors cursor-pointer"
                      title="移除此费用项"
                      :aria-label="`移除${item.label}`"
                      @click="emit('removeCostItem', item.key)"
                    >
                      <X class="h-3 w-3" />
                    </button>
                  </template>
                </div>
              </div>
            </div>

            <div
              v-else
              class="rounded-md border border-dashed border-border bg-surface/60 px-3 py-2 text-center text-[11px] text-ink-muted"
            >
              当前未配置首付外费用项，可在下方快速添加
            </div>

            <!-- Collapsible "+ 添加费用项" bar -->
            <div class="pt-1">
              <button
                type="button"
                class="inline-flex items-center gap-1 text-[11px] font-medium text-pine hover:text-pine-hover transition-colors cursor-pointer"
                @click="addPanelOpen = !addPanelOpen"
              >
                <Plus class="h-3.5 w-3.5" />
                <span>{{ addPanelOpen ? '收起添加面板' : '添加费用项' }}</span>
              </button>

              <div
                v-if="addPanelOpen"
                class="mt-2 space-y-2 rounded-md border border-border/80 bg-surface p-2.5"
              >
                <!-- Quick-add chips -->
                <div class="flex flex-wrap gap-1.5">
                  <button
                    v-for="tpl in missingStandardTemplates"
                    :key="tpl.key"
                    type="button"
                    class="inline-flex items-center gap-0.5 rounded-md border border-border bg-canvas px-2 py-0.5 text-[11px] text-ink-secondary hover:border-pine hover:text-pine transition-colors cursor-pointer"
                    @click="onQuickAddStandard(tpl)"
                  >
                    <span>+ {{ SHORT_TEMPLATE_LABELS[tpl.key] ?? tpl.label }}</span>
                  </button>
                  <button
                    type="button"
                    class="inline-flex items-center gap-0.5 rounded-md border border-dashed border-border-strong bg-canvas px-2 py-0.5 text-[11px] text-ink-muted hover:border-pine hover:text-pine transition-colors cursor-pointer"
                    @click="onPrefillOther"
                  >
                    + 车位/其他
                  </button>
                </div>

                <!-- Custom item form -->
                <div class="flex flex-wrap sm:flex-nowrap items-center gap-1.5">
                  <input
                    v-model="customLabel"
                    type="text"
                    maxlength="24"
                    placeholder="费用名称（如车位、软装）"
                    class="min-w-0 flex-1 rounded-md border border-border bg-canvas px-2 py-1 text-[11px] text-ink placeholder:text-ink-muted/70 focus:outline-none focus:border-pine"
                    @keydown.enter.prevent="onAddCustomCostItem"
                  />
                  <input
                    v-model="customAmount"
                    type="number"
                    min="0"
                    step="1000"
                    placeholder="金额(元)"
                    class="num w-24 rounded-md border border-border bg-canvas px-2 py-1 text-right text-[11px] text-ink placeholder:text-ink-muted/70 focus:outline-none focus:border-pine"
                    @keydown.enter.prevent="onAddCustomCostItem"
                  />
                  <button
                    type="button"
                    class="shrink-0 rounded-md bg-pine px-2.5 py-1 text-[11px] font-medium text-white hover:bg-pine-hover transition-colors disabled:opacity-45"
                    :class="!customLabel.trim() ? 'cursor-not-allowed' : 'cursor-pointer'"
                    :disabled="!customLabel.trim()"
                    @click="onAddCustomCostItem"
                  >
                    添加
                  </button>
                </div>
              </div>
            </div>
          </template>

          <label v-else class="block space-y-1">
            <span class="text-[11px] text-ink-secondary">手动输入首付外总费用（税费 / 装修 / 应急金，元）</span>
            <input
              :value="draft.otherCostsYuan"
              type="number"
              step="5000"
              class="num w-full rounded-lg border border-border bg-surface px-2.5 py-2 text-sm text-ink focus:outline-none focus:border-pine"
              @input="onNumericFieldInput('otherCostsYuan', $event)"
            />
          </label>
        </div>
      </div>

      <!-- 6. 贷款年限、还款方式与利率 -->
      <div class="grid grid-cols-2 sm:grid-cols-4 gap-2 pt-2 border-t border-border">
        <label class="space-y-1">
          <span class="block text-ink-secondary">年限</span>
          <select
            :value="draft.years"
            class="num w-full rounded-lg border border-border bg-canvas px-2 py-1.5 text-xs text-ink focus:outline-none focus:border-pine"
            @change="onYearsChange($event)"
          >
            <option :value="15">15 年</option>
            <option :value="20">20 年</option>
            <option :value="25">25 年</option>
            <option :value="30">30 年</option>
          </select>
        </label>

        <label class="space-y-1">
          <span class="block text-ink-secondary">还款方式</span>
          <select
            :value="draft.repayment"
            class="w-full rounded-lg border border-border bg-canvas px-2 py-1.5 text-xs text-ink focus:outline-none focus:border-pine"
            @change="onRepaymentChange($event)"
          >
            <option value="equal_installment">等额本息</option>
            <option value="equal_principal">等额本金</option>
          </select>
        </label>

        <label class="space-y-1">
          <span class="block text-ink-secondary">公积金利率</span>
          <input
            :value="draft.fundRate"
            type="number"
            step="0.0005"
            class="num w-full rounded-lg border border-border bg-canvas px-2 py-1.5 text-xs text-ink focus:outline-none focus:border-pine"
            @input="onNumericFieldInput('fundRate', $event)"
          />
        </label>

        <label class="space-y-1">
          <span class="block text-ink-secondary">商贷利率</span>
          <input
            :value="draft.commercialRate"
            type="number"
            step="0.0005"
            class="num w-full rounded-lg border border-border bg-canvas px-2 py-1.5 text-xs text-ink focus:outline-none focus:border-pine"
            @input="onNumericFieldInput('commercialRate', $event)"
          />
        </label>
      </div>

      <p v-if="policy" class="num text-[11px] text-ink-muted pt-0.5">
        政策参考（{{ policy.asOf }}）：最低首付 {{ formatPercent(policy.minDownRatio, { decimals: 0 }) }} · 公积金
        {{ formatPercent(policy.fundAnnualRate, { decimals: 2 }) }} · 商贷
        {{ formatPercent(policy.commercialAnnualRate, { decimals: 2 }) }}
      </p>
    </div>
  </SurfaceCard>
</template>
