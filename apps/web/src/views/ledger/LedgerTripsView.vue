<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { useMutation, useQuery } from '@tanstack/vue-query'
import {
  Compass,
  Link2,
  Pencil,
  Plus,
  Search,
  Sparkles,
  Trash2,
  Users,
  X,
} from 'lucide-vue-next'
import {
  addLedgerTripItems,
  createLedgerTrip,
  deleteLedgerTrip,
  fetchLedgerCategories,
  fetchLedgerTransactionDetail,
  fetchLedgerTripCandidates,
  fetchLedgerTripDetail,
  fetchLedgerTrips,
  getErrorMessage,
  patchLedgerTransaction,
  patchLedgerTrip,
  removeLedgerTripItem,
} from '@/api'
import { LEDGER_QUERY_KEYS, useLedgerMutations } from '@/composables/useLedgerMutations'
import { useNotice } from '@/composables/useNotice'
import { useConfirm } from '@/composables/useConfirm'
import { useRouteQueryState } from '@/framework/composables/useRouteQueryState'
import PageFrame from '@/framework/components/PageFrame.vue'
import ModalDialog from '@/framework/components/ModalDialog.vue'
import GroupedSelect from '@/framework/components/GroupedSelect.vue'
import SurfaceCard from '@/components/ui/SurfaceCard.vue'
import MetricCard from '@/components/ui/MetricCard.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import LedgerTxDetailDrawer from '@/components/ledger/LedgerTxDetailDrawer.vue'
import type { TripSummaryOut } from '@/types'
import { formatCurrency } from '@/utils/format'
import { buildLedgerCategoryGroups } from '@/utils/ledgerCategoryGroups'

const { invalidateLedger } = useLedgerMutations()
const { notice, showNotice } = useNotice()
const { confirm } = useConfirm()

const { state: tripIdParam, setState: setTripIdParam } = useRouteQueryState<string>('tripId', {
  defaultValue: '',
})

const selectedTripId = computed<number | null>(() => {
  const n = Number(tripIdParam.value)
  return Number.isFinite(n) && n > 0 ? n : null
})

const candidateSearch = ref('')
const selectedCandidateIds = ref<number[]>([])
const detailTxId = ref<number | null>(null)

const showTripModal = ref(false)
const editingTripId = ref<number | null>(null)
const form = reactive({
  name: '',
  destination: '',
  startDate: '',
  endDate: '',
  budgetYuan: '',
  companions: 1,
  status: 'planning' as 'planning' | 'active' | 'settled',
  note: '',
})

const { data: listData, isLoading, error, refetch } = useQuery({
  queryKey: LEDGER_QUERY_KEYS.trips('trip'),
  queryFn: () => fetchLedgerTrips('trip'),
})

const { data: catData } = useQuery({
  queryKey: LEDGER_QUERY_KEYS.categories,
  queryFn: fetchLedgerCategories,
})

const categoryGroups = computed(() => buildLedgerCategoryGroups(catData.value?.items ?? []))

watch(
  () => listData.value?.items,
  (items) => {
    if (!items || items.length === 0) return
    if (selectedTripId.value === null || !items.some((t) => t.id === selectedTripId.value)) {
      setTripIdParam(String(items[0]!.id))
    }
  },
  { immediate: true },
)

const {
  data: tripDetail,
  isLoading: detailLoading,
} = useQuery({
  queryKey: computed(() => LEDGER_QUERY_KEYS.tripDetail(selectedTripId.value)),
  queryFn: () => fetchLedgerTripDetail(selectedTripId.value!),
  enabled: computed(() => selectedTripId.value !== null),
})

const {
  data: candData,
  isFetching: candFetching,
} = useQuery({
  queryKey: computed(() => LEDGER_QUERY_KEYS.tripCandidates(selectedTripId.value, candidateSearch.value.trim())),
  queryFn: () => fetchLedgerTripCandidates(selectedTripId.value!, { q: candidateSearch.value.trim() }),
  enabled: computed(() => selectedTripId.value !== null),
})

