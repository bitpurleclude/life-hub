<script setup lang="ts">
defineProps<{
  label: string
  value: string
  hint?: string
  valueClass?: string
}>()
</script>

<template>
  <div class="min-w-0 rounded-xl border border-border bg-surface p-4 sm:p-5 shadow-[var(--shadow-card)] flex flex-col justify-between gap-2">
    <div class="flex items-center justify-between gap-2 min-w-0">
      <span class="text-xs font-medium text-ink-secondary truncate">{{ label }}</span>
      <slot name="badge" />
    </div>
    <div class="num text-2xl sm:text-[26px] font-semibold tracking-tight leading-tight text-ink truncate" :class="valueClass">
      {{ value }}
    </div>
    <div v-if="hint || $slots.footer" class="text-xs text-ink-muted flex items-center justify-between gap-2 min-w-0">
      <span v-if="hint" class="truncate">{{ hint }}</span>
      <slot name="footer" />
    </div>
  </div>
</template>
