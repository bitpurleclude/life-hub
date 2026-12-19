<script setup lang="ts">
import { AlertTriangle } from 'lucide-vue-next'
import ModalDialog from './ModalDialog.vue'
import { useConfirm } from '@/composables/useConfirm'

const { state, settle } = useConfirm()
</script>

<template>
  <ModalDialog
    :open="state !== null"
    :title="state?.title ?? '确认操作'"
    max-width-class="max-w-[420px]"
    z-index-class="z-[60]"
    @close="settle(false)"
  >
    <div v-if="state" class="flex items-start gap-3 text-sm text-ink-secondary leading-relaxed">
      <span
        class="h-8 w-8 rounded-lg flex items-center justify-center shrink-0 mt-0.5"
        :class="
          state.tone === 'rust'
            ? 'bg-rust-soft text-rust'
            : state.tone === 'amber'
              ? 'bg-amber-soft text-amber'
              : 'bg-pine-soft text-pine'
        "
      >
        <AlertTriangle class="h-4 w-4" />
      </span>
      <p class="min-w-0 break-words">{{ state.message }}</p>
    </div>

    <template #footer>
      <button
        type="button"
        class="rounded-lg border border-border bg-surface px-3.5 py-1.5 text-xs font-medium text-ink-secondary hover:text-ink hover:border-border-strong transition-colors cursor-pointer"
        @click="settle(false)"
      >
        {{ state?.cancelText || '取消' }}
      </button>
      <button
        type="button"
        class="rounded-lg px-4 py-1.5 text-xs font-medium text-surface transition-colors cursor-pointer"
        :class="
          state?.tone === 'rust'
            ? 'bg-rust hover:opacity-90'
            : state?.tone === 'amber'
              ? 'bg-amber hover:opacity-90'
              : 'bg-pine hover:bg-pine-hover'
        "
        @click="settle(true)"
      >
        {{ state?.confirmText || '确认' }}
      </button>
    </template>
  </ModalDialog>
</template>
