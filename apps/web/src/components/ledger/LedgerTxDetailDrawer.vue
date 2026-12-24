<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useMutation, useQuery } from '@tanstack/vue-query'
import { ArrowUpRight, CheckSquare, Search, Sparkles, Unlink2, Users } from 'lucide-vue-next'
import DetailDrawer from '@/framework/components/DetailDrawer.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import {
  addLedgerAaOffsets,
  addLedgerTripItems,
  fetchLedgerAaCandidates,
  fetchLedgerTrips,
  getErrorMessage,
  removeLedgerAaOffset,
  removeLedgerTripItem,
} from '@/api'
import { LEDGER_QUERY_KEYS, useLedgerMutations } from '@/composables/useLedgerMutations'
import type { AaCandidateOut, TransactionOut } from '@/types'
import { formatCurrency } from '@/utils/format'

const props = withDefaults(
  defineProps<{
    open: boolean
    tx: TransactionOut | undefined
    loading: boolean
    editableNote?: boolean
    savingNote?: boolean
    editableAa?: boolean
  }>(),
  {
    editableNote: true,
    savingNote: false,
    editableAa: true,
  },
)

const emit = defineEmits<{
  close: []
  saveNote: [txId: number, note: string]
  selectTx: [txId: number]
  aaChanged: [message: string]
}>()

const { invalidateLedger } = useLedgerMutations()

const noteDraft = ref('')
const aaWindowDays = ref<number>(7)
const aaSearch = ref('')
const aaNote = ref('')
const selectedChildIds = ref<number[]>([])
const aaFeedback = ref<{ kind: 'success' | 'error'; text: string } | null>(null)

watch(
  () => props.tx?.id,
  () => {
    selectedChildIds.value = []
    aaNote.value = ''
    aaSearch.value = ''
    aaWindowDays.value = 7
    aaFeedback.value = null
  },
)

watch(
  () => props.tx,
  (val) => {
    noteDraft.value = val?.note || ''
  },
  { immediate: true },
)

const canManageAa = computed(
  () =>
    props.editableAa &&
    props.open &&
    Boolean(props.tx) &&
    props.tx!.direction === 'expense' &&
    props.tx!.status !== 'duplicate' &&
    props.tx!.amountYuan < 0,
)

const {
  data: aaCandData,
  isLoading: aaCandLoading,
  isFetching: aaCandFetching,
} = useQuery({
  queryKey: computed(() =>
    LEDGER_QUERY_KEYS.aaCandidates(props.tx?.id ?? null, aaWindowDays.value, aaSearch.value.trim()),
  ),
  queryFn: () =>
    fetchLedgerAaCandidates(props.tx!.id, {
      windowDays: aaWindowDays.value,
      q: aaSearch.value.trim() || undefined,
    }),
  enabled: canManageAa,
})

const selectableCandidates = computed<AaCandidateOut[]>(() =>
  (aaCandData.value?.items ?? []).filter((item) => !item.alreadyLinked),
)

const recommendedCandidates = computed<AaCandidateOut[]>(() =>
  selectableCandidates.value.filter((item) => item.recommended && !item.linkedToOtherId),
)

const recommendedSum = computed(() =>
  recommendedCandidates.value.reduce((acc, item) => acc + item.tx.amountYuan, 0),
)

const selectedMap = computed(() => new Set(selectedChildIds.value))

const selectedExtraYuan = computed(() => {
  const byId = new Map<number, number>()
  for (const item of aaCandData.value?.items ?? []) {
    byId.set(item.tx.id, item.tx.amountYuan)
  }
  return selectedChildIds.value.reduce((acc, cid) => acc + (byId.get(cid) ?? 0), 0)
})

const previewNetExpense = computed(() => {
  if (!props.tx) return 0
  const gross = Math.abs(props.tx.amountYuan)
  const existingOffset = props.tx.aaOffsetYuan ?? 0
  return Math.max(0, Math.round((gross - existingOffset - selectedExtraYuan.value) * 100) / 100)
})

const aaLinks = computed(() =>
  (props.tx?.links ?? []).filter((rel) => rel.kind === 'aa_offset'),
)

const otherLinks = computed(() =>
  (props.tx?.links ?? []).filter((rel) => rel.kind !== 'aa_offset'),
)

function toggleCandidate(childId: number) {
  if (selectedMap.value.has(childId)) {
    selectedChildIds.value = selectedChildIds.value.filter((id) => id !== childId)
  } else {
    selectedChildIds.value = [...selectedChildIds.value, childId]
  }
}

