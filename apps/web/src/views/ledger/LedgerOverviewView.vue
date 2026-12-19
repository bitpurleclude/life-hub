<script setup lang="ts">
import { computed } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { useRouter } from 'vue-router'
import { ArrowRight } from 'lucide-vue-next'
import { fetchLedgerOverview } from '@/api'
import { LEDGER_QUERY_KEYS } from '@/composables/useLedgerMutations'
import PageFrame from '@/framework/components/PageFrame.vue'
import { MODULE_PATHS } from '@/framework/modules'
import SurfaceCard from '@/components/ui/SurfaceCard.vue'
import MetricCard from '@/components/ui/MetricCard.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import CashflowBarChart from '@/components/charts/CashflowBarChart.vue'
import { formatCurrency, formatPercent } from '@/utils/format'

const router = useRouter()

const { data, isLoading, error, refetch } = useQuery({
  queryKey: LEDGER_QUERY_KEYS.overview,
  queryFn: fetchLedgerOverview,
})

const chartColors = ['--chart-1', '--chart-2', '--chart-3', '--chart-4', '--chart-5', '--chart-6']

const netSavings = computed(() => data.value?.totals.netYuan ?? 0)
const savingsRate = computed(() => data.value?.totals.savingsRate ?? null)

function openMonth(month: string) {
  router.push({ path: MODULE_PATHS.ledgerMonthly, query: { month } })
}
</script>

