<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { keepPreviousData, useMutation, useQuery } from '@tanstack/vue-query'
import {
  ArrowLeftRight,
  Check,
  CheckCircle2,
  CheckSquare,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronUp,
  CopyCheck,
  CopyX,
  Link2,
  ReceiptText,
  Sparkles,
} from 'lucide-vue-next'
import {
  confirmLedgerTransaction,
  fetchLedgerCategories,
  fetchLedgerOverview,
  fetchLedgerPending,
  fetchLedgerTransactionDetail,
  fetchLedgerTransactions,
  fetchLedgerTransfers,
  fetchOverview,
  getErrorMessage,
  patchLedgerTransaction,
  type LedgerTransactionQuery,
} from '@/api'
import { QUERY_KEYS } from '@/api/queryKeys'
import { LEDGER_QUERY_KEYS, useLedgerMutations } from '@/composables/useLedgerMutations'
import { useNotice } from '@/composables/useNotice'
import { useRouteQueryState } from '@/framework/composables/useRouteQueryState'
import PageFrame from '@/framework/components/PageFrame.vue'
import FilterBar, { type FilterFieldDef } from '@/framework/components/FilterBar.vue'
import GroupedSelect from '@/framework/components/GroupedSelect.vue'
import SurfaceCard from '@/components/ui/SurfaceCard.vue'
import MetricCard from '@/components/ui/MetricCard.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import LedgerTxDetailDrawer from '@/components/ledger/LedgerTxDetailDrawer.vue'
import { formatCurrency } from '@/utils/format'
import { buildLedgerCategoryGroups } from '@/utils/ledgerCategoryGroups'
import { buildPaginationItems, getPageRange } from '@/utils/pagination'
import { MODULE_PATHS } from '@/framework/modules'

const router = useRouter()

type TxViewMode = 'all' | 'pending' | 'transfers'

function resolveViewMode(raw: unknown): TxViewMode {
  if (raw === 'pending' || raw === 'transfers') return raw
  return 'all'
}

const route = useRoute()
const { invalidateLedger } = useLedgerMutations()
const { notice, showNotice, dismissNotice } = useNotice()

const { state: activeView, setState: switchView } = useRouteQueryState<TxViewMode>('view', {
  defaultValue: 'all',
  parse: resolveViewMode,
  omitDefault: true,
})

// ==================== 1. 全部交易明细 ====================
const filterModel = ref<Record<string, string>>({
  q: '',
  month: (route.query.month as string) || '',
  category: (route.query.category as string) || '',
  platform: '',
  direction: '',
  status: '',
})

const dateFilter = ref<string>((route.query.date as string) || '')
const documentIdFilter = ref<number | undefined>(
  route.query.documentId ? Number(route.query.documentId) || undefined : undefined,
)
const page = ref(1)
const pageSize = ref(20)
const txTableTopRef = ref<HTMLElement | null>(null)
const selectedTxId = ref<number | null>(null)
const dupTargetInput = ref<string>('')
const markingDupTxId = ref<number | null>(null)

watch(
  () => [route.query.month, route.query.category, route.query.date, route.query.documentId],
  ([m, c, d, docId]) => {
    if (typeof m === 'string') filterModel.value.month = m
    if (typeof c === 'string') filterModel.value.category = c
    if (typeof d === 'string') dateFilter.value = d
    documentIdFilter.value = typeof docId === 'string' && docId ? Number(docId) || undefined : undefined
  },
)

watch(
  () => [filterModel.value, dateFilter.value, documentIdFilter.value, pageSize.value],
  () => {
    page.value = 1
  },
  { deep: true },
)

