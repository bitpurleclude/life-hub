<script setup lang="ts">
import { computed, ref } from 'vue'
import type { PanoramaYearOut } from '@/types'
import { buildSparkBars, compactMoney, formatMoney, heat, peakMonth } from '../panoramaUtils'

const props = defineProps<{
  years: PanoramaYearOut[]
  demoMode: boolean
  popOpen: boolean
  activeYearIdx: number
  stageHintText: string
}>()

const emit = defineEmits<{
  (e: 'year-pointer-enter', idx: number, event: PointerEvent): void
  (e: 'year-pointer-leave', event: PointerEvent): void
  (e: 'year-focus', idx: number, event: FocusEvent): void
  (e: 'year-blur'): void
  (e: 'open-exhibition', idx: number, opener: HTMLElement): void
  (e: 'axis-scroll'): void
}>()

const stageRef = ref<HTMLElement | null>(null)
const axisRef = ref<HTMLElement | null>(null)
const canScrollPrev = ref(false)
const canScrollNext = ref(false)
const axisScrollable = ref(false)
const axisNote = ref('')
const isDraggingAxis = ref(false)
let initScrolled = false
let dragState = { on: false, x: 0, left: 0, id: -1 }

const maxYearSpend = computed(() => {
  let mx = 1
  for (const y of props.years) mx = Math.max(mx, y.expenseYuan || 0)
  return mx
})

function yearWidth(yObj: PanoramaYearOut): number {
  if (!(yObj.expenseYuan > 0)) return 132
  const ratio = maxYearSpend.value > 0 ? yObj.expenseYuan / maxYearSpend.value : 0
  return Math.round(132 + 248 * ratio)
}

function yearAccentColor(yObj: PanoramaYearOut): string {
  const h = heat(yObj.expenseYuan, maxYearSpend.value)
  return h.bg === 'transparent' ? 'var(--gx-stage-accent-gold)' : h.bg
}

function yearPeakText(yObj: PanoramaYearOut): string {
  const pk = yObj.months[peakMonth(yObj) - 1]
  return pk && pk.expenseYuan > 0 ? `峰值 ${pk.month} 月 · ¥${compactMoney(pk.expenseYuan)}` : ''
}

function updateAxisScroll() {
  const axis = axisRef.value
  if (!axis) return
  const max = axis.scrollWidth - axis.clientWidth
  const left = axis.scrollLeft
  canScrollPrev.value = max > 1 && left > 1
  canScrollNext.value = max > 1 && left < max - 1
  axisScrollable.value = max > 1
  if (!props.years.length) {
    axisNote.value = ''
  } else if (max <= 1) {
    axisNote.value =
      props.years.length === 1
        ? props.demoMode
          ? '演示数据集的全部年份都在这条轴上'
          : '目前只有这一年 · 可切换右上角「多年演示」体验 2019–2026 时间轴滚动'
        : '全部年份都在这条轴上'
  } else if (left <= 1) {
    axisNote.value = '已到最早年份 · 向右拖动或滚轮查看更多'
  } else if (left >= max - 1) {
    axisNote.value = '已到最新年份 · 向左拖动或滚轮回看'
  } else {
    axisNote.value = '拖动、滚轮或箭头浏览年份'
  }
}

function resetInitScroll() {
  initScrolled = false
}

function scrollToLatest() {
  const axis = axisRef.value
  if (!axis) return
  const max = axis.scrollWidth - axis.clientWidth
  if (!initScrolled && max > 0) {
    axis.scrollLeft = max
    initScrolled = true
  }
  updateAxisScroll()
}

function stepAxis(dir: -1 | 1) {
  const axis = axisRef.value
  if (!axis) return
  initScrolled = true
  axis.scrollBy({ left: dir * Math.max(280, axis.clientWidth * 0.7), behavior: 'smooth' })
}

function onAxisScroll() {
  updateAxisScroll()
  emit('axis-scroll')
}

function onAxisWheel(e: WheelEvent) {
  const axis = axisRef.value
  if (!axis || e.shiftKey) return
  if (Math.abs(e.deltaY) <= Math.abs(e.deltaX)) return
  const max = axis.scrollWidth - axis.clientWidth
  if (max <= 1) return
  const canLeft = axis.scrollLeft > 0
  const canRight = axis.scrollLeft < max - 1
  if ((e.deltaY < 0 && canLeft) || (e.deltaY > 0 && canRight)) {
    initScrolled = true
    e.preventDefault()
    axis.scrollLeft += e.deltaY
  }
}

