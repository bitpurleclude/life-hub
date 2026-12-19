<script setup lang="ts">
import { computed, ref } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { ChevronDown, ChevronUp, Link2 } from 'lucide-vue-next'
import { fetchLedgerTransactionDetail, fetchLedgerTransfers } from '@/api'
import { LEDGER_QUERY_KEYS } from '@/composables/useLedgerMutations'
import PageFrame from '@/framework/components/PageFrame.vue'
import SurfaceCard from '@/components/ui/SurfaceCard.vue'
import MetricCard from '@/components/ui/MetricCard.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import { formatCurrency } from '@/utils/format'

const expandedId = ref<number | null>(null)

const { data, isLoading, error, refetch } = useQuery({
  queryKey: LEDGER_QUERY_KEYS.transfers,
  queryFn: fetchLedgerTransfers,
})

const { data: expandedDetail, isLoading: detailLoading } = useQuery({
  queryKey: computed(() => LEDGER_QUERY_KEYS.txDetail(expandedId.value)),
  queryFn: () => fetchLedgerTransactionDetail(expandedId.value!),
  enabled: computed(() => expandedId.value !== null),
})
</script>

<template>
  <PageFrame
    eyebrow="Ledger · Transfers & Repayments"
    title="划转与还款"
    subtitle="账户间内部资金流转与信用卡/花呗还款记录（不计收支），点击可查看该笔的关联明细"
    :loading="isLoading && !data"
    :error="error"
    @retry="refetch()"
  >
    <template v-if="data">
      <div class="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <MetricCard label="划转与还款总笔数" :value="`${data.count} 笔`" />
        <MetricCard label="资金转出合计" :value="formatCurrency(data.outYuan)" value-class="text-indigo" />
        <MetricCard label="资金转入合计" :value="formatCurrency(data.inYuan)" value-class="text-pine" />
      </div>

      <div class="space-y-3">
        <SurfaceCard v-for="tr in data.items" :key="tr.id" :padded="false">
          <button
            type="button"
            class="w-full p-4 sm:p-5 text-left flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 hover:bg-surface-hover/70 transition-colors cursor-pointer"
            @click="expandedId = expandedId === tr.id ? null : tr.id"
          >
            <div class="space-y-1.5 min-w-0">
              <div class="flex flex-wrap items-center gap-2">
                <StatusBadge :tone="tr.amountYuan < 0 ? 'indigo' : 'pine'">
                  {{ tr.amountYuan < 0 ? '转出 / 还款' : '转入 / 入账' }}
                </StatusBadge>
                <span class="num text-xs text-ink-muted">#{{ tr.id }} · {{ tr.date }} {{ tr.time }} · {{ tr.platformLabel }}</span>
                <span class="inline-flex items-center gap-1 text-xs text-indigo">
                  <Link2 class="h-3 w-3" />
                  查看关联
                </span>
              </div>

              <div class="text-sm font-semibold text-ink">
                {{ tr.counterparty || tr.summary }}
                <span class="font-normal text-ink-secondary ml-1.5">{{ tr.item || tr.summary }}</span>
              </div>

              <p class="text-xs text-ink-muted">
                支付方式：{{ tr.payMethod || '—' }} · {{ tr.classifyBy || tr.category || '划转还款' }}
              </p>
            </div>

            <div class="flex items-center justify-between sm:justify-end gap-3 shrink-0">
              <span
                class="num text-lg font-semibold"
                :class="tr.amountYuan > 0 ? 'text-pine' : 'text-ink'"
              >
                {{ formatCurrency(tr.amountYuan, { showSign: true }) }}
              </span>
              <component
                :is="expandedId === tr.id ? ChevronUp : ChevronDown"
                class="h-4 w-4 text-ink-muted"
              />
            </div>
          </button>

          <div v-if="expandedId === tr.id" class="px-4 sm:px-5 pb-4 pt-3 border-t border-border bg-canvas/55">
            <div class="text-xs font-medium text-ink-secondary mb-2">关联交易关系链</div>
            <div v-if="detailLoading" class="text-xs text-ink-muted py-2">正在查询关联关系…</div>
            <div
              v-else-if="!expandedDetail?.links || expandedDetail.links.length === 0"
              class="text-xs text-ink-muted py-2"
            >
              该笔记录暂无显式关联的子交易或还款配对。
            </div>
            <ul v-else class="divide-y divide-border/80">
              <li
                v-for="(item, idx) in expandedDetail.links"
                :key="`${item.otherId}-${idx}`"
                class="py-2 flex items-center justify-between gap-3 text-xs"
              >
                <div class="min-w-0">
                  <StatusBadge tone="indigo" class="mr-2">{{ item.kindLabel }}</StatusBadge>
                  <span class="font-medium text-ink">{{ item.otherCounterparty || item.otherItem }}</span>
                  <span class="num text-ink-muted ml-2">#{{ item.otherId }} · {{ item.otherTxTime }}</span>
                  <span v-if="item.note" class="text-ink-secondary ml-2">({{ item.note }})</span>
                </div>
                <span class="num font-semibold text-ink shrink-0">
                  {{ formatCurrency(item.otherAmountYuan, { showSign: true }) }}
                </span>
              </li>
            </ul>
          </div>
        </SurfaceCard>
      </div>
    </template>
  </PageFrame>
</template>
