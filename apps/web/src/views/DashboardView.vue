<script setup lang="ts">
import { computed, ref } from 'vue'
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { useRouter } from 'vue-router'
import {
  AlertCircle,
  AlertTriangle,
  ArrowUpRight,
  CalendarClock,
  CheckCircle2,
  Circle,
  Clock3,
  ShieldAlert,
  ShieldCheck,
} from 'lucide-vue-next'
import { fetchChecks, fetchOverview, getErrorMessage, patchTask } from '@/api'
import { QUERY_KEYS } from '@/api/queryKeys'
import { useNotice } from '@/composables/useNotice'
import PageFrame from '@/framework/components/PageFrame.vue'
import { MODULE_PATHS } from '@/framework/modules'
import KpiGrid, { type KpiItem } from '@/framework/components/KpiGrid.vue'
import DetailDrawer from '@/framework/components/DetailDrawer.vue'
import SurfaceCard from '@/components/ui/SurfaceCard.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import CashflowBarChart from '@/components/charts/CashflowBarChart.vue'
import { formatCountdown, formatCurrency, formatDate, formatMonthLabel, formatPercent, formatWan } from '@/utils/format'

const router = useRouter()
const queryClient = useQueryClient()
const { notice, showNotice, dismissNotice } = useNotice()
const checksOpen = ref(false)

const { data, isLoading, error, refetch } = useQuery({
  queryKey: QUERY_KEYS.overview,
  queryFn: fetchOverview,
})

const { data: checksData } = useQuery({
  queryKey: QUERY_KEYS.checks,
  queryFn: fetchChecks,
  enabled: checksOpen,
})

const toggleDecisionMutation = useMutation({
  mutationFn: ({ id, nextStatus }: { id: string; nextStatus: 'open' | 'done' }) =>
    patchTask(id, { status: nextStatus }),
  onSuccess: () => {
    showNotice('pine', '已保存拍板状态')
    queryClient.invalidateQueries({ queryKey: QUERY_KEYS.overview })
    queryClient.invalidateQueries({ queryKey: QUERY_KEYS.tasks() })
  },
  onError: (err) => {
    showNotice('rust', getErrorMessage(err))
  },
})

const kpiItems = computed<KpiItem[]>(() => {
  if (!data.value) return []
  const c = data.value.cashflow
  const hasCurrentMonth = Boolean(c.currentMonth)
  const monthLabel = c.currentMonth ? formatMonthLabel(c.currentMonth) : ''
  const completeMonthBadge =
    hasCurrentMonth && c.inProgressMonth ? { text: '完整月', tone: 'slate' as const } : undefined
  const actualNetYuan =
    hasCurrentMonth && c.monthNetYuan !== null && c.monthNetYuan !== undefined ? c.monthNetYuan : null

  return [
    {
      key: 'inc',
      label: hasCurrentMonth ? `${monthLabel} 实测收入` : '画像月到手',
      value: formatCurrency(c.monthIncomeYuan ?? c.incomeMonthlyYuan),
      valueClass: 'text-pine',
      hint: `画像月到手 ${formatCurrency(c.incomeMonthlyYuan, { decimals: 0 })}`,
      badge: completeMonthBadge,
    },
    {
      key: 'exp',
      label: hasCurrentMonth ? `${monthLabel} 实测支出` : '画像月生活支出',
      value: formatCurrency(c.monthExpenseYuan ?? c.livingFullMonthlyYuan),
      valueClass: 'text-rust',
      hint: `画像全口径生活费 ${formatCurrency(c.livingFullMonthlyYuan, { decimals: 0 })}/月`,
      badge:
        c.expenseMomRatio !== null && c.expenseMomRatio !== undefined
          ? {
              text: `环比 ${formatPercent(c.expenseMomRatio, { showSign: true })}`,
              tone: c.expenseMomRatio <= 0 ? 'pine' : 'rust',
            }
          : completeMonthBadge,
    },
    {
      key: 'free',
      label: actualNetYuan !== null ? `${monthLabel} 实测结余` : '计划月自由结余',
      value:
        actualNetYuan !== null
          ? formatCurrency(actualNetYuan)
          : formatCurrency(c.freeMonthlyYuan, { decimals: 0 }),
      valueClass: actualNetYuan !== null && actualNetYuan < 0 ? 'text-rust' : undefined,
      hint: (() => {
        if (actualNetYuan !== null) {
          const parts: string[] = []
          if (c.freeMonthlyYuan !== null && c.freeMonthlyYuan !== undefined) {
            parts.push(`计划 ${formatCurrency(c.freeMonthlyYuan, { decimals: 0 })}`)
          }
          if (c.afterCarMonthlyYuan !== null && c.afterCarMonthlyYuan !== undefined) {
            parts.push(`购车后 ${formatCurrency(c.afterCarMonthlyYuan, { decimals: 0 })}/月`)
          } else {
            parts.push('未计购车月支出')
          }
          return parts.join(' · ')
        }
        return c.afterCarMonthlyYuan !== null && c.afterCarMonthlyYuan !== undefined
          ? `购车后余 ${formatCurrency(c.afterCarMonthlyYuan, { decimals: 0 })}/月`
          : '未计购车月支出'
      })(),
      badge: completeMonthBadge,
    },
    {
      key: 'save',
      label: '现有可用存款',
      value: formatWan(c.savingsYuan),
      hint: (() => {
        const avgText =
          c.avgMonthlySavingsYuan !== null && c.avgMonthlySavingsYuan !== undefined
            ? `近月实测月均 ${formatCurrency(c.avgMonthlySavingsYuan, { decimals: 0 })}`
            : null
        if (c.savingsSource === 'ledger') {
          const shortDate = c.savingsAsOf ? c.savingsAsOf.slice(5) : null
          const srcText = shortDate ? `账本余额 ${shortDate}` : '账本银行卡余额'
          return avgText ? `${srcText} · 月均 ${formatCurrency(c.avgMonthlySavingsYuan, { decimals: 0 })}` : srcText
        }
        return avgText ?? (c.savingsConfirmed ? '已核对确认' : '假设值，待确认')
      })(),
      badge: c.savingsConfirmed === false ? { text: '待确认', tone: 'amber' } : undefined,
    },
  ]
})

