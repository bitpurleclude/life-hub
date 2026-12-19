<script setup lang="ts">
import { X } from 'lucide-vue-next'

defineProps<{
  open: boolean
  title: string
  subtitle?: string
}>()

defineEmits<{
  close: []
}>()
</script>

<template>
  <Teleport to="body">
    <div v-if="open" class="fixed inset-0 z-50 flex justify-end">
      <div class="fixed inset-0 bg-ink/35 backdrop-blur-[1px]" @click="$emit('close')" />
      <aside
        class="relative z-10 w-full max-w-[540px] h-full bg-surface border-l border-border shadow-[var(--shadow-popover)] flex flex-col"
      >
        <div class="px-5 py-4 border-b border-border flex items-start justify-between gap-3 shrink-0">
          <div class="min-w-0">
            <h2 class="text-base font-semibold text-ink leading-snug">{{ title }}</h2>
            <p v-if="subtitle" class="text-xs text-ink-muted mt-0.5">{{ subtitle }}</p>
          </div>
          <button
            type="button"
            class="h-8 w-8 rounded-lg flex items-center justify-center text-ink-secondary hover:bg-surface-muted cursor-pointer shrink-0"
            aria-label="关闭抽屉"
            @click="$emit('close')"
          >
            <X class="h-4.5 w-4.5" />
          </button>
        </div>
        <div class="flex-1 overflow-y-auto p-5 space-y-4">
          <slot />
        </div>
      </aside>
    </div>
  </Teleport>
</template>
