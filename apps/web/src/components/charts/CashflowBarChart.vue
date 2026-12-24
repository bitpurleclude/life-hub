<script setup lang="ts">
import { computed, ref } from 'vue'
import type { CashflowPointOut } from '@/types'
import { useHoverDwell } from '@/framework/composables/useHoverIntent'
import { formatCurrency } from '@/utils/format'
import {
  formatCashflowAxisLabel,
  formatCashflowTooltipLabel,
  seriesSpansMultipleYears,
  shouldShowAxisLabel,
} from './cashflowAxis'

const props = defineProps<{
  data: CashflowPointOut[]
  height?: number
  clickable?: boolean
  activeMonth?: string
  clickHint?: string
}>()

const emit = defineEmits<{
  selectMonth: [month: string]
}>()

const hoveredIndex = ref<number | null>(null)
const barHover = useHoverDwell<number>({
  enterDelayMs: 45,
  switchDelayMs: 12,
  leaveDelayMs: 100,
  onChange: (idx) => {
    hoveredIndex.value = idx
  },
})

const chartHeight = computed(() => props.height ?? 210)
const padTop = 18
const padBottom = 28
const padLeft = 48
const padRight = 12
const viewWidth = 560

const maxVal = computed(() => {
  const peak = props.data.reduce((m, d) => Math.max(m, d.incomeYuan, d.expenseYuan), 0)
  return Math.max(1000, Math.ceil(peak / 5000) * 5000)
})

const plotHeight = computed(() => chartHeight.value - padTop - padBottom)
const plotWidth = computed(() => viewWidth - padLeft - padRight)

const yTicks = computed(() => [0, 0.25, 0.5, 0.75, 1].map((r) => Math.round(maxVal.value * r)))

function yPos(val: number): number {
  return padTop + plotHeight.value * (1 - val / maxVal.value)
}

const slotWidth = computed(() => (props.data.length > 0 ? plotWidth.value / props.data.length : plotWidth.value))
const barGap = computed(() => (slotWidth.value < 20 ? 1.5 : 3))
const barWidth = computed(() => {
  const innerPad = Math.min(8, slotWidth.value * 0.16)
  const perBar = (slotWidth.value - innerPad - barGap.value) / 2
  return Math.min(22, Math.max(2, perBar))
})
const highlightInset = computed(() => Math.min(4, slotWidth.value * 0.1))
const spansMultipleYears = computed(() => seriesSpansMultipleYears(props.data))

const activePoint = computed(() => (hoveredIndex.value !== null ? props.data[hoveredIndex.value] : null))

function axisLabel(idx: number): string {
  const item = props.data[idx]
  if (!item) return ''
  const prev = idx > 0 ? props.data[idx - 1]?.month ?? null : null
  return formatCashflowAxisLabel(item.month, prev, spansMultipleYears.value, props.data.length)
}

function isSelected(month: string): boolean {
  return Boolean(props.activeMonth && props.activeMonth === month)
}

function slotFill(idx: number, month: string): string {
  if (hoveredIndex.value === idx) return 'var(--color-surface-muted)'
  if (isSelected(month)) return 'var(--color-pine-soft)'
  return 'transparent'
}
</script>

