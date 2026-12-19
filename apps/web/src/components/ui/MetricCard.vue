<script setup lang="ts">
withDefaults(
  defineProps<{
    label: string
    value?: string
    hint?: string
    valueClass?: string
    hintClass?: string
    hintWrap?: boolean
  }>(),
  {
    value: '',
    hint: undefined,
    valueClass: '',
    hintClass: '',
    hintWrap: false,
  },
)
</script>

<template>
  <div class="min-w-0 rounded-xl border border-border bg-surface p-4 sm:p-5 shadow-[var(--shadow-card)] flex flex-col justify-between gap-2">
    <div class="flex items-center justify-between gap-2 min-w-0">
      <span class="text-xs font-medium text-ink-secondary truncate">{{ label }}</span>
      <slot name="badge" />
    </div>
    <div class="num text-2xl sm:text-[26px] font-semibold tracking-tight leading-tight text-ink truncate" :class="valueClass">
      <slot name="value">{{ value }}</slot>
    </div>
    <div
      v-if="hint || $slots.hint || $slots.footer"
      class="text-xs text-ink-muted flex items-center justify-between gap-2 min-w-0"
    >
      <slot name="hint">
        <span
          v-if="hint"
          :class="[hintWrap ? 'leading-snug break-words' : 'truncate', hintClass]"
          :title="hintWrap ? undefined : hint"
        >
          {{ hint }}
        </span>
      </slot>
      <slot name="footer" />
    </div>
  </div>
</template>
