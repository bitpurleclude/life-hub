<script setup lang="ts">
import type { Component } from 'vue'

export type WorkspaceTabBadgeTone = 'pine' | 'rust' | 'amber' | 'slate'

export interface WorkspaceSectionTab {
  key: string
  label: string
  icon?: Component
  badge?: number | string
  badgeTone?: WorkspaceTabBadgeTone
}

withDefaults(
  defineProps<{
    tabs: WorkspaceSectionTab[]
    modelValue: string
    ariaLabel?: string
    sticky?: boolean
  }>(),
  {
    ariaLabel: '工作台功能分区',
    sticky: false,
  },
)

defineEmits<{
  'update:modelValue': [value: string]
}>()

function hasBadge(badge: number | string | undefined): boolean {
  return badge !== undefined && badge !== null && badge !== ''
}
</script>

<template>
  <nav
    class="rounded-xl border border-border p-1.5 shadow-[var(--shadow-card)] overflow-x-auto no-scrollbar"
    :class="sticky ? 'sticky top-2 z-20 bg-surface/95 backdrop-blur-xs' : 'bg-surface'"
    :aria-label="ariaLabel"
  >
    <div class="flex items-center gap-1.5 min-w-max">
      <button
        v-for="tab in tabs"
        :key="tab.key"
        type="button"
        class="inline-flex items-center gap-2 rounded-lg px-3.5 py-2 text-xs font-medium whitespace-nowrap transition-colors cursor-pointer shrink-0"
        :class="
          modelValue === tab.key
            ? 'bg-pine text-surface shadow-2xs'
            : 'text-ink-secondary hover:text-ink hover:bg-surface-muted/70'
        "
        :aria-current="modelValue === tab.key ? 'true' : undefined"
        @click="$emit('update:modelValue', tab.key)"
      >
        <component :is="tab.icon" v-if="tab.icon" class="h-3.5 w-3.5 shrink-0" />
        <span>{{ tab.label }}</span>
        <span
          v-if="hasBadge(tab.badge)"
          class="num rounded-md px-1.5 py-0.5 text-[11px] leading-none"
          :class="
            modelValue === tab.key
              ? 'bg-surface/20 text-surface'
              : tab.badgeTone === 'rust'
                ? 'bg-rust-soft text-rust'
                : tab.badgeTone === 'amber'
                  ? 'bg-amber-soft text-amber'
                  : tab.badgeTone === 'pine'
                    ? 'bg-pine-soft text-pine'
                    : 'bg-surface-muted text-ink-muted'
          "
        >
          {{ tab.badge }}
        </span>
      </button>
    </div>
  </nav>
</template>
