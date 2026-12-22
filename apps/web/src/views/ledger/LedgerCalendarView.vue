<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { keepPreviousData, useMutation, useQuery } from '@tanstack/vue-query'
import {
  confirmLedgerTransaction,
  fetchLedgerCategories,
  fetchLedgerDay,
  fetchLedgerPanorama,
  fetchLedgerTransactionDetail,
  getErrorMessage,
  patchLedgerTransaction,
} from '@/api'
import type { PanoramaMonthOut, PanoramaYearOut } from '@/types'
import { LEDGER_QUERY_KEYS, useLedgerMutations } from '@/composables/useLedgerMutations'
import { useBodyScrollLock } from '@/composables/useBodyScrollLock'
import { useNotice } from '@/composables/useNotice'
import { useHoverAim } from '@/framework/composables/useHoverIntent'
import PageFrame from '@/framework/components/PageFrame.vue'
import { MODULE_PATHS } from '@/framework/modules'
import LedgerTxDetailDrawer from '@/components/ledger/LedgerTxDetailDrawer.vue'
import { getCurrentYearAndMonth } from '@/utils/format'
import { clamp, dateKey, formatMoney, monthKey, peakDay, peakMonth } from './panoramaUtils'
import { computePopoverPosition } from './calendar/popoverPosition'
import { useGlobalTooltip } from './calendar/useGlobalTooltip'
import YearAxisStage from './calendar/YearAxisStage.vue'
import YearHoverPopover from './calendar/YearHoverPopover.vue'
import MonthExhibitionModal from './calendar/MonthExhibitionModal.vue'
import MonthlyWorkbench from './calendar/MonthlyWorkbench.vue'
import '@/styles/panorama.css'

const router = useRouter()
const { invalidateLedger } = useLedgerMutations()
const { notice, showNotice, dismissNotice } = useNotice()

// ============================================================
// 1. 数据源：当前账本 / 多年演示（2019–2026）
// ============================================================
const demoMode = ref(false)

const {
  data: panoramaData,
  isLoading,
  error,
  refetch,
} = useQuery({
  queryKey: computed(() => LEDGER_QUERY_KEYS.panorama(demoMode.value)),
  queryFn: () => fetchLedgerPanorama(demoMode.value),
  placeholderData: keepPreviousData,
})

const { data: catData } = useQuery({
  queryKey: LEDGER_QUERY_KEYS.categories,
  queryFn: fetchLedgerCategories,
})

const categories = computed(() => catData.value?.items ?? [])
const years = computed<PanoramaYearOut[]>(() => panoramaData.value?.years ?? [])
const totals = computed(() => panoramaData.value?.totals ?? null)

const axisStageRef = ref<InstanceType<typeof YearAxisStage> | null>(null)
const popoverCompRef = ref<InstanceType<typeof YearHoverPopover> | null>(null)
const exModalRef = ref<InstanceType<typeof MonthExhibitionModal> | null>(null)

// ============================================================
// 2. 全局跟随指针提示气泡（.gx-tip，带悬停驻留预判）
// ============================================================
const { tipRef, tipVisible, tipText, tipPos, hideTip } = useGlobalTooltip()

// ============================================================
// 3. 年份悬停双栏预览浮层（安全三角形预判 + 防路过误触）
// ============================================================
const popOpen = ref(false)
const popYearIdx = ref(0)
const popMonthNum = ref(1)
const popPos = ref({ left: 0, top: 0 })
let popAnchor: HTMLElement | null = null
let suppressFocusPreviewUntil = 0

const popYearObj = computed(() => years.value[popYearIdx.value] ?? null)

const stageHintText = computed(() =>
  popOpen.value && popYearObj.value
    ? `${popYearObj.value.year} 年 · 十二个月`
    : years.value.length
      ? '悬停年份 · 展开十二个月'
      : '等待第一笔支出',
)

function previewAllowed(): boolean {
  return typeof window !== 'undefined' && window.matchMedia('(min-width: 721px)').matches
}

function closePreview() {
  yearAim.cancel()
  popOpen.value = false
  popAnchor = null
  hideTip()
}

