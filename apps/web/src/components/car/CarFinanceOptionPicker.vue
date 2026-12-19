<script setup lang="ts">
import { computed } from 'vue'

export interface CarFinanceOptionItem {
  id: string
  label: string
  kind: 'full_cash' | 'zero_interest' | 'promo_low_rate' | 'standard'
  recommended: boolean
  expired?: boolean
  belowMinDown?: boolean
  minDownPaymentYuan?: number | null
  downPaymentYuan?: number
  downPaymentRatio?: number
  policyDownApplied?: boolean
  savingVsStandardYuan?: number
  note?: string
  monthlyPaymentYuan: number
  monthlyTotalYuan: number
  totalInterestYuan: number
}

const props = withDefaults(
  defineProps<{
    options: CarFinanceOptionItem[]
    modelValue: string
    compact?: boolean
    disabled?: boolean
  }>(),
  {
    compact: false,
    disabled: false,
  },
)

const emit = defineEmits<{
  'update:modelValue': [optionId: string]
}>()

const active = computed<CarFinanceOptionItem | undefined>(
  () => props.options.find((o) => o.id === props.modelValue) ?? props.options[0],
)

const pillToneClass = computed(() => {
  const item = active.value
  if (item?.belowMinDown || item?.expired) {
    return 'bg-amber-soft text-amber border-amber/25'
  }
  if (
    item?.kind === 'full_cash' ||
    item?.kind === 'zero_interest' ||
    item?.kind === 'promo_low_rate'
  ) {
    return 'bg-pine-soft text-pine border-pine/20'
  }
  return 'bg-slate-soft text-slate border-border'
})

const selectToneClass = computed(() => {
  const item = active.value
  if (item?.belowMinDown || item?.expired) {
    return 'border-amber/70 bg-amber-soft/35 text-amber focus:border-amber focus:ring-amber/20'
  }
  if (
    (item?.kind === 'zero_interest' || item?.kind === 'promo_low_rate') &&
    !item?.belowMinDown
  ) {
    return 'border-pine/60 bg-pine-soft/30 text-pine focus:border-pine focus:ring-pine/20'
  }
  return 'border-border bg-canvas text-ink hover:border-border-strong focus:border-pine focus:ring-pine/20'
})

const helperHint = computed<{ text: string; tone: 'amber' | 'pine' | 'muted' } | null>(() => {
  const item = active.value
  if (!item) return null
  if (item.belowMinDown) {
    return {
      text: item.note || '低于该方案最低首付',
      tone: 'amber',
    }
  }
  if (item.savingVsStandardYuan && item.savingVsStandardYuan > 0) {
    const savingText = `省息 ¥${Math.round(item.savingVsStandardYuan).toLocaleString('zh-CN')}`
    return {
      text: item.note ? `${savingText} · ${item.note}` : savingText,
      tone: 'pine',
    }
  }
  if (item.note) {
    return {
      text: item.note,
      tone: item.expired ? 'amber' : 'muted',
    }
  }
  return null
})

function formatOptionLabel(opt: CarFinanceOptionItem): string {
  let text = opt.label
  if (opt.savingVsStandardYuan && opt.savingVsStandardYuan > 0) {
    text += ` · 省¥${Math.round(opt.savingVsStandardYuan).toLocaleString('zh-CN')}`
  }
  if (opt.recommended) {
    text += ' ★推荐'
  }
  if (opt.belowMinDown) {
    text += ' (低于最低首付)'
  }
  if (opt.expired) {
    text += ' (政策到期)'
  }
  return text
}

function onSelectChange(event: Event) {
  const value = (event.target as HTMLSelectElement).value
  if (value) {
    emit('update:modelValue', value)
  }
}
</script>

<template>
  <div class="inline-flex flex-col items-start min-w-0" @click.stop>
    <!-- 单一方案或无多方案：静态胶囊展示 -->
    <template v-if="options.length <= 1">
      <span
        class="inline-flex items-center rounded-md border font-medium whitespace-nowrap"
        :class="[
          compact ? 'px-2 py-0.5 text-[11px] leading-4' : 'px-2.5 py-0.5 text-xs leading-5',
          pillToneClass,
        ]"
        :title="active?.note || undefined"
      >
        {{ active?.label ?? '常规低息' }}
      </span>
    </template>

    <!-- 多金融方案：下拉选择器 + 一行精简提示 -->
    <template v-else>
      <select
        :value="active?.id ?? modelValue"
        :disabled="disabled"
        aria-label="选择金融方案"
        class="rounded-lg border bg-canvas text-xs num font-medium transition-colors focus:outline-none focus:ring-2 cursor-pointer disabled:opacity-60 disabled:cursor-not-allowed"
        :class="[
          compact
            ? 'px-2 py-1 text-[11px] w-[216px] max-w-full'
            : 'px-2.5 py-1.5 text-xs max-w-full',
          selectToneClass,
        ]"
        @click.stop
        @change="onSelectChange"
      >
        <option
          v-for="opt in options"
          :key="opt.id"
          :value="opt.id"
          class="bg-surface text-ink"
        >
          {{ formatOptionLabel(opt) }}
        </option>
      </select>

      <span
        v-if="helperHint"
        class="mt-0.5 block leading-tight truncate num"
        :class="[
          compact ? 'text-[10px] max-w-[216px]' : 'text-[11px] max-w-[280px]',
          helperHint.tone === 'amber'
            ? 'text-amber'
            : helperHint.tone === 'pine'
              ? 'text-pine'
              : 'text-ink-muted',
        ]"
        :title="helperHint.text"
      >
        {{ helperHint.text }}
      </span>
    </template>
  </div>
</template>