const { data: detailTx, isLoading: detailTxLoading } = useQuery({
  queryKey: computed(() => LEDGER_QUERY_KEYS.txDetail(detailTxId.value)),
  queryFn: () => fetchLedgerTransactionDetail(detailTxId.value!),
  enabled: computed(() => detailTxId.value !== null),
})

watch(selectedTripId, () => {
  selectedCandidateIds.value = []
  candidateSearch.value = ''
})

function statusLabel(s: string): string {
  if (s === 'settled') return '已结算'
  if (s === 'active') return '进行中'
  return '筹备中'
}

function statusTone(s: string): 'pine' | 'amber' | 'indigo' {
  if (s === 'settled') return 'pine'
  if (s === 'active') return 'amber'
  return 'indigo'
}

function openCreateModal() {
  editingTripId.value = null
  const today = new Date().toISOString().slice(0, 10)
  form.name = ''
  form.destination = ''
  form.startDate = today
  form.endDate = today
  form.budgetYuan = ''
  form.companions = 1
  form.status = 'planning'
  form.note = ''
  showTripModal.value = true
}

function openEditModal(trip: TripSummaryOut) {
  editingTripId.value = trip.id
  form.name = trip.name
  form.destination = trip.destination
  form.startDate = trip.startDate
  form.endDate = trip.endDate
  form.budgetYuan = trip.budgetYuan !== null && trip.budgetYuan !== undefined ? String(trip.budgetYuan) : ''
  form.companions = trip.companions
  form.status = trip.status
  form.note = trip.note
  showTripModal.value = true
}

const saveTripMutation = useMutation({
  mutationFn: async () => {
    const budget = form.budgetYuan.trim() ? Number(form.budgetYuan) : null
    if (budget !== null && (!Number.isFinite(budget) || budget < 0)) {
      throw new Error('预算金额必须为非负数字')
    }
    const payload = {
      name: form.name.trim(),
      destination: form.destination.trim(),
      startDate: form.startDate,
      endDate: form.endDate,
      budgetYuan: budget,
      companions: Math.max(1, Number(form.companions) || 1),
      status: form.status,
      note: form.note.trim(),
    }
    if (editingTripId.value !== null) {
      return patchLedgerTrip(editingTripId.value, payload)
    }
    return createLedgerTrip(payload)
  },
  onSuccess: async (saved) => {
    showTripModal.value = false
    await invalidateLedger()
    setTripIdParam(String(saved.id))
    showNotice('pine', editingTripId.value !== null ? `已更新行程「${saved.name}」` : `已新建行程「${saved.name}」`)
  },
  onError: (err) => showNotice('rust', getErrorMessage(err, '保存行程失败')),
})

const deleteTripMutation = useMutation({
  mutationFn: (id: number) => deleteLedgerTrip(id),
  onSuccess: async () => {
    setTripIdParam('')
    await invalidateLedger()
    showNotice('pine', '已删除行程（原始交易流水均完整保留）')
  },
  onError: (err) => showNotice('rust', getErrorMessage(err, '删除行程失败')),
})

async function handleDeleteTrip(trip: TripSummaryOut) {
  const ok = await confirm({
    title: `删除行程「${trip.name}」？`,
    message: '仅解除该行程与交易的关联，不会删除任何原始交易流水。',
    confirmText: '确认删除',
    tone: 'rust',
  })
  if (ok) deleteTripMutation.mutate(trip.id)
}

const addItemsMutation = useMutation({
  mutationFn: ({ tripId, txIds }: { tripId: number; txIds: number[] }) =>
    addLedgerTripItems(tripId, { txIds, source: 'manual' }),
  onSuccess: async (res) => {
    selectedCandidateIds.value = []
    await invalidateLedger()
    showNotice('pine', `已将 ${res.addedCount} 笔流水归入「${res.trip.name}」`)
  },
  onError: (err) => showNotice('rust', getErrorMessage(err, '归入流水失败')),
})

