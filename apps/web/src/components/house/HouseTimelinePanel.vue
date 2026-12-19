<script setup lang="ts">
import { Loader2 } from 'lucide-vue-next'
import SurfaceCard from '@/components/ui/SurfaceCard.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import SavingsTimelineChart from '@/components/charts/SavingsTimelineChart.vue'
import { formatCurrency, formatPercent, formatWan } from '@/utils/format'
import type { HouseLoanItem, HouseTimelinePoint } from './types'

defineProps<{
  downYuan: number
  otherCostsYuan: number
  totalNeedYuan: number
  timeline: HouseTimelinePoint[]
  loans: HouseLoanItem[]
  isUpdating?: boolean
}>()
</script>

<template>
  <SurfaceCard class="flex flex-col justify-between gap-4">
    <div>
      <div class="flex flex-wrap items-center justify-between gap-2 mb-3">
        <div>
          <h2 class="text-[15px] font-semibold text-ink">现金累积与首期需求线</h2>
          <p class="num text-xs text-ink-muted mt-0.5">
            首付 {{ formatWan(downYuan) }} + 首付外费用 {{ formatWan(otherCostsYuan) }}
          </p>
        </div>

        <div class="flex items-center gap-2">
          <span
            v-if="isUpdating"
            class="inline-flex items-center gap-1 rounded-md bg-surface-muted px-2 py-0.5 text-[11px] text-ink-muted"
          >
            <Loader2 class="h-3 w-3 animate-spin" />
            测算中
          </span>
          <StatusBadge tone="indigo">总需 {{ formatWan(totalNeedYuan) }}</StatusBadge>
        </div>
      </div>

      <div class="transition-opacity duration-200" :class="isUpdating ? 'opacity-70' : 'opacity-100'">
        <SavingsTimelineChart :timeline="timeline" :total-need-yuan="totalNeedYuan" />
      </div>
    </div>

    <div
      class="grid grid-cols-1 sm:grid-cols-2 gap-2.5 pt-3 border-t border-border text-xs transition-opacity duration-200"
      :class="isUpdating ? 'opacity-70' : 'opacity-100'"
    >
      <div
        v-for="loan in loans"
        :key="loan.kind"
        class="rounded-lg bg-canvas p-3 border border-border/70"
      >
        <div class="flex items-center justify-between gap-2">
          <span class="font-medium text-ink">{{ loan.kindLabel }}</span>
          <span class="num text-ink-muted">
            {{ formatPercent(loan.annualRate, { decimals: 2 }) }} · {{ loan.years }} 年
          </span>
        </div>
        <div class="num text-sm font-semibold text-ink mt-1">
          本金 {{ formatWan(loan.principalYuan) }} · 首月 {{ formatCurrency(loan.firstPaymentYuan) }}
        </div>
        <div class="num text-[11px] text-ink-muted mt-0.5">
          总利息 {{ formatWan(loan.totalInterestYuan) }} · 末月 {{ formatCurrency(loan.lastMonthPaymentYuan, { decimals: 0 }) }}
        </div>
      </div>
    </div>
  </SurfaceCard>
</template>
