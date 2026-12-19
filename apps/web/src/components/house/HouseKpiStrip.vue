<script setup lang="ts">
import MetricCard from '@/components/ui/MetricCard.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import { formatCurrency, formatMonthLabel, formatWan } from '@/utils/format'

defineProps<{
  affordableNow: boolean
  monthsToReady?: number | null
  readyMonth?: string | null
  totalNeedYuan: number
  cashNeededYuan: number
  fundBalanceAtReadyYuan: number
  monthlyPaymentYuan: number
  monthlyPaymentAfterFundYuan: number
  totalLoanAmount: number
  totalInterestYuan: number
  lastMonthPaymentYuan: number
  isUpdating?: boolean
}>()
</script>

<template>
  <div
    class="grid grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4 transition-opacity duration-200"
    :class="isUpdating ? 'opacity-70' : 'opacity-100'"
  >
    <MetricCard
      label="预计买得起时间"
      :value="
        affordableNow
          ? '当前已达标'
          : monthsToReady !== null && monthsToReady !== undefined
            ? `${monthsToReady} 个月后`
            : '超 50 年未达标'
      "
      value-class="text-pine"
      :hint="readyMonth ? `目标节点 ${formatMonthLabel(readyMonth)}` : '请调整月存或首付预算'"
    >
      <template #badge>
        <StatusBadge :tone="isUpdating ? 'amber' : 'pine'" :dot="isUpdating">
          {{ isUpdating ? '测算中' : '蓄水测算' }}
        </StatusBadge>
      </template>
    </MetricCard>

    <MetricCard
      label="总准备资金 / 需现金"
      :value="formatWan(totalNeedYuan)"
      :hint="`达标时需现金 ${formatWan(cashNeededYuan)} · 公积金余额 ${formatWan(fundBalanceAtReadyYuan)}`"
    />

    <MetricCard
      label="首月组合月供"
      :value="formatCurrency(monthlyPaymentYuan)"
      value-class="text-indigo"
      :hint="`公积金冲还后现金掏 ${formatCurrency(monthlyPaymentAfterFundYuan)}`"
    />

    <MetricCard
      label="贷款总额 / 总利息"
      :value="formatWan(totalLoanAmount)"
      :hint="`利息合计 ${formatWan(totalInterestYuan)} · 末月 ${formatCurrency(lastMonthPaymentYuan, { decimals: 0 })}`"
    />
  </div>
</template>