const removeItemMutation = useMutation({
  mutationFn: ({ tripId, txId }: { tripId: number; txId: number }) =>
    removeLedgerTripItem(tripId, txId),
  onSuccess: async () => {
    await invalidateLedger()
    showNotice('pine', '已移出该笔流水')
  },
  onError: (err) => showNotice('rust', getErrorMessage(err, '移出失败')),
})

const patchTxMutation = useMutation({
  mutationFn: ({ txId, body }: { txId: number; body: { category?: string; note?: string } }) =>
    patchLedgerTransaction(txId, body),
  onSuccess: async () => {
    await invalidateLedger()
    showNotice('pine', '已更新交易信息')
  },
  onError: (err) => showNotice('rust', getErrorMessage(err, '更新交易失败')),
})

function toggleCandidate(txId: number) {
  if (selectedCandidateIds.value.includes(txId)) {
    selectedCandidateIds.value = selectedCandidateIds.value.filter((id) => id !== txId)
  } else {
    selectedCandidateIds.value = [...selectedCandidateIds.value, txId]
  }
}

function selectRecommended() {
  const ids = (candData.value?.items ?? [])
    .filter((c) => c.recommended && !c.assignedTripId)
    .map((c) => c.tx.id)
  selectedCandidateIds.value = Array.from(new Set([...selectedCandidateIds.value, ...ids]))
}

const bucketToneMap: Record<string, string> = {
  transport: 'bg-indigo',
  stay: 'bg-pine',
  food: 'bg-amber',
  activity: 'bg-rust',
  shopping: 'bg-slate',
  other: 'bg-border-strong',
}

const rollup = computed(() => listData.value?.rollup)
const trips = computed(() => listData.value?.items ?? [])
</script>

