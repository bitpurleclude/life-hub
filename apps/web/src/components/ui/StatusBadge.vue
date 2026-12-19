<script setup lang="ts">
export type BadgeTone = 'pine' | 'rust' | 'amber' | 'indigo' | 'slate'

defineProps<{
  tone?: BadgeTone
  dot?: boolean
}>()

const toneClass: Record<BadgeTone, string> = {
  pine: 'bg-pine-soft text-pine',
  rust: 'bg-rust-soft text-rust',
  amber: 'bg-amber-soft text-amber',
  indigo: 'bg-indigo-soft text-indigo',
  slate: 'bg-slate-soft text-slate',
}

const dotClass: Record<BadgeTone, string> = {
  pine: 'bg-pine',
  rust: 'bg-rust',
  amber: 'bg-amber',
  indigo: 'bg-indigo',
  slate: 'bg-slate',
}
</script>

<template>
  <span
    class="inline-flex items-center gap-1.5 rounded-md px-2 py-0.5 text-xs font-medium leading-4 whitespace-nowrap"
    :class="toneClass[tone ?? 'slate']"
  >
    <span v-if="dot" class="h-1.5 w-1.5 rounded-full" :class="dotClass[tone ?? 'slate']" />
    <slot />
  </span>
</template>
