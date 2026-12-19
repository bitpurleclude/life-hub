<script setup lang="ts">
import { Check } from 'lucide-vue-next'
import DetailDrawer from '@/framework/components/DetailDrawer.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import CarFinanceOptionPicker from '@/components/car/CarFinanceOptionPicker.vue'
import {
  affordabilityMeta,
  alertTagClass,
  positiveTagClass,
  toneForStatus,
} from '@/components/car/carDisplayHelpers'
import type { CarOut } from '@/types'
import { formatCurrency, formatDate, formatPercent, formatWan } from '@/utils/format'

defineProps<{
  car: CarOut | null
  downPayment: number
  plan: string
  isSelected: boolean
}>()

const emit = defineEmits<{
  close: []
  toggleFinalist: [carId: string]
  selectFinanceOption: [carId: string, optionId: string]
}>()
</script>

<template>
  <DetailDrawer
    :open="car !== null"
    :title="car ? car.name : '车型详情'"
    :subtitle="car ? `${car.brandName ? car.brandName + ' · ' : ''}${formatWan(car.priceYuan)} · ${car.powertrain}` : ''"
    @close="emit('close')"
  >
    <template v-if="car">
      <div class="flex flex-wrap items-center justify-between gap-2">
        <div class="flex flex-wrap gap-1.5">
          <StatusBadge :tone="toneForStatus(car.status)" dot>{{ car.statusLabel }}</StatusBadge>
          <StatusBadge v-if="car.affordability" :tone="affordabilityMeta(car.affordability.level).tone">
            {{ affordabilityMeta(car.affordability.level).label }}
          </StatusBadge>
          <StatusBadge v-if="car.marketStage !== 'on_sale'" tone="indigo">
            {{ car.marketStageLabel }}{{ car.launchWindow ? ` · ${car.launchWindow}` : '' }}
          </StatusBadge>
        </div>
        <button
          type="button"
          class="inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-xs font-medium border cursor-pointer"
          :class="isSelected ? 'bg-pine text-surface border-pine' : 'bg-canvas text-pine border-pine/40'"
          @click="emit('toggleFinalist', car.id)"
        >
          <Check v-if="isSelected" class="h-3.5 w-3.5" />
          {{ isSelected ? '已在决赛圈' : '加入决赛圈' }}
        </button>
      </div>

      <!-- 生效金融政策 & 质保 -->
      <div v-if="car.effectiveFinancePolicy" class="rounded-lg border border-pine/25 bg-pine-soft/25 p-3 text-xs space-y-1.5">
        <div class="flex items-center justify-between gap-2">
          <span class="font-semibold text-pine">生效金融与权益政策</span>
          <span class="rounded bg-surface px-1.5 py-0.5 text-[10.5px] text-ink-muted border border-border">
            {{ car.effectiveFinancePolicy.inheritedFromBrand ? '继承自品牌条件库' : '车型专属政策' }}
          </span>
        </div>
        <div class="text-ink leading-relaxed">{{ car.effectiveFinancePolicy.summary }}</div>
        <div class="flex flex-wrap gap-x-3 gap-y-1 text-[11px] text-ink-secondary num">
          <span v-if="(car.promoInterestSavingYuan ?? 0) > 0" class="text-pine font-semibold">
            贴息预计省息约 {{ formatCurrency(car.promoInterestSavingYuan!, { decimals: 0 }) }}
          </span>
          <span v-if="car.effectiveFinancePolicy.validUntil">
            截止 {{ formatDate(car.effectiveFinancePolicy.validUntil) }}
            <template v-if="car.effectiveFinancePolicy.isExpired">（已过期）</template>
            <template v-else-if="car.effectiveFinancePolicy.daysLeft !== null && car.effectiveFinancePolicy.daysLeft !== undefined">
              （剩 {{ car.effectiveFinancePolicy.daysLeft }} 天）
            </template>
          </span>
        </div>
        <div v-if="car.effectiveFinancePolicy.note" class="text-[11px] text-ink-muted">
          {{ car.effectiveFinancePolicy.note }}
        </div>
        <div v-if="car.effectiveWarranty" class="pt-1.5 border-t border-pine/15 text-[11px] text-ink-secondary">
          质保：{{ car.effectiveWarranty.summary }}
        </div>
      </div>

      <!-- 核心配置参数 -->
      <div v-if="car.specs" class="rounded-lg border border-border bg-canvas p-3 text-xs space-y-2">
        <div class="font-semibold text-ink">车辆核心配置与三电参数</div>
        <dl class="grid grid-cols-1 sm:grid-cols-2 gap-y-1.5 gap-x-4 text-[11.5px]">
          <div><dt class="text-ink-muted inline">智驾：</dt><dd class="inline text-ink">{{ car.adasDesc }}</dd></div>
          <div v-if="car.lidar"><dt class="text-ink-muted inline">感知：</dt><dd class="inline text-ink">{{ car.lidar }}</dd></div>
          <div v-if="car.specs.cltcKm"><dt class="text-ink-muted inline">CLTC续航：</dt><dd class="inline num font-medium text-ink">{{ car.specs.cltcKm }} km</dd></div>
          <div v-if="car.specs.batteryKwh"><dt class="text-ink-muted inline">电池：</dt><dd class="inline text-ink">{{ car.specs.batteryKwh }}</dd></div>
          <div v-if="car.specs.voltagePlatform"><dt class="text-ink-muted inline">平台/快充：</dt><dd class="inline text-ink">{{ car.specs.voltagePlatform }} · {{ car.specs.chargeRate || '快充' }}</dd></div>
          <div v-if="car.specs.zeroToHundredS"><dt class="text-ink-muted inline">零百加速：</dt><dd class="inline num text-ink">{{ car.specs.zeroToHundredS }} s</dd></div>
          <div v-if="car.specs.dimensionsMm"><dt class="text-ink-muted inline">尺寸/轴距：</dt><dd class="inline num text-ink">{{ car.specs.dimensionsMm }}<template v-if="car.specs.wheelbaseMm"> / {{ car.specs.wheelbaseMm }}mm</template></dd></div>
          <div v-if="car.specs.cockpit"><dt class="text-ink-muted inline">座舱：</dt><dd class="inline text-ink">{{ car.specs.cockpit }}</dd></div>
          <div v-if="car.specs.chassis" class="sm:col-span-2"><dt class="text-ink-muted inline">底盘悬架：</dt><dd class="inline text-ink">{{ car.specs.chassis }}</dd></div>
          <div v-if="car.specs.comfort" class="sm:col-span-2"><dt class="text-ink-muted inline">舒适亮点：</dt><dd class="inline text-ink">{{ car.specs.comfort }}</dd></div>
        </dl>
      </div>

      <div v-if="car.faceliftNote" class="rounded-lg border border-indigo/25 bg-indigo-soft/40 p-3 text-xs space-y-1">
        <div class="font-semibold text-indigo">未来一年改款 / 周期动态</div>
        <p class="text-ink-secondary leading-relaxed">{{ car.faceliftNote }}</p>
      </div>

      <div class="rounded-lg border border-border bg-canvas p-3 text-xs space-y-2.5">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <div class="font-semibold text-ink">
            当前方案财务拆解（{{ formatPercent(downPayment, { decimals: 0 }) }} 首付 · 方案 {{ plan }}）
          </div>
          <CarFinanceOptionPicker
            v-if="(car.financeOptions ?? []).length > 0"
            compact
            :options="car.financeOptions ?? []"
            :model-value="car.activeFinanceOptionId ?? 'standard'"
            @update:model-value="emit('selectFinanceOption', car.id, $event)"
          />
        </div>
        <dl class="grid grid-cols-2 gap-y-1.5 gap-x-4 num">
          <div class="flex justify-between"><dt class="text-ink-muted">签约垫付</dt><dd class="font-medium text-ink">{{ formatWan(car.finance.upfrontCashYuan) }}</dd></div>
          <div class="flex justify-between"><dt class="text-ink-muted">国补</dt><dd class="font-medium text-pine">{{ formatWan(car.finance.subsidyYuan) }}</dd></div>
          <div class="flex justify-between">
            <dt class="text-ink-muted">补贴后首期</dt>
            <dd class="font-semibold" :class="(car.finance.subsidySurplusYuan ?? 0) > 0 ? 'text-pine' : 'text-ink'">
              <template v-if="(car.finance.subsidySurplusYuan ?? 0) > 0">
                ¥0（倒盈+{{ formatCurrency(car.finance.subsidySurplusYuan ?? 0, { decimals: 0 }) }}）
              </template>
              <template v-else>
                {{ formatWan(car.finance.netFirstPaymentYuan ?? Math.max(0, car.finance.firstPaymentYuan)) }}
              </template>
            </dd>
          </div>
          <div class="flex justify-between"><dt class="text-ink-muted">贷款本金</dt><dd class="text-ink">{{ formatWan(car.finance.loanPrincipalYuan) }}</dd></div>
          <div class="flex justify-between"><dt class="text-ink-muted">月供（{{ car.finance.months }}期）</dt><dd class="font-semibold" :class="car.finance.paymentOverLimit ? 'text-rust' : 'text-ink'">{{ formatCurrency(car.finance.monthlyPaymentYuan, { decimals: 0 }) }}</dd></div>
          <div class="flex justify-between"><dt class="text-ink-muted">总利息</dt><dd :class="car.finance.totalInterestYuan === 0 ? 'text-pine font-semibold' : 'text-ink'">{{ car.finance.totalInterestYuan === 0 ? '¥0（0息）' : formatCurrency(car.finance.totalInterestYuan, { decimals: 0 }) }}</dd></div>
          <div class="flex justify-between"><dt class="text-ink-muted">月养车费</dt><dd class="text-ink">{{ formatCurrency(car.upkeepMonthlyYuan, { decimals: 0 }) }}</dd></div>
          <div class="flex justify-between"><dt class="text-ink-muted">月总支出</dt><dd class="font-semibold text-pine">{{ formatCurrency(car.finance.monthlyTotalYuan, { decimals: 0 }) }}</dd></div>
        </dl>
        <div v-if="car.affordability" class="pt-2 border-t border-border/80 flex flex-wrap justify-between gap-2 text-[11.5px]">
          <span class="num">
            买后月结余：
            <strong :class="car.affordability.monthlyBufferYuan >= 0 ? 'text-pine' : 'text-rust'">
              {{ formatCurrency(car.affordability.monthlyBufferYuan, { decimals: 0, showSign: true }) }}/月
            </strong>
          </span>
          <span class="num text-ink-secondary">
            <template v-if="car.affordability.upfrontGapYuan > 0">
              距签约垫付差 {{ formatWan(car.affordability.upfrontGapYuan) }}（约攒 {{ car.affordability.monthsToSaveUpfront ?? '—' }} 月）
            </template>
            <template v-else>现有存款已覆盖签约垫付</template>
          </span>
        </div>
      </div>

      <!-- 自动判定标签及触发依据 -->
      <div v-if="(car.autoTags ?? []).length > 0" class="rounded-lg border border-border bg-canvas p-3 text-xs space-y-2">
        <div class="font-semibold text-ink">自动判定标签与触发依据</div>
        <div class="space-y-1.5">
          <div
            v-for="tag in car.autoTags"
            :key="tag.key"
            class="rounded-md border px-2.5 py-1.5 text-[11px]"
            :class="tag.category === 'positive' ? positiveTagClass(tag) : alertTagClass(tag)"
          >
            <div class="font-semibold">{{ tag.label }}</div>
            <div class="opacity-85 mt-0.5 leading-snug">{{ tag.reason }}</div>
          </div>
        </div>
      </div>

      <div class="rounded-lg border border-border bg-canvas p-3 text-xs space-y-2">
        <div class="flex justify-between items-center">
          <span class="font-semibold text-ink">各维度评分明细</span>
          <span class="num font-semibold text-pine">加权 {{ car.weighted.toFixed(2) }} / 10</span>
        </div>
        <div v-for="s in car.scores" :key="s.key" class="space-y-1">
          <div class="flex justify-between text-[11.5px]">
            <span class="text-ink-secondary">{{ s.name }}（{{ formatPercent(s.weight, { decimals: 0 }) }}）</span>
            <span class="num font-medium text-ink">{{ s.score.toFixed(1) }}</span>
          </div>
          <div class="h-1.5 rounded-full bg-surface-muted overflow-hidden">
            <div class="h-full rounded-full bg-pine/80" :style="{ width: `${Math.min(100, s.score * 10)}%` }" />
          </div>
        </div>
      </div>

      <div v-if="car.note" class="rounded-lg border border-border bg-canvas p-3 text-xs space-y-1">
        <div class="font-semibold text-ink">完整调研备注</div>
        <p class="text-ink-secondary leading-relaxed break-words">{{ car.note }}</p>
      </div>
    </template>
  </DetailDrawer>
</template>
