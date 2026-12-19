<script setup lang="ts">
import { onBeforeUnmount, watch } from 'vue'
import { X } from 'lucide-vue-next'
import { useBodyScrollLock } from '@/composables/useBodyScrollLock'

const props = withDefaults(
  defineProps<{
    open: boolean
    title: string
    subtitle?: string
    maxWidthClass?: string
    closeOnBackdrop?: boolean
    closeOnEsc?: boolean
    zIndexClass?: string
  }>(),
  {
    subtitle: '',
    maxWidthClass: 'max-w-[540px]',
    closeOnBackdrop: true,
    closeOnEsc: true,
    zIndexClass: 'z-50',
  },
)

const emit = defineEmits<{
  close: []
}>()

useBodyScrollLock(() => props.open)

function onKeydown(e: KeyboardEvent) {
  if (e.key === 'Escape' && props.open && props.closeOnEsc) {
    e.preventDefault()
    emit('close')
  }
}

watch(
  () => props.open,
  (isOpen) => {
    if (typeof window === 'undefined') return
    if (isOpen) {
      window.addEventListener('keydown', onKeydown)
    } else {
      window.removeEventListener('keydown', onKeydown)
    }
  },
  { immediate: true },
)

onBeforeUnmount(() => {
  if (typeof window !== 'undefined') {
    window.removeEventListener('keydown', onKeydown)
  }
})
</script>

<template>
  <Teleport to="body">
    <div
      v-if="open"
      class="fixed inset-0 flex items-center justify-center p-4"
      :class="zIndexClass"
      role="dialog"
      aria-modal="true"
      :aria-label="title"
    >
      <div
        class="fixed inset-0 bg-ink/35 backdrop-blur-[1px] transition-opacity"
        @click="closeOnBackdrop && emit('close')"
      />

      <div
        class="relative z-10 w-full rounded-xl border border-border bg-surface shadow-[var(--shadow-popover)] flex flex-col max-h-[90dvh] overflow-hidden"
        :class="maxWidthClass"
      >
        <div class="px-5 py-4 border-b border-border flex items-start justify-between gap-3 shrink-0">
          <div class="min-w-0">
            <h2 class="text-base font-semibold text-ink leading-snug">{{ title }}</h2>
            <p v-if="subtitle" class="text-xs text-ink-muted mt-0.5">{{ subtitle }}</p>
          </div>
          <button
            type="button"
            class="h-8 w-8 rounded-lg flex items-center justify-center text-ink-secondary hover:bg-surface-muted cursor-pointer shrink-0"
            aria-label="关闭弹窗"
            @click="emit('close')"
          >
            <X class="h-4.5 w-4.5" />
          </button>
        </div>

        <div class="flex-1 overflow-y-auto px-5 py-4">
          <slot />
        </div>

        <div
          v-if="$slots.footer"
          class="px-5 py-3.5 border-t border-border bg-canvas/55 flex items-center justify-end gap-2 shrink-0"
        >
          <slot name="footer" />
        </div>
      </div>
    </div>
  </Teleport>
</template>
