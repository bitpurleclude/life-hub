<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import type { CategoryOut, DayOut, PanoramaMonthOut, PanoramaYearOut } from '@/types'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import { formatCurrency } from '@/utils/format'
import {
  DOWS,
  activeDays,
  buildAreaCalendarCells,
  dateKey,
  dimOf,
  formatMoney,
  heat,
  monthKey,
  monthMax,
  monthMin,
  peakDay,
  sizeFor,
} from '../panoramaUtils'
import { useDialogFocusTrap } from './useDialogFocusTrap'
import { useHoverAim } from '@/framework/composables/useHoverIntent'
import TxInlineActions from './TxInlineActions.vue'

const props = defineProps<{
  open: boolean
  years: PanoramaYearOut[]
  yearIdx: number
  monthNum: number
  dayNum: number | null
  dayFilter: 'expense' | 'all'
  dayData: DayOut | undefined
  dayLoading: boolean
  categories: CategoryOut[]
  demoMode: boolean
}>()

const emit = defineEmits<{
  (e: 'close'): void
  (e: 'switch-year', idx: number): void
  (e: 'select-month', month: number, immediate: boolean): void
  (e: 'select-day', day: number): void
  (e: 'update:dayFilter', val: 'expense' | 'all'): void
  (e: 'change-category', txId: number, category: string): void
  (e: 'confirm', txId: number): void
  (e: 'open-detail', txId: number): void
  (e: 'go-monthly', ym: string): void
  (e: 'go-transactions', query: { month?: string; date?: string }): void
}>()

const dialogRef = ref<HTMLElement | null>(null)
const dlgCloseRef = ref<HTMLButtonElement | null>(null)
const daySectionRef = ref<HTMLElement | null>(null)
const detailPanelRef = ref<HTMLElement | null>(null)

const { onDialogKeydown } = useDialogFocusTrap(dialogRef, () => props.open)

const monthAim = useHoverAim<number>({
  getTargetRect: () => detailPanelRef.value?.getBoundingClientRect() ?? null,
  enterDelayMs: 45,
  aimDelayMs: 300,
  switchDelayMs: 40,
  padding: 20,
  onActivate: (m) => emit('select-month', m, false),
})

const yearObj = computed(() => props.years[props.yearIdx] ?? null)
const monthObj = computed<PanoramaMonthOut | null>(
  () => yearObj.value?.months[props.monthNum - 1] ?? null,
)

const yearAvg = computed(() => {
  const yObj = yearObj.value
  return yObj && yObj.activeMonths > 0 ? yObj.expenseYuan / yObj.activeMonths : 0
})

const monthCards = computed(() => {
  const yObj = yearObj.value
  if (!yObj) return []
  const mx = Math.max(1, monthMax(yObj))
  const mn = monthMin(yObj)
  return yObj.months.map((mo) => {
    const empty = !(mo.expenseYuan > 0)
    const size = empty ? 26 : sizeFor(mo.expenseYuan, mx, 44, 104)
    const h = empty ? null : heat(mo.expenseYuan, mx, mn)
    return {
      mo,
      empty,
      size,
      bg: empty ? 'transparent' : h!.bg,
      ink: empty ? 'var(--gx-subtle)' : h!.ink,
    }
  })
})

const monthStats = computed(() => {
  const yObj = yearObj.value
  const mo = monthObj.value
  if (!yObj || !mo) return { dim: 30, active: 0, avgDay: 0, pk: null as ReturnType<typeof peakDay> }
  const dim = dimOf(yObj.year, mo.month)
  return {
    dim,
    active: activeDays(mo),
    avgDay: mo.expenseYuan / dim,
    pk: peakDay(mo),
  }
})

const calCells = computed(() => {
  if (!yearObj.value || !monthObj.value) return []
  return buildAreaCalendarCells(yearObj.value, monthObj.value, {
    min: 10,
    max: 36,
    empty: 7,
    selectedDay: props.dayNum,
  })
})

const currentDate = computed(() => {
  if (!yearObj.value || !props.dayNum) return ''
  return dateKey(yearObj.value.year, props.monthNum, props.dayNum)
})

