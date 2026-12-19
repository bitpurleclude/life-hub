<script setup lang="ts">
import { ref, watch } from 'vue'
import DetailDrawer from '@/framework/components/DetailDrawer.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import type { TransactionOut } from '@/types'
import { formatCurrency } from '@/utils/format'

const props = withDefaults(
  defineProps<{
    open: boolean
    tx: TransactionOut | undefined
    loading: boolean
    editableNote?: boolean
    savingNote?: boolean
  }>(),
  {
    editableNote: true,
    savingNote: false,
  },
)

const emit = defineEmits<{
  close: []
  saveNote: [txId: number, note: string]
}>()

const noteDraft = ref('')

watch(
  () => props.tx,
  (val) => {
    noteDraft.value = val?.note || ''
  },
  { immediate: true },
)

function submitNote() {
  if (!props.tx) return
  emit('saveNote', props.tx.id, noteDraft.value)
}
</script>

<template>
  <DetailDrawer
    :open="open"
    :title="tx ? (tx.counterparty || tx.summary) : '交易详情'"
    :subtitle="tx ? `#${tx.id} · ${tx.txTime}` : ''"
    @close="emit('close')"
  >
    <div v-if="loading || !tx" class="py-10 text-center text-xs text-ink-muted">
      正在拉取交易关系网…
    </div>

    <template v-else>
      <dl class="space-y-2.5 text-xs">
        <div class="flex justify-between gap-2">
          <dt class="text-ink-muted">金额</dt>
          <dd class="num font-semibold text-ink">
            {{ formatCurrency(tx.amountYuan, { showSign: true }) }}
          </dd>
        </div>
        <div class="flex justify-between gap-2">
          <dt class="text-ink-muted">平台 / 支付方式</dt>
          <dd class="text-ink">{{ tx.platformLabel }} / {{ tx.payMethod || '—' }}</dd>
        </div>
        <div class="flex justify-between gap-2">
          <dt class="text-ink-muted">类目 / 依据</dt>
          <dd class="text-ink-secondary text-right">
            {{ tx.category || '未分类' }}（{{ tx.classifyBy || '—' }}）
          </dd>
        </div>
        <div class="flex justify-between gap-2">
          <dt class="text-ink-muted">商品说明</dt>
          <dd class="text-ink-secondary text-right break-words max-w-[320px]">
            {{ tx.item || tx.summary }}
          </dd>
        </div>
        <div v-if="tx.duplicateOf" class="flex justify-between gap-2">
          <dt class="text-ink-muted">重复指向</dt>
          <dd class="num text-rust">#{{ tx.duplicateOf }}</dd>
        </div>
      </dl>

      <div v-if="editableNote" class="pt-3 border-t border-border space-y-2">
        <label class="block text-xs font-semibold text-ink">人工备注</label>
        <div class="flex gap-2">
          <input
            v-model="noteDraft"
            type="text"
            placeholder="补充说明（重算不丢失）"
            class="flex-1 rounded-lg border border-border bg-canvas px-2.5 py-1.5 text-xs text-ink focus:outline-none focus:border-pine"
            @keydown.enter.prevent="submitNote"
          />
          <button
            type="button"
            :disabled="savingNote"
            class="rounded-lg bg-pine px-3 py-1.5 text-xs font-medium text-surface hover:bg-pine-hover disabled:opacity-50 cursor-pointer"
            @click="submitNote"
          >
            保存备注
          </button>
        </div>
      </div>

      <div class="pt-3 border-t border-border">
        <div class="text-xs font-semibold text-ink mb-2.5">
          关联关系（还款 / 退款对 / 分期 · {{ tx.links?.length ?? 0 }}）
        </div>
        <div
          v-if="!tx.links || tx.links.length === 0"
          class="rounded-lg bg-canvas p-3 text-xs text-ink-muted"
        >
          该笔交易暂无关联的还款、退款对或分期记录。
        </div>
        <ul v-else class="space-y-2.5">
          <li
            v-for="(rel, idx) in tx.links"
            :key="`${rel.otherId}-${idx}`"
            class="rounded-lg border border-border bg-canvas p-3 space-y-1 text-xs"
          >
            <div class="flex items-center justify-between gap-2">
              <StatusBadge tone="indigo">{{ rel.kindLabel }}</StatusBadge>
              <span class="num font-semibold text-ink">
                {{ formatCurrency(rel.otherAmountYuan, { showSign: true }) }}
              </span>
            </div>
            <div class="font-medium text-ink">{{ rel.otherCounterparty || rel.otherItem }}</div>
            <div class="num text-ink-muted">#{{ rel.otherId }} · {{ rel.otherTxTime }}</div>
            <div v-if="rel.note" class="text-ink-secondary">{{ rel.note }}</div>
          </li>
        </ul>
      </div>
    </template>
  </DetailDrawer>
</template>
