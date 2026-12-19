<script setup lang="ts">
import { computed, ref, watch } from 'vue'

const props = withDefaults(
  defineProps<{
    modelValue: number
    presets?: number[]
    min?: number
    max?: number
    step?: number
    minPolicyHint?: number
    label?: string
    compact?: boolean
    accent?: 'pine' | 'ink'
  }>(),
  {
    presets: () => [0, 0.15, 0.2, 0.3, 0.5, 1],
    min: 0,
    max: 1,
    step: 0.01,
    minPolicyHint: undefined,
    label: '',
    compact: false,
    accent: 'pine',
  },
)

const emit = defineEmits<{
  'update:modelValue': [value: number]
}>()

function toPercentDisplay(ratio: number): string {
  const pct = Math.round(ratio * 1000) / 10
  return Number.isInteger(pct) ? String(pct) : pct.toFixed(1)
}

function clampRatio(ratio: number): number {
  const clamped = Math.min(props.max, Math.max(props.min, ratio))
  return Math.round(clamped * 10000) / 10000
}

const inputText = ref<string>(toPercentDisplay(props.modelValue))
const isFocused = ref(false)

watch(
  () => props.modelValue,
  (val) => {
    if (!isFocused.value) {
      inputText.value = toPercentDisplay(val)
    }
  },
  { immediate: true },
)

const minPct = computed(() => Math.round(props.min * 1000) / 10)
const maxPct = computed(() => Math.round(props.max * 1000) / 10)
const stepPct = computed(() => Math.max(0.1, Math.round(props.step * 1000) / 10))
const sliderPct = computed(() => Math.min(maxPct.value, Math.max(minPct.value, Math.round(props.modelValue * 1000) / 10)))

const belowPolicyMin = computed(
  () => props.minPolicyHint !== undefined && props.modelValue + 1e-6 < props.minPolicyHint,
)

function presetLabel(ratio: number): string {
  if (Math.abs(ratio) < 1e-6) return '0首付'
  if (Math.abs(ratio - 1) < 1e-6) return '全款'
  const pct = Math.round(ratio * 1000) / 10
  return `${Number.isInteger(pct) ? pct : pct.toFixed(1)}%`
}

function isPresetActive(ratio: number): boolean {
  return Math.abs(props.modelValue - ratio) < 0.0005
}

function onSliderInput(event: Event) {
  const raw = Number((event.target as HTMLInputElement).value)
  if (!Number.isFinite(raw)) return
  const next = clampRatio(raw / 100)
  inputText.value = toPercentDisplay(next)
  emit('update:modelValue', next)
}

function onTextInput(event: Event) {
  const raw = (event.target as HTMLInputElement).value
  inputText.value = raw
  const trimmed = raw.trim()
  if (trimmed === '' || trimmed === '.' || trimmed === '-') return
  const num = Number(trimmed)
  if (!Number.isFinite(num)) return
  const next = clampRatio(num / 100)
  emit('update:modelValue', next)
}

function onTextFocus() {
  isFocused.value = true
}

function onTextBlur() {
  isFocused.value = false
  const trimmed = inputText.value.trim()
  const num = Number(trimmed)
  if (trimmed === '' || !Number.isFinite(num)) {
    inputText.value = toPercentDisplay(props.modelValue)
    return
  }
  const next = clampRatio(num / 100)
  inputText.value = toPercentDisplay(next)
  if (Math.abs(next - props.modelValue) > 1e-6) {
    emit('update:modelValue', next)
  }
}

function selectPreset(ratio: number) {
  const next = clampRatio(ratio)
  inputText.value = toPercentDisplay(next)
  emit('update:modelValue', next)
}
</script>

<template>
  <div class="space-y-1.5 min-w-0">
    <!-- 顶部：标签 + 滑块 + 百分比直填框 -->
    <div class="flex flex-wrap items-center gap-2">
      <span v-if="label" class="text-xs font-medium text-ink-secondary shrink-0">{{ label }}</span>

      <div class="flex items-center gap-2 flex-1 min-w-[140px]">
        <input
          type="range"
          :min="minPct"
          :max="maxPct"
          :step="stepPct"
          :value="sliderPct"
          :aria-label="label || '首付比例滑块'"
          class="w-full h-1.5 rounded-lg bg-border cursor-pointer"
          :class="accent === 'ink' ? 'accent-ink' : 'accent-pine'"
          @input="onSliderInput"
        />

        <div
          class="inline-flex items-center rounded-lg border border-border bg-canvas focus-within:border-pine shrink-0"
          :class="compact ? 'px-2 py-0.5' : 'px-2.5 py-1'"
        >
          <input
            type="number"
            inputmode="decimal"
            :min="minPct"
            :max="maxPct"
            :step="stepPct"
            :value="inputText"
            :aria-label="label ? `${label}百分比` : '首付比例百分比'"
            class="num bg-transparent text-right font-semibold text-ink focus:outline-none [appearance:textfield] [&::-webkit-outer-spin-button]:appearance-none [&::-webkit-inner-spin-button]:appearance-none"
            :class="compact ? 'w-11 text-xs' : 'w-12 text-xs'"
            @focus="onTextFocus"
            @input="onTextInput"
            @blur="onTextBlur"
          />
          <span class="num text-[11px] text-ink-muted ml-0.5 select-none">%</span>
        </div>
      </div>
    </div>

    <!-- 底部：快捷预设胶囊 + 可选政策底线温和提示 -->
    <div v-if="presets.length > 0 || belowPolicyMin" class="flex flex-wrap items-center gap-1.5">
      <button
        v-for="ratio in presets"
        :key="ratio"
        type="button"
        class="num rounded-md border font-medium transition-colors cursor-pointer"
        :class="[
          compact ? 'px-1.5 py-0.5 text-[11px]' : 'px-2 py-0.5 text-[11px]',
          isPresetActive(ratio)
            ? accent === 'ink'
              ? 'bg-ink text-surface border-ink'
              : 'border-pine bg-pine-soft/75 text-pine'
            : 'border-border bg-canvas text-ink-secondary hover:border-border-strong hover:text-ink',
        ]"
        @click="selectPreset(ratio)"
      >
        {{ presetLabel(ratio) }}
      </button>

      <span v-if="belowPolicyMin && minPolicyHint !== undefined" class="text-[11px] text-amber">
        低于首套政策最低 {{ Math.round(minPolicyHint * 100) }}%
      </span>
    </div>
  </div>
</template>
