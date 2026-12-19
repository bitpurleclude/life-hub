<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'
import {
  AlertCircle,
  Building2,
  Database,
  Landmark,
  Loader2,
  Pencil,
  Plus,
  Trash2,
  Wallet,
} from 'lucide-vue-next'
import SurfaceCard from '@/components/ui/SurfaceCard.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import { formatCurrency, formatWan } from '@/utils/format'
import type { CashflowBasis, HouseBaselineMeta, HouseScenarioSummary } from './types'

const props = withDefaults(
  defineProps<{
    scenarios: HouseScenarioSummary[]
    selectedScenarioId?: string
    asOf?: string
    basis: CashflowBasis
    baseline?: HouseBaselineMeta | null
    isUpdating?: boolean
    canManageCustom?: boolean
  }>(),
  {
    canManageCustom: true,
  },
)

const emit = defineEmits<{
  selectScenario: [id: string]
  'update:basis': [basis: CashflowBasis]
  createScenario: []
  editScenario: [scenario: HouseScenarioSummary]
  deleteScenario: [id: string]
}>()

const confirmingDeleteId = ref<string | null>(null)
let confirmTimer: ReturnType<typeof setTimeout> | null = null

function clearDeleteConfirm() {
  confirmingDeleteId.value = null
  if (confirmTimer !== null) {
    clearTimeout(confirmTimer)
    confirmTimer = null
  }
}

onBeforeUnmount(clearDeleteConfirm)

function onRequestDelete(id: string) {
  if (confirmingDeleteId.value === id) {
    clearDeleteConfirm()
    emit('deleteScenario', id)
    return
  }
  clearDeleteConfirm()
  confirmingDeleteId.value = id
  confirmTimer = setTimeout(() => {
    confirmingDeleteId.value = null
    confirmTimer = null
  }, 4000)
}

function onSelectCard(id: string) {
  if (confirmingDeleteId.value && confirmingDeleteId.value !== id) {
    clearDeleteConfirm()
  }
  emit('selectScenario', id)
}

const ledgerEnabled = computed(() => props.baseline?.ledgerConnected ?? true)

const sampleMonthsRange = computed(() => {
  const months = props.baseline?.ledgerSampleMonths ?? []
  if (months.length === 0) return ''
  if (months.length === 1) return `样本 ${months[0]}`
  return `样本 ${months[0]} ~ ${months[months.length - 1]}（${months.length} 个月）`
})

const fundSummaryText = computed(() => {
  const b = props.baseline
  if (!b) return ''
  const parts = [
    `${formatCurrency(b.fundBalanceYuan, { decimals: 0, symbol: false })} 元`,
    `口径 ${b.fundBalanceAsOf}`,
  ]
  if (b.fundBalanceNote) {
    parts.push(b.fundBalanceNote)
  }
  return parts.join(' · ')
})

function onSwitchBasis(next: CashflowBasis) {
  if (next === 'ledger' && !ledgerEnabled.value) return
  if (next === props.basis) return
  emit('update:basis', next)
}

function formatPreviewTag(sc: HouseScenarioSummary): string | null {
  const res = sc.result
  if (!res) return null
  if (res.monthsToReady === 0) return '当前已达标'
  if (res.readyMonth && res.monthsToReady !== null && res.monthsToReady !== undefined) {
    return `${res.readyMonth} · ${res.monthsToReady} 个月`
  }
  if (res.readyMonth) return res.readyMonth
  if (res.monthsToReady !== null && res.monthsToReady !== undefined) {
    return `${res.monthsToReady} 个月`
  }
  return null
}
</script>