function placePop() {
  const popEl = popoverCompRef.value?.popRef ?? null
  if (!popEl || !popOpen.value || !popAnchor) return
  const rect = popAnchor.getBoundingClientRect()
  const pos = computePopoverPosition({
    anchor: {
      left: rect.left,
      right: rect.right,
      top: rect.top,
      bottom: rect.bottom,
      width: rect.width,
      height: rect.height,
    },
    popWidth: popEl.offsetWidth || 520,
    popHeight: popEl.offsetHeight || 340,
    viewportWidth: window.innerWidth,
    viewportHeight: window.innerHeight,
    stageTop: axisStageRef.value?.getStageTop() ?? 0,
  })
  if (!pos) {
    closePreview()
    return
  }
  popPos.value = pos
}

function openPreview(idx: number, anchor: HTMLElement) {
  const yObj = years.value[idx]
  if (!yObj) return
  popYearIdx.value = idx
  popMonthNum.value = peakMonth(yObj)
  popAnchor = anchor
  popOpen.value = true
  hideTip()
  nextTick(() => placePop())
}

const yearAim = useHoverAim<number, HTMLElement>({
  getTargetRect: () => {
    if (!popOpen.value) return null
    return popoverCompRef.value?.popRef?.getBoundingClientRect() ?? null
  },
  enterDelayMs: 95,
  aimDelayMs: 280,
  switchDelayMs: 50,
  leaveDelayMs: 180,
  padding: 18,
  shouldStayOpen: () => {
    const popEl = popoverCompRef.value?.popRef ?? null
    if (popOpen.value && popEl) {
      if (popEl.matches(':hover') || popEl.contains(document.activeElement)) return true
      if (popAnchor && (popAnchor.matches(':hover') || popAnchor === document.activeElement)) return true
    }
    return false
  },
  onActivate: (idx, anchor) => {
    if (!previewAllowed()) return
    if (!popOpen.value || popAnchor !== anchor) {
      openPreview(idx, anchor)
    }
  },
  onLeave: () => {
    closePreview()
  },
})

function onYearPointerEnter(idx: number, e: PointerEvent) {
  if (e.pointerType === 'touch' || !previewAllowed()) return
  const el = e.currentTarget as HTMLElement
  if (popOpen.value && popAnchor === el) {
    yearAim.onTargetEnter()
    return
  }
  yearAim.onTriggerEnter(idx, e, el)
}

function onYearPointerLeave(e: PointerEvent) {
  if (e.pointerType === 'touch') return
  yearAim.onTriggerLeave(e)
}

function onYearFocus(idx: number, e: FocusEvent) {
  if (Date.now() < suppressFocusPreviewUntil || !previewAllowed()) return
  const el = e.currentTarget as HTMLElement
  if (!popOpen.value || popAnchor !== el) {
    yearAim.activateImmediate(idx, el)
  }
}

function selectPreviewMonth(m: number) {
  if (popMonthNum.value === m) return
  popMonthNum.value = m
  hideTip()
}

// ============================================================
// 4. 月份展览模态窗（状态与单日延迟拉取）
// ============================================================
const exOpen = ref(false)
const exYearIdx = ref(0)
const exMonthNum = ref(1)
const exDayNum = ref<number | null>(null)
const exDayFilter = ref<'expense' | 'all'>('expense')
let exOpener: HTMLElement | null = null
let exLockUntil = 0
let exFetchTimer: ReturnType<typeof setTimeout> | null = null
const exDebouncedDate = ref('')

useBodyScrollLock(() => exOpen.value)

const exYearObj = computed(() => years.value[exYearIdx.value] ?? null)
const exMonthObj = computed<PanoramaMonthOut | null>(
  () => exYearObj.value?.months[exMonthNum.value - 1] ?? null,
)
const exCurrentDate = computed(() => {
  if (!exYearObj.value || !exDayNum.value) return ''
  return dateKey(exYearObj.value.year, exMonthNum.value, exDayNum.value)
})

function scheduleExDayFetch(dateStr: string, delay: number) {
  if (exFetchTimer) {
    clearTimeout(exFetchTimer)
    exFetchTimer = null
  }
  if (!dateStr) {
    exDebouncedDate.value = ''
    return
  }
  if (delay <= 0) {
    exDebouncedDate.value = dateStr
  } else {
    exFetchTimer = setTimeout(() => {
      exFetchTimer = null
      exDebouncedDate.value = dateStr
    }, delay)
  }
}