function selectAllRecommended() {
  const ids = recommendedCandidates.value.map((c) => c.tx.id)
  selectedChildIds.value = Array.from(new Set([...selectedChildIds.value, ...ids]))
}

const bindAaMutation = useMutation({
  mutationFn: ({ parentId, childIds, note }: { parentId: number; childIds: number[]; note: string }) =>
    addLedgerAaOffsets(parentId, { childIds, note }),
  onSuccess: async (updated) => {
    const count = selectedChildIds.value.length
    selectedChildIds.value = []
    aaNote.value = ''
    await invalidateLedger()
    const netText =
      updated.netAmountYuan !== undefined && updated.netAmountYuan !== null
        ? formatCurrency(updated.netAmountYuan, { showSign: true })
        : formatCurrency(updated.amountYuan, { showSign: true })
    const msg = `已关联 ${count} 笔 AA 回款，当前实付净额 ${netText}`
    aaFeedback.value = { kind: 'success', text: msg }
    emit('aaChanged', msg)
  },
  onError: (err) => {
    aaFeedback.value = { kind: 'error', text: getErrorMessage(err, '绑定 AA 回款失败') }
  },
})

const unbindAaMutation = useMutation({
  mutationFn: ({ parentId, childId }: { parentId: number; childId: number }) =>
    removeLedgerAaOffset(parentId, childId),
  onSuccess: async () => {
    await invalidateLedger()
    const msg = '已解除该笔 AA 回款冲抵'
    aaFeedback.value = { kind: 'success', text: msg }
    emit('aaChanged', msg)
  },
  onError: (err) => {
    aaFeedback.value = { kind: 'error', text: getErrorMessage(err, '解除 AA 回款失败') }
  },
})

function submitBindAa() {
  if (!props.tx || selectedChildIds.value.length === 0) return
  bindAaMutation.mutate({
    parentId: props.tx.id,
    childIds: selectedChildIds.value,
    note: aaNote.value.trim(),
  })
}

function submitNote() {
  if (!props.tx) return
  emit('saveNote', props.tx.id, noteDraft.value)
}

const { data: tripsData } = useQuery({
  queryKey: LEDGER_QUERY_KEYS.trips('trip'),
  queryFn: () => fetchLedgerTrips('trip'),
  enabled: computed(() => props.open),
})

const tripAssignMutation = useMutation({
  mutationFn: async ({ txId, nextTripId, prevTripId }: { txId: number; nextTripId: number | null; prevTripId: number | null }) => {
    if (nextTripId === null) {
      if (prevTripId !== null) return removeLedgerTripItem(prevTripId, txId)
      return null
    }
    return addLedgerTripItems(nextTripId, { txIds: [txId], source: 'manual', reassign: true })
  },
  onSuccess: async (_res, vars) => {
    await invalidateLedger()
    const msg = vars.nextTripId === null ? '已从行程中移出' : '已归入行程账本'
    aaFeedback.value = { kind: 'success', text: msg }
    emit('aaChanged', msg)
  },
  onError: (err) => {
    aaFeedback.value = { kind: 'error', text: getErrorMessage(err, '更新行程归属失败') }
  },
})