function onAxisPointerDown(e: PointerEvent) {
  const axis = axisRef.value
  if (!axis || e.button !== 0) return
  initScrolled = true
  const target = e.target as HTMLElement | null
  if (target?.closest('.gx-year')) return
  dragState = { on: true, x: e.clientX, left: axis.scrollLeft, id: e.pointerId }
  isDraggingAxis.value = true
  try {
    axis.setPointerCapture(e.pointerId)
  } catch {
    /* noop */
  }
}

function onAxisPointerMove(e: PointerEvent) {
  const axis = axisRef.value
  if (!axis || !dragState.on || e.pointerId !== dragState.id) return
  axis.scrollLeft = dragState.left - (e.clientX - dragState.x)
}

function onAxisPointerEnd(e: PointerEvent) {
  const axis = axisRef.value
  if (!dragState.on || e.pointerId !== dragState.id) return
  dragState.on = false
  isDraggingAxis.value = false
  try {
    axis?.releasePointerCapture(dragState.id)
  } catch {
    /* noop */
  }
  dragState.id = -1
}

function getStageTop(): number {
  return stageRef.value?.getBoundingClientRect().top ?? 0
}

defineExpose({
  getStageTop,
  resetInitScroll,
  scrollToLatest,
  updateAxisScroll,
})
</script>

<template>
  <section ref="stageRef" class="gx-stage" aria-label="年份数轴">
    <div class="gx-stage-top">
      <div class="gx-legend">
        <span><i class="gx-dot" />年份宽度 = 花销</span>
        <span><i class="gx-sq" />方块面积 = 花销</span>
      </div>
      <div class="gx-stage-hint" :class="{ 'is-live': popOpen }">
        {{ stageHintText }}
      </div>
    </div>

    <div class="gx-axis-shell">
      <button
        type="button"
        class="gx-scroll gx-scroll-prev"
        aria-label="向前浏览年份"
        :disabled="!canScrollPrev"
        @click="stepAxis(-1)"
      >
        ‹
      </button>

      <div
        ref="axisRef"
        class="gx-axis"
        :class="{ 'is-drag': isDraggingAxis }"
        aria-label="年份数轴，可左右滚动"
        @scroll="onAxisScroll"
        @wheel="onAxisWheel"
        @pointerdown="onAxisPointerDown"
        @pointermove="onAxisPointerMove"
        @pointerup="onAxisPointerEnd"
        @pointercancel="onAxisPointerEnd"
      >
        <div class="gx-axis-inner">
          <div v-if="!years.length" class="gx-axis-empty">
            还没有支出数据。<br />到「导入」页导入账单后，时间轴会从第一笔支出开始生长。
          </div>

          <button
            v-for="(yObj, idx) in years"
            :key="yObj.year"
            type="button"
            class="gx-year"
            :class="{
              'is-empty-year': !(yObj.expenseYuan > 0),
              'is-active': popOpen && activeYearIdx === idx,
            }"
            :style="{
              '--w': `${yearWidth(yObj)}px`,
              '--gx-hi': yearAccentColor(yObj),
            }"
            :aria-label="`${yObj.year} 年，花销 ${formatMoney(yObj.expenseYuan)}，${yObj.activeMonths} 个月，${yObj.txCount} 笔。点击打开月份展览。`"
            @pointerenter="emit('year-pointer-enter', idx, $event)"
            @pointerleave="emit('year-pointer-leave', $event)"
            @focus="emit('year-focus', idx, $event)"
            @blur="emit('year-blur')"
            @click="emit('open-exhibition', idx, $event.currentTarget as HTMLElement)"
          >
            <span class="gx-year-num">{{ yObj.year }}</span>
            <span class="gx-year-amt">{{ compactMoney(yObj.expenseYuan) }}<small>元</small></span>
            <span class="gx-year-meta">{{ yObj.activeMonths }} 个月 · {{ yObj.txCount }} 笔</span>
            <span class="gx-year-peak">{{ yearPeakText(yObj) }}</span>
            <span class="gx-spark" aria-hidden="true">
              <i
                v-for="bar in buildSparkBars(yObj)"
                :key="bar.month"
                :class="{ 'is-empty': bar.empty }"
                :style="{ height: `${bar.height}px`, background: bar.bg }"
              />
            </span>
          </button>
        </div>
      </div>

      <button
        type="button"
        class="gx-scroll gx-scroll-next"
        aria-label="向后浏览年份"
        :disabled="!canScrollNext"
        @click="stepAxis(1)"
      >
        ›
      </button>
    </div>

    <div class="gx-stage-foot">
      <span class="gx-axis-note" :class="{ 'is-scrollable': axisScrollable }">{{ axisNote }}</span>
      <span>颜色越暖，相对金额越高 · 最小尺寸保证小额可见</span>
    </div>
  </section>
</template>
