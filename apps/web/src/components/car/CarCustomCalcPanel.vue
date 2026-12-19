<script setup lang="ts">
import SurfaceCard from '@/components/ui/SurfaceCard.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import CarFirstPaymentText from '@/components/car/CarFirstPaymentText.vue'
import type { CarFinanceOut } from '@/types'
import { formatCurrency, formatPercent, formatWan } from '@/utils/format'

defineProps<{
  downPayment: number
  plan: string
  priceYuan: number
  upkeepMonthlyYuan: number
  interestFree: boolean
  finance?: CarFinanceOut
}>()

const emit = defineEmits<{
  'update:priceYuan': [value: number]
  'update:upkeepMonthlyYuan': [value: number]
  'update:interestFree': [value: boolean]
}>()
</script>

<template>
  <SurfaceCard>
    <div class="flex flex-wrap items-center justify-between gap-2 mb-3">
      <div>
        <h2 class="text-[15px] font-semibold text-ink">自由车价测算器</h2>
        <p class="text-xs text-ink-muted mt-0.5">
          随下方首付比例（{{ formatPercent(downPayment, { decimals: 0 }) }}）与补贴方案（{{ plan }}）同步计算任意新车
        </p>
      </div>
      <StatusBadge v-if="finance?.totalOverLimit" tone="rust">月总支出超红线</StatusBadge>
      <StatusBadge v-else tone="pine">符合预算红线</StatusBadge>
    </div>

    <div class="grid grid-cols-1 lg:grid-cols-12 gap-4 items-end">
      <div class="lg:col-span-5 grid grid-cols-2 sm:grid-cols-3 gap-3 text-xs">
        <label class="space-y-1">
          <span class="text-ink-secondary">车价（元）</span>
          <input
            :value="priceYuan"
            type="number"
            step="5000"
            class="num w-full rounded-lg border border-border bg-canvas px-2.5 py-2 text-sm text-ink"
            @input="emit('update:priceYuan', Number(($event.target as HTMLInputElement).value) || 0)"
          />
        </label>
        <label class="space-y-1">
          <span class="text-ink-secondary">月养车费（元）</span>
          <input
            :value="upkeepMonthlyYuan"
            type="number"
            step="50"
            class="num w-full rounded-lg border border-border bg-canvas px-2.5 py-2 text-sm text-ink"
            @input="emit('update:upkeepMonthlyYuan', Number(($event.target as HTMLInputElement).value) || 0)"
          />
        </label>
        <label class="flex items-center gap-2 pb-2 cursor-pointer select-none">
          <input
            :checked="interestFree"
            type="checkbox"
            class="accent-pine"
            @change="emit('update:interestFree', ($event.target as HTMLInputElement).checked)"
          />
          <span class="text-ink font-medium">厂家 0 息</span>
        </label>
      </div>

      <div v-if="finance" class="lg:col-span-7 grid grid-cols-2 sm:grid-cols-4 gap-2.5 text-xs">
        <div class="rounded-lg bg-canvas p-2.5 border border-border">
          <div class="text-ink-muted">签约当天现金</div>
          <div class="num text-sm font-semibold text-ink mt-0.5">{{ formatWan(finance.upfrontCashYuan) }}</div>
        </div>
        <div class="rounded-lg bg-canvas p-2.5 border border-border">
          <div class="text-ink-muted">补贴后首期</div>
          <div class="text-sm font-semibold text-pine mt-0.5">
            <CarFirstPaymentText
              :first-payment-yuan="finance.firstPaymentYuan"
              :net-first-payment-yuan="finance.netFirstPaymentYuan"
              :subsidy-surplus-yuan="finance.subsidySurplusYuan"
              surplus-prefix="补贴倒盈 +"
            />
          </div>
        </div>
        <div class="rounded-lg bg-canvas p-2.5 border border-border">
          <div class="text-ink-muted">贷款月供</div>
          <div class="num text-sm font-semibold mt-0.5" :class="finance.paymentOverLimit ? 'text-rust' : 'text-ink'">
            {{ formatCurrency(finance.monthlyPaymentYuan, { decimals: 0 }) }}
          </div>
        </div>
        <div class="rounded-lg bg-canvas p-2.5 border border-border">
          <div class="text-ink-muted">月总支出（占比）</div>
          <div class="num text-sm font-semibold mt-0.5" :class="finance.totalOverLimit ? 'text-rust' : 'text-pine'">
            {{ formatCurrency(finance.monthlyTotalYuan, { decimals: 0 }) }}
            <span class="text-[11px] font-normal text-ink-muted">({{ formatPercent(finance.incomeRatio) }})</span>
          </div>
        </div>
      </div>
    </div>
  </SurfaceCard>
</template>
