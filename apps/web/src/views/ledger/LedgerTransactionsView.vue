<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { useMutation, useQuery } from '@tanstack/vue-query'
import { ChevronLeft, ChevronRight, CopyCheck, CopyX, Link2 } from 'lucide-vue-next'
import {
  fetchLedgerCategories,
  fetchLedgerOverview,
  fetchLedgerTransactionDetail,
  fetchLedgerTransactions,
  getErrorMessage,
  patchLedgerTransaction,
  type LedgerTransactionQuery,
} from '@/api'
import { LEDGER_QUERY_KEYS, useLedgerMutations } from '@/composables/useLedgerMutations'
import PageFrame from '@/framework/components/PageFrame.vue'
import FilterBar, { type FilterFieldDef } from '@/framework/components/FilterBar.vue'
import DetailDrawer from '@/framework/components/DetailDrawer.vue'
import SurfaceCard from '@/components/ui/SurfaceCard.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import { formatCurrency } from '@/utils/format'

const route = useRoute()
const { invalidateLedger } = useLedgerMutations()

const filterModel = ref<Record<string, string>>({
  q: '',
  month: (route.query.month as string) || '',
  category: (route.query.category as string) || '',
  platform: '',
  direction: '',
  status: '',
})

const dateFilter = ref<string>((route.query.date as string) || '')
const page = ref(1)
const pageSize = ref(20)
const selectedTxId = ref<number | null>(null)
const notice = ref<{ tone: 'pine' | 'rust'; text: string } | null>(null)
const dupTargetInput = ref<string>('')
const markingDupTxId = ref<number | null>(null)
const noteDraft = ref<string>('')

watch(
  () => [filterModel.value, dateFilter.value, pageSize.value],
  () => {
    page.value = 1
  },
  { deep: true },
)

const queryPayload = computed<LedgerTransactionQuery>(() => ({
  q: filterModel.value.q.trim() || undefined,
  month: dateFilter.value ? undefined : (filterModel.value.month || undefined),
  date: dateFilter.value || undefined,
  category: filterModel.value.category || undefined,
  platform: filterModel.value.platform || undefined,
  direction: (filterModel.value.direction || undefined) as LedgerTransactionQuery['direction'],
  status: (filterModel.value.status || undefined) as LedgerTransactionQuery['status'],
  page: page.value,
  pageSize: pageSize.value,
}))

const { data: listData, isLoading, error, refetch } = useQuery({
  queryKey: computed(() => LEDGER_QUERY_KEYS.transactions(queryPayload.value)),
  queryFn: () => fetchLedgerTransactions(queryPayload.value),
})

const { data: overviewData } = useQuery({
  queryKey: LEDGER_QUERY_KEYS.overview,
  queryFn: fetchLedgerOverview,
})

const { data: catData } = useQuery({
  queryKey: LEDGER_QUERY_KEYS.categories,
  queryFn: fetchLedgerCategories,
})

const { data: selectedTxDetail, isLoading: detailLoading } = useQuery({
  queryKey: computed(() => LEDGER_QUERY_KEYS.txDetail(selectedTxId.value)),
  queryFn: () => fetchLedgerTransactionDetail(selectedTxId.value!),
  enabled: computed(() => selectedTxId.value !== null),
})

watch(selectedTxDetail, (val) => {
  if (val) noteDraft.value = val.note || ''
})

