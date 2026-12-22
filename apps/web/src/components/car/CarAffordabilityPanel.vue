<script setup lang="ts">
import { computed } from 'vue'
import { ArrowUpRight, Wallet } from 'lucide-vue-next'
import SurfaceCard from '@/components/ui/SurfaceCard.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import MetricCard from '@/components/ui/MetricCard.vue'
import type { CarAffordabilityOut } from '@/types'
import { formatCurrency } from '@/utils/format'

const props = defineProps<{
  affordability: CarAffordabilityOut
  cashflowBasis: 'ledger' | 'plan'
}>()

const emit = defineEmits<{
  'update:cashflowBasis': [value: 'ledger' | 'plan']
  goLedger: []
}>()

const savingsSourceText = computed(() => {
  const base = props.affordability.cashSavingsSource === 'ledger' ? '账本余额' : '画像存款'
  return props.affordability.cashSavingsAsOf ? `${base} ${props.affordability.cashSavingsAsOf}` : base
})
</script>

<template>
  <SurfaceCard>
    <div class="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-3 mb-4">
      <div class="min-w-0">
        <div class="flex flex-wrap items-center gap-2">
          <Wallet class="h-4 w-4 text-pine shrink-0" />
          <h2 class="text-[15px] font-semibold text-ink">存款与流水联动 · 可负担月供</h2>
          <StatusBadge :tone="affordability.basis === 'ledger' ? 'pine' : 'indigo'">
            {{ affordability.basisLabel }}
          </StatusBadge>
          <StatusBadge v-if="!affordability.cashSavingsConfirmed" tone="amber">存款未确认</StatusBadge>
        </div>
        <p class="text-xs text-ink-muted mt-1 break-words">{{ affordability.explanation }}</p>
      </div>

      <div class="flex flex-wrap items-center gap-2 shrink-0">
        <div class="inline-flex rounded-lg border border-border bg-canvas p-0.5 text-xs">
          <button
            type="button"
            class="rounded-md px-2.5 py-1 font-medium transition-colors cursor-pointer"
            :class="cashflowBasis === 'ledger' ? 'bg-pine text-surface' : 'text-ink-secondary hover:text-ink'"
            :disabled="!affordability.ledgerConnected"
            @click="emit('update:cashflowBasis', 'ledger')"
          >
            按账本实测流水
          </button>
          <button
            type="button"
            class="rounded-md px-2.5 py-1 font-medium transition-colors cursor-pointer"
            :class="cashflowBasis === 'plan' ? 'bg-pine text-surface' : 'text-ink-secondary hover:text-ink'"
            @click="emit('update:cashflowBasis', 'plan')"
          >
            按画像计划口径
          </button>
        </div>
        <button
          type="button"
          class="inline-flex items-center gap-1 rounded-lg border border-border bg-canvas px-2.5 py-1.5 text-xs font-medium text-pine hover:border-pine cursor-pointer"
          @click="emit('goLedger')"
        >
          看收支流水
          <ArrowUpRight class="h-3.5 w-3.5" />
        </button>
      </div>
    </div>

    <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
      <MetricCard
        label="稳健可负担月供"
        class="!border-pine/30 !bg-pine-soft/45 !shadow-none"
        value-class="text-pine"
        :hint="`含养车月总 ≤ ${formatCurrency(affordability.comfortableMonthlyTotalYuan, { decimals: 0 })} · 仍留 ${Math.round(affordability.reserveSavingsRatio * 100)}% 储蓄`"
        hint-wrap
      >
        <template #value>
          {{ formatCurrency(affordability.comfortableMonthlyPaymentYuan, { decimals: 0 }) }}
          <span class="text-xs font-normal text-ink-secondary">/月</span>
        </template>
      </MetricCard>

      <MetricCard
        label="极限可负担月供"
        class="!bg-canvas !shadow-none"
        :hint="`月总 ≤ ${formatCurrency(affordability.maxMonthlyTotalYuan, { decimals: 0 })} · 红线 ${formatCurrency(affordability.redLinePaymentYuan, { decimals: 0 })}`"
        hint-wrap
      >
        <template #value>
          {{ formatCurrency(affordability.maxMonthlyPaymentYuan, { decimals: 0 }) }}
          <span class="text-xs font-normal text-ink-muted">/月</span>
        </template>
      </MetricCard>

      <MetricCard
        :label="affordability.basis === 'ledger' ? '近月实测月均净结余' : '画像保守月结余'"
        class="!bg-canvas !shadow-none"
        :hint="
          affordability.basis === 'ledger' && affordability.ledgerAvgIncomeYuan !== null && affordability.ledgerAvgExpenseYuan !== null
            ? `收 ${formatCurrency(affordability.ledgerAvgIncomeYuan, { decimals: 0 })} − 支 ${formatCurrency(affordability.ledgerAvgExpenseYuan, { decimals: 0 })}（画像 ${formatCurrency(affordability.planNetYuan, { decimals: 0 })}）`
            : `到手 ${formatCurrency(affordability.planIncomeYuan, { decimals: 0 })} · 全口径支 ${formatCurrency(affordability.planExpenseYuan, { decimals: 0 })}`
        "
        hint-wrap
      >
        <template #value>
          {{ formatCurrency(affordability.effectiveMonthlyNetYuan, { decimals: 0 }) }}
          <span class="text-xs font-normal text-ink-muted">/月</span>
        </template>
      </MetricCard>

      <MetricCard
        label="现有现金存款"
        class="!bg-canvas !shadow-none"
        :value="formatCurrency(affordability.cashSavingsYuan, { decimals: 0 })"
        :hint="`${savingsSourceText} · 留 ${affordability.emergencyMonths} 月应急垫 ${formatCurrency(affordability.emergencyReserveYuan, { decimals: 0 })} · 可动用 ${formatCurrency(affordability.availableDownCashYuan, { decimals: 0 })}`"
        hint-wrap
      />
    </div>
  </SurfaceCard>
</template>
