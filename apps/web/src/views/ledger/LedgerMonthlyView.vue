<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useQuery } from '@tanstack/vue-query'
import { TrendingDown, TrendingUp } from 'lucide-vue-next'
import { fetchLedgerMonth } from '@/api'
import { LEDGER_QUERY_KEYS } from '@/composables/useLedgerMutations'
import PageFrame from '@/framework/components/PageFrame.vue'
import SurfaceCard from '@/components/ui/SurfaceCard.vue'
import MetricCard from '@/components/ui/MetricCard.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import CategoryDonutChart from '@/components/charts/CategoryDonutChart.vue'
import { formatCurrency, formatMonthLabel, formatPercent, getCurrentYearMonth } from '@/utils/format'

const route = useRoute()
const router = useRouter()

const selectedMonth = ref<string>((route.query.month as string) || getCurrentYearMonth())
const hasUserPicked = ref<boolean>(Boolean(route.query.month))

watch(
  () => route.query.month,
  (m) => {
    if (typeof m === 'string' && m) {
      selectedMonth.value = m
      hasUserPicked.value = true
    }
  },
)

function changeMonth(m: string) {
  selectedMonth.value = m
  hasUserPicked.value = true
  router.replace({ query: { ...route.query, month: m } })
}

const { data, isLoading, error, refetch } = useQuery({
  queryKey: computed(() => LEDGER_QUERY_KEYS.month(selectedMonth.value)),
  queryFn: () => fetchLedgerMonth(selectedMonth.value),
})

watch(data, (val) => {
  if (!val || hasUserPicked.value) return
  if (val.availableMonths.length > 0 && !val.availableMonths.includes(selectedMonth.value)) {
    selectedMonth.value = val.availableMonths[val.availableMonths.length - 1]
  }
})

const chartColors = ['--chart-1', '--chart-2', '--chart-3', '--chart-4', '--chart-5', '--chart-6']

const donutSlices = computed(() =>
  (data.value?.byCategory ?? []).map((c, idx) => ({
    id: c.key,
    label: c.label,
    amount: c.amountYuan,
    ratio: c.ratio,
    colorToken: chartColors[idx % chartColors.length],
  })),
)
</script>