const queryPayload = computed<LedgerTransactionQuery>(() => ({
  q: filterModel.value.q.trim() || undefined,
  month: dateFilter.value ? undefined : (filterModel.value.month || undefined),
  date: dateFilter.value || undefined,
  documentId: documentIdFilter.value,
  category: filterModel.value.category || undefined,
  platform: filterModel.value.platform || undefined,
  direction: (filterModel.value.direction || undefined) as LedgerTransactionQuery['direction'],
  status: (filterModel.value.status || undefined) as LedgerTransactionQuery['status'],
  page: page.value,
  pageSize: pageSize.value,
}))

const {
  data: listData,
  isLoading: listLoading,
  isFetching: listFetching,
  error: listError,
  refetch: refetchList,
} = useQuery({
  queryKey: computed(() => LEDGER_QUERY_KEYS.transactions(queryPayload.value)),
  queryFn: () => fetchLedgerTransactions(queryPayload.value),
  placeholderData: keepPreviousData,
  enabled: computed(() => activeView.value === 'all'),
})

const { data: overviewData } = useQuery({
  queryKey: LEDGER_QUERY_KEYS.overview,
  queryFn: fetchLedgerOverview,
})

const { data: appOverviewData } = useQuery({
  queryKey: QUERY_KEYS.overview,
  queryFn: fetchOverview,
})

const { data: catData } = useQuery({
  queryKey: LEDGER_QUERY_KEYS.categories,
  queryFn: fetchLedgerCategories,
})

// ==================== 2. 待确认归类队列 ====================
const draftCategory = reactive<Record<number, string>>({})

const { data: pendingData, isLoading: pendingLoading, error: pendingError, refetch: refetchPending } = useQuery({
  queryKey: LEDGER_QUERY_KEYS.pending,
  queryFn: fetchLedgerPending,
  enabled: computed(() => activeView.value === 'pending'),
})

// ==================== 3. 划转与还款列表 ====================
const expandedTransferId = ref<number | null>(null)

const { data: transfersData, isLoading: transfersLoading, error: transfersError, refetch: refetchTransfers } = useQuery({
  queryKey: LEDGER_QUERY_KEYS.transfers,
  queryFn: fetchLedgerTransfers,
  enabled: computed(() => activeView.value === 'transfers'),
})

const { data: expandedTransferDetail, isLoading: expandedTransferLoading } = useQuery({
  queryKey: computed(() => LEDGER_QUERY_KEYS.txDetail(expandedTransferId.value)),
  queryFn: () => fetchLedgerTransactionDetail(expandedTransferId.value!),
  enabled: computed(() => activeView.value === 'transfers' && expandedTransferId.value !== null),
})

// ==================== 共享交易详情抽屉 ====================
const { data: selectedTxDetail, isLoading: detailLoading } = useQuery({
  queryKey: computed(() => LEDGER_QUERY_KEYS.txDetail(selectedTxId.value)),
  queryFn: () => fetchLedgerTransactionDetail(selectedTxId.value!),
  enabled: computed(() => selectedTxId.value !== null),
})

const categories = computed(() => catData.value?.items ?? [])
const categoryGroups = computed(() => buildLedgerCategoryGroups(categories.value))
const monthOptions = computed(() =>
  [...(overviewData.value?.monthly ?? [])].reverse().map((m) => ({ value: m.month, label: m.month })),
)

const filterFields = computed<FilterFieldDef[]>(() => [
  { key: 'q', type: 'search', placeholder: '搜索对方、商品或摘要…', span: 2 },
  {
    key: 'month',
    type: 'select',
    options: [{ value: '', label: '全部月份' }, ...monthOptions.value],
  },
  {
    key: 'category',
    type: 'grouped-select',
    placeholder: '筛选类目',
    clearLabel: '全部类目',
    layout: 'dual',
    recentKey: 'ledger-category',
    groups: categoryGroups.value,
  },
  {
    key: 'platform',
    type: 'select',
    options: [
      { value: '', label: '全部平台' },
      { value: 'alipay', label: '支付宝' },
      { value: 'wechat', label: '微信支付' },
      { value: 'bank_debit', label: '储蓄卡' },
      { value: 'cmb_credit', label: '招行信用卡' },
      { value: 'icbc_credit', label: '工行信用卡' },
      { value: 'bank', label: '银行卡（历史）' },
      { value: 'jd', label: '京东' },
      { value: 'meituan', label: '美团' },
    ],
  },
  {
    key: 'status',
    type: 'select',
    options: [
      { value: '', label: '全部状态' },
      { value: 'confirmed', label: '已确认' },
      { value: 'pending', label: '待确认' },
      { value: 'duplicate', label: '已标记重复' },
    ],
  },
])