<template>
  <SurfaceCard>
    <!-- 顶部栏：标题 + 口径切换 + 口径日 -->
    <div class="flex flex-wrap items-center justify-between gap-2.5 mb-3">
      <div class="flex items-center gap-2">
        <Building2 class="h-4 w-4 text-pine shrink-0" />
        <span class="text-xs font-semibold text-ink">购房方案</span>
        <span
          v-if="isUpdating"
          class="inline-flex items-center gap-1 rounded-md bg-surface-muted px-1.5 py-0.5 text-[11px] text-ink-muted"
        >
          <Loader2 class="h-3 w-3 animate-spin" />
          更新中
        </span>
      </div>

      <div class="flex flex-wrap items-center gap-2.5">
        <div
          class="inline-flex items-center rounded-lg border border-border bg-canvas p-0.5 text-xs"
          role="group"
          aria-label="收支基线口径"
        >
          <button
            type="button"
            class="rounded-md px-2.5 py-1 font-medium transition-colors"
            :class="[
              basis === 'ledger'
                ? 'bg-surface text-pine shadow-xs'
                : 'text-ink-secondary hover:text-ink',
              !ledgerEnabled ? 'opacity-45 cursor-not-allowed' : 'cursor-pointer',
            ]"
            :disabled="!ledgerEnabled"
            :title="!ledgerEnabled ? '收支账本未接入，当前仅支持画像计划' : '使用账本实测银行卡余额与月均结余'"
            @click="onSwitchBasis('ledger')"
          >
            账本实测
          </button>
          <button
            type="button"
            class="rounded-md px-2.5 py-1 font-medium transition-colors cursor-pointer"
            :class="
              basis === 'plan'
                ? 'bg-surface text-pine shadow-xs'
                : 'text-ink-secondary hover:text-ink'
            "
            title="使用事实库画像存款与计划月存"
            @click="onSwitchBasis('plan')"
          >
            画像计划
          </button>
        </div>

        <span v-if="baseline && !baseline.ledgerConnected" class="text-[11px] text-amber">
          账本未接入
        </span>
        <span v-if="asOf" class="num text-[11px] text-ink-muted">口径日 {{ asOf }}</span>
      </div>
    </div>

    <!-- 方案切换按钮组 + 新建方案 -->
    <div class="flex flex-wrap items-stretch gap-2">
      <div
        v-for="sc in scenarios"
        :key="sc.id"
        role="button"
        tabindex="0"
        class="group relative rounded-lg border px-3 py-2 text-left text-xs transition-colors cursor-pointer focus:outline-none focus-visible:ring-2 focus-visible:ring-pine/40"
        :class="
          selectedScenarioId === sc.id
            ? 'border-pine bg-pine-soft/60 text-pine font-medium'
            : 'border-border bg-canvas text-ink-secondary hover:border-border-strong'
        "
        :title="sc.note || undefined"
        @click="onSelectCard(sc.id)"
        @keydown.enter.self="onSelectCard(sc.id)"
        @keydown.space.self.prevent="onSelectCard(sc.id)"
      >
        <div class="flex items-center justify-between gap-2">
          <div class="flex items-center gap-1.5 min-w-0">
            <span class="truncate">{{ sc.name }}</span>
            <StatusBadge v-if="sc.recommended" tone="pine">推荐</StatusBadge>
            <span
              v-if="sc.custom"
              class="inline-flex items-center rounded bg-indigo-soft px-1.5 py-0.5 text-[10px] font-medium leading-3 text-indigo shrink-0"
            >
              自建
            </span>
          </div>

          <div
            v-if="canManageCustom && sc.custom"
            class="flex items-center gap-0.5 shrink-0 ml-1"
            @click.stop
          >
            <button
              type="button"
              class="inline-flex h-5 w-5 items-center justify-center rounded text-ink-muted hover:bg-surface hover:text-ink transition-colors cursor-pointer"
              title="编辑方案名称与备注"
              aria-label="编辑方案"
              @click.stop="emit('editScenario', sc)"
            >
              <Pencil class="h-3 w-3" />
            </button>

            <button
              v-if="confirmingDeleteId === sc.id"
              type="button"
              class="inline-flex items-center rounded bg-rust px-1.5 py-0.5 text-[10px] font-medium leading-3 text-white hover:opacity-90 transition-opacity cursor-pointer"
              title="再次点击确认删除该自建方案"
              @click.stop="onRequestDelete(sc.id)"
            >
              确认删?
            </button>
            <button
              v-else
              type="button"
              class="inline-flex h-5 w-5 items-center justify-center rounded text-ink-muted hover:bg-rust-soft hover:text-rust transition-colors cursor-pointer"
              title="删除该自建方案"
              aria-label="删除方案"
              @click.stop="onRequestDelete(sc.id)"
            >
              <Trash2 class="h-3 w-3" />
            </button>
          </div>
        </div>

        <div
          class="num mt-1 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[11px]"
          :class="selectedScenarioId === sc.id ? 'text-pine/85' : 'text-ink-muted'"
        >
          <span>总价 {{ formatWan(sc.priceYuan, 0) }}</span>
          <span v-if="formatPreviewTag(sc)">· {{ formatPreviewTag(sc) }}</span>
        </div>
      </div>

      <!-- 新建自建方案入口 -->
      <button
        v-if="canManageCustom"
        type="button"
        class="inline-flex flex-col items-center justify-center gap-0.5 rounded-lg border border-dashed border-pine/55 bg-pine-soft/30 px-3.5 py-2 text-xs font-medium text-pine hover:border-pine hover:bg-pine-soft/65 transition-colors cursor-pointer"
        @click="emit('createScenario')"
      >
        <span class="inline-flex items-center gap-1">
          <Plus class="h-3.5 w-3.5" />
          新建方案
        </span>
        <span class="text-[10px] font-normal text-pine/75">自定义对比</span>
      </button>
    </div>

    <!-- 基线数据来源溯源条 -->
    <div
      v-if="baseline"
      class="mt-3 pt-3 border-t border-border/80 flex flex-wrap items-center gap-x-4 gap-y-2 text-[11px] text-ink-secondary"
    >
      <div class="inline-flex items-center gap-1.5 min-w-0">
        <Wallet class="h-3.5 w-3.5 text-ink-muted shrink-0" />
        <span class="text-ink-muted">现金：</span>
        <span class="font-medium text-ink">{{ baseline.cashSourceLabel }}</span>
        <span class="num text-ink-secondary">{{ formatWan(baseline.cashYuan) }}</span>
        <span v-if="baseline.cashAsOf" class="num text-ink-muted">· {{ baseline.cashAsOf }}</span>
      </div>

      <div class="inline-flex items-center gap-1.5 min-w-0">
        <Database class="h-3.5 w-3.5 text-ink-muted shrink-0" />
        <span class="text-ink-muted">月存：</span>
        <span class="font-medium text-ink">{{ baseline.monthlySaveSourceLabel }}</span>
        <span class="num text-ink-secondary">{{ formatCurrency(baseline.monthlySaveYuan, { decimals: 0 }) }}/月</span>
        <span v-if="sampleMonthsRange" class="num text-ink-muted">· {{ sampleMonthsRange }}</span>
      </div>

      <div class="inline-flex items-center gap-1.5 min-w-0">
        <Landmark class="h-3.5 w-3.5 text-ink-muted shrink-0" />
        <span class="text-ink-muted">公积金：</span>
        <StatusBadge
          :tone="baseline.fundBalanceConfirmed ? 'slate' : 'amber'"
          :dot="!baseline.fundBalanceConfirmed"
        >
          <AlertCircle v-if="!baseline.fundBalanceConfirmed" class="h-3 w-3 shrink-0" />
          <span class="num">{{ fundSummaryText }}</span>
        </StatusBadge>
      </div>
    </div>
  </SurfaceCard>
</template>