<template>
  <PageFrame
    eyebrow="收支账本 · 专项旅行账本"
    title="旅行账本"
    subtitle="与日常类目正交，跨日期/平台汇总单趟旅行总账；自动联动退款与 AA 回款计算个人净花费"
    :loading="isLoading && !listData"
    :error="error"
    @retry="refetch()"
  >
    <template #actions>
      <button
        type="button"
        class="inline-flex items-center gap-1.5 rounded-lg bg-pine px-3.5 py-2 text-xs font-medium text-surface hover:bg-pine-hover cursor-pointer"
        @click="openCreateModal"
      >
        <Plus class="h-3.5 w-3.5" />
        新建行程
      </button>
    </template>

    <div
      v-if="notice"
      class="rounded-xl border px-3.5 py-2.5 text-xs flex items-center justify-between gap-2"
      :class="
        notice.tone === 'rust'
          ? 'border-rust/30 bg-rust-soft/70 text-rust'
          : 'border-pine/30 bg-pine-soft/70 text-pine'
      "
    >
      <span>{{ notice.text }}</span>
    </div>

    <!-- 顶部汇总 KPI -->
    <div v-if="rollup" class="grid grid-cols-2 lg:grid-cols-4 gap-3.5">
      <MetricCard
        label="旅行累计净花费"
        :value="formatCurrency(rollup.totalNetYuan)"
        :hint="`毛支出 ${formatCurrency(rollup.totalGrossYuan)}`"
        tone="default"
      />
      <MetricCard
        label="记录行程数"
        :value="`${rollup.tripCount} 趟`"
        :hint="`单次均值 ${formatCurrency(rollup.avgNetPerTripYuan)}`"
        tone="indigo"
      />
      <MetricCard
        label="退款冲抵"
        :value="formatCurrency(rollup.totalRefundYuan)"
        hint="退押金 / 取消退差价"
        tone="pine"
      />
      <MetricCard
        label="AA 回款冲抵"
        :value="formatCurrency(rollup.totalAaOffsetYuan)"
        hint="复用全站 AA 关联"
        tone="pine"
      />
    </div>

    <!-- 独立旅行汇总表 -->
    <SurfaceCard :padded="false">
      <div class="p-4 sm:px-5 border-b border-border flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 class="text-[15px] font-semibold text-ink">行程汇总表</h2>
          <p class="text-xs text-ink-muted mt-0.5">点击任意一行即可在下方展开该趟旅行的成本结构、流水明细与智能补录候选</p>
        </div>
      </div>

      <div v-if="trips.length === 0" class="py-12 text-center space-y-3">
        <Compass class="h-8 w-8 text-ink-muted mx-auto opacity-60" />
        <p class="text-sm text-ink-muted">还没有记录任何行程</p>
        <button
          type="button"
          class="inline-flex items-center gap-1.5 rounded-lg bg-pine px-3.5 py-2 text-xs font-medium text-surface hover:bg-pine-hover cursor-pointer"
          @click="openCreateModal"
        >
          <Plus class="h-3.5 w-3.5" />
          新建第一趟行程
        </button>
      </div>

      <div v-else class="overflow-x-auto">
        <table class="w-full min-w-[820px] border-collapse text-left text-[13px]">
          <thead>
            <tr class="bg-surface-muted/80 text-xs font-medium text-ink-secondary border-b border-border">
              <th class="py-2.5 pl-4 sm:pl-5 pr-3">行程名称</th>
              <th class="py-2.5 px-3">日期与天数</th>
              <th class="py-2.5 px-3">状态</th>
              <th class="py-2.5 px-3 text-right">同行人数</th>
              <th class="py-2.5 px-3 text-right">毛支出</th>
              <th class="py-2.5 px-3 text-right">退款 / AA</th>
              <th class="py-2.5 px-3 text-right">个人净花费</th>
              <th class="py-2.5 px-3 text-right">日均 / 人均</th>
              <th class="py-2.5 pl-3 pr-4 sm:pr-5 text-right">预算 / 操作</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-border">
            <tr
              v-for="trip in trips"
              :key="trip.id"
              class="transition-colors cursor-pointer"
              :class="selectedTripId === trip.id ? 'bg-pine-soft/40' : 'hover:bg-surface-hover'"
              @click="setTripIdParam(String(trip.id))"
            >
              <td class="py-3 pl-4 sm:pl-5 pr-3">
                <div class="font-semibold text-ink">{{ trip.name }}</div>
                <div v-if="trip.destination" class="text-xs text-ink-muted">{{ trip.destination }}</div>
              </td>
              <td class="py-3 px-3 num text-xs text-ink-secondary whitespace-nowrap">
                <div>{{ trip.startDate }} ~ {{ trip.endDate }}</div>
                <div class="text-ink-muted">{{ trip.days }} 天 · {{ trip.txCount }} 笔</div>
              </td>
              <td class="py-3 px-3 whitespace-nowrap">
                <StatusBadge :tone="statusTone(trip.status)" dot>{{ statusLabel(trip.status) }}</StatusBadge>
              </td>
              <td class="py-3 px-3 text-right num text-xs text-ink-secondary whitespace-nowrap">
                <span class="inline-flex items-center gap-1">
                  <Users class="h-3 w-3 text-ink-muted" />
                  {{ trip.companions }} 人
                </span>
              </td>
              <td class="py-3 px-3 text-right num text-xs text-ink-secondary whitespace-nowrap">
                {{ formatCurrency(trip.grossExpenseYuan) }}
              </td>
              <td class="py-3 px-3 text-right num text-xs whitespace-nowrap">
                <span v-if="trip.refundYuan + trip.aaOffsetYuan > 0" class="text-pine">
                  -{{ formatCurrency(trip.refundYuan + trip.aaOffsetYuan) }}
                </span>
                <span v-else class="text-ink-muted">—</span>
              </td>
              <td class="py-3 px-3 text-right num font-semibold text-ink whitespace-nowrap">
                {{ formatCurrency(trip.netExpenseYuan) }}
              </td>
              <td class="py-3 px-3 text-right num text-xs text-ink-secondary whitespace-nowrap">
                <div>{{ formatCurrency(trip.dailyAvgYuan) }}/天</div>
                <div v-if="trip.companions > 1" class="text-ink-muted">人均 {{ formatCurrency(trip.perPersonYuan) }}</div>
              </td>
              <td class="py-3 pl-3 pr-4 sm:pr-5 text-right whitespace-nowrap" @click.stop>
                <div class="inline-flex items-center gap-2">
                  <span v-if="trip.budgetYuan !== null && trip.budgetYuan !== undefined" class="num text-xs">
                    <span
                      :class="(trip.budgetDiffYuan ?? 0) > 0 ? 'text-rust font-medium' : 'text-pine'"
                    >
                      {{ (trip.budgetDiffYuan ?? 0) > 0 ? '超' : '余' }} {{ formatCurrency(Math.abs(trip.budgetDiffYuan ?? 0)) }}
                    </span>
                  </span>
                  <button
                    type="button"
                    aria-label="编辑行程"
                    class="rounded-md border border-border bg-canvas p-1.5 text-ink-secondary hover:text-ink cursor-pointer"
                    @click="openEditModal(trip)"
                  >
                    <Pencil class="h-3.5 w-3.5" />
                  </button>
                  <button
                    type="button"
                    aria-label="删除行程"
                    class="rounded-md border border-border bg-canvas p-1.5 text-rust hover:bg-rust-soft/50 cursor-pointer"
                    @click="handleDeleteTrip(trip)"
                  >
                    <Trash2 class="h-3.5 w-3.5" />
                  </button>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </SurfaceCard>

    <!-- 选中行程详情区 -->
    <template v-if="tripDetail">
      <div class="grid grid-cols-1 lg:grid-cols-12 gap-5">
        <!-- 成本结构拆解 + 已归入流水 -->
        <div class="lg:col-span-7 space-y-5">
          <SurfaceCard>
            <div class="flex flex-wrap items-center justify-between gap-2 mb-3">
              <div>
                <h3 class="text-[15px] font-semibold text-ink">{{ tripDetail.name }} · 成本结构</h3>
                <p class="text-xs text-ink-muted num mt-0.5">
                  {{ tripDetail.startDate }} ~ {{ tripDetail.endDate }}（{{ tripDetail.days }} 天 · {{ tripDetail.companions }} 人同行）
                  <span v-if="tripDetail.note"> · {{ tripDetail.note }}</span>
                </p>
              </div>
              <StatusBadge :tone="statusTone(tripDetail.status)">{{ statusLabel(tripDetail.status) }}</StatusBadge>
            </div>

            <div v-if="(tripDetail.buckets ?? []).length === 0" class="py-4 text-xs text-ink-muted">
              暂无归入支出，从右侧候选面板勾选即可实时汇总。
            </div>
            <div v-else class="space-y-3">
              <div class="h-2.5 w-full rounded-full overflow-hidden bg-surface-muted flex">
                <div
                  v-for="b in tripDetail.buckets ?? []"
                  :key="b.bucket"
                  class="h-full"
                  :class="bucketToneMap[b.bucket] ?? 'bg-slate'"
                  :style="{ width: `${Math.max(2, b.ratio * 100)}%` }"
                  :title="`${b.label} ${formatCurrency(b.amountYuan)}`"
                />
              </div>
              <div class="grid grid-cols-2 sm:grid-cols-3 gap-2.5 text-xs">
                <div
                  v-for="b in tripDetail.buckets ?? []"
                  :key="`card-${b.bucket}`"
                  class="rounded-lg border border-border bg-canvas/60 px-3 py-2 flex items-center justify-between gap-2"
                >
                  <div class="flex items-center gap-1.5 min-w-0">
                    <span class="h-2 w-2 rounded-full shrink-0" :class="bucketToneMap[b.bucket] ?? 'bg-slate'" />
                    <span class="truncate text-ink">{{ b.label }}</span>
                  </div>
                  <div class="num text-right shrink-0">
                    <span class="font-semibold text-ink">{{ formatCurrency(b.amountYuan) }}</span>
                    <span class="text-[11px] text-ink-muted ml-1">{{ (b.ratio * 100).toFixed(0) }}%</span>
                  </div>
                </div>
              </div>
            </div>
          </SurfaceCard>

          <SurfaceCard :padded="false">
            <div class="p-4 border-b border-border flex items-center justify-between gap-2">
              <h3 class="text-[15px] font-semibold text-ink">
                已归入流水（{{ (tripDetail.transactions ?? []).length }} 笔）
              </h3>
              <span class="num text-xs text-ink-muted">净花费 {{ formatCurrency(tripDetail.netExpenseYuan) }}</span>
            </div>

            <div v-if="detailLoading" class="p-8 text-center text-xs text-ink-muted">加载行程明细…</div>
            <div v-else-if="(tripDetail.transactions ?? []).length === 0" class="p-8 text-center text-xs text-ink-muted">
              当前行程还没有归入任何交易，可在右侧智能推荐面板勾选添加。
            </div>
            <ul v-else class="divide-y divide-border">
              <li
                v-for="tx in tripDetail.transactions ?? []"
                :key="tx.id"
                class="p-3.5 sm:px-4 flex flex-col sm:flex-row sm:items-center justify-between gap-2.5 hover:bg-surface-hover"
              >
                <div class="min-w-0 space-y-1">
                  <div class="flex flex-wrap items-center gap-1.5">
                    <span class="text-sm font-medium text-ink truncate">{{ tx.counterparty || tx.summary }}</span>
                    <StatusBadge tone="slate">{{ tx.bucketLabel }}</StatusBadge>
                    <StatusBadge v-if="(tx.aaOffsetCount ?? 0) > 0" tone="pine">
                      AA抵 {{ formatCurrency(tx.aaOffsetYuan ?? 0) }}
                    </StatusBadge>
                    <StatusBadge v-if="tx.status === 'pending'" tone="amber">待确认</StatusBadge>
                  </div>
                  <div class="num text-xs text-ink-muted">
                    {{ tx.date }} · {{ tx.platformLabel }} · {{ tx.item || tx.summary }}
                  </div>
                </div>

                <div class="flex flex-wrap items-center gap-2 shrink-0">
                  <span
                    class="num text-sm font-semibold"
                    :class="tx.amountYuan > 0 ? 'text-pine' : 'text-ink'"
                  >
                    {{ formatCurrency(tx.netAmountYuan ?? tx.amountYuan, { showSign: true }) }}
                  </span>
                  <GroupedSelect
                    :model-value="tx.category || ''"
                    :groups="categoryGroups"
                    layout="dual"
                    size="xs"
                    recent-key="ledger-category"
                    placeholder="未分类"
                    :title="`修改类目 · ${tx.counterparty || tx.summary}`"
                    trigger-class="max-w-[144px]"
                    @update:model-value="
                      patchTxMutation.mutate({ txId: tx.id, body: { category: String($event ?? '') } })
                    "
                  />
                  <button
                    type="button"
                    class="inline-flex items-center gap-1 rounded-md border border-border bg-canvas px-2 py-1 text-xs text-ink-secondary hover:text-ink cursor-pointer"
                    @click="detailTxId = tx.id"
                  >
                    <Link2 class="h-3 w-3" />
                    AA/详情
                  </button>
                  <button
                    type="button"
                    aria-label="移出行程"
                    class="rounded-md border border-border bg-canvas p-1 text-ink-muted hover:text-rust cursor-pointer"
                    @click="removeItemMutation.mutate({ tripId: tripDetail.id, txId: tx.id })"
                  >
                    <X class="h-3.5 w-3.5" />
                  </button>
                </div>
              </li>
            </ul>
          </SurfaceCard>
        </div>

        <!-- 智能推荐候选流水面板 -->
        <div class="lg:col-span-5">
          <SurfaceCard :padded="false">
            <div class="p-4 border-b border-border space-y-2.5">
              <div class="flex flex-wrap items-center justify-between gap-2">
                <div class="flex items-center gap-1.5">
                  <Sparkles class="h-4 w-4 text-pine" />
                  <h3 class="text-[15px] font-semibold text-ink">智能推荐候选流水</h3>
                </div>
                <div class="flex items-center gap-1.5">
                  <button
                    type="button"
                    class="rounded-md border border-border bg-canvas px-2 py-1 text-xs text-pine hover:border-pine cursor-pointer"
                    @click="selectRecommended"
                  >
                    全选推荐
                  </button>
                  <button
                    type="button"
                    :disabled="selectedCandidateIds.length === 0 || addItemsMutation.isPending.value"
                    class="rounded-md bg-pine px-2.5 py-1 text-xs font-medium text-surface hover:bg-pine-hover disabled:opacity-45 cursor-pointer"
                    @click="addItemsMutation.mutate({ tripId: tripDetail.id, txIds: selectedCandidateIds })"
                  >
                    归入 ({{ selectedCandidateIds.length }})
                  </button>
                </div>
              </div>
              <p class="text-[11px] text-ink-muted">
                默认扫描行程前 14 天至返程后 5 天内的消费与退款，也可输入关键词搜索任意历史流水。
              </p>
              <div class="relative">
                <Search class="h-3.5 w-3.5 text-ink-muted absolute left-2.5 top-1/2 -translate-y-1/2" />
                <input
                  v-model="candidateSearch"
                  type="text"
                  placeholder="搜索商户、城市、酒店或租车…"
                  class="w-full rounded-lg border border-border bg-canvas pl-8 pr-3 py-1.5 text-xs text-ink placeholder:text-ink-muted focus:outline-none focus:border-pine"
                />
              </div>
            </div>

            <div class="max-h-[540px] overflow-y-auto divide-y divide-border">
              <div v-if="candFetching && !candData" class="p-6 text-center text-xs text-ink-muted">
                正在匹配候选流水…
              </div>
              <div v-else-if="(candData?.items ?? []).length === 0" class="p-6 text-center text-xs text-ink-muted">
                时间窗口内暂无未归入的候选流水。
              </div>
              <label
                v-for="cand in candData?.items ?? []"
                :key="cand.tx.id"
                class="flex items-start gap-2.5 p-3 hover:bg-surface-hover cursor-pointer transition-colors"
                :class="cand.recommended ? 'bg-pine-soft/20' : ''"
              >
                <input
                  type="checkbox"
                  :checked="selectedCandidateIds.includes(cand.tx.id)"
                  class="mt-1 rounded border-border accent-pine"
                  @change="toggleCandidate(cand.tx.id)"
                />
                <div class="min-w-0 flex-1 space-y-1">
                  <div class="flex items-center justify-between gap-2">
                    <span class="text-xs font-medium text-ink truncate">
                      {{ cand.tx.counterparty || cand.tx.summary }}
                    </span>
                    <span
                      class="num text-xs font-semibold shrink-0"
                      :class="cand.tx.amountYuan > 0 ? 'text-pine' : 'text-ink'"
                    >
                      {{ formatCurrency(cand.tx.amountYuan, { showSign: true }) }}
                    </span>
                  </div>
                  <div class="flex flex-wrap items-center gap-1 text-[11px] text-ink-muted">
                    <span class="num">{{ cand.tx.date }}</span>
                    <span>· {{ cand.tx.category || '未分类' }}</span>
                    <StatusBadge v-if="cand.recommended" tone="pine">推荐</StatusBadge>
                    <span
                      v-for="rs in cand.reasons"
                      :key="rs"
                      class="rounded border border-border bg-canvas px-1 py-0.5 text-[10.5px]"
                    >
                      {{ rs }}
                    </span>
                    <StatusBadge v-if="cand.assignedTripId" tone="amber">已在其他行程</StatusBadge>
                  </div>
                </div>
              </label>
            </div>
          </SurfaceCard>
        </div>
      </div>
    </template>

    <!-- 新建 / 编辑行程弹窗 -->
    <ModalDialog
      :open="showTripModal"
      :title="editingTripId !== null ? '编辑行程' : '新建行程'"
      @close="showTripModal = false"
    >
      <form class="space-y-3.5 text-xs" @submit.prevent="saveTripMutation.mutate()">
        <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <label class="space-y-1 sm:col-span-2">
            <span class="text-ink-secondary">行程名称 *</span>
            <input
              v-model="form.name"
              type="text"
              required
              placeholder="如：元旦自驾游"
              class="w-full rounded-lg border border-border bg-canvas px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
            />
          </label>
          <label class="space-y-1">
            <span class="text-ink-secondary">目的地（可选）</span>
            <input
              v-model="form.destination"
              type="text"
              placeholder="城市或区域"
              class="w-full rounded-lg border border-border bg-canvas px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
            />
          </label>
          <label class="space-y-1">
            <span class="text-ink-secondary">状态</span>
            <select
              v-model="form.status"
              class="w-full rounded-lg border border-border bg-canvas px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
            >
              <option value="planning">筹备中</option>
              <option value="active">进行中</option>
              <option value="settled">已结算</option>
            </select>
          </label>
          <label class="space-y-1">
            <span class="text-ink-secondary">开始日期 *</span>
            <input
              v-model="form.startDate"
              type="date"
              required
              class="num w-full rounded-lg border border-border bg-canvas px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
            />
          </label>
          <label class="space-y-1">
            <span class="text-ink-secondary">结束日期 *</span>
            <input
              v-model="form.endDate"
              type="date"
              required
              class="num w-full rounded-lg border border-border bg-canvas px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
            />
          </label>
          <label class="space-y-1">
            <span class="text-ink-secondary">同行人数</span>
            <input
              v-model.number="form.companions"
              type="number"
              min="1"
              max="50"
              class="num w-full rounded-lg border border-border bg-canvas px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
            />
          </label>
          <label class="space-y-1">
            <span class="text-ink-secondary">预算金额（元，可选）</span>
            <input
              v-model="form.budgetYuan"
              type="number"
              min="0"
              step="0.01"
              placeholder="留空不限制"
              class="num w-full rounded-lg border border-border bg-canvas px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
            />
          </label>
          <label class="space-y-1 sm:col-span-2">
            <span class="text-ink-secondary">备注（可选）</span>
            <input
              v-model="form.note"
              type="text"
              placeholder="如：含租车、过路费与 AA 聚餐"
              class="w-full rounded-lg border border-border bg-canvas px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
            />
          </label>
        </div>

        <div class="flex items-center justify-end gap-2 pt-2 border-t border-border">
          <button
            type="button"
            class="rounded-lg border border-border bg-canvas px-3 py-2 text-xs text-ink-secondary hover:text-ink cursor-pointer"
            @click="showTripModal = false"
          >
            取消
          </button>
          <button
            type="submit"
            :disabled="saveTripMutation.isPending.value"
            class="rounded-lg bg-pine px-4 py-2 text-xs font-medium text-surface hover:bg-pine-hover disabled:opacity-50 cursor-pointer"
          >
            {{ saveTripMutation.isPending.value ? '保存中…' : '保存行程' }}
          </button>
        </div>
      </form>
    </ModalDialog>

    <!-- 详情与 AA 回款抽屉 -->
    <LedgerTxDetailDrawer
      :open="detailTxId !== null"
      :tx="detailTx"
      :loading="detailTxLoading"
      :saving-note="patchTxMutation.isPending.value"
      @close="detailTxId = null"
      @select-tx="(id) => (detailTxId = id)"
      @save-note="(txId, note) => patchTxMutation.mutate({ txId, body: { note } })"
      @aa-changed="(msg) => showNotice('pine', msg)"
    />
  </PageFrame>
</template>
