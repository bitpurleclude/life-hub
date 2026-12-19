<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import type { TimelinePointOut } from '@/types'
import { useHoverDwell } from '@/framework/composables/useHoverIntent'
import { formatWan } from '@/utils/format'

const props = defineProps<{
  timeline: TimelinePointOut[]
  totalNeedYuan: number
}>()

type SeriesKey = 'cash' | 'fund' | 'combined' | 'need'

const SERIES_META: ReadonlyArray<{
  key: SeriesKey
  label: string
  color: string
  lineStyle: 'solid' | 'dotted' | 'dashed'
}> = [
  { key: 'cash', label: '可用现金累积', color: 'var(--chart-2)', lineStyle: 'solid' },
  { key: 'fund', label: '公积金余额', color: 'var(--chart-1)', lineStyle: 'solid' },
  { key: 'combined', label: '现金+公积金合计', color: 'var(--chart-5)', lineStyle: 'dotted' },
  { key: 'need', label: '当月所需现金线', color: 'var(--chart-4)', lineStyle: 'dashed' },
]

const visible = reactive<Record<SeriesKey, boolean>>({
  cash: true,
  fund: true,
  combined: true,
  need: true,
})

const containerRef = ref<HTMLDivElement | null>(null)
const hoveredIndex = ref<number | null>(null)

const hoverDwell = useHoverDwell<number>({
  enterDelayMs: 25,
  switchDelayMs: 0,
  leaveDelayMs: 100,
  onChange: (idx) => {
    hoveredIndex.value = idx
  },
})

const viewWidth = 680
const viewHeight = 276
const padTop = 26
const padRight = 18
const padBottom = 30
const padLeft = 52
const plotWidth = viewWidth - padLeft - padRight
const plotHeight = viewHeight - padTop - padBottom

const yMax = computed(() => {
  const peak = props.timeline.reduce((m, p) => {
    let cur = m
    if (visible.cash) cur = Math.max(cur, p.cashYuan)
    if (visible.fund) cur = Math.max(cur, p.fundBalanceYuan)
    if (visible.combined) cur = Math.max(cur, p.cashYuan + p.fundBalanceYuan)
    if (visible.need) cur = Math.max(cur, p.needYuan)
    return cur
  }, props.totalNeedYuan || 0)
  return Math.max(50000, Math.ceil((peak * 1.12) / 50000) * 50000)
})

const yTicks = computed(() => [0, 0.25, 0.5, 0.75, 1].map((r) => Math.round(yMax.value * r)))

function xAt(index: number): number {
  const len = props.timeline.length
  if (len <= 1) return padLeft + plotWidth / 2
  return padLeft + (index / (len - 1)) * plotWidth
}

function yAt(value: number): number {
  const ratio = Math.max(0, Math.min(1, value / yMax.value))
  return padTop + plotHeight * (1 - ratio)
}

function buildLinePath(values: number[]): string {
  if (values.length === 0) return ''
  return values
    .map((v, i) => `${i === 0 ? 'M' : 'L'}${xAt(i).toFixed(1)},${yAt(v).toFixed(1)}`)
    .join(' ')
}

function buildAreaPath(values: number[]): string {
  if (values.length === 0) return ''
  const line = buildLinePath(values)
  const baseY = (padTop + plotHeight).toFixed(1)
  return `${line} L${xAt(values.length - 1).toFixed(1)},${baseY} L${xAt(0).toFixed(1)},${baseY} Z`
}

const cashPath = computed(() => buildLinePath(props.timeline.map((p) => p.cashYuan)))
const cashArea = computed(() => buildAreaPath(props.timeline.map((p) => p.cashYuan)))
const fundPath = computed(() => buildLinePath(props.timeline.map((p) => p.fundBalanceYuan)))
const fundArea = computed(() => buildAreaPath(props.timeline.map((p) => p.fundBalanceYuan)))
const combinedPath = computed(() =>
  buildLinePath(props.timeline.map((p) => p.cashYuan + p.fundBalanceYuan)),
)
const needPath = computed(() => buildLinePath(props.timeline.map((p) => p.needYuan)))

