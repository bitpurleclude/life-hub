<script setup lang="ts">
import { ref } from 'vue'
import { X } from 'lucide-vue-next'
import { useOverlayStack } from '@/framework/composables/useOverlayStack'

const props = withDefaults(
  defineProps<{
    open: boolean
    title?: string
    subtitle?: string
    maxWidthClass?: string
    closeOnBackdrop?: boolean
    closeOnEsc?: boolean
    zIndexClass?: string
    bodyClass?: string
    scrollable?: boolean
  }>(),
  {
    title: '',
    subtitle: '',
    maxWidthClass: 'max-w-[540px]',
    closeOnBackdrop: true,
    closeOnEsc: true,
    zIndexClass: 'z-50',
    bodyClass: 'p-5 space-y-4',
    scrollable: true,
  },
)

const emit = defineEmits<{
  close: []
}>()

const panelRef = ref<HTMLElement | null>(null)

useOverlayStack({
  open: () => props.open,
  onClose: () => emit('close'),
  containerRef: panelRef,
  closeOnEsc: () => props.closeOnEsc,
})
</script>

<template>
  <Teleport to="body">
    <div
      v-if="open"
      class="fixed inset-0 flex justify-end"
      :class="zIndexClass"
      role="dialog"
      aria-modal="true"
      :aria-label="title || '详情抽屉'"
    >
      <div
        class="fixed inset-0 bg-ink/35 backdrop-blur-[1px]"
        @click="closeOnBackdrop && emit('close')"
      />
      <aside
        ref="panelRef"
        tabindex="-1"
        class="relative z-10 w-full h-full bg-surface border-l border-border shadow-[var(--shadow-popover)] flex flex-col outline-none"
        :class="maxWidthClass"
      >
        <slot v-if="$slots.header" name="header" />
        <div
          v-else
          class="px-5 py-4 border-b border-border flex items-start justify-between gap-3 shrink-0"
        >
          <div class="min-w-0">
            <h2 class="text-base font-semibold text-ink leading-snug">{{ title }}</h2>
            <p v-if="subtitle" class="text-xs text-ink-muted mt-0.5">{{ subtitle }}</p>
          </div>
          <button
            type="button"
            class="h-8 w-8 rounded-lg flex items-center justify-center text-ink-secondary hover:bg-surface-muted cursor-pointer shrink-0"
            aria-label="关闭抽屉"
            @click="emit('close')"
          >
            <X class="h-4.5 w-4.5" />
          </button>
        </div>

        <div
          class="flex-1 min-h-0"
          :class="[scrollable ? 'overflow-y-auto' : 'overflow-hidden flex flex-col', bodyClass]"
        >
          <slot />
        </div>

        <div v-if="$slots.footer" class="shrink-0">
          <slot name="footer" />
        </div>
      </aside>
    </div>
  </Teleport>
</template>