const categories = computed(() => catData.value?.items ?? [])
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
    type: 'select',
    options: [{ value: '', label: '全部类目' }, ...categories.value.map((c) => ({ value: c.name, label: c.name }))],
  },
  {
    key: 'platform',
    type: 'select',
    options: [
      { value: '', label: '全部平台' },
      { value: 'alipay', label: '支付宝' },
      { value: 'wechat', label: '微信支付' },
      { value: 'bank', label: '银行卡' },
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

const patchMutation = useMutation({
  mutationFn: ({ txId, body }: { txId: number; body: Parameters<typeof patchLedgerTransaction>[1] }) =>
    patchLedgerTransaction(txId, body),
  onSuccess: () => {
    notice.value = { tone: 'pine', text: '已保存交易修改' }
    markingDupTxId.value = null
    dupTargetInput.value = ''
    invalidateLedger()
  },
  onError: (err) => {
    notice.value = { tone: 'rust', text: getErrorMessage(err) }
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
    notice.value = { tone: 'rust', text: '请输入有效的主交易编号（且不能是本笔自身）' }
    return
  }
  patchMutation.mutate({ txId, body: { duplicateOf: dupOf } })
}
</script>

<template>
  <PageFrame
    eyebrow="Ledger · Transactions"
    title="交易明细"
    subtitle="支持关键词搜索、月份/类目/平台/状态多维筛选、原位改类目、标记/撤销重复、查看关系链与编辑备注"
    :error="error"
    :notice="notice"
    @retry="refetch()"
    @dismiss-notice="notice = null"
  >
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

    <SurfaceCard :padded="false">
      <div class="px-4 py-3 sm:px-5 border-b border-border flex flex-wrap items-center justify-between gap-2 text-xs text-ink-muted">
        <span>
          共 <strong class="num text-ink">{{ listData?.total ?? 0 }}</strong> 笔交易 · 第
          <span class="num text-ink">{{ page }} / {{ totalPages }}</span> 页
        </span>
        <div class="inline-flex flex-wrap items-center gap-2">
          <select
            v-model.number="pageSize"
            class="num rounded-md border border-border bg-canvas px-2 py-1 text-xs text-ink cursor-pointer"
          >
            <option :value="20">20 条/页</option>
            <option :value="50">50 条/页</option>
            <option :value="100">100 条/页</option>
          </select>
          <button
            type="button"
            class="h-7 px-2 rounded-md border border-border bg-canvas text-ink disabled:opacity-40 cursor-pointer inline-flex items-center"
            :disabled="page <= 1"
            @click="page -= 1"
          >
            <ChevronLeft class="h-3.5 w-3.5" />
            上一页
          </button>
          <button
            type="button"
            class="h-7 px-2 rounded-md border border-border bg-canvas text-ink disabled:opacity-40 cursor-pointer inline-flex items-center"
            :disabled="page >= totalPages"
            @click="page += 1"
          >
            下一页
            <ChevronRight class="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      <div v-if="isLoading" class="p-8 text-center text-sm text-ink-muted">正在加载交易明细…</div>
      <div v-else-if="!listData || listData.items.length === 0" class="p-10 text-center text-sm text-ink-muted">
        当前筛选条件下没有交易记录
      </div>

      <div v-else class="w-full overflow-x-auto">
        <table class="w-full min-w-[820px] border-collapse text-left text-[13px]">
          <thead>
            <tr class="bg-surface-muted/85 text-xs font-medium text-ink-secondary border-b border-border">
              <th class="py-2.5 pl-4 sm:pl-5 pr-3">ID / 时间</th>
              <th class="py-2.5 px-3">对方与商品摘要</th>
              <th class="py-2.5 px-3">类目（原位修改）</th>
              <th class="py-2.5 px-3">平台 / 支付方式</th>
              <th class="py-2.5 px-3 text-right">金额</th>
              <th class="py-2.5 pl-3 pr-4 sm:pr-5 text-right">关系与重复</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-border">
            <template v-for="tx in listData.items" :key="tx.id">
              <tr
                class="transition-colors"
                :class="[
                  tx.status === 'duplicate' ? 'opacity-60 bg-rust-soft/20' : 'hover:bg-surface-hover',
                  selectedTxId === tx.id ? 'bg-pine-soft/35' : '',
                ]"
              >
                <td class="py-2.5 pl-4 sm:pl-5 pr-3 num text-xs text-ink-secondary whitespace-nowrap">
                  <div class="text-ink">{{ tx.date }} <span class="text-ink-muted">{{ tx.time }}</span></div>
                  <div class="text-[11px] text-ink-muted">#{{ tx.id }}</div>
                </td>
                <td class="py-2.5 px-3 max-w-[260px]">
                  <div class="flex items-center gap-1.5">
                    <span class="font-medium text-ink truncate" :class="tx.status === 'duplicate' ? 'line-through' : ''">
                      {{ tx.counterparty || tx.summary }}
                    </span>
                    <StatusBadge v-if="tx.status === 'pending'" tone="amber">待确认</StatusBadge>
                    <StatusBadge v-if="tx.status === 'duplicate'" tone="rust">重复</StatusBadge>
                  </div>
                  <div class="text-xs text-ink-muted truncate mt-0.5">{{ tx.item || tx.summary }}</div>
                </td>
                <td class="py-2.5 px-3">
                  <select
                    :value="tx.category || ''"
                    class="rounded-md border border-border bg-canvas px-2 py-1 text-xs text-ink focus:outline-none focus:border-pine cursor-pointer max-w-[150px]"
                    @change="
                      patchMutation.mutate({
                        txId: tx.id,
                        body: { category: ($event.target as HTMLSelectElement).value },
                      })
                    "
                  >
                    <option v-if="!tx.category" value="">未分类</option>
                    <option v-for="cat in categories" :key="cat.name" :value="cat.name">
                      {{ cat.name }}
                    </option>
                  </select>
                </td>
                <td class="py-2.5 px-3 text-xs text-ink-secondary whitespace-nowrap">
                  <div>{{ tx.platformLabel }}</div>
                  <div class="text-ink-muted">{{ tx.payMethod || '—' }}</div>
                </td>
                <td
                  class="py-2.5 px-3 text-right num font-semibold whitespace-nowrap"
                  :class="tx.amountYuan > 0 ? 'text-pine' : 'text-ink'"
                >
                  {{ formatCurrency(tx.amountYuan, { showSign: true }) }}
                </td>
                <td class="py-2.5 pl-3 pr-4 sm:pr-5 text-right whitespace-nowrap">
                  <div class="inline-flex items-center justify-end gap-1.5">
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
    </SurfaceCard>

    <!-- 详情、备注编辑与关系链抽屉 -->
    <DetailDrawer
      :open="selectedTxId !== null"
      :title="selectedTxDetail ? (selectedTxDetail.counterparty || selectedTxDetail.summary) : '交易详情'"
      :subtitle="selectedTxDetail ? `#${selectedTxDetail.id} · ${selectedTxDetail.txTime}` : ''"
      @close="selectedTxId = null"
    >
      <div v-if="detailLoading || !selectedTxDetail" class="py-10 text-center text-xs text-ink-muted">
        正在拉取交易关系网…
      </div>

      <template v-else>
        <dl class="space-y-2.5 text-xs">
          <div class="flex justify-between gap-2">
            <dt class="text-ink-muted">金额</dt>
            <dd class="num font-semibold text-ink">
              {{ formatCurrency(selectedTxDetail.amountYuan, { showSign: true }) }}
            </dd>
          </div>
          <div class="flex justify-between gap-2">
            <dt class="text-ink-muted">平台 / 支付方式</dt>
            <dd class="text-ink">{{ selectedTxDetail.platformLabel }} / {{ selectedTxDetail.payMethod || '—' }}</dd>
          </div>
          <div class="flex justify-between gap-2">
            <dt class="text-ink-muted">分类依据</dt>
            <dd class="text-ink-secondary text-right">{{ selectedTxDetail.classifyBy || '—' }}</dd>
          </div>
          <div class="flex justify-between gap-2">
            <dt class="text-ink-muted">商品说明</dt>
            <dd class="text-ink-secondary text-right break-words max-w-[320px]">
              {{ selectedTxDetail.item || selectedTxDetail.summary }}
            </dd>
          </div>
          <div v-if="selectedTxDetail.duplicateOf" class="flex justify-between gap-2">
            <dt class="text-ink-muted">重复指向</dt>
            <dd class="num text-rust">#{{ selectedTxDetail.duplicateOf }}</dd>
          </div>
        </dl>

        <!-- 人工备注编辑 -->
        <div class="pt-3 border-t border-border space-y-2">
          <label class="block text-xs font-semibold text-ink">人工备注</label>
          <div class="flex gap-2">
            <input
              v-model="noteDraft"
              type="text"
              placeholder="补充说明（重算不丢失）"
              class="flex-1 rounded-lg border border-border bg-canvas px-2.5 py-1.5 text-xs text-ink focus:outline-none focus:border-pine"
            />
            <button
              type="button"
              class="rounded-lg bg-pine px-3 py-1.5 text-xs font-medium text-surface hover:bg-pine-hover cursor-pointer"
              @click="patchMutation.mutate({ txId: selectedTxDetail.id, body: { note: noteDraft } })"
            >
              保存备注
            </button>
          </div>
        </div>

        <!-- 关联关系网 -->
        <div class="pt-3 border-t border-border">
          <div class="text-xs font-semibold text-ink mb-2.5">
            关联关系（还款 / 退款对 / 分期 · {{ selectedTxDetail.links?.length ?? 0 }}）
          </div>
          <div
            v-if="!selectedTxDetail.links || selectedTxDetail.links.length === 0"
            class="rounded-lg bg-canvas p-3 text-xs text-ink-muted"
          >
            该笔交易暂无关联的还款、退款对或分期记录。
          </div>
          <ul v-else class="space-y-2.5">
            <li
              v-for="(rel, idx) in selectedTxDetail.links"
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
  </PageFrame>
</template>