const xTickIndices = computed(() => {
  const n = props.timeline.length
  if (n === 0) return []
  if (n <= 6) return props.timeline.map((_, i) => i)
  const targetTicks = 6
  const step = Math.max(1, Math.ceil((n - 1) / (targetTicks - 1)))
  const indices: number[] = []
  for (let i = 0; i < n; i += step) indices.push(i)
  if (indices[indices.length - 1] !== n - 1) {
    if (n - 1 - indices[indices.length - 1]! < step * 0.45 && indices.length > 1) {
      indices[indices.length - 1] = n - 1
    } else {
      indices.push(n - 1)
    }
  }
  return indices
})

const milestoneInfo = computed(() => {
  const idx = props.timeline.findIndex((p) => p.isMilestone)
  if (idx < 0) return null
  const pt = props.timeline[idx]!
  const x = xAt(idx)
  const y = yAt(pt.cashYuan)
  const labelText = `${pt.month} 达标`
  const badgeW = 78
  const badgeX = Math.max(padLeft, Math.min(viewWidth - padRight - badgeW, x - badgeW / 2))
  return { idx, pt, x, y, labelText, badgeX, badgeW }
})

const activePoint = computed(() =>
  hoveredIndex.value !== null ? props.timeline[hoveredIndex.value] ?? null : null,
)

const activeX = computed(() =>
  hoveredIndex.value !== null ? xAt(hoveredIndex.value) : null,
)

const tooltipLeftPercent = computed(() => {
  if (activeX.value === null) return 0
  return (activeX.value / viewWidth) * 100
})

const tooltipAlignRight = computed(() => tooltipLeftPercent.value > 58)

function formatAxisWan(value: number): string {
  if (value === 0) return '0'
  const wan = value / 10000
  const decimals = Math.abs(wan - Math.round(wan)) < 0.05 ? 0 : 1
  return `${wan.toFixed(decimals)}万`
}

function toggleSeries(key: SeriesKey) {
  const enabledCount = Object.values(visible).filter(Boolean).length
  if (visible[key] && enabledCount <= 1) return
  visible[key] = !visible[key]
}

function onPointerMove(e: PointerEvent) {
  const el = containerRef.value
  const len = props.timeline.length
  if (!el || len === 0) return
  const rect = el.getBoundingClientRect()
  if (rect.width <= 0) return
  const svgX = ((e.clientX - rect.left) / rect.width) * viewWidth
  const clamped = Math.max(padLeft, Math.min(padLeft + plotWidth, svgX))
  const ratio = plotWidth > 0 ? (clamped - padLeft) / plotWidth : 0
  const idx = len === 1 ? 0 : Math.round(ratio * (len - 1))
  hoverDwell.enter(Math.max(0, Math.min(len - 1, idx)))
}

function onPointerLeave() {
  hoverDwell.leave()
}
</script>

