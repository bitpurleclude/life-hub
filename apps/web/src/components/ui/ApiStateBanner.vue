<script setup lang="ts">
import { computed } from 'vue'
import { AlertCircle, Database } from 'lucide-vue-next'
import { getErrorMessage, getErrorRequestId, isLedgerNotConnectedError } from '@/api'
import SurfaceCard from './SurfaceCard.vue'

const props = defineProps<{
  error: unknown
}>()

defineEmits<{
  retry: []
}>()

const requestId = computed(() => getErrorRequestId(props.error))
</script>

<template>
  <SurfaceCard v-if="isLedgerNotConnectedError(error)" class="py-10 text-center">
    <Database class="h-8 w-8 text-indigo mx-auto mb-2.5" :stroke-width="1.75" />
    <div class="text-base font-semibold text-ink">真实账本尚未并入统一服务</div>
    <p class="text-xs text-ink-secondary mt-1.5 max-w-md mx-auto leading-relaxed">
      当前后端处于真实数据模式，但收支数据库尚未接入（<code class="num px-1 py-0.5 rounded bg-surface-muted">ledgerConnected: false</code>）。
      买车、房产与总控台均可正常使用；如需预览完整收支交互，可在演示模式下启动后端服务。
    </p>
  </SurfaceCard>

  <SurfaceCard v-else class="py-10 text-center">
    <AlertCircle class="h-8 w-8 text-rust mx-auto mb-2.5" :stroke-width="1.75" />
    <div class="text-base font-semibold text-ink">数据加载失败</div>
    <p class="text-xs text-ink-secondary mt-1.5 max-w-md mx-auto">
      {{ getErrorMessage(error, undefined, { includeRequestId: false }) }}
    </p>
    <p v-if="requestId" class="num text-[11px] text-ink-muted mt-1.5">
      请求编号：<code class="px-1.5 py-0.5 rounded bg-surface-muted text-ink-secondary">{{ requestId }}</code>
    </p>
    <button
      type="button"
      class="mt-4 rounded-lg border border-border bg-canvas px-3.5 py-1.5 text-xs font-medium text-ink hover:border-border-strong cursor-pointer"
      @click="$emit('retry')"
    >
      重新加载
    </button>
  </SurfaceCard>
</template>
