<script setup lang="ts">
import { onBeforeUnmount, ref, watch } from 'vue'
import * as echarts from 'echarts/core'
import { LineChart, type LineSeriesOption } from 'echarts/charts'
import {
  GridComponent,
  LegendComponent,
  MarkLineComponent,
  MarkPointComponent,
  TooltipComponent,
  type GridComponentOption,
  type LegendComponentOption,
  type MarkLineComponentOption,
  type MarkPointComponentOption,
  type TooltipComponentOption,
} from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import type { TimelinePointOut } from '@/types'
import { formatWan } from '@/utils/format'

echarts.use([
  LineChart,
  GridComponent,
  LegendComponent,
  MarkLineComponent,
  MarkPointComponent,
  TooltipComponent,
  CanvasRenderer,
])

type EChartsOption = echarts.ComposeOption<
  | LineSeriesOption
  | GridComponentOption
  | LegendComponentOption
  | MarkLineComponentOption
  | MarkPointComponentOption
  | TooltipComponentOption
>

const props = defineProps<{
  timeline: TimelinePointOut[]
  totalNeedYuan: number
}>()

const chartEl = ref<HTMLDivElement | null>(null)

let chart: echarts.ECharts | null = null
let resizeObserver: ResizeObserver | null = null

const COLORS = {
  cash: '#28517B', // --chart-2
  fund: '#1F5C4A', // --chart-1
  combined: '#6E5A8A', // --chart-5
  need: '#B93D2E', // --chart-4
  border: '#DFD9CB',
  borderStrong: '#C9C1B0',
  ink: '#1B1A17',
  inkSecondary: '#524E46',
  inkMuted: '#847E73',
  surface: '#FFFDF9',
  pineSoft: 'rgba(229, 240, 235, 0.94)',
} as const

function escapeHtml(raw: string): string {
  return raw
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
}

function formatAxisWan(value: number): string {
  if (value === 0) return '0'
  const wan = value / 10000
  const decimals = Math.abs(wan - Math.round(wan)) < 0.05 ? 0 : 1
  return `${wan.toFixed(decimals)}万`
}

function buildTooltipHtml(dataIndex: number): string {
  const pt = props.timeline[dataIndex]
  if (!pt) return ''

  const combined = pt.cashYuan + pt.fundBalanceYuan
  const covered = pt.gapYuan <= 0
  const statusColor = covered ? COLORS.fund : COLORS.need
  const statusText = covered ? '已覆盖' : `缺 ${formatWan(pt.gapYuan)}`
  const milestoneBadge = pt.isMilestone
    ? `<span style="display:inline-flex;align-items:center;padding:1px 6px;border-radius:4px;background:#E5F0EB;color:#1F5C4A;font-size:10px;font-weight:600;">达标节点</span>`
    : ''

  const row = (dotHtml: string, label: string, value: string, valueColor: string = COLORS.ink) =>
    `<div style="display:flex;align-items:center;justify-content:space-between;gap:18px;line-height:1.65;">
      <span style="display:inline-flex;align-items:center;gap:6px;color:${COLORS.inkSecondary};">${dotHtml}<span>${label}</span></span>
      <span style="font-variant-numeric:tabular-nums;font-weight:600;color:${valueColor};">${value}</span>
    </div>`

  const solidDot = (color: string) =>
    `<span style="display:inline-block;width:8px;height:8px;border-radius:9999px;background:${color};flex-shrink:0;"></span>`
  const dashedBar = (color: string) =>
    `<span style="display:inline-block;width:10px;height:0;border-top:2px dashed ${color};flex-shrink:0;"></span>`
  const dottedBar = (color: string) =>
    `<span style="display:inline-block;width:10px;height:0;border-top:2px dotted ${color};flex-shrink:0;"></span>`

  return `
    <div style="min-width:210px;font-size:12px;color:${COLORS.ink};">
      <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;margin-bottom:6px;padding-bottom:6px;border-bottom:1px solid ${COLORS.border};">
        <span style="font-weight:600;font-variant-numeric:tabular-nums;">${escapeHtml(pt.month)} (M+${pt.monthOffset})</span>
        ${milestoneBadge}
      </div>
      ${row(solidDot(COLORS.cash), '可用现金', formatWan(pt.cashYuan))}
      ${row(solidDot(COLORS.fund), '公积金余额', formatWan(pt.fundBalanceYuan))}
      ${row(dottedBar(COLORS.combined), '现金 + 公积金合计', formatWan(combined))}
      ${row(dashedBar(COLORS.need), '当月需现金', formatWan(pt.needYuan))}
      <div style="display:flex;align-items:center;justify-content:space-between;gap:18px;margin-top:6px;padding-top:6px;border-top:1px dashed ${COLORS.border};">
        <span style="color:${COLORS.inkMuted};">${covered ? '达标状态' : '现金缺口'}</span>
        <span style="font-variant-numeric:tabular-nums;font-weight:600;color:${statusColor};">${statusText}</span>
      </div>
    </div>
  `
}

