<script setup lang="ts">
import DetailDrawer from '@/framework/components/DetailDrawer.vue'
import type { CarRulesOut, MatterContentOut } from '@/types'
import { formatCurrency, formatDate, formatPercent, formatWan } from '@/utils/format'

defineProps<{
  conclusionOpen: boolean
  rulesOpen: boolean
  contentData?: MatterContentOut
  rulesData?: CarRulesOut
}>()

const emit = defineEmits<{
  'update:conclusionOpen': [value: boolean]
  'update:rulesOpen': [value: boolean]
}>()
</script>

<template>
  <DetailDrawer
    :open="conclusionOpen"
    title="买车当前结论与参考资料"
    :subtitle="contentData?.conclusionAsOf ? `结论更新于 ${formatDate(contentData.conclusionAsOf)}` : ''"
    @close="emit('update:conclusionOpen', false)"
  >
    <template v-if="contentData">
      <pre class="whitespace-pre-wrap font-sans text-xs leading-relaxed text-ink-secondary bg-canvas rounded-lg p-3.5 border border-border break-words">{{ contentData.conclusionMarkdown }}</pre>
      <div v-for="note in contentData.notes" :key="note.key" class="rounded-lg border border-border bg-canvas p-3.5">
        <div class="text-xs font-semibold text-ink mb-2">{{ note.title }}</div>
        <pre class="whitespace-pre-wrap font-sans text-xs leading-relaxed text-ink-secondary break-words">{{ note.markdown }}</pre>
      </div>
    </template>
  </DetailDrawer>

  <DetailDrawer
    :open="rulesOpen"
    title="评分依据、红线与自动标签规则"
    :subtitle="rulesData ? `口径日 ${formatDate(rulesData.asOf)} · 改规则只改 买车/规则.yaml` : ''"
    @close="emit('update:rulesOpen', false)"
  >
    <template v-if="rulesData">
      <div v-if="rulesData.tagRules" class="rounded-lg border border-pine/25 bg-pine-soft/25 p-3 text-xs space-y-1.5">
        <div class="font-semibold text-pine">自动标签判定阈值（动态生效）</div>
        <dl class="grid grid-cols-2 gap-y-1.5 gap-x-4 num text-[11.5px]">
          <div class="flex justify-between"><dt class="text-ink-muted">月供红线</dt><dd class="font-semibold text-ink">≤ {{ formatCurrency(rulesData.redLines.monthlyPaymentYuan, { decimals: 0 }) }}</dd></div>
          <div class="flex justify-between"><dt class="text-ink-muted">月总红线</dt><dd class="font-semibold text-ink">≤ {{ formatCurrency(rulesData.redLines.monthlyTotalYuan, { decimals: 0 }) }}</dd></div>
          <div class="flex justify-between"><dt class="text-ink-muted">本命形态</dt><dd class="text-ink">{{ rulesData.tagRules.preferredSeats }}座 · {{ rulesData.tagRules.preferredPowertrain.toUpperCase() }}</dd></div>
          <div class="flex justify-between"><dt class="text-ink-muted">低门槛价位线</dt><dd class="text-ink">≤ {{ formatWan(rulesData.tagRules.lowPriceThresholdYuan) }}</dd></div>
          <div class="flex justify-between"><dt class="text-ink-muted">品牌月销警戒线</dt><dd class="text-ink">&lt; {{ rulesData.tagRules.brandSalesWarn.toLocaleString() }} 台</dd></div>
          <div class="flex justify-between"><dt class="text-ink-muted">车型月销红线</dt><dd class="text-ink">&lt; {{ rulesData.tagRules.modelSalesDanger.toLocaleString() }} 台</dd></div>
          <div class="flex justify-between"><dt class="text-ink-muted">热销爆款线</dt><dd class="text-ink">≥ {{ rulesData.tagRules.modelSalesSafe.toLocaleString() }} 台</dd></div>
          <div class="flex justify-between"><dt class="text-ink-muted">权益临期提醒</dt><dd class="text-ink">≤ {{ rulesData.tagRules.promoExpiringDays }} 天</dd></div>
        </dl>
      </div>

      <div class="space-y-2.5">
        <div class="text-xs font-semibold text-ink">各维度权重与评分依据</div>
        <div v-for="a in rulesData.axes" :key="a.key" class="rounded-lg border border-border bg-canvas p-3 text-xs">
          <div class="flex justify-between font-medium text-ink">
            <span>{{ a.name }}</span>
            <span class="num text-pine">{{ formatPercent(a.weight, { decimals: 0 }) }}</span>
          </div>
          <p class="text-ink-secondary mt-1 leading-relaxed">{{ a.rubric }}</p>
        </div>
      </div>

      <div class="space-y-2 pt-2 border-t border-border">
        <div class="text-xs font-semibold text-ink">购入分阶梯对照（首期越低得分越高）</div>
        <table class="w-full text-xs border-collapse">
          <thead>
            <tr class="border-b border-border text-ink-muted">
              <th class="py-1.5 text-left">首期上限</th>
              <th class="py-1.5 text-right">对应购入分</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-border/70">
            <tr v-for="(step, idx) in rulesData.purchaseLadder" :key="idx">
              <td class="py-1.5 num text-ink">
                {{ step.maxFirstPaymentYuan !== null ? `≤ ${formatWan(step.maxFirstPaymentYuan)}` : '以上（兜底档）' }}
              </td>
              <td class="py-1.5 num text-right font-semibold text-pine">{{ step.score.toFixed(1) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </template>
  </DetailDrawer>
</template>