function onTripSelectChange(event: Event) {
  if (!props.tx) return
  const raw = (event.target as HTMLSelectElement).value
  const nextTripId = raw ? Number(raw) : null
  tripAssignMutation.mutate({
    txId: props.tx.id,
    nextTripId,
    prevTripId: props.tx.tripId ?? null,
  })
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
      <!-- AA 回款子单状态提示 -->
      <div
        v-if="tx.aaParentId"
        class="mb-3 rounded-lg border border-pine/30 bg-pine-soft/45 p-3 text-xs space-y-2"
      >
        <div class="flex items-center justify-between gap-2">
          <span class="font-semibold text-pine flex items-center gap-1.5">
            <Users class="h-3.5 w-3.5" />
            已作为 AA 回款冲抵到主单 #{{ tx.aaParentId }}
          </span>
          <StatusBadge tone="pine">不计收入</StatusBadge>
        </div>
        <p class="text-ink-secondary">
          该笔收入已从个人收入统计中剔除，并直接抵扣主单支出金额。
        </p>
        <div class="flex items-center gap-2">
          <button
            type="button"
            class="inline-flex items-center gap-1 rounded-md border border-pine/35 bg-surface px-2.5 py-1 text-xs font-medium text-pine hover:bg-pine-soft cursor-pointer"
            @click="emit('selectTx', tx.aaParentId)"
          >
            <ArrowUpRight class="h-3 w-3" />
            查看支出主单 #{{ tx.aaParentId }}
          </button>
          <button
            v-if="editableAa"
            type="button"
            :disabled="unbindAaMutation.isPending.value"
            class="inline-flex items-center gap-1 rounded-md border border-rust/35 bg-surface px-2.5 py-1 text-xs text-rust hover:bg-rust-soft/40 disabled:opacity-50 cursor-pointer"
            @click="unbindAaMutation.mutate({ parentId: tx.aaParentId, childId: tx.id })"
          >
            <Unlink2 class="h-3 w-3" />
            解除 AA 冲抵
          </button>
        </div>
      </div>

      <dl class="space-y-2.5 text-xs">
        <div class="flex justify-between gap-2">
          <dt class="text-ink-muted">{{ (tx.aaOffsetCount ?? 0) > 0 ? '原始支出' : '金额' }}</dt>
          <dd
            class="num font-semibold"
            :class="(tx.aaOffsetCount ?? 0) > 0 ? 'text-ink-muted line-through' : 'text-ink'"
          >
            {{ formatCurrency(tx.amountYuan, { showSign: true }) }}
          </dd>
        </div>
        <div v-if="(tx.aaOffsetCount ?? 0) > 0" class="flex justify-between gap-2">
          <dt class="text-ink-muted">AA 回款冲抵（{{ tx.aaOffsetCount }} 笔）</dt>
          <dd class="num font-medium text-pine">
            +{{ formatCurrency(tx.aaOffsetYuan ?? 0) }}
          </dd>
        </div>
        <div v-if="tx.netAmountYuan !== null && tx.netAmountYuan !== undefined" class="flex justify-between gap-2">
          <dt class="font-medium text-ink">实付净支出</dt>
          <dd class="num text-sm font-semibold text-ink">
            {{ formatCurrency(tx.netAmountYuan, { showSign: true }) }}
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

      <div v-if="editableNote && tx.direction !== 'transfer'" class="pt-3 border-t border-border space-y-2">
        <label class="block text-xs font-semibold text-ink">所属行程（旅行账本）</label>
        <div class="flex items-center gap-2">
          <select
            :value="tx.tripId ? String(tx.tripId) : ''"
            :disabled="tripAssignMutation.isPending.value"
            class="flex-1 rounded-lg border border-border bg-canvas px-2.5 py-1.5 text-xs text-ink focus:outline-none focus:border-pine cursor-pointer"
            @change="onTripSelectChange"
          >
            <option value="">未归属任何行程</option>
            <option v-for="tr in tripsData?.items ?? []" :key="tr.id" :value="String(tr.id)">
              {{ tr.name }}（{{ tr.startDate }} ~ {{ tr.endDate }}）
            </option>
          </select>
          <StatusBadge v-if="tx.tripName" tone="indigo">已归入</StatusBadge>
        </div>
      </div>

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

      <!-- 反馈条 -->
      <div
        v-if="aaFeedback"
        class="mt-3 rounded-lg border px-3 py-2 text-xs"
        :class="
          aaFeedback.kind === 'success'
            ? 'border-pine/30 bg-pine-soft/45 text-pine'
            : 'border-rust/30 bg-rust-soft/40 text-rust'
        "
      >
        {{ aaFeedback.text }}
      </div>

      <!-- AA 冲抵管理（仅支出主单展示） -->
      <div v-if="canManageAa" class="pt-3 border-t border-border space-y-2.5">
        <div class="flex items-center justify-between gap-2">
          <div class="text-xs font-semibold text-ink flex items-center gap-1.5">
            <Users class="h-3.5 w-3.5 text-pine" />
            AA 回款冲抵（群收款 / 熟人转账）
          </div>
          <div class="inline-flex items-center rounded-md border border-border bg-canvas p-0.5 text-[11px]">
            <button
              v-for="w in [7, 14, 30]"
              :key="w"
              type="button"
              class="rounded px-1.5 py-0.5 transition-colors cursor-pointer"
              :class="aaWindowDays === w ? 'bg-surface font-medium text-pine shadow-xs' : 'text-ink-muted hover:text-ink'"
              @click="aaWindowDays = w"
            >
              ±{{ w }}天
            </button>
          </div>
        </div>

        <div class="relative">
          <Search class="h-3.5 w-3.5 text-ink-muted absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
          <input
            v-model="aaSearch"
            type="text"
            placeholder="按对方姓名或备注搜索全部收入流水…"
            class="w-full rounded-lg border border-border bg-canvas pl-8 pr-2.5 py-1.5 text-xs text-ink focus:outline-none focus:border-pine"
          />
        </div>

        <div
          v-if="recommendedCandidates.length > 0"
          class="flex items-center justify-between gap-2 rounded-lg border border-pine/25 bg-pine-soft/35 px-2.5 py-2 text-xs"
        >
          <span class="text-pine flex items-center gap-1.5">
            <Sparkles class="h-3.5 w-3.5 shrink-0" />
            检测到 {{ recommendedCandidates.length }} 笔疑似 AA 回款（共 {{ formatCurrency(recommendedSum) }}）
          </span>
          <button
            type="button"
            class="inline-flex items-center gap-1 rounded-md bg-pine px-2 py-1 text-[11px] font-medium text-surface hover:bg-pine-hover shrink-0 cursor-pointer"
            @click="selectAllRecommended"
          >
            <CheckSquare class="h-3 w-3" />
            一键全选
          </button>
        </div>

        <div v-if="aaCandLoading && !aaCandData" class="py-4 text-center text-xs text-ink-muted">
          正在匹配窗口期内的回款流水…
        </div>
        <div
          v-else-if="selectableCandidates.length === 0"
          class="rounded-lg bg-canvas p-3 text-xs text-ink-muted"
        >
          {{ aaSearch.trim() ? '未搜到匹配的可选收入流水。' : `前后 ${aaWindowDays} 天内暂无待绑定的收入候选，可扩大天数或输入关键词搜索。` }}
        </div>
        <ul v-else class="max-h-56 overflow-y-auto space-y-1.5 pr-0.5">
          <li
            v-for="cand in selectableCandidates"
            :key="cand.tx.id"
            class="rounded-lg border p-2 text-xs transition-colors"
            :class="[
              cand.linkedToOtherId
                ? 'border-border/60 bg-canvas/50 opacity-55'
                : selectedMap.has(cand.tx.id)
                  ? 'border-pine bg-pine-soft/35'
                  : 'border-border bg-canvas hover:bg-surface-hover',
            ]"
          >
            <label
              class="flex items-start gap-2"
              :class="cand.linkedToOtherId ? 'cursor-not-allowed' : 'cursor-pointer'"
            >
              <input
                type="checkbox"
                class="mt-0.5 accent-pine"
                :disabled="Boolean(cand.linkedToOtherId)"
                :checked="selectedMap.has(cand.tx.id)"
                @change="toggleCandidate(cand.tx.id)"
              />
              <div class="min-w-0 flex-1 space-y-0.5">
                <div class="flex items-center justify-between gap-2">
                  <span class="font-medium text-ink truncate">
                    {{ cand.tx.counterparty || cand.tx.summary }}
                  </span>
                  <span class="num font-semibold text-pine shrink-0">
                    +{{ formatCurrency(cand.tx.amountYuan) }}
                  </span>
                </div>
                <div class="flex items-center justify-between gap-2 text-[11px] text-ink-muted">
                  <span class="truncate">#{{ cand.tx.id }} · {{ cand.tx.date }} · {{ cand.tx.platformLabel }}</span>
                  <StatusBadge v-if="cand.linkedToOtherId" tone="slate">
                    已绑 #{{ cand.linkedToOtherId }}
                  </StatusBadge>
                  <StatusBadge v-else-if="cand.recommended" tone="pine">
                    {{ cand.reason }}
                  </StatusBadge>
                  <span v-else class="shrink-0">{{ cand.reason }}</span>
                </div>
              </div>
            </label>
          </li>
        </ul>

        <!-- 选中提交区 -->
        <div
          v-if="selectedChildIds.length > 0"
          class="rounded-lg border border-pine/30 bg-surface p-2.5 space-y-2 text-xs"
        >
          <div class="flex items-center justify-between gap-2">
            <span class="text-ink-secondary">
              新选 <strong class="text-ink">{{ selectedChildIds.length }}</strong> 笔（+{{ formatCurrency(selectedExtraYuan) }}）
            </span>
            <span class="num font-semibold text-pine">
              预计实付 -{{ formatCurrency(previewNetExpense) }}
            </span>
          </div>
          <div class="flex gap-2">
            <input
              v-model="aaNote"
              type="text"
              placeholder="可选备注（如：聚餐7人AA / 羽毛球场地）"
              class="flex-1 rounded-md border border-border bg-canvas px-2 py-1 text-xs text-ink focus:outline-none focus:border-pine"
            />
            <button
              type="button"
              :disabled="bindAaMutation.isPending.value || aaCandFetching"
              class="rounded-md bg-pine px-3 py-1 text-xs font-medium text-surface hover:bg-pine-hover disabled:opacity-50 shrink-0 cursor-pointer"
              @click="submitBindAa"
            >
              确认冲抵
            </button>
          </div>
        </div>
      </div>

      <!-- 已关联的 AA 回款明细 -->
      <div v-if="aaLinks.length > 0" class="pt-3 border-t border-border">
        <div class="text-xs font-semibold text-ink mb-2.5">
          已绑定 AA 回款关系（{{ aaLinks.length }}）
        </div>
        <ul class="space-y-2">
          <li
            v-for="(rel, idx) in aaLinks"
            :key="`aa-${rel.otherId}-${idx}`"
            class="rounded-lg border border-pine/25 bg-pine-soft/20 p-2.5 space-y-1 text-xs"
          >
            <div class="flex items-center justify-between gap-2">
              <StatusBadge tone="pine">{{ rel.kindLabel }}</StatusBadge>
              <div class="flex items-center gap-2">
                <span class="num font-semibold text-ink">
                  {{ formatCurrency(rel.otherAmountYuan, { showSign: true }) }}
                </span>
                <button
                  v-if="editableAa && rel.side === 'child'"
                  type="button"
                  :disabled="unbindAaMutation.isPending.value"
                  class="inline-flex items-center gap-0.5 rounded border border-rust/30 bg-surface px-1.5 py-0.5 text-[11px] text-rust hover:bg-rust-soft/40 disabled:opacity-50 cursor-pointer"
                  @click="unbindAaMutation.mutate({ parentId: tx.id, childId: rel.otherId })"
                >
                  <Unlink2 class="h-3 w-3" />
                  解除
                </button>
              </div>
            </div>
            <div class="flex items-center justify-between gap-2">
              <button
                type="button"
                class="font-medium text-ink hover:text-pine text-left truncate cursor-pointer"
                @click="emit('selectTx', rel.otherId)"
              >
                {{ rel.otherCounterparty || rel.otherItem }}
              </button>
              <span class="num text-[11px] text-ink-muted shrink-0">#{{ rel.otherId }} · {{ rel.otherTxTime.slice(0, 10) }}</span>
            </div>
            <div v-if="rel.note" class="text-ink-secondary">{{ rel.note }}</div>
          </li>
        </ul>
      </div>

      <!-- 其他关联关系（还款 / 退款对 / 分期） -->
      <div class="pt-3 border-t border-border">
        <div class="text-xs font-semibold text-ink mb-2.5">
          其他关联关系（还款 / 退款对 / 分期 · {{ otherLinks.length }}）
        </div>
        <div
          v-if="otherLinks.length === 0"
          class="rounded-lg bg-canvas p-3 text-xs text-ink-muted"
        >
          该笔交易暂无关联的还款、退款对或分期记录。
        </div>
        <ul v-else class="space-y-2.5">
          <li
            v-for="(rel, idx) in otherLinks"
            :key="`${rel.otherId}-${idx}`"
            class="rounded-lg border border-border bg-canvas p-3 space-y-1 text-xs"
          >
            <div class="flex items-center justify-between gap-2">
              <StatusBadge tone="indigo">{{ rel.kindLabel }}</StatusBadge>
              <span class="num font-semibold text-ink">
                {{ formatCurrency(rel.otherAmountYuan, { showSign: true }) }}
              </span>
            </div>
            <button
              type="button"
              class="font-medium text-ink hover:text-pine text-left cursor-pointer"
              @click="emit('selectTx', rel.otherId)"
            >
              {{ rel.otherCounterparty || rel.otherItem }}
            </button>
            <div class="num text-ink-muted">#{{ rel.otherId }} · {{ rel.otherTxTime }}</div>
            <div v-if="rel.note" class="text-ink-secondary">{{ rel.note }}</div>
          </li>
        </ul>
      </div>
    </template>
  </DetailDrawer>
</template>
