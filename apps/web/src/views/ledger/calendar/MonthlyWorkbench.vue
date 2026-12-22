<script setup lang="ts">
import { computed } from 'vue'
import { ArrowUpRight, CalendarDays, ChevronLeft, ChevronRight, Flame, Sparkles } from 'lucide-vue-next'
import type { CategoryOut, DayOut, PanoramaMonthOut, PanoramaYearOut } from '@/types'
import SurfaceCard from '@/components/ui/SurfaceCard.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import { formatCurrency } from '@/utils/format'
import { DOWS, dateKey, dimOf, firstDowOf, heat, peakDay } from '../panoramaUtils'
import TxInlineActions from './TxInlineActions.vue'

type DayFilter = 'all' | 'expense' | 'income' | 'active'

const props = defineProps<{
  years: PanoramaYearOut[]
  yearObj: PanoramaYearOut
  monthObj: PanoramaMonthOut
  year: number
  month: number
  selectedDate: string
  dayFilter: DayFilter
  dayData: DayOut | undefined
  dayLoading: boolean
  categories: CategoryOut[]
  demoMode: boolean
}>()

const emit = defineEmits<{
  (e: 'update:year', val: number): void
  (e: 'update:month', val: number): void
  (e: 'update:selectedDate', val: string): void
  (e: 'update:dayFilter', val: DayFilter): void
  (e: 'step-month', delta: number): void
  (e: 'open-exhibition'): void
  (e: 'change-category', txId: number, category: string): void
  (e: 'confirm', txId: number): void
  (e: 'open-detail', txId: number): void
  (e: 'go-transactions-date', date: string): void
}>()

const monthStats = computed(() => {
  const yObj = props.yearObj
  const mo = props.monthObj
  const dim = dimOf(yObj.year, mo.month)
  const pk = peakDay(mo)
  return {
    exp: mo.expenseYuan,
    inc: mo.incomeYuan,
    net: mo.netYuan,
    txCount: mo.txCount,
    active: Object.values(mo.days).filter((d) => d.txCount > 0).length,
    avgDay: mo.expenseYuan / dim,
    pk,
    maxExp: pk?.expenseYuan ?? 0,
  }
})

type WorkbenchCell =
  | { blank: true; key: string }
  | {
      blank: false
      dayNum: number
      date: string
      expenseYuan: number
      incomeYuan: number
      txCount: number
      dimmed: boolean
      isPeak: boolean
      heatBg: string
      heatBorder: string
    }

const weeks = computed(() => {
  const y = props.yearObj.year
  const m = props.monthObj.month
  const mo = props.monthObj
  const dim = dimOf(y, m)
  const lead = (firstDowOf(y, m) + 6) % 7
  const maxExp = monthStats.value.maxExp
  const peakDayNum = monthStats.value.pk?.day ?? null

  const flat: WorkbenchCell[] = []
  for (let i = 0; i < lead; i++) flat.push({ blank: true, key: `lead-${i}` })

  for (let d = 1; d <= dim; d++) {
    const info = mo.days[String(d)]
    const expenseYuan = info?.expenseYuan ?? 0
    const incomeYuan = info?.incomeYuan ?? 0
    const txCount = info?.txCount ?? 0
    let dimmed = false
    if (props.dayFilter === 'expense' && expenseYuan <= 0) dimmed = true
    if (props.dayFilter === 'income' && incomeYuan <= 0) dimmed = true
    if (props.dayFilter === 'active' && txCount <= 0) dimmed = true

    const h = expenseYuan > 0 ? heat(expenseYuan, Math.max(100, maxExp)) : null
    const heatBg = h
      ? `color-mix(in srgb, ${h.bg} 28%, var(--color-surface))`
      : 'color-mix(in srgb, var(--color-canvas) 70%, transparent)'
    const heatBorder = h
      ? `color-mix(in srgb, ${h.bg} 55%, var(--color-border))`
      : 'var(--color-border)'

    flat.push({
      blank: false,
      dayNum: d,
      date: dateKey(y, m, d),
      expenseYuan,
      incomeYuan,
      txCount,
      dimmed,
      isPeak: Boolean(peakDayNum && d === peakDayNum && expenseYuan > 0),
      heatBg,
      heatBorder,
    })
  }
  while (flat.length % 7 !== 0) flat.push({ blank: true, key: `tail-${flat.length}` })

  const out: Array<{ weekNo: number; cells: WorkbenchCell[]; weekExpense: number; weekIncome: number }> = []
  for (let i = 0; i < flat.length; i += 7) {
    const slice = flat.slice(i, i + 7)
    let weekExpense = 0
    let weekIncome = 0
    for (const c of slice) {
      if (!c.blank) {
        weekExpense += c.expenseYuan
        weekIncome += c.incomeYuan
      }
    }
    out.push({ weekNo: i / 7 + 1, cells: slice, weekExpense, weekIncome })
  }
  return out
})