const filteredItems = computed(() => {
  const items = props.dayData?.items ?? []
  if (props.dayFilter === 'expense') return items.filter((t) => t.direction === 'expense')
  return items
})

function focusClose() {
  nextTick(() => {
    dlgCloseRef.value?.focus({ preventScroll: true })
  })
}

function scrollToDayList() {
  nextTick(() => {
    daySectionRef.value?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
  })
}

watch(
  () => props.open,
  (isOpen) => {
    if (isOpen) focusClose()
  },
)

defineExpose({
  focusClose,
  scrollToDayList,
})
</script>

<template>
  <Teleport to="body">
    <div
      v-if="open && yearObj && monthObj"
      class="gx-overlay"
      @click.self="emit('close')"
      @keydown="onDialogKeydown"
    >
      <div
        ref="dialogRef"
        class="gx-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="gx-dlg-title"
      >
        <header class="gx-dlg-head">
          <div>
            <div class="gx-dlg-eyebrow">MONTH EXHIBITION · 月份展览</div>
            <h2 id="gx-dlg-title">{{ yearObj.year }}</h2>
            <p>
              {{
                yearObj.activeMonths > 0
                  ? `${yearObj.activeMonths} 个月 · ${yearObj.txCount} 笔 · 月均 ${formatMoney(yearAvg)} · 净结余 ${formatMoney(yearObj.netYuan)}`
                  : '这一年还没有支出记录'
              }}
            </p>
          </div>
          <div class="gx-dlg-actions">
            <button
              type="button"
              class="gx-icon"
              aria-label="上一年"
              :disabled="yearIdx <= 0"
              @click="emit('switch-year', yearIdx - 1)"
            >
              ‹
            </button>
            <button
              type="button"
              class="gx-icon"
              aria-label="下一年"
              :disabled="yearIdx >= years.length - 1"
              @click="emit('switch-year', yearIdx + 1)"
            >
              ›
            </button>
            <button
              ref="dlgCloseRef"
              type="button"
              class="gx-icon"
              aria-label="关闭展览"
              @click="emit('close')"
            >
              ×
            </button>
          </div>
        </header>

        <div class="gx-dlg-body">
          <!-- 左上：12 个月大号面积方块展陈 -->
          <section class="gx-dlg-months" aria-label="全年十二个月">
            <div class="gx-mini-label">
              <span>十二个月</span>
              <span>方块面积 = 花销</span>
            </div>
            <div class="gx-month-grid">
              <button
                v-for="card in monthCards"
                :key="card.mo.key"
                type="button"
                class="gx-dmonth"
                :class="{ 'is-empty': card.empty, 'is-on': card.mo.month === monthNum }"
                :style="{ '--s': `${card.size}px`, '--bg': card.bg, '--ink-c': card.ink }"
                :aria-label="`${yearObj.year} 年 ${card.mo.month} 月，${card.empty ? '没有支出' : `${formatMoney(card.mo.expenseYuan)}，${card.mo.txCount} 笔`}`"
                @pointerenter="monthAim.onTriggerEnter(card.mo.month, $event)"
                @pointerleave="monthAim.onTriggerLeave($event)"
                @focus="emit('select-month', card.mo.month, false)"
                @click="monthAim.cancel(); emit('select-month', card.mo.month, true)"
              >
                <span class="gx-dmonth-box">{{ card.mo.month }}</span>
                <span class="gx-dmonth-name">
                  {{ card.mo.month }} 月<em>{{ card.empty ? '无记录' : `${card.mo.txCount} 笔` }}</em>
                </span>
                <span class="gx-dmonth-amt">{{ card.empty ? '—' : formatMoney(card.mo.expenseYuan) }}</span>
              </button>
            </div>
          </section>

          <!-- 右上：当月详情 + 4 格统计 + 大号每日面积日历 -->
          <aside ref="detailPanelRef" class="gx-dlg-detail" @pointerenter="monthAim.onTargetEnter()">
            <div class="gx-detail-head">
              <div>
                <div class="gx-detail-month">{{ yearObj.year }} 年 {{ monthObj.month }} 月</div>
                <div class="gx-detail-amt">{{ formatMoney(monthObj.expenseYuan) }}</div>
              </div>
              <button
                v-if="!demoMode && monthObj.txCount > 0"
                type="button"
                class="gx-link"
                @click="emit('go-monthly', monthKey(yearObj.year, monthObj.month))"
              >
                月度页 →
              </button>
            </div>

            <div class="gx-stats">
              <div class="gx-stat">
                <span>笔数</span>
                <b>{{ monthObj.txCount }}</b>
              </div>
              <div class="gx-stat">
                <span>有支出</span>
                <b>{{ monthStats.active }} 天</b>
              </div>
              <div class="gx-stat">
                <span>日均</span>
                <b>{{ formatMoney(monthStats.avgDay) }}</b>
              </div>
              <div class="gx-stat">
                <span>最高单日</span>
                <b
                  :title="
                    monthStats.pk
                      ? `${monthObj.month} 月 ${monthStats.pk.day} 日 · ${monthStats.pk.count} 笔`
                      : '没有支出'
                  "
                >
                  {{ monthStats.pk ? formatMoney(monthStats.pk.expenseYuan) : '—' }}
                </b>
              </div>
            </div>

            <div class="gx-cal gx-cal-lg">
              <span v-for="d in DOWS" :key="d" class="gx-dow">{{ d }}</span>
              <template v-for="cell in calCells" :key="cell.key">
                <span v-if="cell.kind === 'blank'" class="gx-day is-blank" />
                <button
                  v-else-if="cell.hasActivity"
                  type="button"
                  class="gx-day has-tx"
                  :class="{ 'is-empty': cell.empty, 'is-sel': cell.selected }"
                  :data-tip="cell.tipText"
                  :aria-label="cell.tipText"
                  :aria-pressed="cell.selected ? 'true' : 'false'"
                  @click="emit('select-day', cell.day)"
                >
                  <span class="gx-day-n">{{ cell.day }}</span>
                  <i class="gx-day-box" :style="{ '--s': `${cell.size}px`, '--bg': cell.bg }" />
                </button>
                <div
                  v-else
                  class="gx-day is-empty"
                  :data-tip="cell.tipText"
                  role="img"
                  :aria-label="cell.tipText"
                >
                  <span class="gx-day-n">{{ cell.day }}</span>
                  <i class="gx-day-box" :style="{ '--s': `${cell.size}px`, '--bg': cell.bg }" />
                </div>
              </template>
            </div>

            <div class="gx-detail-foot">
              <span>
                {{ monthObj.expenseYuan > 0 ? '点击日期查看每一单 · 面积按当月最大单日归一' : '本月没有支出记录' }}
              </span>
              <button
                v-if="!demoMode && monthObj.txCount > 0"
                type="button"
                class="gx-link"
                @click="emit('go-transactions', { month: monthKey(yearObj.year, monthObj.month) })"
              >
                本月流水 →
              </button>
            </div>
          </aside>

          <!-- 底部全宽：当日逐笔明细（融合原位改分类 / 确认 / 详情抽屉） -->
          <section ref="daySectionRef" class="gx-day-list" aria-label="当日明细">
            <div class="gx-day-list-head" aria-live="polite">
              <div class="gx-day-list-head-left">
                <span>
                  {{ dayNum ? `${monthObj.month} 月 ${dayNum} 日` : '当日明细' }}
                </span>
                <em v-if="dayNum && dayData">
                  支出 {{ formatMoney(dayData.expenseYuan) }}
                  <template v-if="dayData.incomeYuan > 0"> · 收入 {{ formatMoney(dayData.incomeYuan) }}</template>
                  · {{ filteredItems.length }} 笔
                </em>
                <em v-else>本月没有支出</em>
              </div>

              <div class="flex items-center gap-2">
                <div class="inline-flex rounded-md border border-border bg-canvas p-0.5 text-[11px]">
                  <button
                    type="button"
                    class="rounded px-2 py-0.5 cursor-pointer transition-colors"
                    :class="dayFilter === 'expense' ? 'bg-ink text-surface font-medium' : 'text-ink-secondary hover:text-ink'"
                    @click="emit('update:dayFilter', 'expense')"
                  >
                    仅支出
                  </button>
                  <button
                    type="button"
                    class="rounded px-2 py-0.5 cursor-pointer transition-colors"
                    :class="dayFilter === 'all' ? 'bg-ink text-surface font-medium' : 'text-ink-secondary hover:text-ink'"
                    @click="emit('update:dayFilter', 'all')"
                  >
                    全部收支
                  </button>
                </div>
                <button
                  v-if="!demoMode && currentDate"
                  type="button"
                  class="gx-link"
                  @click="emit('go-transactions', { date: currentDate })"
                >
                  明细页查看 →
                </button>
              </div>
            </div>

            <div class="gx-tx-list">
              <div v-if="!dayNum" class="gx-tx-empty">本月没有支出记录。</div>
              <div v-else-if="dayLoading" class="gx-tx-empty">正在取当日明细…</div>
              <div v-else-if="filteredItems.length === 0" class="gx-tx-empty">
                这天没有{{ dayFilter === 'expense' ? '支出' : '收支' }}记录。
              </div>

              <div
                v-for="(tx, idx) in filteredItems"
                v-else
                :key="tx.id || `${tx.txTime}-${idx}`"
                class="gx-tx-row"
              >
                <div class="flex items-center gap-3 min-w-0 flex-1">
                  <span class="num text-[11px] text-ink-muted shrink-0 w-10">{{ tx.time || '—' }}</span>
                  <div class="min-w-0 flex-1">
                    <div class="flex flex-wrap items-center gap-1.5">
                      <span class="text-[12.5px] font-semibold text-ink truncate max-w-[220px]">
                        {{ tx.counterparty || tx.summary || tx.item || '未识别商户' }}
                      </span>
                      <StatusBadge v-if="tx.status === 'duplicate'" tone="rust">重复</StatusBadge>
                      <StatusBadge v-else-if="tx.status === 'pending'" tone="amber">待确认</StatusBadge>
                      <span
                        v-if="tx.item && tx.item !== tx.counterparty"
                        class="text-[11px] text-ink-secondary truncate max-w-[240px]"
                      >
                        {{ tx.item }}
                      </span>
                    </div>
                    <div class="text-[10.5px] text-ink-muted mt-0.5 flex flex-wrap items-center gap-1.5">
                      <span>{{ tx.platformLabel }}</span>
                      <span v-if="tx.payMethod">· {{ tx.payMethod }}</span>
                      <span v-if="demoMode || tx.id <= 0">· {{ tx.category || '未分类' }}</span>
                    </div>
                  </div>
                </div>

                <!-- 右侧原位交互 + 金额 -->
                <div class="flex flex-wrap items-center gap-2 shrink-0">
                  <TxInlineActions
                    :tx="tx"
                    :categories="categories"
                    :demo-mode="demoMode"
                    compact
                    @change-category="(id, cat) => emit('change-category', id, cat)"
                    @confirm="(id) => emit('confirm', id)"
                    @open-detail="(id) => emit('open-detail', id)"
                  />

                  <div
                    class="num text-[13px] font-semibold min-w-[84px] text-right"
                    :class="tx.amountYuan > 0 ? 'text-pine' : 'text-[var(--gx-ember)]'"
                  >
                    <template v-if="tx.netAmountYuan !== null && tx.netAmountYuan !== undefined">
                      <div>{{ formatCurrency(tx.netAmountYuan, { showSign: true }) }}</div>
                      <div class="text-[10px] font-normal text-ink-muted line-through">
                        {{ formatCurrency(tx.amountYuan, { showSign: true }) }}
                      </div>
                    </template>
                    <template v-else>
                      {{ formatCurrency(tx.amountYuan, { showSign: true }) }}
                    </template>
                  </div>
                </div>
              </div>
            </div>
          </section>
        </div>

        <footer class="gx-dlg-foot">
          <span>面积按当前层级的最大金额归一；最小尺寸保证小额仍可见。</span>
          <span class="num">全年 {{ formatMoney(yearObj.expenseYuan) }}</span>
        </footer>
      </div>
    </div>
  </Teleport>
</template>
