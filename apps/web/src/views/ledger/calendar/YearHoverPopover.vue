<script setup lang="ts">
import { computed, ref } from 'vue'
import type { PanoramaMonthOut, PanoramaYearOut } from '@/types'
import { useHoverAim } from '@/framework/composables/useHoverIntent'
import {
  DOWS,
  buildAreaCalendarCells,
  compactMoney,
  formatMoney,
  heat,
  monthMax,
  monthMin,
  sizeFor,
} from '../panoramaUtils'

const props = defineProps<{
  open: boolean
  yearObj: PanoramaYearOut | null
  yearIdx: number
  monthNum: number
  pos: { left: number; top: number }
}>()

const emit = defineEmits<{
  (e: 'pointer-enter'): void
  (e: 'pointer-leave'): void
  (e: 'focus-in'): void
  (e: 'focus-out'): void
  (e: 'close'): void
  (e: 'select-month', month: number): void
  (e: 'open-exhibition', yearIdx: number, month: number | null, day?: number | null): void
}>()

const popRef = ref<HTMLElement | null>(null)
const popDaysRef = ref<HTMLElement | null>(null)

const monthAim = useHoverAim<number>({
  getTargetRect: () => popDaysRef.value?.getBoundingClientRect() ?? null,
  enterDelayMs: 40,
  aimDelayMs: 280,
  switchDelayMs: 35,
  padding: 16,
  onActivate: (m) => emit('select-month', m),
})

const monthObj = computed<PanoramaMonthOut | null>(
  () => props.yearObj?.months[props.monthNum - 1] ?? null,
)

const monthCards = computed(() => {
  const yObj = props.yearObj
  if (!yObj) return []
  const mx = Math.max(1, monthMax(yObj))
  const mn = monthMin(yObj)
  return yObj.months.map((mo) => {
    const empty = !(mo.expenseYuan > 0)
    const size = empty ? 15 : sizeFor(mo.expenseYuan, mx, 22, 44)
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

const calCells = computed(() => {
  if (!props.yearObj || !monthObj.value) return []
  return buildAreaCalendarCells(props.yearObj, monthObj.value, { min: 6, max: 18, empty: 8 })
})

defineExpose({
  popRef,
})
</script>

<template>
  <Teleport to="body">
    <aside
      v-if="open && yearObj && monthObj"
      ref="popRef"
      class="gx-pop"
      :style="{ left: `${pos.left}px`, top: `${pos.top}px` }"
      :aria-label="`${yearObj.year} 年月份预览`"
      @pointerenter="emit('pointer-enter')"
      @pointerleave="emit('pointer-leave')"
      @focusin="emit('focus-in')"
      @focusout="emit('focus-out')"
    >
      <div class="gx-pop-head">
        <div class="gx-pop-title">
          <span>{{ yearObj.year }}</span>
          <em>{{ yearObj.activeMonths }} 个月 · {{ yearObj.txCount }} 笔</em>
        </div>
        <div class="gx-pop-right">
          <b>{{ formatMoney(yearObj.expenseYuan) }}</b>
          <button type="button" class="gx-icon" aria-label="关闭预览" @click="emit('close')">×</button>
        </div>
      </div>

      <div class="gx-pop-body">
        <div class="gx-pop-months">
          <div class="gx-mini-label">
            <span>十二个月</span>
            <span>面积为花销</span>
          </div>
          <div class="gx-months">
            <button
              v-for="card in monthCards"
              :key="card.mo.key"
              type="button"
              class="gx-month"
              :class="{ 'is-empty': card.empty, 'is-on': card.mo.month === monthNum }"
              :style="{ '--s': `${card.size}px`, '--bg': card.bg, '--ink-c': card.ink }"
              :aria-label="`${yearObj.year} 年 ${card.mo.month} 月，${card.empty ? '没有支出' : `${formatMoney(card.mo.expenseYuan)}，${card.mo.txCount} 笔`}`"
              @pointerenter="monthAim.onTriggerEnter(card.mo.month, $event)"
              @pointerleave="monthAim.onTriggerLeave($event)"
              @focus="monthAim.activateImmediate(card.mo.month)"
              @click="emit('open-exhibition', yearIdx, card.mo.month)"
            >
              <span class="gx-month-box">{{ card.mo.month }}</span>
              <span class="gx-month-amt">{{ card.empty ? '—' : compactMoney(card.mo.expenseYuan) }}</span>
            </button>
          </div>
        </div>

        <div
          ref="popDaysRef"
          class="gx-pop-days"
          @pointerenter="monthAim.onTargetEnter()"
        >
          <div class="gx-mini-label">
            <span>{{ monthObj.month }} 月</span>
            <span>
              {{
                monthObj.expenseYuan > 0
                  ? `${formatMoney(monthObj.expenseYuan)} · ${monthObj.txCount} 笔`
                  : '没有支出'
              }}
            </span>
          </div>
          <div class="gx-cal">
            <span v-for="d in DOWS" :key="d" class="gx-dow">{{ d }}</span>
            <template v-for="cell in calCells" :key="cell.key">
              <span v-if="cell.kind === 'blank'" class="gx-day is-blank" />
              <div
                v-else
                class="gx-day"
                :class="{ 'is-empty': cell.empty, 'has-tx': cell.hasActivity }"
                :data-tip="cell.tipText"
                role="img"
                :aria-label="cell.tipText"
                @click="cell.hasActivity && emit('open-exhibition', yearIdx, monthObj.month, cell.day)"
              >
                <span class="gx-day-n">{{ cell.day }}</span>
                <i class="gx-day-box" :style="{ '--s': `${cell.size}px`, '--bg': cell.bg }" />
              </div>
            </template>
          </div>
        </div>
      </div>

      <div class="gx-pop-foot">
        <span>悬停月份切换每日 · 点击日期看每一单</span>
        <button type="button" class="gx-link" @click="emit('open-exhibition', yearIdx, null)">
          全年展览 →
        </button>
      </div>
    </aside>
  </Teleport>
</template>