function resolveDefaultExDay(mo: PanoramaMonthOut | null, preferDay: number | null): number | null {
  if (!mo) return null
  if (preferDay && mo.days[String(preferDay)]) return preferDay
  const pk = peakDay(mo)
  if (pk) return pk.day
  const firstKey = Object.keys(mo.days).sort((a, b) => Number(a) - Number(b))[0]
  return firstKey ? Number(firstKey) : null
}

function openExhibition(idx: number, month?: number | null, opener?: HTMLElement | null, day?: number | null) {
  if (!years.value.length) return
  const clampedIdx = clamp(idx, 0, years.value.length - 1)
  const yObj = years.value[clampedIdx]
  if (!yObj) return
  exYearIdx.value = clampedIdx
  exMonthNum.value = month || peakMonth(yObj)
  const mo = yObj.months[exMonthNum.value - 1] ?? null
  exDayNum.value = resolveDefaultExDay(mo, day ?? null)
  exOpener = opener ?? (document.activeElement as HTMLElement | null)
  exLockUntil = Date.now() + 280

  wbYear.value = yObj.year
  wbMonth.value = exMonthNum.value
  if (exDayNum.value) {
    wbDate.value = dateKey(yObj.year, exMonthNum.value, exDayNum.value)
  }

  closePreview()
  hideTip()
  exOpen.value = true
  scheduleExDayFetch(exCurrentDate.value, 0)

  nextTick(() => {
    exModalRef.value?.focusClose()
    if (day) {
      setTimeout(() => {
        if (!exOpen.value || exDayNum.value !== day) return
        exModalRef.value?.scrollToDayList()
      }, 80)
    }
  })
}

function closeExhibition() {
  if (!exOpen.value) return
  exOpen.value = false
  if (exFetchTimer) {
    clearTimeout(exFetchTimer)
    exFetchTimer = null
  }
  suppressFocusPreviewUntil = Date.now() + 500
  const op = exOpener
  exOpener = null
  nextTick(() => {
    if (op && op.isConnected) op.focus({ preventScroll: true })
  })
}

function switchExhibitionYear(nextIdx: number) {
  const clampedIdx = clamp(nextIdx, 0, years.value.length - 1)
  const yObj = years.value[clampedIdx]
  if (!yObj) return
  exYearIdx.value = clampedIdx
  exMonthNum.value = peakMonth(yObj)
  const mo = yObj.months[exMonthNum.value - 1] ?? null
  exDayNum.value = resolveDefaultExDay(mo, null)
  exLockUntil = Date.now() + 280
  scheduleExDayFetch(exCurrentDate.value, 0)
}

function selectExMonth(m: number, immediate: boolean) {
  if (!immediate && Date.now() < exLockUntil) return
  if (m === exMonthNum.value && !immediate) return
  exMonthNum.value = m
  const mo = exYearObj.value?.months[m - 1] ?? null
  exDayNum.value = resolveDefaultExDay(mo, null)
  scheduleExDayFetch(exCurrentDate.value, immediate ? 0 : 180)
}

function selectExDay(day: number) {
  const mo = exMonthObj.value
  if (!mo || !mo.days[String(day)]) return
  exDayNum.value = day
  scheduleExDayFetch(exCurrentDate.value, 0)
  exModalRef.value?.scrollToDayList()
}

const { data: exDayData, isLoading: exDayLoading } = useQuery({
  queryKey: computed(() => LEDGER_QUERY_KEYS.day(exDebouncedDate.value, demoMode.value)),
  queryFn: () => fetchLedgerDay(exDebouncedDate.value, demoMode.value),
  placeholderData: keepPreviousData,
  enabled: computed(() => exOpen.value && Boolean(exDebouncedDate.value)),
})

// ============================================================
// 5. 月度周计工作台（默认当前年月，有数据时对齐最新有账月）
// ============================================================
const currentYm = getCurrentYearAndMonth()
const wbYear = ref(currentYm.year)
const wbMonth = ref(currentYm.month)
const wbDate = ref('')
const wbDayFilter = ref<'all' | 'expense' | 'income' | 'active'>('all')

const wbYearObj = computed<PanoramaYearOut | null>(() => {
  return years.value.find((y) => y.year === wbYear.value) ?? years.value[years.value.length - 1] ?? null
})

