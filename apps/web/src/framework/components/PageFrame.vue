<script setup lang="ts">
import PageHeader from '@/components/ui/PageHeader.vue'
import ApiStateBanner from '@/components/ui/ApiStateBanner.vue'

withDefaults(
  defineProps<{
    eyebrow?: string
    title: string
    subtitle?: string
    loading?: boolean
    error?: unknown
    notice?: { tone: 'pine' | 'rust' | 'amber'; text: string } | null
    skeletonRows?: number
  }>(),
  {
    loading: false,
    notice: null,
    skeletonRows: 3,
  },
)

defineEmits<{
  retry: []
  dismissNotice: []
}>()
</script>

<template>
  <div class="min-w-0">
    <PageHeader :eyebrow="eyebrow" :title="title" :subtitle="subtitle">
      <template v-if="$slots.actions" #actions>
        <slot name="actions" />
      </template>
    </PageHeader>

    <div
      v-if="notice"
      class="mb-4 rounded-xl border px-4 py-2.5 text-xs font-medium flex items-center justify-between gap-2"
      :class="
        notice.tone === 'pine'
          ? 'border-pine/30 bg-pine-soft text-pine'
          : notice.tone === 'amber'
            ? 'border-amber/30 bg-amber-soft text-amber'
            : 'border-rust/30 bg-rust-soft text-rust'
      "
    >
      <span class="min-w-0 break-words">{{ notice.text }}</span>
      <button type="button" class="shrink-0 hover:underline cursor-pointer" @click="$emit('dismissNotice')">
        关闭
      </button>
    </div>

    <ApiStateBanner v-if="error" :error="error" @retry="$emit('retry')" />

    <div v-else-if="loading" class="space-y-4">
      <div class="grid grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4">
        <div v-for="i in 4" :key="i" class="h-26 rounded-xl bg-surface-muted animate-pulse" />
      </div>
      <div
        v-for="r in Math.max(1, skeletonRows - 1)"
        :key="r"
        class="h-56 rounded-xl bg-surface-muted animate-pulse"
      />
    </div>

    <div v-else class="space-y-5 sm:space-y-6 min-w-0">
      <slot />
    </div>
  </div>
</template>
