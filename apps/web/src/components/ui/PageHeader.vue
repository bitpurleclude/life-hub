<script setup lang="ts">
defineProps<{
  title: string
  subtitle?: string
  eyebrow?: string
}>()
</script>

<template>
  <header class="mb-5 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
    <div class="min-w-0">
      <p v-if="eyebrow" class="text-[11px] font-medium uppercase tracking-wider text-ink-muted mb-1">
        {{ eyebrow }}
      </p>
      <h1 class="font-editorial text-[22px] sm:text-2xl font-semibold tracking-tight text-ink leading-snug">
        {{ title }}
      </h1>
      <p v-if="subtitle" class="mt-1 text-sm text-ink-secondary">
        {{ subtitle }}
      </p>
    </div>
    <div v-if="$slots.actions" class="flex flex-wrap items-center gap-2 shrink-0">
      <slot name="actions" />
    </div>
  </header>
</template>