<template>
  <div class="relative w-full">
    <div class="mb-2.5 min-h-[24px] flex flex-wrap items-center justify-between gap-2 text-xs">
      <div class="flex items-center gap-4 text-ink-secondary">
        <span class="inline-flex items-center gap-1.5">
          <span class="h-2.5 w-2.5 rounded-xs bg-pine" />
          收入
        </span>
        <span class="inline-flex items-center gap-1.5">
          <span class="h-2.5 w-2.5 rounded-xs bg-rust/85" />
          支出
        </span>
        <span v-if="clickable && !activePoint" class="text-ink-muted hidden sm:inline">{{ clickHint ?? '点击月份柱可钻取月度分析' }}</span>
      </div>
      <div v-if="activePoint" class="num flex items-center gap-2.5 text-xs bg-surface-muted px-2.5 py-0.5 rounded-md">
        <span class="font-medium text-ink">{{ formatCashflowTooltipLabel(activePoint.month) }}</span>
        <span class="text-pine">收 {{ formatCurrency(activePoint.incomeYuan, { decimals: 0 }) }}</span>
        <span class="text-rust">支 {{ formatCurrency(activePoint.expenseYuan, { decimals: 0 }) }}</span>
        <span class="text-ink-secondary">净 {{ formatCurrency(activePoint.netYuan, { decimals: 0, showSign: true }) }}</span>
      </div>
    </div>

    <div v-if="data.length === 0" class="py-12 text-center text-xs text-ink-muted">
      暂无月度现金流数据
    </div>

    <svg
      v-else
      :viewBox="`0 0 ${viewWidth} ${chartHeight}`"
      class="w-full h-auto select-none overflow-visible"
      role="img"
      aria-label="月度收支柱状图"
    >
      <g v-for="tick in yTicks" :key="tick">
        <line
          :x1="padLeft"
          :x2="viewWidth - padRight"
          :y1="yPos(tick)"
          :y2="yPos(tick)"
          stroke="var(--color-border)"
          stroke-dasharray="3 3"
          stroke-width="1"
        />
        <text
          :x="padLeft - 8"
          :y="yPos(tick) + 3.5"
          text-anchor="end"
          fill="var(--color-ink-muted)"
          font-size="10.5"
          class="num"
        >
          {{ tick >= 10000 ? `${(tick / 10000).toFixed(1)}万` : tick }}
        </text>
      </g>

      <g
        v-for="(item, idx) in data"
        :key="item.month"
        :class="clickable ? 'cursor-pointer' : ''"
        @mouseenter="barHover.enter(idx)"
        @mouseleave="barHover.leave()"
        @click="clickable && emit('selectMonth', item.month)"
      >
        <rect
          :x="padLeft + idx * slotWidth + highlightInset"
          :y="padTop"
          :width="Math.max(0, slotWidth - highlightInset * 2)"
          :height="plotHeight"
          rx="6"
          :fill="slotFill(idx, item.month)"
          :opacity="hoveredIndex === idx ? 1 : 0.72"
          class="transition-colors duration-150"
        />

        <rect
          :x="padLeft + idx * slotWidth + slotWidth / 2 - barWidth - barGap / 2"
          :y="yPos(item.incomeYuan)"
          :width="barWidth"
          :height="Math.max(1, padTop + plotHeight - yPos(item.incomeYuan))"
          rx="3"
          fill="var(--chart-1)"
          :opacity="hoveredIndex === null || hoveredIndex === idx ? 0.92 : 0.45"
          class="transition-opacity duration-150"
        />

        <rect
          :x="padLeft + idx * slotWidth + slotWidth / 2 + barGap / 2"
          :y="yPos(item.expenseYuan)"
          :width="barWidth"
          :height="Math.max(1, padTop + plotHeight - yPos(item.expenseYuan))"
          rx="3"
          fill="var(--chart-4)"
          :opacity="hoveredIndex === null || hoveredIndex === idx ? 0.88 : 0.42"
          class="transition-opacity duration-150"
        />

        <text
          v-if="shouldShowAxisLabel(idx, data.length)"
          :x="padLeft + idx * slotWidth + slotWidth / 2"
          :y="chartHeight - 8"
          text-anchor="middle"
          :fill="isSelected(item.month) ? 'var(--color-pine)' : hoveredIndex === idx ? 'var(--color-ink)' : 'var(--color-ink-secondary)'"
          :font-weight="isSelected(item.month) || hoveredIndex === idx ? '600' : '400'"
          :font-size="spansMultipleYears && data.length > 10 ? 10 : 11"
          class="num"
        >
          {{ axisLabel(idx) }}
        </text>
      </g>
    </svg>
  </div>
</template>