const FILTER_OPTS: ReadonlyArray<{ k: DayFilter; l: string }> = [
  { k: 'all', l: '全部' },
  { k: 'expense', l: '仅支出日' },
  { k: 'income', l: '仅收入日' },
  { k: 'active', l: '仅有账日' },
]
</script>

<template>
  <section class="space-y-4">
    <SurfaceCard>
      <div class="flex flex-wrap items-center justify-between gap-3 mb-3.5">
        <div class="flex items-center gap-2.5 flex-wrap">
          <div class="inline-flex items-center gap-1.5 text-[15px] font-semibold text-ink">
            <CalendarDays class="h-4 w-4 text-pine" />
            <span>月度周计工作台</span>
          </div>
          <span class="num text-xs text-ink-muted">
            {{ yearObj.year }}-{{ String(month).padStart(2, '0') }} · 支
            <strong class="text-rust font-semibold">{{ formatCurrency(monthStats.exp) }}</strong> · 收
            <strong class="text-pine font-semibold">{{ formatCurrency(monthStats.inc) }}</strong> · 净
            <strong :class="monthStats.net >= 0 ? 'text-pine' : 'text-rust'" class="font-semibold">
              {{ formatCurrency(monthStats.net, { showSign: true }) }}
            </strong>
          </span>
        </div>

        <div class="flex flex-wrap items-center gap-2">
          <div class="inline-flex items-center gap-0.5 rounded-lg border border-border bg-canvas p-0.5">
            <button
              type="button"
              class="h-7 w-7 rounded-md flex items-center justify-center text-ink-secondary hover:bg-surface cursor-pointer"
              aria-label="上个月"
              @click="emit('step-month', -1)"
            >
              <ChevronLeft class="h-4 w-4" />
            </button>
            <select
              :value="year"
              class="num bg-transparent px-1.5 py-1 text-xs font-medium text-ink focus:outline-none cursor-pointer"
              @change="emit('update:year', Number(($event.target as HTMLSelectElement).value))"
            >
              <option v-for="y in years" :key="y.year" :value="y.year">{{ y.year }} 年</option>
            </select>
            <select
              :value="month"
              class="num bg-transparent px-1.5 py-1 text-xs font-medium text-ink focus:outline-none cursor-pointer"
              @change="emit('update:month', Number(($event.target as HTMLSelectElement).value))"
            >
              <option v-for="m in 12" :key="m" :value="m">{{ m }} 月</option>
            </select>
            <button
              type="button"
              class="h-7 w-7 rounded-md flex items-center justify-center text-ink-secondary hover:bg-surface cursor-pointer"
              aria-label="下个月"
              @click="emit('step-month', 1)"
            >
              <ChevronRight class="h-4 w-4" />
            </button>
          </div>

          <button
            type="button"
            class="inline-flex items-center gap-1.5 rounded-lg bg-ink px-3 py-1.5 text-xs font-medium text-surface hover:bg-ink/90 cursor-pointer transition-colors"
            @click="emit('open-exhibition')"
          >
            <Sparkles class="h-3.5 w-3.5 text-amber-300" />
            打开 {{ yearObj.year }} 年月份展览
          </button>
        </div>
      </div>

      <!-- 12 个月快选条 -->
      <div class="grid grid-cols-3 sm:grid-cols-6 lg:grid-cols-12 gap-1.5">
        <button
          v-for="m in yearObj.months"
          :key="m.key"
          type="button"
          class="rounded-lg border px-2 py-1.5 text-left transition-colors cursor-pointer"
          :class="
            month === m.month
              ? 'border-pine bg-pine-soft/75 text-pine'
              : m.txCount > 0
                ? 'border-border bg-canvas/70 hover:border-border-strong'
                : 'border-border/60 bg-canvas/35 opacity-55 hover:opacity-80'
          "
          @click="emit('update:month', m.month)"
        >
          <div class="num text-[11px] font-semibold flex items-center justify-between">
            <span>{{ m.month }}月</span>
            <span v-if="m.txCount > 0" class="text-[10px] font-normal text-ink-muted">{{ m.txCount }}</span>
          </div>
          <div class="num text-[10.5px] text-ink-secondary truncate mt-0.5">
            {{ m.expenseYuan > 0 ? formatCurrency(m.expenseYuan, { decimals: 0 }) : '无支出' }}
          </div>
        </button>
      </div>
    </SurfaceCard>

    <div class="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
      <!-- 左侧 8 列（含周小计）暖色热力月历 -->
      <SurfaceCard class="lg:col-span-7 min-w-0">
        <div class="flex flex-wrap items-center justify-between gap-2 mb-4 pb-3 border-b border-border text-xs">
          <div class="flex flex-wrap items-center gap-1.5">
            <button
              v-for="opt in FILTER_OPTS"
              :key="opt.k"
              type="button"
              class="rounded-md px-2 py-1 text-[11.5px] font-medium transition-colors cursor-pointer"
              :class="
                dayFilter === opt.k
                  ? 'bg-ink text-surface'
                  : 'bg-canvas border border-border text-ink-secondary hover:text-ink'
              "
              @click="emit('update:dayFilter', opt.k)"
            >
              {{ opt.l }}
            </button>
          </div>
          <div class="flex items-center gap-1.5 text-[11px] text-ink-muted">
            <span>连续热力：低</span>
            <span class="h-2.5 w-14 rounded-full" style="background: linear-gradient(90deg, hsl(42 79% 81%), hsl(28 83% 63%), hsl(12 88% 42%))" />
            <span>高</span>
          </div>
        </div>

        <div class="grid grid-cols-7 sm:grid-cols-8 gap-1.5 text-center text-[11px] font-medium text-ink-muted mb-2">
          <span v-for="w in DOWS" :key="w">周{{ w }}</span>
          <span class="hidden sm:inline text-ink-secondary">周小计</span>
        </div>

        <div class="space-y-1.5">
          <div v-for="week in weeks" :key="week.weekNo" class="grid grid-cols-7 sm:grid-cols-8 gap-1.5">
            <template v-for="cell in week.cells" :key="cell.blank ? cell.key : cell.date">
              <div v-if="cell.blank" class="min-h-[64px] sm:min-h-[76px]" />
              <button
                v-else
                type="button"
                class="min-h-[64px] sm:min-h-[76px] rounded-lg border p-1.5 flex flex-col justify-between text-left transition-all cursor-pointer"
                :class="[
                  cell.dimmed ? 'opacity-25' : '',
                  selectedDate === cell.date
                    ? 'ring-2 ring-pine ring-offset-1 ring-offset-surface'
                    : 'hover:border-border-strong',
                ]"
                :style="{ background: cell.heatBg, borderColor: cell.heatBorder }"
                @click="emit('update:selectedDate', cell.date)"
              >
                <div class="flex items-center justify-between w-full gap-0.5">
                  <span class="num text-xs font-semibold text-ink">{{ cell.dayNum }}</span>
                  <span class="inline-flex items-center gap-0.5">
                    <Flame v-if="cell.isPeak" class="h-3 w-3 text-rust" title="本月最高消费日" />
                    <span
                      v-if="cell.txCount > 0"
                      class="num rounded bg-surface/85 px-1 text-[9.5px] text-ink-secondary"
                    >
                      {{ cell.txCount }}
                    </span>
                  </span>
                </div>
                <div class="num text-[10px] leading-tight space-y-0.5 w-full">
                  <div v-if="cell.expenseYuan > 0" class="text-rust font-semibold truncate">
                    -{{ cell.expenseYuan >= 1000 ? `${(cell.expenseYuan / 1000).toFixed(1)}k` : cell.expenseYuan.toFixed(0) }}
                  </div>
                  <div v-if="cell.incomeYuan > 0" class="text-pine font-semibold truncate">
                    +{{ cell.incomeYuan >= 1000 ? `${(cell.incomeYuan / 1000).toFixed(1)}k` : cell.incomeYuan.toFixed(0) }}
                  </div>
                  <div v-if="cell.expenseYuan === 0 && cell.incomeYuan === 0" class="text-ink-muted/50">—</div>
                </div>
              </button>
            </template>

            <!-- 桌面端周小计格 -->
            <div class="hidden sm:flex min-h-[76px] rounded-lg border border-dashed border-border bg-canvas/55 p-1.5 flex-col justify-center text-right num text-[10.5px]">
              <div class="text-[9.5px] text-ink-muted mb-0.5">W{{ week.weekNo }}</div>
              <div v-if="week.weekExpense > 0" class="text-rust font-medium">
                -{{ formatCurrency(week.weekExpense, { decimals: 0, symbol: false }) }}
              </div>
              <div v-if="week.weekIncome > 0" class="text-pine font-medium">
                +{{ formatCurrency(week.weekIncome, { decimals: 0, symbol: false }) }}
              </div>
              <div v-if="week.weekExpense === 0 && week.weekIncome === 0" class="text-ink-muted">—</div>
            </div>
          </div>
        </div>
      </SurfaceCard>

      <!-- 右侧当日逐笔明细与原位操作 -->
      <SurfaceCard class="lg:col-span-5 min-w-0 lg:sticky lg:top-6">
        <div class="flex items-start justify-between gap-2 mb-3.5 pb-3 border-b border-border">
          <div class="min-w-0">
            <h2 class="num text-[15px] font-semibold text-ink">{{ selectedDate }} 当日逐笔</h2>
            <p class="num text-xs text-ink-muted mt-0.5">
              支 {{ formatCurrency(dayData?.expenseYuan ?? 0) }} · 收 {{ formatCurrency(dayData?.incomeYuan ?? 0) }} · {{ dayData?.txCount ?? 0 }} 笔
            </p>
          </div>
          <button
            v-if="!demoMode"
            type="button"
            class="shrink-0 inline-flex items-center gap-1 rounded-lg border border-border bg-canvas px-2.5 py-1 text-xs font-medium text-pine hover:border-pine cursor-pointer"
            @click="emit('go-transactions-date', selectedDate)"
          >
            明细页查看
            <ArrowUpRight class="h-3 w-3" />
          </button>
          <StatusBadge v-else tone="amber">演示只读</StatusBadge>
        </div>

        <div v-if="dayLoading" class="py-10 text-center text-xs text-ink-muted">正在加载当日流水…</div>
        <div v-else-if="!dayData || dayData.items.length === 0" class="py-10 text-center text-sm text-ink-muted">
          当日暂无记账记录
        </div>

        <ul v-else class="divide-y divide-border">
          <li v-for="(tx, idx) in dayData.items" :key="tx.id || `${tx.txTime}-${idx}`" class="py-3 first:pt-1 last:pb-1 space-y-2">
            <div class="flex items-start justify-between gap-2.5">
              <div class="min-w-0">
                <div class="flex flex-wrap items-center gap-1.5">
                  <span class="text-sm font-medium text-ink break-all">{{ tx.counterparty || tx.summary }}</span>
                  <StatusBadge v-if="tx.status === 'duplicate'" tone="rust">重复</StatusBadge>
                  <StatusBadge v-else-if="tx.status === 'pending'" tone="amber">待确认</StatusBadge>
                </div>
                <p class="text-xs text-ink-secondary mt-0.5 break-words">{{ tx.item || tx.summary }}</p>
                <div class="num text-[11px] text-ink-muted mt-1">
                  <template v-if="tx.id > 0">#{{ tx.id }} · </template>{{ tx.time }} · {{ tx.platformLabel }} · {{ tx.payMethod || '—' }}
                </div>
              </div>
              <div class="num text-sm font-semibold shrink-0 text-right" :class="tx.amountYuan > 0 ? 'text-pine' : 'text-ink'">
                <template v-if="tx.netAmountYuan !== null && tx.netAmountYuan !== undefined">
                  <div>{{ formatCurrency(tx.netAmountYuan, { showSign: true }) }}</div>
                  <div class="text-[11px] font-normal text-ink-muted">
                    <span class="line-through">{{ formatCurrency(tx.amountYuan, { showSign: true }) }}</span>
                    <span class="text-pine ml-1">AA抵</span>
                  </div>
                </template>
                <template v-else>
                  {{ formatCurrency(tx.amountYuan, { showSign: true }) }}
                </template>
              </div>
            </div>

            <TxInlineActions
              :tx="tx"
              :categories="categories"
              :demo-mode="demoMode"
              @change-category="(id, cat) => emit('change-category', id, cat)"
              @confirm="(id) => emit('confirm', id)"
              @open-detail="(id) => emit('open-detail', id)"
            />
          </li>
        </ul>
      </SurfaceCard>
    </div>
  </section>
</template>
