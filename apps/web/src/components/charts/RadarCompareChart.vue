<script setup lang="ts">
import { computed, ref } from 'vue'
import type { AxisOut, CarOut } from '@/types'
import { useHoverDwell } from '@/framework/composables/useHoverIntent'

const props = defineProps<{
  axes: AxisOut[]
  cars: CarOut[]
}>()

const hoveredCarId = ref<string | null>(null)
const pinnedCarId = ref<string | null>(null)
const activeCarId = computed(() => pinnedCarId.value ?? hoveredCarId.value)
const legendHover = useHoverDwell<string>({
  enterDelayMs: 50,
  switchDelayMs: 15,
  leaveDelayMs: 100,
  onChange: (id) => {
    hoveredCarId.value = id
  },
})

const palette = [
  'var(--chart-1)',
  'var(--chart-2)',
  'var(--chart-3)',
  'var(--chart-4)',
  'var(--chart-5)',
  'var(--chart-6)',
]

const size = 360
const cx = size / 2
const cy = size / 2
const maxRadius = 116
const levels = [2, 4, 6, 8, 10]

function angleFor(index: number): number {
  const total = Math.max(3, props.axes.length)
  return -Math.PI / 2 + (index * 2 * Math.PI) / total
}

function pointAt(index: number, value: number, radiusScale = 1): { x: number; y: number } {
  const r = (value / 10) * maxRadius * radiusScale
  const angle = angleFor(index)
  return {
    x: cx + r * Math.cos(angle),
    y: cy + r * Math.sin(angle),
  }
}

function polygonPoints(values: number[]): string {
  return values
    .map((v, i) => {
      const p = pointAt(i, v)
      return `${p.x.toFixed(1)},${p.y.toFixed(1)}`
    })
    .join(' ')
}

const gridPolygons = computed(() =>
  levels.map((lv) => ({
    level: lv,
    points: polygonPoints(props.axes.map(() => lv)),
  })),
)

const axisLines = computed(() =>
  props.axes.map((axis, idx) => {
    const outer = pointAt(idx, 10)
    const labelPos = pointAt(idx, 10, 1.27)
    return {
      key: axis.key,
      label: axis.name.replace(/（.*?）/g, ''),
      weight: Math.round(axis.weight * 100),
      x2: outer.x,
      y2: outer.y,
      lx: labelPos.x,
      ly: labelPos.y,
    }
  }),
)

const carShapes = computed(() =>
  props.cars.map((car, idx) => {
    const values = props.axes.map(
      (axis) => car.scores.find((s) => s.key === axis.key)?.score ?? 0,
    )
    return {
      car,
      color: palette[idx % palette.length],
      points: polygonPoints(values),
      vertices: values.map((v, i) => ({ ...pointAt(i, v), value: v })),
    }
  }),
)
</script>

<template>
  <div class="flex flex-col items-center">
    <svg
      :viewBox="`0 0 ${size} ${size}`"
      class="w-full max-w-[360px] h-auto select-none overflow-visible"
      role="img"
      aria-label="候选车多维雷达对比图"
    >
      <polygon
        v-for="grid in gridPolygons"
        :key="grid.level"
        :points="grid.points"
        fill="none"
        stroke="var(--color-border)"
        :stroke-dasharray="grid.level === 10 ? undefined : '3 3'"
        stroke-width="1"
      />

      <g v-for="axis in axisLines" :key="axis.key">
        <line
          :x1="cx"
          :y1="cy"
          :x2="axis.x2"
          :y2="axis.y2"
          stroke="var(--color-border)"
          stroke-width="1"
        />
        <text
          :x="axis.lx"
          :y="axis.ly"
          text-anchor="middle"
          dominant-baseline="middle"
          fill="var(--color-ink)"
          font-size="11"
          font-weight="500"
        >
          {{ axis.label }}
        </text>
        <text
          :x="axis.lx"
          :y="axis.ly + 13"
          text-anchor="middle"
          dominant-baseline="middle"
          fill="var(--color-ink-muted)"
          font-size="9.5"
          class="num"
        >
          {{ axis.weight }}%
        </text>
      </g>

      <text
        v-for="lv in [4, 6, 8, 10]"
        :key="lv"
        :x="cx + 4"
        :y="cy - (lv / 10) * maxRadius + 3"
        fill="var(--color-ink-muted)"
        font-size="9"
        class="num"
      >
        {{ lv }}
      </text>

      <g
        v-for="shape in carShapes"
        :key="shape.car.id"
        class="transition-opacity duration-150"
        :opacity="activeCarId && activeCarId !== shape.car.id ? 0.16 : 1"
      >
        <polygon
          :points="shape.points"
          :fill="shape.color"
          fill-opacity="0.14"
          :stroke="shape.color"
          :stroke-width="activeCarId === shape.car.id ? 2.5 : 1.75"
          stroke-linejoin="round"
        />
        <circle
          v-for="(pt, idx) in shape.vertices"
          :key="idx"
          :cx="pt.x"
          :cy="pt.y"
          :r="activeCarId === shape.car.id ? 3.5 : 2.5"
          :fill="shape.color"
        />
      </g>
    </svg>

    <div class="mt-2 flex flex-wrap justify-center gap-2">
      <button
        v-for="shape in carShapes"
        :key="shape.car.id"
        type="button"
        class="inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs transition-colors cursor-pointer"
        :class="
          activeCarId === shape.car.id
            ? 'border-ink bg-surface-muted text-ink font-medium'
            : 'border-border bg-surface text-ink-secondary hover:border-border-strong'
        "
        @mouseenter="legendHover.enter(shape.car.id)"
        @mouseleave="legendHover.leave()"
        @click="pinnedCarId = pinnedCarId === shape.car.id ? null : shape.car.id"
      >
        <span class="h-2.5 w-2.5 rounded-full" :style="{ backgroundColor: shape.color }" />
        <span>{{ shape.car.name }}</span>
        <span class="num text-ink-muted">{{ shape.car.weighted.toFixed(2) }}</span>
      </button>
    </div>
  </div>
</template>
