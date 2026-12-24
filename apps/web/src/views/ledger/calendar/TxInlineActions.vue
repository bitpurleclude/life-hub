<script setup lang="ts">
import { computed } from 'vue'
import { Check, Link2 } from 'lucide-vue-next'
import GroupedSelect from '@/framework/components/GroupedSelect.vue'
import type { CategoryOut, TransactionOut } from '@/types'
import { buildLedgerCategoryGroups } from '@/utils/ledgerCategoryGroups'

const props = withDefaults(
  defineProps<{
    tx: TransactionOut
    categories: CategoryOut[]
    demoMode: boolean
    compact?: boolean
  }>(),
  {
    compact: false,
  },
)

const emit = defineEmits<{
  (e: 'change-category', txId: number, category: string): void
  (e: 'confirm', txId: number): void
  (e: 'open-detail', txId: number): void
}>()

const categoryGroups = computed(() => buildLedgerCategoryGroups(props.categories))
</script>

<template>
  <template v-if="!demoMode && tx.id > 0">
    <div v-if="!compact" class="flex flex-wrap items-center justify-between gap-2">
      <GroupedSelect
        :model-value="tx.category || ''"
        :groups="categoryGroups"
        layout="dual"
        size="xs"
        recent-key="ledger-category"
        aria-label="修改交易分类"
        placeholder="未分类"
        :title="`修改分类 · ${tx.counterparty || tx.summary}`"
        trigger-class="max-w-[168px]"
        @update:model-value="emit('change-category', tx.id, String($event ?? ''))"
      />

      <div class="inline-flex items-center gap-1.5">
        <button
          v-if="tx.status === 'pending'"
          type="button"
          class="inline-flex items-center gap-1 rounded-md bg-pine px-2 py-1 text-[11px] font-medium text-surface hover:bg-pine-hover cursor-pointer"
          @click="emit('confirm', tx.id)"
        >
          <Check class="h-3 w-3" />
          确认
        </button>
        <button
          type="button"
          class="inline-flex items-center gap-1 rounded-md border border-border bg-canvas px-2 py-1 text-[11px] text-ink-secondary hover:text-ink cursor-pointer"
          @click="emit('open-detail', tx.id)"
        >
          <Link2 class="h-3 w-3" />
          详情与关系
        </button>
      </div>
    </div>

    <template v-else>
      <GroupedSelect
        :model-value="tx.category || ''"
        :groups="categoryGroups"
        layout="dual"
        size="xs"
        recent-key="ledger-category"
        aria-label="修改交易分类"
        placeholder="未分类"
        :title="`修改分类 · ${tx.counterparty || tx.summary}`"
        trigger-class="max-w-[136px]"
        @update:model-value="emit('change-category', tx.id, String($event ?? ''))"
      />

      <button
        v-if="tx.status === 'pending'"
        type="button"
        class="inline-flex items-center gap-0.5 rounded-md bg-pine px-2 py-0.5 text-[11px] font-medium text-surface hover:bg-pine-hover cursor-pointer"
        @click="emit('confirm', tx.id)"
      >
        <Check class="h-3 w-3" />
        确认
      </button>

      <button
        type="button"
        class="inline-flex items-center gap-0.5 rounded-md border border-border bg-canvas px-2 py-0.5 text-[11px] text-ink-secondary hover:text-ink cursor-pointer"
        @click="emit('open-detail', tx.id)"
      >
        <Link2 class="h-3 w-3" />
        详情
      </button>
    </template>
  </template>
  <div v-else-if="!compact" class="text-[11px] text-ink-muted">
    类目：{{ tx.category || '未分类' }}
  </div>
</template>