function buildChartOption(): EChartsOption {
  const months = props.timeline.map((p) => p.month)
  const cashData = props.timeline.map((p) => p.cashYuan)
  const fundData = props.timeline.map((p) => p.fundBalanceYuan)
  const combinedData = props.timeline.map((p) => p.cashYuan + p.fundBalanceYuan)
  const needData = props.timeline.map((p) => p.needYuan)

  const milestone = props.timeline.find((p) => p.isMilestone) ?? null

  const peak = props.timeline.reduce(
    (m, p) => Math.max(m, p.cashYuan, p.fundBalanceYuan, p.cashYuan + p.fundBalanceYuan, p.needYuan),
    props.totalNeedYuan || 0,
  )
  const yMax = Math.max(50000, Math.ceil((peak * 1.12) / 50000) * 50000)

  const cashSeries: LineSeriesOption = {
    name: '可用现金累积',
    type: 'line',
    data: cashData,
    smooth: false,
    showSymbol: false,
    symbol: 'circle',
    symbolSize: 6,
    itemStyle: { color: COLORS.cash },
    lineStyle: { color: COLORS.cash, width: 2.2 },
    areaStyle: {
      color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
        { offset: 0, color: 'rgba(40, 81, 123, 0.16)' },
        { offset: 1, color: 'rgba(40, 81, 123, 0.01)' },
      ]),
    },
    emphasis: { focus: 'none' },
    z: 4,
    ...(milestone
      ? {
          markLine: {
            silent: true,
            symbol: ['none', 'none'],
            animation: false,
            lineStyle: {
              color: COLORS.fund,
              type: 'dashed',
              width: 1.2,
              opacity: 0.85,
            },
            label: {
              show: true,
              position: 'insideEndTop',
              formatter: `${milestone.month} 达标`,
              color: COLORS.fund,
              fontSize: 11,
              fontWeight: 600,
              backgroundColor: COLORS.pineSoft,
              padding: [2, 6],
              borderRadius: 4,
              distance: 4,
            },
            data: [{ xAxis: milestone.month }],
          },
          markPoint: {
            silent: true,
            animation: false,
            symbol: 'circle',
            symbolSize: 10,
            itemStyle: {
              color: COLORS.surface,
              borderColor: COLORS.fund,
              borderWidth: 2.5,
            },
            label: { show: false },
            data: [{ name: '达标节点', coord: [milestone.month, milestone.cashYuan] }],
          },
        }
      : {}),
  }

  const fundSeries: LineSeriesOption = {
    name: '公积金余额',
    type: 'line',
    data: fundData,
    smooth: false,
    showSymbol: false,
    symbol: 'circle',
    symbolSize: 6,
    itemStyle: { color: COLORS.fund },
    lineStyle: { color: COLORS.fund, width: 2.2 },
    areaStyle: {
      color: 'rgba(31, 92, 74, 0.08)',
    },
    emphasis: { focus: 'none' },
    z: 3,
  }

  const combinedSeries: LineSeriesOption = {
    name: '现金+公积金合计',
    type: 'line',
    data: combinedData,
    smooth: false,
    showSymbol: false,
    symbol: 'circle',
    symbolSize: 5,
    itemStyle: { color: COLORS.combined },
    lineStyle: {
      color: COLORS.combined,
      width: 1.6,
      type: [2, 3],
    },
    emphasis: { focus: 'none' },
    z: 2,
  }

  const needSeries: LineSeriesOption = {
    name: '当月所需现金线',
    type: 'line',
    data: needData,
    smooth: false,
    showSymbol: false,
    symbol: 'circle',
    symbolSize: 5,
    itemStyle: { color: COLORS.need },
    lineStyle: {
      color: COLORS.need,
      width: 1.8,
      type: 'dashed',
    },
    emphasis: { focus: 'none' },
    z: 5,
  }

  return {
    animationDuration: 300,
    animationDurationUpdate: 220,
    animationEasingUpdate: 'cubicOut',
    legend: {
      top: 0,
      left: 0,
      selectedMode: true,
      icon: 'roundRect',
      itemWidth: 12,
      itemHeight: 3,
      itemGap: 14,
      textStyle: {
        color: COLORS.inkSecondary,
        fontSize: 11,
      },
      data: ['可用现金累积', '公积金余额', '现金+公积金合计', '当月所需现金线'],
    },
    grid: {
      top: 46,
      left: 10,
      right: 16,
      bottom: 8,
      containLabel: true,
    },
    tooltip: {
      trigger: 'axis',
      confine: true,
      backgroundColor: 'rgba(255, 253, 249, 0.96)',
      borderColor: COLORS.border,
      borderWidth: 1,
      padding: [10, 12],
      extraCssText:
        'box-shadow: 0 10px 28px rgba(27, 26, 23, 0.12); border-radius: 10px; pointer-events: none;',
      textStyle: {
        color: COLORS.ink,
        fontSize: 12,
      },
      axisPointer: {
        type: 'line',
        lineStyle: {
          color: COLORS.borderStrong,
          type: 'dashed',
          width: 1,
        },
      },
      formatter: (params: unknown) => {
        const list = Array.isArray(params) ? params : [params]
        const first = list[0] as { dataIndex?: number } | undefined
        if (typeof first?.dataIndex !== 'number') return ''
        return buildTooltipHtml(first.dataIndex)
      },
    },
    xAxis: {
      type: 'category',
      boundaryGap: false,
      data: months,
      axisLine: { lineStyle: { color: COLORS.border } },
      axisTick: { show: false },
      axisLabel: {
        color: COLORS.inkMuted,
        fontSize: 10,
        margin: 10,
        hideOverlap: true,
      },
    },
    yAxis: {
      type: 'value',
      min: 0,
      max: yMax,
      splitNumber: 4,
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: {
        color: COLORS.inkMuted,
        fontSize: 10,
        formatter: formatAxisWan,
      },
      splitLine: {
        lineStyle: {
          color: COLORS.border,
          type: 'dashed',
        },
      },
    },
    series: [cashSeries, fundSeries, combinedSeries, needSeries],
  }
}