<template>
  <PageFrame
    eyebrow="Ledger · Monthly Analysis"
    title="月度分析"
    :subtitle="`${formatMonthLabel(selectedMonth)} 收支环比、分类构成、平台构成与大额消费`"
    :loading="isLoading && !data"
    :error="error"
    @retry="refetch()"
  >
    <template #actions>
      <select
        :value="selectedMonth"
        class="num rounded-lg border border-border bg-surface px-3 py-2 text-xs font-medium text-ink focus:outline-none focus:border-pine cursor-pointer"
        @change="changeMonth(($event.target as HTMLSelectElement).value)"
      >
        <option v-for="m in [...(data?.availableMonths ?? [selectedMonth])].reverse()" :key="m" :value="m">
          {{ formatMonthLabel(m) }}
        </option>
      </select>
    </template>

    <template v-if="data">
      <div class="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <MetricCard
          label="本月收入"
          :value="formatCurrency(data.incomeYuan)"
          value-class="text-pine"
          :hint="data.prevIncomeYuan !== null && data.prevIncomeYuan !== undefined ? `上月 ${formatCurrency(data.prevIncomeYuan)}` : undefined"
        >
          <template v-if="data.incomeMomRatio !== null && data.incomeMomRatio !== undefined" #badge>
            <StatusBadge :tone="data.incomeMomRatio >= 0 ? 'pine' : 'amber'">
              环比 {{ formatPercent(data.incomeMomRatio, { showSign: true }) }}
            </StatusBadge>
          </template>
        </MetricCard>

        <MetricCard
          label="本月支出"
          :value="formatCurrency(data.expenseYuan)"
          value-class="text-rust"
          :hint="data.prevExpenseYuan !== null && data.prevExpenseYuan !== undefined ? `上月 ${formatCurrency(data.prevExpenseYuan)}` : undefined"
        >
          <template v-if="data.expenseMomRatio !== null && data.expenseMomRatio !== undefined" #badge>
            <StatusBadge :tone="data.expenseMomRatio <= 0 ? 'pine' : 'rust'">
              <component :is="data.expenseMomRatio <= 0 ? TrendingDown : TrendingUp" class="h-3 w-3" />
              环比 {{ formatPercent(data.expenseMomRatio, { showSign: true }) }}
            </StatusBadge>
          </template>
        </MetricCard>

        <MetricCard
          label="本月净结余"
          :value="formatCurrency(data.netYuan, { showSign: true })"
          :hint="data.savingsRate !== null && data.savingsRate !== undefined ? `储蓄率 ${formatPercent(data.savingsRate)}` : undefined"
        />
      </div>

      <div class="grid grid-cols-1 lg:grid-cols-12 gap-5">
        <SurfaceCard class="lg:col-span-7">
          <div class="mb-4">
            <h2 class="text-[15px] font-semibold text-ink">支出分类构成</h2>
            <p class="text-xs text-ink-muted mt-0.5">悬停扇区或图例查看单类金额与占比</p>
          </div>
          <CategoryDonutChart
            :slices="donutSlices"
            :total-amount="data.expenseYuan"
            center-label="本月支出"
          />
        </SurfaceCard>

        <SurfaceCard class="lg:col-span-5">
          <div class="mb-4">
            <h2 class="text-[15px] font-semibold text-ink">支付平台构成</h2>
            <p class="text-xs text-ink-muted mt-0.5">各渠道消费占比与笔数</p>
          </div>
          <ul class="space-y-4">
            <li v-for="p in data.byPlatform" :key="p.key">
              <div class="flex items-center justify-between text-xs mb-1.5">
                <span class="font-medium text-ink">
                  {{ p.label }}
                  <span class="num text-ink-muted font-normal ml-1">{{ p.count }} 笔</span>
                </span>
                <span class="num">
                  <span class="text-ink-muted mr-2">{{ formatPercent(p.ratio) }}</span>
                  <strong class="text-ink">{{ formatCurrency(p.amountYuan) }}</strong>
                </span>
              </div>
              <div class="h-2 w-full rounded-full bg-surface-muted overflow-hidden">
                <div
                  class="h-full rounded-full bg-indigo/80"
                  :style="{ width: `${Math.max(3, p.ratio * 100)}%` }"
                />
              </div>
            </li>
          </ul>
        </SurfaceCard>
      </div>

      <!-- 分类环比表 + 大额 Top 5 -->
      <div class="grid grid-cols-1 lg:grid-cols-12 gap-5">
        <SurfaceCard :padded="false" class="lg:col-span-7">
          <div class="p-4 sm:p-5 border-b border-border">
            <h2 class="text-[15px] font-semibold text-ink">分类环比对照表</h2>
          </div>
          <div class="overflow-x-auto">
            <table class="w-full min-w-[480px] border-collapse text-left text-[13px]">
              <thead>
                <tr class="bg-surface-muted/80 text-xs font-medium text-ink-secondary border-b border-border">
                  <th class="py-2.5 pl-4 pr-3">分类</th>
                  <th class="py-2.5 px-3 text-right">本月</th>
                  <th class="py-2.5 px-3 text-right">上月</th>
                  <th class="py-2.5 px-3 text-right">环比</th>
                  <th class="py-2.5 pl-3 pr-4 text-right">占比</th>
                </tr>
              </thead>
              <tbody class="divide-y divide-border">
                <tr v-for="(c, idx) in data.byCategory" :key="c.key" class="hover:bg-surface-hover">
                  <td class="py-2.5 pl-4 pr-3 font-medium text-ink flex items-center gap-2">
                    <span class="h-2.5 w-2.5 rounded-xs" :style="{ backgroundColor: `var(${chartColors[idx % chartColors.length]})` }" />
                    {{ c.label }}
                  </td>
                  <td class="py-2.5 px-3 text-right num font-semibold text-ink">{{ formatCurrency(c.amountYuan) }}</td>
                  <td class="py-2.5 px-3 text-right num text-ink-secondary">
                    {{ c.prevAmountYuan !== null && c.prevAmountYuan !== undefined ? formatCurrency(c.prevAmountYuan) : '—' }}
                  </td>
                  <td class="py-2.5 px-3 text-right num">
                    <StatusBadge v-if="c.momRatio !== null && c.momRatio !== undefined" :tone="c.momRatio <= 0 ? 'pine' : 'rust'">
                      {{ formatPercent(c.momRatio, { showSign: true }) }}
                    </StatusBadge>
                    <span v-else class="text-ink-muted">—</span>
                  </td>
                  <td class="py-2.5 pl-3 pr-4 text-right num text-ink-secondary">{{ formatPercent(c.ratio) }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </SurfaceCard>

        <SurfaceCard class="lg:col-span-5">
          <div class="mb-3.5">
            <h2 class="text-[15px] font-semibold text-ink">当月大额支出 Top 5</h2>
            <p class="text-xs text-ink-muted mt-0.5">单笔金额最高的消费记录</p>
          </div>
          <ul class="divide-y divide-border">
            <li
              v-for="tx in data.topExpenses"
              :key="tx.id"
              class="py-3 first:pt-1 last:pb-1 flex items-start justify-between gap-3 text-xs"
            >
              <div class="min-w-0">
                <div class="text-sm font-medium text-ink truncate">{{ tx.counterparty || tx.summary }}</div>
                <div class="text-ink-secondary truncate mt-0.5">{{ tx.item || tx.summary }}</div>
                <div class="num text-[11px] text-ink-muted mt-0.5">
                  {{ tx.date }} · {{ tx.category || '未分类' }} · {{ tx.platformLabel }}
                </div>
              </div>
              <span class="num text-sm font-semibold text-rust shrink-0">
                {{ formatCurrency(tx.amountYuan) }}
              </span>
            </li>
          </ul>
        </SurfaceCard>
      </div>
    </template>
  </PageFrame>
</template>
