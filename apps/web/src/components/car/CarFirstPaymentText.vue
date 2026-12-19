<script setup lang="ts">
import { computed } from 'vue'
import { formatCurrency, formatWan } from '@/utils/format'

const props = withDefaults(
  defineProps<{
    firstPaymentYuan: number
    netFirstPaymentYuan?: number | null
    subsidySurplusYuan?: number | null
    policyDownApplied?: boolean
    downPaymentRatio?: number | null
    upfrontCashYuan?: number | null
    showUpfrontSub?: boolean
    inlineSurplus?: boolean
    surplusPrefix?: string
  }>(),
  {
    netFirstPaymentYuan: null,
    subsidySurplusYuan: null,
    policyDownApplied: false,
    downPaymentRatio: null,
    upfrontCashYuan: null,
    showUpfrontSub: false,
    inlineSurplus: false,
    surplusPrefix: '倒盈+',
  },
)

const surplus = computed(() =>
  props.subsidySurplusYuan !== null && props.subsidySurplusYuan !== undefined
    ? props.subsidySurplusYuan
    : Math.max(0, -props.firstPaymentYuan),
)

const netFirst = computed(() =>
  props.netFirstPaymentYuan !== null && props.netFirstPaymentYuan !== undefined
    ? props.netFirstPaymentYuan
    : Math.max(0, props.firstPaymentYuan),
)
</script>

<template>
  <span class="num">
    <template v-if="surplus > 0">
      <span class="text-pine font-semibold">¥0</span>
      <span v-if="inlineSurplus" class="text-pine font-semibold">
        （{{ surplusPrefix }}{{ formatCurrency(surplus, { decimals: 0 }) }}）
      </span>
      <span v-else class="block text-[10px] font-normal text-pine leading-tight">
        {{ surplusPrefix }}{{ formatCurrency(surplus, { decimals: 0 }) }}
      </span>
      <span
        v-if="showUpfrontSub && upfrontCashYuan"
        class="block text-[10px] font-normal text-ink-muted leading-tight"
      >
        签约垫付 {{ formatWan(upfrontCashYuan) }}
      </span>
    </template>
    <template v-else>
      <span>{{ formatWan(netFirst) }}</span>
      <span
        v-if="showUpfrontSub && upfrontCashYuan && upfrontCashYuan !== netFirst"
        class="block text-[10px] font-normal text-ink-muted leading-tight"
      >
        垫付 {{ formatWan(upfrontCashYuan) }}
      </span>
    </template>
    <span
      v-if="policyDownApplied"
      class="block text-[9.5px] font-normal text-pine leading-tight"
    >
      政策首付{{ Math.round((downPaymentRatio ?? 0) * 100) }}%
    </span>
  </span>
</template>