const wbMonthObj = computed<PanoramaMonthOut | null>(
  () => wbYearObj.value?.months[wbMonth.value - 1] ?? null,
)

function stepWorkbenchMonth(delta: number) {
  let nextM = wbMonth.value + delta
  let nextY = wbYear.value
  if (nextM < 1) {
    nextM = 12
    nextY -= 1
  } else if (nextM > 12) {
    nextM = 1
    nextY += 1
  }
  const hasNextYear = years.value.some((y) => y.year === nextY)
  if (hasNextYear) {
    wbYear.value = nextY
    wbMonth.value = nextM
  } else if (nextY === wbYear.value) {
    wbMonth.value = nextM
  }
}

function openWorkbenchExhibition() {
  const idx = years.value.findIndex((y) => y.year === wbYear.value)
  if (idx >= 0) {
    const dayNum = wbDate.value.startsWith(monthKey(wbYear.value, wbMonth.value))
      ? Number(wbDate.value.slice(8, 10))
      : null
    openExhibition(idx, wbMonth.value, null, dayNum)
  }
}

const { data: wbDayData, isLoading: wbDayLoading } = useQuery({
  queryKey: computed(() => LEDGER_QUERY_KEYS.day(wbDate.value, demoMode.value)),
  queryFn: () => fetchLedgerDay(wbDate.value, demoMode.value),
  placeholderData: keepPreviousData,
  enabled: computed(() => Boolean(wbDate.value) && !error.value),
})

function syncWbDate() {
  const yObj = wbYearObj.value
  const mo = wbMonthObj.value
  if (!yObj || !mo) return
  const ym = monthKey(yObj.year, mo.month)
  if (!wbDate.value.startsWith(ym)) {
    const activeKeys = Object.keys(mo.days)
      .filter((k) => (mo.days[k]?.txCount ?? 0) > 0)
      .map(Number)
      .sort((a, b) => a - b)
    const lastDay = activeKeys[activeKeys.length - 1] ?? 1
    wbDate.value = dateKey(yObj.year, mo.month, lastDay)
  }
}

watch(
  panoramaData,
  (val) => {
    if (!val || !val.years.length) return
    axisStageRef.value?.resetInitScroll()
    const lastY = val.years[val.years.length - 1]!
    const hasCurYear = val.years.some((y) => y.year === wbYear.value)
    if (!hasCurYear) {
      wbYear.value = lastY.year
    }
    const targetY = val.years.find((y) => y.year === wbYear.value) ?? lastY
    const curMo = targetY.months[wbMonth.value - 1]
    if (!curMo || curMo.txCount === 0) {
      const lastActiveMo = [...targetY.months].reverse().find((m) => m.txCount > 0)
      wbMonth.value = lastActiveMo?.month ?? 1
    }
    syncWbDate()
    nextTick(() => {
      requestAnimationFrame(() => requestAnimationFrame(() => axisStageRef.value?.scrollToLatest()))
      setTimeout(() => axisStageRef.value?.scrollToLatest(), 160)
    })
  },
  { immediate: true },
)

watch([wbYear, wbMonth], () => {
  syncWbDate()
})

function switchDataSource(toDemo: boolean) {
  if (demoMode.value === toDemo) return
  closePreview()
  closeExhibition()
  detailTxId.value = null
  demoMode.value = toDemo
}

// ============================================================
// 6. 详情抽屉与原位写操作（共享 LedgerTxDetailDrawer + 备注编辑）
// ============================================================
const detailTxId = ref<number | null>(null)

const { data: detailTx, isLoading: detailLoading } = useQuery({
  queryKey: computed(() => LEDGER_QUERY_KEYS.txDetail(detailTxId.value)),
  queryFn: () => fetchLedgerTransactionDetail(detailTxId.value!),
  enabled: computed(() => detailTxId.value !== null && !demoMode.value),
})

const patchMutation = useMutation({
  mutationFn: ({ txId, body }: { txId: number; body: Parameters<typeof patchLedgerTransaction>[1] }) =>
    patchLedgerTransaction(txId, body),
  onSuccess: (_data, vars) => {
    showNotice('pine', vars.body.note !== undefined ? '已保存人工备注' : '已更新该笔交易分类')
    invalidateLedger()
  },
  onError: (err) => {
    showNotice('rust', getErrorMessage(err))
  },
})