<template>
  <div class="w-full">
    <div v-if="timeline.length === 0" class="py-14 text-center text-xs text-ink-muted">
      暂无时间线数据
    </div>

    <div v-else class="space-y-2.5">
      <!-- 可交互图例栏 -->
      <div class="flex flex-wrap items-center gap-x-3.5 gap-y-1.5 text-[11px]">
        <button
          v-for="s in SERIES_META"
          :key="s.key"
          type="button"
          class="inline-flex items-center gap-1.5 transition-opacity cursor-pointer select-none"
          :class="visible[s.key] ? 'text-ink-secondary opacity-100' : 'text-ink-muted opacity-40 line-through'"
          @click="toggleSeries(s.key)"
        >
          <span
            v-if="s.lineStyle === 'solid'"
            class="inline-block w-3 h-[3px] rounded-full"
            :style="{ backgroundColor: s.color }"
          />
          <span
            v-else-if="s.lineStyle === 'dashed'"
            class="inline-block w-3 h-0 border-t-2 border-dashed"
            :style="{ borderColor: s.color }"
          />
          <span
            v-else
            class="inline-block w-3 h-0 border-t-2 border-dotted"
            :style="{ borderColor: s.color }"
          />
          <span>{{ s.label }}</span>
        </button>
      </div>

      <!-- 原生轻量 SVG 折线图 -->
      <div
        ref="containerRef"
        class="relative w-full select-none"
        @pointermove="onPointerMove"
        @pointerleave="onPointerLeave"
      >
        <svg
          :viewBox="`0 0 ${viewWidth} ${viewHeight}`"
          class="w-full h-auto block overflow-visible"
          role="img"
          aria-label="现金累积、公积金余额与首期需求时间线"
        >
          <defs>
            <linearGradient id="lh-cash-area-grad" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stop-color="var(--chart-2)" stop-opacity="0.18" />
              <stop offset="100%" stop-color="var(--chart-2)" stop-opacity="0.01" />
            </linearGradient>
          </defs>

          <!-- 水平虚线网格 & Y 轴刻度 -->
          <g v-for="tick in yTicks" :key="tick">
            <line
              :x1="padLeft"
              :x2="viewWidth - padRight"
              :y1="yAt(tick)"
              :y2="yAt(tick)"
              stroke="var(--color-border)"
              stroke-dasharray="3 3"
              stroke-width="1"
            />
            <text
              :x="padLeft - 8"
              :y="yAt(tick) + 3.5"
              text-anchor="end"
              fill="var(--color-ink-muted)"
              font-size="10"
              class="num"
            >
              {{ formatAxisWan(tick) }}
            </text>
          </g>

          <!-- X 轴底线与刻度 -->
          <line
            :x1="padLeft"
            :x2="viewWidth - padRight"
            :y1="padTop + plotHeight"
            :y2="padTop + plotHeight"
            stroke="var(--color-border)"
            stroke-width="1"
          />
          <text
            v-for="idx in xTickIndices"
            :key="idx"
            :x="xAt(idx)"
            :y="viewHeight - 8"
            :text-anchor="idx === 0 ? 'start' : idx === timeline.length - 1 ? 'end' : 'middle'"
            fill="var(--color-ink-muted)"
            font-size="10"
            class="num"
          >
            {{ timeline[idx]?.month }}
          </text>

          <!-- 面积层 -->
          <path v-if="visible.fund" :d="fundArea" fill="var(--chart-1)" fill-opacity="0.08" />
          <path v-if="visible.cash" :d="cashArea" fill="url(#lh-cash-area-grad)" />

          <!-- 折线层 -->
          <path
            v-if="visible.combined"
            :d="combinedPath"
            fill="none"
            stroke="var(--chart-5)"
            stroke-width="1.6"
            stroke-dasharray="2 3"
          />
          <path
            v-if="visible.fund"
            :d="fundPath"
            fill="none"
            stroke="var(--chart-1)"
            stroke-width="2.2"
            stroke-linejoin="round"
          />
          <path
            v-if="visible.cash"
            :d="cashPath"
            fill="none"
            stroke="var(--chart-2)"
            stroke-width="2.2"
            stroke-linejoin="round"
          />
          <path
            v-if="visible.need"
            :d="needPath"
            fill="none"
            stroke="var(--chart-4)"
            stroke-width="1.8"
            stroke-dasharray="5 4"
          />

          <!-- 达标里程碑标记 -->
          <g v-if="milestoneInfo && visible.cash">
            <line
              :x1="milestoneInfo.x"
              :x2="milestoneInfo.x"
              :y1="padTop"
              :y2="padTop + plotHeight"
              stroke="var(--chart-1)"
              stroke-dasharray="4 3"
              stroke-width="1.2"
              stroke-opacity="0.85"
            />
            <rect
              :x="milestoneInfo.badgeX"
              :y="padTop - 20"
              :width="milestoneInfo.badgeW"
              height="18"
              rx="4"
              fill="var(--color-pine-soft)"
            />
            <text
              :x="milestoneInfo.badgeX + milestoneInfo.badgeW / 2"
              :y="padTop - 8"
              text-anchor="middle"
              fill="var(--chart-1)"
              font-size="10.5"
              font-weight="600"
              class="num"
            >
              {{ milestoneInfo.labelText }}
            </text>
            <circle
              :cx="milestoneInfo.x"
              :cy="milestoneInfo.y"
              r="5"
              fill="var(--color-surface)"
              stroke="var(--chart-1)"
              stroke-width="2.5"
            />
          </g>

          <!-- 悬停十字参考线与数据点 -->
          <g v-if="activePoint && activeX !== null">
            <line
              :x1="activeX"
              :x2="activeX"
              :y1="padTop"
              :y2="padTop + plotHeight"
              stroke="var(--color-border-strong)"
              stroke-dasharray="3 3"
              stroke-width="1"
            />
            <circle
              v-if="visible.cash"
              :cx="activeX"
              :cy="yAt(activePoint.cashYuan)"
              r="4"
              fill="var(--color-surface)"
              stroke="var(--chart-2)"
              stroke-width="2"
            />
            <circle
              v-if="visible.fund"
              :cx="activeX"
              :cy="yAt(activePoint.fundBalanceYuan)"
              r="4"
              fill="var(--color-surface)"
              stroke="var(--chart-1)"
              stroke-width="2"
            />
            <circle
              v-if="visible.combined"
              :cx="activeX"
              :cy="yAt(activePoint.cashYuan + activePoint.fundBalanceYuan)"
              r="3.5"
              fill="var(--color-surface)"
              stroke="var(--chart-5)"
              stroke-width="2"
            />
            <circle
              v-if="visible.need"
              :cx="activeX"
              :cy="yAt(activePoint.needYuan)"
              r="3.5"
              fill="var(--color-surface)"
              stroke="var(--chart-4)"
              stroke-width="2"
            />
          </g>
        </svg>

        <!-- 悬停详情浮卡（自适应左右对齐防溢出） -->
        <div
          v-if="activePoint"
          class="pointer-events-none absolute top-3 z-10 min-w-[205px] rounded-[10px] border border-border bg-surface/96 px-3 py-2.5 text-xs text-ink shadow-[var(--shadow-popover)] transition-all duration-100"
          :style="
            tooltipAlignRight
              ? { right: `${Math.max(2, 100 - tooltipLeftPercent + 2)}%` }
              : { left: `${Math.max(2, tooltipLeftPercent + 2)}%` }
          "
        >
          <div class="flex items-center justify-between gap-2 pb-1.5 mb-1.5 border-b border-border">
            <span class="num font-semibold">{{ activePoint.month }} (M+{{ activePoint.monthOffset }})</span>
            <span
              v-if="activePoint.isMilestone"
              class="rounded bg-pine-soft px-1.5 py-0.5 text-[10px] font-semibold text-pine"
            >
              达标节点
            </span>
          </div>

          <div class="space-y-1">
            <div class="flex items-center justify-between gap-4">
              <span class="inline-flex items-center gap-1.5 text-ink-secondary">
                <span class="h-2 w-2 rounded-full" style="background: var(--chart-2)" />
                可用现金
              </span>
              <span class="num font-semibold">{{ formatWan(activePoint.cashYuan) }}</span>
            </div>
            <div class="flex items-center justify-between gap-4">
              <span class="inline-flex items-center gap-1.5 text-ink-secondary">
                <span class="h-2 w-2 rounded-full" style="background: var(--chart-1)" />
                公积金余额
              </span>
              <span class="num font-semibold">{{ formatWan(activePoint.fundBalanceYuan) }}</span>
            </div>
            <div class="flex items-center justify-between gap-4">
              <span class="inline-flex items-center gap-1.5 text-ink-secondary">
                <span class="inline-block w-2.5 border-t-2 border-dotted" style="border-color: var(--chart-5)" />
                现金 + 公积金
              </span>
              <span class="num font-semibold">
                {{ formatWan(activePoint.cashYuan + activePoint.fundBalanceYuan) }}
              </span>
            </div>
            <div class="flex items-center justify-between gap-4">
              <span class="inline-flex items-center gap-1.5 text-ink-secondary">
                <span class="inline-block w-2.5 border-t-2 border-dashed" style="border-color: var(--chart-4)" />
                当月需现金
              </span>
              <span class="num font-semibold">{{ formatWan(activePoint.needYuan) }}</span>
            </div>
          </div>

          <div class="flex items-center justify-between gap-4 mt-1.5 pt-1.5 border-t border-dashed border-border">
            <span class="text-ink-muted">{{ activePoint.gapYuan <= 0 ? '达标状态' : '现金缺口' }}</span>
            <span
              class="num font-semibold"
              :class="activePoint.gapYuan <= 0 ? 'text-pine' : 'text-rust'"
            >
              {{ activePoint.gapYuan <= 0 ? '已覆盖' : `缺 ${formatWan(activePoint.gapYuan)}` }}
            </span>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