const totalPages = computed(() =>
  listData.value ? Math.max(1, Math.ceil(listData.value.total / listData.value.pageSize)) : 1,
)

const paginationItems = computed(() => buildPaginationItems(page.value, totalPages.value))

const pageRange = computed(() =>
  getPageRange(page.value, listData.value?.pageSize ?? pageSize.value, listData.value?.total ?? 0),
)

function goToPage(nextPage: number) {
  const clamped = Math.min(totalPages.value, Math.max(1, nextPage))
  if (clamped === page.value) return
  page.value = clamped
  const anchor = txTableTopRef.value
  if (anchor && anchor.getBoundingClientRect().top < 16) {
    anchor.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }
}

const pendingCount = computed(() =>
  activeView.value === 'pending'
    ? (pendingData.value?.count ?? overviewData.value?.pendingCount ?? appOverviewData.value?.pendingConfirmCount ?? 0)
    : (overviewData.value?.pendingCount ?? appOverviewData.value?.pendingConfirmCount ?? pendingData.value?.count ?? 0),
)

const activeError = computed(() => {
  if (activeView.value === 'pending') return pendingError.value
  if (activeView.value === 'transfers') return transfersError.value
  return listError.value
})

function retryActive() {
  if (activeView.value === 'pending') return refetchPending()
  if (activeView.value === 'transfers') return refetchTransfers()
  return refetchList()
}

// ==================== Mutations ====================
const patchMutation = useMutation({
  mutationFn: ({ txId, body }: { txId: number; body: Parameters<typeof patchLedgerTransaction>[1] }) =>
    patchLedgerTransaction(txId, body),
  onSuccess: () => {
    showNotice('pine', '已保存交易修改')
    markingDupTxId.value = null
    dupTargetInput.value = ''
    invalidateLedger()
  },
  onError: (err) => {
    showNotice('rust', getErrorMessage(err))
  },
})

const confirmMutation = useMutation({
  mutationFn: async ({
    txId,
    currentCategory,
    nextCategory,
  }: {
    txId: number
    currentCategory?: string
    nextCategory?: string
  }) => {
    if (nextCategory && nextCategory !== currentCategory) {
      return patchLedgerTransaction(txId, { category: nextCategory, confirmed: true })
    }
    return confirmLedgerTransaction(txId)
  },
  onSuccess: () => {
    showNotice('pine', '已确认归类')
    invalidateLedger()
  },
  onError: (err) => {
    showNotice('rust', getErrorMessage(err))
  },
})

function resetFilters() {
  filterModel.value = { q: '', month: '', category: '', platform: '', direction: '', status: '' }
  dateFilter.value = ''
}

function openMarkDup(txId: number) {
  markingDupTxId.value = txId
  const items = listData.value?.items ?? []
  const idx = items.findIndex((t) => t.id === txId)
  const neighbor = items[idx + 1] ?? items[idx - 1]
  dupTargetInput.value = neighbor ? String(neighbor.id) : ''
}

function submitMarkDup(txId: number) {
  const dupOf = Number(dupTargetInput.value)
  if (!Number.isInteger(dupOf) || dupOf <= 0 || dupOf === txId) {
    showNotice('rust', '请输入有效的主交易编号（且不能是本笔自身）')
    return
  }
  patchMutation.mutate({ txId, body: { duplicateOf: dupOf } })
}

function selectedCatFor(txId: number, fallback: string): string {
  return draftCategory[txId] ?? fallback
}