const confirmMutation = useMutation({
  mutationFn: (txId: number) => confirmLedgerTransaction(txId),
  onSuccess: () => {
    showNotice('pine', '已确认该笔交易归类')
    invalidateLedger()
  },
  onError: (err) => {
    showNotice('rust', getErrorMessage(err))
  },
})

function goMonthly(month: string) {
  closeExhibition()
  router.push({ path: MODULE_PATHS.ledgerOverview, query: { month } })
}

function goTransactions(query: { month?: string; date?: string }) {
  closeExhibition()
  router.push({ path: MODULE_PATHS.ledgerTransactions, query })
}

function onDocKeydown(e: KeyboardEvent) {
  if (e.key !== 'Escape') return
  if (tipVisible.value) hideTip()
  if (detailTxId.value !== null) {
    detailTxId.value = null
  } else if (exOpen.value) {
    closeExhibition()
  } else if (popOpen.value) {
    closePreview()
  }
}

function onWindowResize() {
  axisStageRef.value?.updateAxisScroll()
  if (popOpen.value) closePreview()
}

function onWindowScroll() {
  if (popOpen.value) closePreview()
}

onMounted(() => {
  document.addEventListener('keydown', onDocKeydown)
  window.addEventListener('resize', onWindowResize)
  window.addEventListener('scroll', onWindowScroll, { passive: true })
  nextTick(() => {
    requestAnimationFrame(() => requestAnimationFrame(() => axisStageRef.value?.scrollToLatest()))
  })
})

onBeforeUnmount(() => {
  document.removeEventListener('keydown', onDocKeydown)
  window.removeEventListener('resize', onWindowResize)
  window.removeEventListener('scroll', onWindowScroll)
  if (exFetchTimer) clearTimeout(exFetchTimer)
})
</script>

