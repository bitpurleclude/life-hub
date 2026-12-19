<script setup lang="ts">
import MetricCard from '@/components/ui/MetricCard.vue'
import StatusBadge, { type BadgeTone } from '@/components/ui/StatusBadge.vue'

export interface KpiItem {
  key: string
  label: string
  value: string
  hint?: string
  valueClass?: string
  badge?: {
    text: string
    tone?: BadgeTone
  }
}

withDefaults(
  defineProps<{
    items: KpiItem[]
    cols?: 2 | 3 | 4
  }>(),
  {
    cols: 4,
  },
)

const gridClass = {
  2: 'grid-cols-1 sm:grid-cols-2',
  3: 'grid-cols-1 sm:grid-cols-3',
  4: 'grid-cols-2 lg:grid-cols-4',
}
</script>

<template>
  <div class="grid gap-3 sm:gap-4 min-w-0" :class="gridClass[cols]">
    <MetricCard
      v-for="item in items"
      :key="item.key"
      :label="item.label"
      :value="item.value"
      :hint="item.hint"
      :value-class="item.valueClass"
    >
      <template v-if="item.badge" #badge>
        <StatusBadge :tone="item.badge.tone ?? 'slate'">{{ item.badge.text }}</StatusBadge>
      </template>
    </MetricCard>
  </div>
</template>