const viewTabs = computed(() => [
  { key: 'all' as const, label: '全部明细', icon: ReceiptText, badge: 0 },
  { key: 'pending' as const, label: '待确认归类', icon: CheckSquare, badge: pendingCount.value },
  { key: 'transfers' as const, label: '划转与还款', icon: ArrowLeftRight, badge: 0 },
])
</script>

<template>
  <PageFrame
    eyebrow="收支账本 · 交易明细与核验"
    title="交易明细"
    subtitle="统一承载全量流水检索、待确认逐条核验与划转还款关系链，支持原位改类目、确认、标重复与备注"
    :error="activeError"
    :notice="notice"
    @retry="retryActive()"
    @dismiss-notice="dismissNotice"
  >
    <!-- 顶部视图分段切换（合并原明细 / 待确认 / 划转还款三页） -->
    <div class="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border bg-surface p-1.5 shadow-[var(--shadow-card)]">
      <div class="flex items-center gap-1 overflow-x-auto no-scrollbar">
        <button
          v-for="tab in viewTabs"
          :key="tab.key"
          type="button"
          class="inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-xs font-medium whitespace-nowrap transition-colors cursor-pointer"
          :class="
            activeView === tab.key
              ? 'bg-pine text-surface shadow-2xs'
              : 'text-ink-secondary hover:text-ink hover:bg-surface-muted/70'
          "
          @click="switchView(tab.key)"
        >
          <component :is="tab.icon" class="h-3.5 w-3.5 shrink-0" />
          <span>{{ tab.label }}</span>
          <span
            v-if="tab.badge > 0"
            class="num rounded-full px-1.5 py-0.2 text-[10.5px] font-semibold leading-4"
            :class="activeView === tab.key ? 'bg-surface/20 text-surface' : 'bg-amber-soft text-amber'"
          >
            {{ tab.badge }}
          </span>
        </button>
      </div>

      <span class="hidden sm:inline text-xs text-ink-muted pr-2">
        <template v-if="activeView === 'pending'">剩余 {{ pendingCount }} 笔待人工核验</template>
        <template v-else-if="activeView === 'transfers'">账户间内部资金流转与还款（不计收支）</template>
        <template v-else>支持原位改类目、确认与关系链溯源</template>
      </span>
    </div>

    <!-- ==================== 视图 A：全部交易明细 ==================== -->
    <template v-if="activeView === 'all'">
      <FilterBar
        v-model="filterModel"
        :fields="filterFields"
        show-reset
        @reset="resetFilters"
      >
        <template #extra>
          <select
            :value="filterModel.direction"
            class="rounded-lg border border-border bg-canvas px-2.5 py-2 text-xs text-ink focus:outline-none focus:border-pine cursor-pointer"
            @change="filterModel = { ...filterModel, direction: ($event.target as HTMLSelectElement).value }"
          >
            <option value="">全部方向</option>
            <option value="expense">支出</option>
            <option value="income">收入</option>
            <option value="transfer">划转还款</option>
            <option value="excluded">已排除</option>
          </select>
        </template>
      </FilterBar>

      <div v-if="dateFilter" class="flex items-center gap-2 text-xs">
        <StatusBadge tone="indigo">已限定单日：{{ dateFilter }}</StatusBadge>
        <button type="button" class="text-pine hover:underline cursor-pointer" @click="dateFilter = ''">
          清除单日限定
        </button>
      </div>

      <div ref="txTableTopRef" class="scroll-mt-16 lg:scroll-mt-4">
        <SurfaceCard :padded="false">
          <div class="px-4 py-3 sm:px-5 border-b border-border flex flex-wrap items-center justify-between gap-2 text-xs text-ink-muted">
            <span>
              共 <strong class="num text-ink">{{ listData?.total ?? 0 }}</strong> 笔交易
              <template v-if="pageRange.end > 0">
                · 当前第 <span class="num text-ink">{{ pageRange.start }}–{{ pageRange.end }}</span> 笔
              </template>
            </span>
            <div class="inline-flex items-center gap-2">
              <label for="ledger-page-size" class="text-ink-muted">每页显示</label>
              <select
                id="ledger-page-size"
                v-model.number="pageSize"
                class="num rounded-md border border-border bg-canvas px-2 py-1 text-xs text-ink cursor-pointer"
              >
                <option :value="20">20 条/页</option>
                <option :value="50">50 条/页</option>
                <option :value="100">100 条/页</option>
              </select>
            </div>
          </div>

        <div v-if="listLoading && !listData" class="p-8 text-center text-sm text-ink-muted">正在加载交易明细…</div>
        <div v-else-if="!listData || listData.items.length === 0" class="p-10 text-center text-sm text-ink-muted">
          当前筛选条件下没有交易记录
        </div>

        <div
          v-else
          class="w-full overflow-x-auto transition-opacity duration-150"
          :class="listFetching ? 'opacity-70' : 'opacity-100'"
        >
          <table class="w-full min-w-[860px] border-collapse text-left text-[13px]">
            <thead>
              <tr class="bg-surface-muted/85 text-xs font-medium text-ink-secondary border-b border-border">
                <th class="py-2.5 pl-4 sm:pl-5 pr-3">ID / 时间</th>
                <th class="py-2.5 px-3">对方与商品摘要</th>
                <th class="py-2.5 px-3">类目（原位修改）</th>
                <th class="py-2.5 px-3">平台 / 支付方式</th>
                <th class="py-2.5 px-3 text-right">金额</th>
                <th class="py-2.5 pl-3 pr-4 sm:pr-5 text-right">操作</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-border">
              <template v-for="tx in listData.items" :key="tx.id">
                <tr
                  class="transition-colors"
                  :class="[
                    tx.status === 'duplicate'
                      ? 'opacity-60 bg-rust-soft/20'
                      : tx.aaParentId
                        ? 'opacity-65 bg-pine-soft/15 hover:bg-surface-hover'
                        : 'hover:bg-surface-hover',
                    selectedTxId === tx.id ? 'bg-pine-soft/35' : '',
                  ]"
                >
                  <td class="py-2.5 pl-4 sm:pl-5 pr-3 num text-xs text-ink-secondary whitespace-nowrap">
                    <div class="text-ink">{{ tx.date }} <span class="text-ink-muted">{{ tx.time }}</span></div>
                    <div class="text-[11px] text-ink-muted">#{{ tx.id }}</div>
                  </td>
                  <td class="py-2.5 px-3 max-w-[260px]">
                    <div class="flex items-center gap-1.5 flex-wrap">
                      <span
                        class="font-medium text-ink truncate"
                        :class="tx.status === 'duplicate' || tx.aaParentId ? 'line-through' : ''"
                      >
                        {{ tx.counterparty || tx.summary }}
                      </span>
                      <StatusBadge v-if="tx.status === 'pending'" tone="amber">待确认</StatusBadge>
                      <StatusBadge v-if="tx.status === 'duplicate'" tone="rust">重复</StatusBadge>
                      <button
                        v-if="tx.tripId && tx.tripName"
                        type="button"
                        class="cursor-pointer"
                        @click="router.push({ path: MODULE_PATHS.ledgerTrips, query: { tripId: String(tx.tripId) } })"
                      >
                        <StatusBadge tone="indigo">{{ tx.tripName }}</StatusBadge>
                      </button>
                      <StatusBadge v-if="(tx.aaOffsetCount ?? 0) > 0" tone="pine">
                        AA实付 · 回款{{ tx.aaOffsetCount }}笔
                      </StatusBadge>
                      <button
                        v-if="tx.aaParentId"
                        type="button"
                        class="cursor-pointer"
                        @click="selectedTxId = tx.aaParentId"
                      >
                        <StatusBadge tone="pine">AA回款 → #{{ tx.aaParentId }}</StatusBadge>
                      </button>
                    </div>
                    <div class="text-xs text-ink-muted truncate mt-0.5">{{ tx.item || tx.summary }}</div>
                  </td>
                  <td class="py-2.5 px-3">
                    <GroupedSelect
                      :model-value="tx.category || ''"
                      :groups="categoryGroups"
                      layout="dual"
                      size="xs"
                      recent-key="ledger-category"
                      placeholder="未分类"
                      :title="`修改类目 · ${tx.counterparty || tx.summary}`"
                      trigger-class="max-w-[164px]"
                      @update:model-value="
                        patchMutation.mutate({
                          txId: tx.id,
                          body: { category: String($event ?? '') },
                        })
                      "
                    />
                  </td>
                  <td class="py-2.5 px-3 text-xs text-ink-secondary whitespace-nowrap">
                    <div>{{ tx.platformLabel }}</div>
                    <div class="text-ink-muted">{{ tx.payMethod || '—' }}</div>
                  </td>
                  <td
                    class="py-2.5 px-3 text-right num font-semibold whitespace-nowrap"
                    :class="tx.amountYuan > 0 ? 'text-pine' : 'text-ink'"
                  >
                    <template v-if="tx.netAmountYuan !== null && tx.netAmountYuan !== undefined">
                      <div>{{ formatCurrency(tx.netAmountYuan, { showSign: true }) }}</div>
                      <div class="text-[11px] font-normal text-ink-muted">
                        <span class="line-through">{{ formatCurrency(tx.amountYuan, { showSign: true }) }}</span>
                        <span class="text-pine ml-1">抵{{ formatCurrency(tx.aaOffsetYuan ?? 0) }}</span>
                      </div>
                    </template>
                    <template v-else>
                      {{ formatCurrency(tx.amountYuan, { showSign: true }) }}
                    </template>
                  </td>
                  <td class="py-2.5 pl-3 pr-4 sm:pr-5 text-right whitespace-nowrap">
                    <div class="inline-flex items-center justify-end gap-1.5">
                      <button
                        v-if="tx.status === 'pending'"
                        type="button"
                        class="inline-flex items-center gap-1 rounded-md bg-pine px-2 py-1 text-xs font-medium text-surface hover:bg-pine-hover cursor-pointer disabled:opacity-50"
                        :disabled="confirmMutation.isPending.value"
                        @click="confirmMutation.mutate({ txId: tx.id })"
                      >
                        <Check class="h-3 w-3" />
                        确认
                      </button>
                      <button
                        type="button"
                        class="inline-flex items-center gap-1 rounded-md border px-2 py-1 text-xs transition-colors cursor-pointer"
                        :class="
                          selectedTxId === tx.id
                            ? 'border-pine bg-pine-soft text-pine font-medium'
                            : 'border-border bg-canvas text-ink-secondary hover:text-ink'
                        "
                        @click="selectedTxId = tx.id"
                      >
                        <Link2 class="h-3 w-3" />
                        详情关系
                      </button>
                      <button
                        v-if="tx.status === 'duplicate'"
                        type="button"
                        class="inline-flex items-center gap-1 rounded-md border border-pine/35 bg-pine-soft px-2 py-1 text-xs text-pine cursor-pointer"
                        @click="patchMutation.mutate({ txId: tx.id, body: { clearDup: true } })"
                      >
                        <CopyCheck class="h-3 w-3" />
                        撤销重复
                      </button>
                      <button
                        v-else
                        type="button"
                        class="inline-flex items-center gap-1 rounded-md border border-border bg-canvas px-2 py-1 text-xs text-ink-secondary hover:border-rust/40 hover:text-rust cursor-pointer"
                        @click="openMarkDup(tx.id)"
                      >
                        <CopyX class="h-3 w-3" />
                        标重复
                      </button>
                    </div>
                  </td>
                </tr>

                <tr v-if="markingDupTxId === tx.id" class="bg-amber-soft/50">
                  <td colspan="6" class="px-4 sm:px-5 py-2.5 text-xs">
                    <div class="flex flex-wrap items-center gap-2">
                      <span class="text-ink font-medium">将 #{{ tx.id }} 标记为重复，指向主交易 ID：</span>
                      <input
                        v-model="dupTargetInput"
                        type="number"
                        placeholder="如 123"
                        class="num w-28 rounded-md border border-border bg-surface px-2 py-1 text-xs text-ink"
                      />
                      <button
                        type="button"
                        class="rounded-md bg-rust px-2.5 py-1 text-xs font-medium text-surface cursor-pointer"
                        @click="submitMarkDup(tx.id)"
                      >
                        确认标记
                      </button>
                      <button
                        type="button"
                        class="rounded-md border border-border bg-surface px-2.5 py-1 text-xs text-ink-secondary cursor-pointer"
                        @click="markingDupTxId = null"
                      >
                        取消
                      </button>
                    </div>
                  </td>
                </tr>
              </template>
            </tbody>
          </table>
        </div>

        <nav
          v-if="listData && listData.total > 0"
          aria-label="交易明细分页"
          class="px-4 py-3 sm:px-5 border-t border-border bg-surface-muted/35 flex flex-wrap items-center justify-between gap-3 text-xs text-ink-muted"
        >
          <span>
            第 <strong class="num text-ink">{{ page }} / {{ totalPages }}</strong> 页 · 共
            <span class="num text-ink">{{ listData.total }}</span> 笔
          </span>
          <div class="inline-flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              class="h-8 px-2.5 rounded-md border border-border bg-canvas text-ink hover:bg-surface-hover disabled:opacity-40 disabled:cursor-not-allowed cursor-pointer inline-flex items-center gap-0.5 transition-colors"
              :disabled="page <= 1"
              @click="goToPage(page - 1)"
            >
              <ChevronLeft class="h-3.5 w-3.5" />
              上一页
            </button>
            <template v-for="(item, idx) in paginationItems" :key="`${item}-${idx}`">
              <span
                v-if="item === 'ellipsis'"
                class="px-1.5 text-ink-muted select-none"
                aria-hidden="true"
              >
                …
              </span>
              <button
                v-else
                type="button"
                class="num h-8 min-w-8 px-2 rounded-md border text-xs transition-colors cursor-pointer"
                :class="
                  item === page
                    ? 'border-pine bg-pine text-surface font-semibold shadow-2xs'
                    : 'border-border bg-canvas text-ink hover:bg-surface-hover'
                "
                :aria-current="item === page ? 'page' : undefined"
                @click="goToPage(item)"
              >
                {{ item }}
              </button>
            </template>
            <button
              type="button"
              class="h-8 px-2.5 rounded-md border border-border bg-canvas text-ink hover:bg-surface-hover disabled:opacity-40 disabled:cursor-not-allowed cursor-pointer inline-flex items-center gap-0.5 transition-colors"
              :disabled="page >= totalPages"
              @click="goToPage(page + 1)"
            >
              下一页
              <ChevronRight class="h-3.5 w-3.5" />
            </button>
          </div>
        </nav>
      </SurfaceCard>
      </div>
    </template>

    <!-- ==================== 视图 B：待确认归类队列 ==================== -->
    <template v-else-if="activeView === 'pending'">
      <div v-if="pendingLoading && !pendingData" class="py-10 text-center text-xs text-ink-muted">
        正在加载待确认归类队列…
      </div>

      <SurfaceCard v-else-if="!pendingData || pendingData.items.length === 0" class="py-12 text-center">
        <CheckCircle2 class="h-9 w-9 text-pine mx-auto mb-2.5" />
        <div class="text-base font-semibold text-ink">全部交易已确认归类</div>
        <p class="text-xs text-ink-muted mt-1">当前没有待人工复核的条目，可切回「全部明细」或前往「导入与规则」。</p>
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
            <GroupedSelect
              :model-value="selectedCatFor(tx.id, tx.category || '')"
              :groups="categoryGroups"
              layout="dual"
              size="sm"
              recent-key="ledger-category"
              show-group-in-trigger
              placeholder="选择类目"
              :title="`选择类目 · ${tx.counterparty || tx.summary}`"
              trigger-class="min-w-[156px]"
              @update:model-value="draftCategory[tx.id] = String($event ?? '')"
            />

            <button
              type="button"
              class="inline-flex items-center gap-1 rounded-lg border border-border bg-canvas px-3 py-2 text-xs text-ink-secondary hover:text-ink cursor-pointer"
              @click="selectedTxId = tx.id"
            >
              <Link2 class="h-3.5 w-3.5" />
              详情
            </button>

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
    </template>

    <!-- ==================== 视图 C：划转与还款 ==================== -->
    <template v-else>
      <div v-if="transfersLoading && !transfersData" class="py-10 text-center text-xs text-ink-muted">
        正在加载划转与还款记录…
      </div>

      <template v-else-if="transfersData">
        <div class="grid grid-cols-1 sm:grid-cols-3 gap-4">
          <MetricCard label="划转与还款总笔数" :value="`${transfersData.count} 笔`" />
          <MetricCard label="资金转出合计" :value="formatCurrency(transfersData.outYuan)" value-class="text-indigo" />
          <MetricCard label="资金转入合计" :value="formatCurrency(transfersData.inYuan)" value-class="text-pine" />
        </div>

        <SurfaceCard v-if="transfersData.items.length === 0" class="py-10 text-center text-sm text-ink-muted">
          暂无划转与还款记录
        </SurfaceCard>

        <div v-else class="space-y-3">
          <SurfaceCard v-for="tr in transfersData.items" :key="tr.id" :padded="false">
            <button
              type="button"
              class="w-full p-4 sm:p-5 text-left flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 hover:bg-surface-hover/70 transition-colors cursor-pointer"
              @click="expandedTransferId = expandedTransferId === tr.id ? null : tr.id"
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
                  :is="expandedTransferId === tr.id ? ChevronUp : ChevronDown"
                  class="h-4 w-4 text-ink-muted"
                />
              </div>
            </button>

            <div v-if="expandedTransferId === tr.id" class="px-4 sm:px-5 pb-4 pt-3 border-t border-border bg-canvas/55">
              <div class="flex items-center justify-between gap-2 mb-2">
                <span class="text-xs font-medium text-ink-secondary">关联交易关系链</span>
                <button
                  type="button"
                  class="text-xs text-pine hover:underline cursor-pointer"
                  @click="selectedTxId = tr.id"
                >
                  打开详情与备注
                </button>
              </div>
              <div v-if="expandedTransferLoading" class="text-xs text-ink-muted py-2">正在查询关联关系…</div>
              <div
                v-else-if="!expandedTransferDetail?.links || expandedTransferDetail.links.length === 0"
                class="text-xs text-ink-muted py-2"
              >
                该笔记录暂无显式关联的子交易或还款配对。
              </div>
              <ul v-else class="divide-y divide-border/80">
                <li
                  v-for="(item, idx) in expandedTransferDetail.links"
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
    </template>

    <!-- 共享交易详情、备注编辑与关系链抽屉 -->
    <LedgerTxDetailDrawer
      :open="selectedTxId !== null"
      :tx="selectedTxDetail"
      :loading="detailLoading"
      :saving-note="patchMutation.isPending.value"
      @close="selectedTxId = null"
      @save-note="(txId, note) => patchMutation.mutate({ txId, body: { note } })"
      @select-tx="(txId) => (selectedTxId = txId)"
      @aa-changed="(msg) => showNotice('pine', msg)"
    />
  </PageFrame>
</template>