<template>
  <PageFrame
    class="gx-panorama-root"
    eyebrow="收支账本 · 年月全景"
    title="把花销放回时间里"
    subtitle="年份沿数轴排开，宽度随花销增长。悬停年份展开十二个月（支持安全三角形防误触），点击进入月份展览，或在下方周计工作台直接原位改分类、确认与备注。"
    :loading="isLoading && !panoramaData"
    :error="error"
    :notice="notice"
    @retry="refetch()"
    @dismiss-notice="dismissNotice"
  >
    <template #actions>
      <div class="gx-switch" role="group" aria-label="全景数据源">
        <button type="button" :class="{ on: !demoMode }" @click="switchDataSource(false)">
          当前账本
        </button>
        <button type="button" :class="{ on: demoMode }" @click="switchDataSource(true)">
          多年演示
        </button>
      </div>
    </template>

    <template v-if="panoramaData && totals">
      <!-- 多年演示横幅提示 -->
      <div v-if="demoMode" class="gx-demo">
        <b>演示数据</b>
        <span>
          2019—2026 为按固定种子生成的虚构账目（只读预览），用于体验多年数轴滚动、悬停十二月与月份展览交互；查看和修改账本请切回「当前账本」。
        </span>
      </div>

      <!-- 跨全周期 4 格 KPI 汇总条 -->
      <section class="gx-kpis" aria-label="总览指标">
        <div class="gx-kpi">
          <span>总花销</span>
          <b>{{ formatMoney(totals.expenseYuan) }}</b>
          <i>{{ totals.txCount }} 笔收支 · 净结余 {{ formatMoney(totals.netYuan) }}</i>
        </div>
        <div class="gx-kpi">
          <span>覆盖范围</span>
          <b>{{ totals.rangeLabel }}</b>
          <i>{{ totals.years }} 个年份 · {{ totals.activeMonths }} 个有数据月份</i>
        </div>
        <div class="gx-kpi">
          <span>月均花销</span>
          <b>{{ formatMoney(totals.monthlyAvgYuan) }}</b>
          <i>按有数据的月份平均</i>
        </div>
        <div class="gx-kpi">
          <span>最高月</span>
          <template v-if="totals.peakMonth">
            <b>{{ totals.peakMonth.key.slice(0, 4) }} 年 {{ Number(totals.peakMonth.key.slice(5, 7)) }} 月</b>
            <i>{{ formatMoney(totals.peakMonth.expenseYuan) }} · {{ totals.peakMonth.count }} 笔</i>
          </template>
          <template v-else>
            <b>—</b>
            <i>还没有支出数据</i>
          </template>
        </div>
      </section>

      <!-- 第一层：深色舞台 & 年份数轴 -->
      <YearAxisStage
        ref="axisStageRef"
        :years="years"
        :demo-mode="demoMode"
        :pop-open="popOpen"
        :active-year-idx="popYearIdx"
        :stage-hint-text="stageHintText"
        @year-pointer-enter="onYearPointerEnter"
        @year-pointer-leave="onYearPointerLeave"
        @year-focus="onYearFocus"
        @year-blur="yearAim.onTriggerLeave()"
        @open-exhibition="(idx, opener) => openExhibition(idx, null, opener)"
        @axis-scroll="popOpen && closePreview()"
      />

      <!-- 融合工作台：当月周计详历与常驻明细 -->
      <MonthlyWorkbench
        v-if="wbYearObj && wbMonthObj"
        v-model:year="wbYear"
        v-model:month="wbMonth"
        v-model:selected-date="wbDate"
        v-model:day-filter="wbDayFilter"
        :years="years"
        :year-obj="wbYearObj"
        :month-obj="wbMonthObj"
        :day-data="wbDayData"
        :day-loading="wbDayLoading && !wbDayData"
        :categories="categories"
        :demo-mode="demoMode"
        @step-month="stepWorkbenchMonth"
        @open-exhibition="openWorkbenchExhibition"
        @change-category="(txId, category) => patchMutation.mutate({ txId, body: { category } })"
        @confirm="(txId) => confirmMutation.mutate(txId)"
        @open-detail="(txId) => (detailTxId = txId)"
        @go-transactions-date="(date) => router.push({ path: MODULE_PATHS.ledgerTransactions, query: { date } })"
      />
    </template>

    <!-- 第二层：年份悬停双栏预览浮层 -->
    <YearHoverPopover
      ref="popoverCompRef"
      :open="popOpen"
      :year-obj="popYearObj"
      :year-idx="popYearIdx"
      :month-num="popMonthNum"
      :pos="popPos"
      @pointer-enter="yearAim.onTargetEnter()"
      @pointer-leave="yearAim.onTargetLeave()"
      @focus-in="yearAim.onTargetEnter()"
      @focus-out="yearAim.onTargetLeave()"
      @close="closePreview"
      @select-month="selectPreviewMonth"
      @open-exhibition="(idx, month, day) => openExhibition(idx, month, popAnchor, day)"
    />

    <!-- 第三层：月份展览模态弹窗 -->
    <MonthExhibitionModal
      ref="exModalRef"
      v-model:day-filter="exDayFilter"
      :open="exOpen"
      :years="years"
      :year-idx="exYearIdx"
      :month-num="exMonthNum"
      :day-num="exDayNum"
      :day-data="exDayData"
      :day-loading="exDayLoading && !exDayData"
      :categories="categories"
      :demo-mode="demoMode"
      @close="closeExhibition"
      @switch-year="switchExhibitionYear"
      @select-month="selectExMonth"
      @select-day="selectExDay"
      @change-category="(txId, category) => patchMutation.mutate({ txId, body: { category } })"
      @confirm="(txId) => confirmMutation.mutate(txId)"
      @open-detail="(txId) => (detailTxId = txId)"
      @go-monthly="goMonthly"
      @go-transactions="goTransactions"
    />

    <!-- 共享交易详情与关系抽屉（支持人工备注编辑与 AA 冲抵） -->
    <LedgerTxDetailDrawer
      :open="detailTxId !== null"
      :tx="detailTx"
      :loading="detailLoading"
      :editable-note="!demoMode"
      :editable-aa="!demoMode"
      :saving-note="patchMutation.isPending.value"
      @close="detailTxId = null"
      @save-note="(txId, note) => patchMutation.mutate({ txId, body: { note } })"
      @select-tx="(txId) => (detailTxId = txId)"
    />

    <!-- 全局鼠标跟随深色提示气泡（z-60） -->
    <Teleport to="body">
      <div
        v-if="tipVisible"
        ref="tipRef"
        class="gx-tip"
        :class="{ 'is-below': tipPos.below }"
        :style="{ left: `${tipPos.left}px`, top: `${tipPos.top}px` }"
      >
        {{ tipText }}
      </div>
    </Teleport>
  </PageFrame>
</template>
