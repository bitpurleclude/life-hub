<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { useMutation, useQuery } from '@tanstack/vue-query'
import { Check, CheckCircle2, Sparkles } from 'lucide-vue-next'
import {
  confirmLedgerTransaction,
  fetchLedgerCategories,
  fetchLedgerPending,
  getErrorMessage,
  patchLedgerTransaction,
} from '@/api'
import { LEDGER_QUERY_KEYS, useLedgerMutations } from '@/composables/useLedgerMutations'
import PageFrame from '@/framework/components/PageFrame.vue'
import SurfaceCard from '@/components/ui/SurfaceCard.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import { formatCurrency } from '@/utils/format'

const { invalidateLedger } = useLedgerMutations()
const draftCategory = reactive<Record<number, string>>({})
const notice = ref<{ tone: 'pine' | 'rust'; text: string } | null>(null)

const { data: pendingData, isLoading, error, refetch } = useQuery({
  queryKey: LEDGER_QUERY_KEYS.pending,
  queryFn: fetchLedgerPending,
})

const { data: catData } = useQuery({
  queryKey: LEDGER_QUERY_KEYS.categories,
  queryFn: fetchLedgerCategories,
})

const categories = computed(() => catData.value?.items ?? [])

const confirmMutation = useMutation({
  mutationFn: async ({ txId, currentCategory, nextCategory }: { txId: number; currentCategory: string; nextCategory: string }) => {
    if (nextCategory && nextCategory !== currentCategory) {
      return patchLedgerTransaction(txId, { category: nextCategory, confirmed: true })
    }
    return confirmLedgerTransaction(txId)
  },
  onSuccess: () => {
    notice.value = { tone: 'pine', text: '已确认归类' }
    invalidateLedger()
  },
  onError: (err) => {
    notice.value = { tone: 'rust', text: getErrorMessage(err) }
  },
})

function selectedCatFor(txId: number, fallback: string): string {
  return draftCategory[txId] ?? fallback
}
</script>

<template>
  <PageFrame
    eyebrow="Ledger · Pending Review"
    title="待确认归类"
    :subtitle="`剩余 ${pendingData?.count ?? 0} 笔交易等待人工确认归类，确认后状态将持久化`"
    :loading="isLoading && !pendingData"
    :error="error"
    :notice="notice"
    @retry="refetch()"
    @dismiss-notice="notice = null"
  >
    <SurfaceCard v-if="!pendingData || pendingData.items.length === 0" class="py-12 text-center">
      <CheckCircle2 class="h-9 w-9 text-pine mx-auto mb-2.5" />
      <div class="text-base font-semibold text-ink">全部交易已确认归类</div>
      <p class="text-xs text-ink-muted mt-1">当前没有待人工复核的条目，可前往导入页重新勾稽或生成报表。</p>
    </SurfaceCard>

    <div v-else class="space-y-3">
      <SurfaceCard
        v-for="tx in pendingData.items"
        :key="tx.id"
        class="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4"
      >
        <div class="min-w-0 space-y-1.5">
          <div class="flex flex-wrap items-center gap-2">
            <span class="num text-xs text-ink-muted">#{{ tx.id }} · {{ tx.date }} {{ tx.time }}</span>
            <StatusBadge tone="slate">{{ tx.platformLabel }}</StatusBadge>
            <StatusBadge v-if="tx.classifyBy" tone="amber">
              <Sparkles class="h-3 w-3" />
              {{ tx.classifyBy }}
            </StatusBadge>
          </div>
          <div class="flex items-baseline gap-3">
            <span class="text-base font-semibold text-ink">{{ tx.counterparty || tx.summary }}</span>
            <span class="num text-base font-semibold" :class="tx.amountYuan > 0 ? 'text-pine' : 'text-rust'">
              {{ formatCurrency(tx.amountYuan, { showSign: true }) }}
            </span>
          </div>
          <p class="text-xs text-ink-secondary">
            {{ tx.item || tx.summary }}
            <span v-if="tx.payMethod" class="text-ink-muted"> · {{ tx.payMethod }}</span>
          </p>
        </div>

        <div class="flex flex-wrap items-center gap-2 shrink-0">
          <select
            :value="selectedCatFor(tx.id, tx.category || '')"
            class="rounded-lg border border-border bg-canvas px-3 py-2 text-xs font-medium text-ink focus:outline-none focus:border-pine cursor-pointer"
            @change="draftCategory[tx.id] = ($event.target as HTMLSelectElement).value"
          >
            <option v-for="cat in categories" :key="cat.name" :value="cat.name">
              {{ cat.name }}
            </option>
          </select>

          <button
            type="button"
            class="inline-flex items-center gap-1.5 rounded-lg bg-pine px-3.5 py-2 text-xs font-medium text-surface hover:bg-pine-hover transition-colors cursor-pointer disabled:opacity-50"
            :disabled="confirmMutation.isPending.value"
            @click="
              confirmMutation.mutate({
                txId: tx.id,
                currentCategory: tx.category || '',
                nextCategory: selectedCatFor(tx.id, tx.category || ''),
              })
            "
          >
            <Check class="h-3.5 w-3.5" />
            确认归类
          </button>
        </div>
      </SurfaceCard>
    </div>
  </PageFrame>
</template>