function matterTone(status: string) {
  if (status === 'urgent') return 'rust' as const
  if (status === 'attention') return 'amber' as const
  return 'pine' as const
}

function urgencyTone(u: string) {
  if (u === 'high') return 'rust' as const
  if (u === 'medium') return 'amber' as const
  return 'slate' as const
}

function urgencyLabel(u: string) {
  if (u === 'high') return '高优先'
  if (u === 'medium') return '近期处理'
  return '待拍板'
}

function freshnessTone(level: string) {
  if (level === 'expired') return 'rust' as const
  if (level === 'stale') return 'amber' as const
  return 'pine' as const
}

function freshnessLabel(level: string) {
  if (level === 'expired') return '已过期'
  if (level === 'stale') return '偏旧'
  return '最新'
}

function formatMatterMetric(kind: string, value: string | number): string {
  if (kind === 'money' && typeof value === 'number') {
    return value >= 10000 ? formatWan(value) : formatCurrency(value, { decimals: 0 })
  }
  return String(value)
}

function goMonth(month: string) {
  router.push({ path: MODULE_PATHS.ledgerMonthly, query: { month } })
}
</script>

<template>
  <PageFrame
    eyebrow="Personal Ledger & Decisions"
    title="总控台"
    :subtitle="data ? `数据截至 ${formatDate(data.asOf)} · 校验错误 ${data.checkErrors} / 提醒 ${data.checkWarnings}` : '正在加载全局概览…'"
    :loading="isLoading && !data"
    :error="error"
    :notice="notice"
    @retry="refetch()"
    @dismiss-notice="dismissNotice"
  >
    <template #actions>
      <button
        v-if="data"
        type="button"
        class="inline-flex items-center gap-1.5 rounded-lg border border-border bg-surface px-3 py-2 text-xs font-medium text-ink hover:bg-surface-hover cursor-pointer"
        @click="checksOpen = true"
      >
        <ShieldCheck class="h-3.5 w-3.5" :class="data.checkErrors > 0 ? 'text-rust' : 'text-pine'" />
        检查报告（{{ data.checkWarnings }} 提醒）
      </button>
      <button
        type="button"
        class="rounded-lg border border-border bg-surface px-3 py-2 text-xs font-medium text-ink hover:bg-surface-hover transition-colors cursor-pointer"
        @click="router.push(MODULE_PATHS.ledgerImport)"
      >
        导入新账单
      </button>
      <button
        type="button"
        class="rounded-lg bg-pine px-3.5 py-2 text-xs font-medium text-surface hover:bg-pine-hover transition-colors cursor-pointer"
        @click="router.push(MODULE_PATHS.ledgerPending)"
      >
        处理待确认（{{ data?.pendingConfirmCount ?? 0 }}）
      </button>
    </template>

    <template v-if="data">
      <!-- 过期提示条 -->
      <div
        v-if="data.freshness.some((f) => f.level !== 'fresh')"
        class="rounded-xl border border-amber/30 bg-amber-soft/80 px-4 py-3 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2"
      >
        <div class="flex items-start gap-2.5 text-xs sm:text-sm text-ink min-w-0">
          <AlertTriangle class="h-4 w-4 text-amber shrink-0 mt-0.5" />
          <div class="min-w-0 break-words">
            <span class="font-medium">部分数据源已超过建议更新周期：</span>
            <span class="text-ink-secondary">
              {{
                data.freshness
                  .filter((f) => f.level !== 'fresh')
                  .map((f) => `${f.label}（${f.ageDays} 天前）`)
                  .join('、')
              }}
            </span>
          </div>
        </div>
        <a href="#freshness-panel" class="text-xs font-medium text-amber underline underline-offset-4 shrink-0">
          查看详情
        </a>
      </div>

      <!-- KPI -->
      <div class="space-y-2.5">
        <KpiGrid :items="kpiItems" :cols="4" />
        <div
          v-if="data.cashflow.inProgressMonth"
          class="rounded-lg border border-border bg-surface-muted/60 px-3.5 py-2 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-1.5 text-xs text-ink-secondary"
        >
          <div class="flex items-start sm:items-center gap-2 min-w-0">
            <Clock3 class="h-3.5 w-3.5 text-ink-muted shrink-0 mt-0.5 sm:mt-0" />
            <span class="min-w-0 break-words">
              {{ formatMonthLabel(data.cashflow.inProgressMonth) }}进行中（{{
                data.cashflow.inProgressLastDate ? `账单截至 ${data.cashflow.inProgressLastDate.slice(5)}` : '尚未满月'
              }}<template v-if="data.cashflow.inProgressExpenseYuan !== null && data.cashflow.inProgressExpenseYuan !== undefined">
                · 累计支出 <span class="num font-medium text-ink">{{ formatCurrency(data.cashflow.inProgressExpenseYuan) }}</span>
              </template>），前 3 卡按最近完整月统计以避免发薪未齐影响环比与结余
            </span>
          </div>
          <button
            type="button"
            class="text-xs font-medium text-pine hover:underline shrink-0 self-start sm:self-auto cursor-pointer"
            @click="goMonth(data.cashflow.inProgressMonth)"
          >
            查看 {{ formatMonthLabel(data.cashflow.inProgressMonth) }} →
          </button>
        </div>
      </div>

      <!-- 各事项状态卡 -->
      <section class="min-w-0">
        <div class="flex items-center justify-between mb-3">
          <h2 class="text-[15px] font-semibold text-ink">各事项进展</h2>
          <span class="text-xs text-ink-muted">点击进入对应决策台或账本</span>
        </div>
        <div class="grid grid-cols-1 md:grid-cols-3 gap-4 min-w-0">
          <button
            v-for="matter in data.matters"
            :key="matter.key"
            type="button"
            class="group min-w-0 text-left rounded-xl border border-border bg-surface p-5 shadow-[var(--shadow-card)] hover:border-border-strong transition-all duration-150 flex flex-col justify-between gap-4 cursor-pointer"
            @click="router.push(matter.route)"
          >
            <div class="min-w-0">
              <div class="flex items-center justify-between gap-2 mb-2.5">
                <div class="flex items-center gap-2 min-w-0">
                  <span class="text-base font-semibold text-ink">{{ matter.name }}</span>
                  <StatusBadge :tone="matterTone(matter.status)" dot>{{ matter.stage }}</StatusBadge>
                </div>
                <ArrowUpRight class="h-4 w-4 text-ink-muted group-hover:text-pine transition-colors shrink-0" />
              </div>
              <p class="text-xs leading-relaxed text-ink-secondary break-words">
                {{ matter.headline }}
              </p>
              <p v-if="matter.nextAction" class="text-[11.5px] text-pine mt-2 break-words">
                下一步：{{ matter.nextAction }}
              </p>
            </div>

            <div class="pt-3 border-t border-border space-y-2.5">
              <div class="grid grid-cols-2 gap-2">
                <div
                  v-for="m in matter.metrics"
                  :key="m.label"
                  class="rounded-lg bg-surface-muted/75 px-2.5 py-1.5 min-w-0"
                  :class="m.kind === 'text' ? 'col-span-2' : ''"
                >
                  <div class="text-[11px] text-ink-muted">{{ m.label }}</div>
                  <div class="num text-xs font-semibold text-ink mt-0.5 truncate">
                    {{ formatMatterMetric(m.kind, m.value) }}
                  </div>
                </div>
              </div>
              <div class="num text-[11px] text-ink-muted">口径日 {{ formatDate(matter.asOf) }}</div>
            </div>
          </button>
        </div>
      </section>

      <!-- 主体双栏（严格 min-w-0 防止网格溢出） -->
      <div class="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start min-w-0">
        <div class="lg:col-span-7 space-y-5 min-w-0">
          <SurfaceCard>
            <div class="flex items-center justify-between gap-2 mb-3">
              <div class="min-w-0">
                <h2 class="text-[15px] font-semibold text-ink">近月实测现金流</h2>
                <p class="text-xs text-ink-muted mt-0.5">完整月实测序列（已自动对齐跨月迟发工资/补贴），点击月份柱查看当月明细</p>
              </div>
              <button
                type="button"
                class="text-xs font-medium text-pine hover:underline cursor-pointer shrink-0"
                @click="router.push(MODULE_PATHS.ledgerOverview)"
              >
                进入收支总览
              </button>
            </div>
            <CashflowBarChart
              :data="data.cashflow.recentMonths"
              :height="210"
              clickable
              @select-month="goMonth"
            />
          </SurfaceCard>

          <SurfaceCard>
            <div class="flex items-center justify-between gap-2 mb-4">
              <div class="min-w-0">
                <h2 class="text-[15px] font-semibold text-ink">等我拍板</h2>
                <p class="text-xs text-ink-muted mt-0.5">需要人工裁定的规则与决策项，点击左侧圆圈保存完成状态</p>
              </div>
              <StatusBadge tone="amber">
                {{ data.decisions.filter((d) => d.status !== 'done').length }} 项待定
              </StatusBadge>
            </div>

            <div v-if="data.decisions.length === 0" class="py-6 text-center text-xs text-ink-muted">
              当前没有待拍板的阻塞项
            </div>

            <ul v-else class="divide-y divide-border">
              <li
                v-for="item in data.decisions"
                :key="item.id"
                class="py-4 first:pt-1 last:pb-1 flex flex-col sm:flex-row sm:items-start justify-between gap-3"
              >
                <div class="flex items-start gap-3 min-w-0 flex-1">
                  <button
                    type="button"
                    class="mt-0.5 text-ink-muted hover:text-pine transition-colors shrink-0 cursor-pointer"
                    :aria-label="item.status === 'done' ? '重新打开' : '标记已拍板'"
                    @click="
                      toggleDecisionMutation.mutate({
                        id: item.id,
                        nextStatus: item.status === 'done' ? 'open' : 'done',
                      })
                    "
                  >
                    <CheckCircle2 v-if="item.status === 'done'" class="h-4.5 w-4.5 text-pine" />
                    <Circle v-else class="h-4.5 w-4.5" />
                  </button>
                  <div class="min-w-0 flex-1">
                    <div class="flex flex-wrap items-center gap-1.5 mb-1.5">
                      <StatusBadge :tone="urgencyTone(item.urgency)">
                        {{ urgencyLabel(item.urgency) }}
                      </StatusBadge>
                      <span class="text-xs text-ink-muted">{{ item.matterName }}</span>
                    </div>
                    <p
                      class="text-sm font-semibold leading-snug break-words"
                      :class="item.status === 'done' ? 'line-through text-ink-muted' : 'text-ink'"
                    >
                      {{ item.title }}
                    </p>
                    <p v-if="item.detail" class="text-xs text-ink-secondary mt-1.5 leading-relaxed break-words">
                      {{ item.detail }}
                    </p>
                    <p v-if="item.proposal" class="text-xs text-pine mt-1.5 leading-relaxed break-words">
                      建议：{{ item.proposal }}
                    </p>
                  </div>
                </div>
                <button
                  type="button"
                  class="self-start shrink-0 rounded-lg border border-border bg-canvas px-3 py-1.5 text-xs font-medium text-ink hover:border-border-strong transition-colors cursor-pointer"
                  @click="router.push(item.route)"
                >
                  前往查看
                </button>
              </li>
            </ul>
          </SurfaceCard>
        </div>

        <div class="lg:col-span-5 space-y-5 min-w-0">
          <SurfaceCard>
            <div class="flex items-center justify-between mb-3.5">
              <div class="flex items-center gap-2">
                <CalendarClock class="h-4 w-4 text-pine" />
                <h2 class="text-[15px] font-semibold text-ink">近期截止日倒计时</h2>
              </div>
              <span class="text-xs text-ink-muted">按时间先后</span>
            </div>

            <div v-if="data.deadlines.length === 0" class="py-6 text-center text-xs text-ink-muted">
              暂无设置了截止日的事项
            </div>

            <ul v-else class="space-y-2.5">
              <li
                v-for="dl in data.deadlines"
                :key="dl.id"
                class="rounded-lg border border-border bg-canvas/65 p-3.5 hover:border-border-strong transition-colors cursor-pointer"
                @click="router.push(dl.route)"
              >
                <div class="flex items-start justify-between gap-2">
                  <div class="min-w-0 flex-1">
                    <div class="text-sm font-medium text-ink leading-snug break-words">{{ dl.title }}</div>
                    <div v-if="dl.note" class="text-xs text-ink-secondary mt-1 break-words">{{ dl.note }}</div>
                  </div>
                  <StatusBadge :tone="dl.daysLeft <= 7 ? 'rust' : dl.daysLeft <= 15 ? 'amber' : 'indigo'" class="shrink-0">
                    <Clock3 class="h-3 w-3" />
                    {{ formatCountdown(dl.daysLeft) }}
                  </StatusBadge>
                </div>
                <div class="mt-2 flex items-center justify-between text-[11px] text-ink-muted">
                  <span>{{ dl.matterName }}</span>
                  <span class="num">截止 {{ formatDate(dl.deadline) }}</span>
                </div>
              </li>
            </ul>
          </SurfaceCard>

          <SurfaceCard id="freshness-panel">
            <div class="flex items-center justify-between mb-3.5">
              <div class="flex items-center gap-2">
                <ShieldAlert class="h-4 w-4 text-ink-secondary" />
                <h2 class="text-[15px] font-semibold text-ink">数据新鲜度检查</h2>
              </div>
              <span class="text-xs text-ink-muted">防止基于旧数据拍板</span>
            </div>

            <ul class="divide-y divide-border">
              <li
                v-for="fs in data.freshness"
                :key="fs.key"
                class="py-3 first:pt-1 last:pb-1 space-y-1"
              >
                <div class="flex items-center justify-between gap-2">
                  <span class="text-sm font-medium text-ink">{{ fs.label }}</span>
                  <StatusBadge :tone="freshnessTone(fs.level)" dot>
                    {{ freshnessLabel(fs.level) }} · {{ fs.ageDays }} 天前
                  </StatusBadge>
                </div>
                <p class="text-xs text-ink-secondary break-words">{{ fs.hint }}</p>
                <div class="num text-[11px] text-ink-muted">
                  口径日 {{ formatDate(fs.asOf) }}（建议 ≤ {{ fs.thresholdDays }} 天）
                </div>
              </li>
            </ul>
          </SurfaceCard>
        </div>
      </div>
    </template>

    <!-- 检查闸门抽屉 -->
    <DetailDrawer
      :open="checksOpen"
      title="数据一致性与检查闸门报告"
      :subtitle="checksData ? `共 ${checksData.errors} 个错误 · ${checksData.warnings} 条提醒` : '加载中…'"
      @close="checksOpen = false"
    >
      <div v-if="!checksData" class="py-10 text-center text-xs text-ink-muted">正在加载检查报告…</div>
      <div v-else-if="checksData.findings.length === 0" class="py-10 text-center text-sm text-pine">
        所有数据检查项均已通过，无异常。
      </div>
      <ul v-else class="space-y-2.5">
        <li
          v-for="(f, idx) in checksData.findings"
          :key="`${f.code}-${idx}`"
          class="rounded-lg border border-border bg-canvas p-3 text-xs flex items-start gap-2.5"
        >
          <AlertCircle v-if="f.level === 'error'" class="h-4 w-4 text-rust shrink-0 mt-0.5" />
          <AlertTriangle v-else class="h-4 w-4 text-amber shrink-0 mt-0.5" />
          <div class="min-w-0 space-y-1">
            <div class="flex flex-wrap items-center gap-1.5">
              <StatusBadge :tone="f.level === 'error' ? 'rust' : 'amber'">{{ f.level }}</StatusBadge>
              <code class="text-[11px] text-ink-muted">{{ f.code }}</code>
              <span v-if="f.matter" class="text-ink-muted">[{{ f.matter }}]</span>
            </div>
            <p class="text-ink leading-relaxed break-words">{{ f.message }}</p>
          </div>
        </li>
      </ul>
    </DetailDrawer>
  </PageFrame>
</template>