<template>
  <PageFrame
    eyebrow="Ledger · Overview"
    title="收支总览"
    :subtitle="
      data
        ? `统计区间：${data.fromMonth ?? '—'} 至 ${data.toMonth ?? '—'} · 点击月度柱状图可进入单月分析`
        : '正在加载收支总览…'
    "
    :loading="isLoading && !data"
    :error="error"
    @retry="refetch()"
  >
    <template #actions>
      <button
        type="button"
        class="rounded-lg border border-border bg-surface px-3 py-2 text-xs font-medium text-ink hover:bg-surface-hover cursor-pointer"
        @click="router.push(MODULE_PATHS.ledgerTransactions)"
      >
        查看交易明细
      </button>
      <button
        type="button"
        class="rounded-lg bg-pine px-3.5 py-2 text-xs font-medium text-surface hover:bg-pine-hover cursor-pointer"
        @click="router.push(MODULE_PATHS.ledgerImport)"
      >
        导入账单
      </button>
    </template>

    <template v-if="data">
      <div class="grid grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4">
        <MetricCard
          label="区间总收入"
          :value="formatCurrency(data.totals.incomeYuan)"
          value-class="text-pine"
          :hint="
            data.totals.balanceClosingYuan !== null && data.totals.balanceClosingYuan !== undefined
              ? `期末参考余额 ${formatCurrency(data.totals.balanceClosingYuan)}`
              : '不含内部划转'
          "
        />
        <MetricCard
          label="区间总支出"
          :value="formatCurrency(data.totals.spendYuan)"
          value-class="text-rust"
          :hint="`划转对冲 ${formatCurrency(data.totals.transferOutYuan, { decimals: 0 })}`"
        />
        <MetricCard
          label="区间净结余"
          :value="formatCurrency(netSavings, { showSign: true })"
          :hint="savingsRate !== null ? `综合储蓄率 ${formatPercent(savingsRate)}` : '暂无收入记录'"
        />
        <MetricCard
          label="待确认归类"
          :value="`${data.pendingCount} 笔`"
          :value-class="data.pendingCount > 0 ? 'text-amber' : 'text-pine'"
        >
          <template #footer>
            <button
              type="button"
              class="inline-flex items-center gap-1 text-pine font-medium hover:underline cursor-pointer"
              @click="router.push(MODULE_PATHS.ledgerPending)"
            >
              前往逐条确认
              <ArrowRight class="h-3 w-3" />
            </button>
          </template>
        </MetricCard>
      </div>

      <div class="grid grid-cols-1 lg:grid-cols-12 gap-5">
        <SurfaceCard class="lg:col-span-7">
          <div class="flex items-center justify-between mb-3">
            <div>
              <h2 class="text-[15px] font-semibold text-ink">月度收支对照</h2>
              <p class="text-xs text-ink-muted mt-0.5">点击任意月份柱子进入当月详细分析</p>
            </div>
            <StatusBadge tone="pine">可点击钻取</StatusBadge>
          </div>
          <CashflowBarChart
            :data="data.monthly"
            :height="240"
            clickable
            @select-month="openMonth"
          />

          <div class="mt-4 pt-3 border-t border-border overflow-x-auto">
            <table class="w-full min-w-[440px] text-xs border-collapse">
              <thead>
                <tr class="text-ink-muted border-b border-border">
                  <th class="py-1.5 text-left font-medium">月份</th>
                  <th class="py-1.5 text-right font-medium">收入</th>
                  <th class="py-1.5 text-right font-medium">支出</th>
                  <th class="py-1.5 text-right font-medium">净结余</th>
                  <th class="py-1.5 text-right font-medium">笔数</th>
                </tr>
              </thead>
              <tbody class="divide-y divide-border/70">
                <tr
                  v-for="row in [...data.monthly].reverse()"
                  :key="row.month"
                  class="hover:bg-surface-hover cursor-pointer"
                  @click="openMonth(row.month)"
                >
                  <td class="py-2 num font-medium text-ink">{{ row.month }}</td>
                  <td class="py-2 num text-right text-pine">{{ formatCurrency(row.incomeYuan, { decimals: 0 }) }}</td>
                  <td class="py-2 num text-right text-rust">{{ formatCurrency(row.expenseYuan, { decimals: 0 }) }}</td>
                  <td class="py-2 num text-right font-medium text-ink">{{ formatCurrency(row.netYuan, { decimals: 0, showSign: true }) }}</td>
                  <td class="py-2 num text-right text-ink-muted">{{ row.txCount }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </SurfaceCard>

        <SurfaceCard class="lg:col-span-5 space-y-5">
          <div>
            <h2 class="text-[15px] font-semibold text-ink">分类支出汇总</h2>
            <p class="text-xs text-ink-muted mt-0.5">按支出金额降序，点击可筛选该类明细</p>
          </div>

          <ul class="space-y-3">
            <li
              v-for="(cat, idx) in data.byCategory"
              :key="cat.key"
              class="group cursor-pointer"
              @click="router.push({ path: MODULE_PATHS.ledgerTransactions, query: { category: cat.key } })"
            >
              <div class="flex items-center justify-between gap-2 text-xs mb-1">
                <div class="flex items-center gap-2 min-w-0">
                  <span
                    class="h-2.5 w-2.5 rounded-xs shrink-0"
                    :style="{ backgroundColor: `var(${chartColors[idx % chartColors.length]})` }"
                  />
                  <span class="font-medium text-ink group-hover:text-pine transition-colors truncate">{{ cat.label }}</span>
                  <span class="num text-ink-muted">{{ cat.count }} 笔</span>
                </div>
                <div class="num flex items-center gap-2.5 shrink-0">
                  <span class="text-ink-muted">{{ formatPercent(cat.ratio) }}</span>
                  <span class="font-semibold text-ink">{{ formatCurrency(cat.amountYuan) }}</span>
                </div>
              </div>
              <div class="h-1.5 w-full rounded-full bg-surface-muted overflow-hidden">
                <div
                  class="h-full rounded-full transition-all duration-200"
                  :style="{
                    width: `${Math.max(2, cat.ratio * 100)}%`,
                    backgroundColor: `var(${chartColors[idx % chartColors.length]})`,
                  }"
                />
              </div>
            </li>
          </ul>
        </SurfaceCard>
      </div>
    </template>
  </PageFrame>
</template>