function disposeChart() {
  resizeObserver?.disconnect()
  resizeObserver = null
  chart?.dispose()
  chart = null
}

function ensureChartInitialized(el: HTMLDivElement) {
  if (!chart) {
    chart = echarts.init(el, undefined, { renderer: 'canvas' })
    resizeObserver = new ResizeObserver(() => {
      chart?.resize()
    })
    resizeObserver.observe(el)
  }
}

function renderChart() {
  const el = chartEl.value
  if (!el || props.timeline.length === 0) {
    disposeChart()
    return
  }
  ensureChartInitialized(el)
  chart?.setOption(buildChartOption(), {
    notMerge: false,
    replaceMerge: ['series'],
  })
}

watch(
  chartEl,
  (el) => {
    if (el && props.timeline.length > 0) {
      renderChart()
    } else if (!el) {
      disposeChart()
    }
  },
  { flush: 'post' },
)

watch(
  () => [props.timeline, props.timeline.length, props.totalNeedYuan] as const,
  () => {
    renderChart()
  },
  { deep: false, flush: 'post' },
)

onBeforeUnmount(() => {
  disposeChart()
})
</script>

<template>
  <div class="w-full">
    <div v-if="timeline.length === 0" class="py-14 text-center text-xs text-ink-muted">
      暂无时间线数据
    </div>
    <div
      v-else
      ref="chartEl"
      class="h-[270px] sm:h-[290px] w-full select-none"
      aria-label="现金累积、公积金余额与首期需求时间线"
    />
  </div>
</template>
