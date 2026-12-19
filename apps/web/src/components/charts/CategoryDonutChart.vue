<script setup lang="ts">
import { computed, ref } from 'vue'
import { useHoverDwell } from '@/framework/composables/useHoverIntent'
import { formatCurrency, formatPercent } from '@/utils/format'

export interface DonutSlice {
  id: string
  label: string
  amount: number
  ratio: number
  colorToken: string
}

const props = defineProps<{
  slices: DonutSlice[]
  totalAmount: number
  centerLabel?: string
}>()

const hoveredId = ref<string | null>(null)
const sliceHover = useHoverDwell<string>({
  enterDelayMs: 50,
  switchDelayMs: 15,
  leaveDelayMs: 110,
  onChange: (id) => {
    hoveredId.value = id
  },
})

const size = 200
const cx = size / 2
const cy = size / 2
const radius = 72
const strokeWidth = 24
const circumference = 2 * Math.PI * radius

const segments = computed(() => {
  let offset = 0
  return props.slices.map((slice) => {
    const length = Math.max(0, slice.ratio * circumference)
    const seg = {
      ...slice,
      dashArray: `${Math.max(0, length - 2)} ${circumference}`,
      dashOffset: -offset,
    }
    offset += length
    return seg
  })
})

const activeSlice = computed(() => props.slices.find((s) => s.id === hoveredId.value) ?? null)
</script>

<template>
  <div class="flex flex-col sm:flex-row items-center gap-5">
    <div class="relative shrink-0">
      <svg :width="size" :height="size" :viewBox="`0 0 ${size} ${size}`" class="-rotate-90">
        <circle
          :cx="cx"
          :cy="cy"
          :r="radius"
          fill="none"
          stroke="var(--color-surface-muted)"
          :stroke-width="strokeWidth"
        />
        <circle
          v-for="seg in segments"
          :key="seg.id"
          :cx="cx"
          :cy="cy"
          :r="radius"
          fill="none"
          :stroke="`var(${seg.colorToken})`"
          :stroke-width="hoveredId === seg.id ? strokeWidth + 4 : strokeWidth"
          :stroke-dasharray="seg.dashArray"
          :stroke-dashoffset="seg.dashOffset"
          :opacity="hoveredId && hoveredId !== seg.id ? 0.35 : 0.95"
          class="transition-all duration-150 cursor-pointer"
          @mouseenter="sliceHover.enter(seg.id)"
          @mouseleave="sliceHover.leave()"
        />
      </svg>
      <div class="absolute inset-0 flex flex-col items-center justify-center text-center pointer-events-none px-4">
        <span class="text-[11px] text-ink-muted">
          {{ activeSlice ? activeSlice.label : (centerLabel ?? '总支出') }}
        </span>
        <span class="num text-base font-semibold text-ink mt-0.5">
          {{ formatCurrency(activeSlice ? activeSlice.amount : totalAmount, { decimals: 0 }) }}
        </span>
        <span v-if="activeSlice" class="num text-[11px] text-pine font-medium">
          {{ formatPercent(activeSlice.ratio) }}
        </span>
      </div>
    </div>

    <ul class="w-full flex-1 space-y-2 text-xs">
      <li
        v-for="s in slices"
        :key="s.id"
        class="flex items-center justify-between gap-2 rounded-lg px-2 py-1.5 transition-colors cursor-pointer"
        :class="hoveredId === s.id ? 'bg-surface-muted' : 'hover:bg-surface-hover'"
        @mouseenter="sliceHover.enter(s.id)"
        @mouseleave="sliceHover.leave()"
      >
        <span class="flex items-center gap-2 min-w-0">
          <span class="h-2.5 w-2.5 rounded-xs shrink-0" :style="{ backgroundColor: `var(${s.colorToken})` }" />
          <span class="text-ink truncate">{{ s.label }}</span>
        </span>
        <span class="num flex items-center gap-3 shrink-0">
          <span class="text-ink-muted">{{ formatPercent(s.ratio) }}</span>
          <span class="font-medium text-ink w-20 text-right">{{ formatCurrency(s.amount) }}</span>
        </span>
      </li>
    </ul>
  </div>
</template>
