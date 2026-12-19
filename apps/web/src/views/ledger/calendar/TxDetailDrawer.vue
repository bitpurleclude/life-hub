<script setup lang="ts">
import type { TransactionOut } from '@/types'
import DetailDrawer from '@/framework/components/DetailDrawer.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import { formatCurrency } from '@/utils/format'

defineProps<{
  open: boolean
  tx: TransactionOut | undefined
  loading: boolean
}>()

const emit = defineEmits<{
  (e: 'close'): void
}>()
</script>

<template>
  <DetailDrawer
    :open="open"
    :title="tx ? `${tx.counterparty || tx.summary}` : '交易详情'"
    :subtitle="tx ? `#${tx.id} · ${tx.txTime}` : ''"
    @close="emit('close')"
  >
    <div v-if="loading || !tx" class="py-10 text-center text-xs text-ink-muted">正在加载…</div>
    <template v-else>
      <dl class="space-y-2 text-xs">
        <div class="flex justify-between gap-2">
          <dt class="text-ink-muted">金额</dt>
          <dd class="num font-semibold text-ink">{{ formatCurrency(tx.amountYuan, { showSign: true }) }}</dd>
        </div>
        <div class="flex justify-between gap-2">
          <dt class="text-ink-muted">平台 / 支付方式</dt>
          <dd class="text-ink">{{ tx.platformLabel }} / {{ tx.payMethod || '—' }}</dd>
        </div>
        <div class="flex justify-between gap-2">
          <dt class="text-ink-muted">类目 / 依据</dt>
          <dd class="text-ink text-right">{{ tx.category || '未分类' }}（{{ tx.classifyBy || '—' }}）</dd>
        </div>
        <div class="flex justify-between gap-2">
          <dt class="text-ink-muted">说明</dt>
          <dd class="text-ink-secondary text-right break-words max-w-[300px]">{{ tx.item || tx.summary }}</dd>
        </div>
      </dl>

      <div class="pt-3 border-t border-border">
        <div class="text-xs font-semibold text-ink mb-2">关联关系（{{ tx.links?.length ?? 0 }}）</div>
        <div v-if="!tx.links || tx.links.length === 0" class="rounded-lg bg-canvas p-3 text-xs text-ink-muted">
          暂无关联还款、退款对或分期关系。
        </div>
        <ul v-else class="space-y-2">
          <li
            v-for="(rel, idx) in tx.links"
            :key="`${rel.otherId}-${idx}`"
            class="rounded-lg border border-border bg-canvas p-3 text-xs space-y-1"
          >
            <div class="flex justify-between items-center">
              <StatusBadge tone="indigo">{{ rel.kindLabel }}</StatusBadge>
              <span class="num font-semibold">{{ formatCurrency(rel.otherAmountYuan, { showSign: true }) }}</span>
            </div>
            <div class="font-medium text-ink">{{ rel.otherCounterparty || rel.otherItem }}</div>
            <div class="num text-ink-muted">#{{ rel.otherId }} · {{ rel.otherTxTime }}</div>
          </li>
        </ul>
      </div>
    </template>
  </DetailDrawer>
</template>
