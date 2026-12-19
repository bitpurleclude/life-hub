<script setup lang="ts">
import { computed, ref } from 'vue'
import { Building2, CheckCircle2, CreditCard, MapPin, ShieldCheck } from 'lucide-vue-next'
import type { CarBrandOut, CarOut, CarRulesOut } from '@/types'
import DetailDrawer from '@/framework/components/DetailDrawer.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import { formatDate, formatWan } from '@/utils/format'

const props = defineProps<{
  open: boolean
  brands: CarBrandOut[]
  cars: CarOut[]
  rules?: CarRulesOut
}>()

const brandSalesWarn = computed(() => props.rules?.tagRules?.brandSalesWarn)

const emit = defineEmits<{
  (e: 'close'): void
  (e: 'filter-brand', brandId: string): void
}>()

const activeBrandIds = computed(() => {
  const ids = new Set<string>()
  for (const c of props.cars) {
    if (c.brandId && c.status !== 'out') ids.add(c.brandId)
  }
  return ids
})
const onlyFocus = ref(false)

const carCountByBrand = computed(() => {
  const map = new Map<string, number>()
  for (const c of props.cars) {
    if (!c.brandId) continue
    map.set(c.brandId, (map.get(c.brandId) ?? 0) + 1)
  }
  return map
})

const sortedBrands = computed(() => {
  const active = activeBrandIds.value
  const list = [...props.brands].sort((a, b) => {
    const af = active.has(a.id) ? 0 : 1
    const bf = active.has(b.id) ? 0 : 1
    if (af !== bf) return af - bf
    return (b.monthlySales ?? 0) - (a.monthlySales ?? 0)
  })
  return onlyFocus.value ? list.filter((b) => active.has(b.id)) : list
})

function relationTone(rel: string | undefined) {
  if (rel === 'hima') return 'pine' as const
  if (rel === 'hi_plus') return 'indigo' as const
  if (rel === 'qiankun') return 'amber' as const
  return 'slate' as const
}
</script>

<template>
  <DetailDrawer
    :open="open"
    title="品牌条件与金融政策库"
    subtitle="所有车型自动继承所属品牌的月销、金融政策与质保条件（改一处全品牌自动重算）"
    @close="emit('close')"
  >
    <div class="flex items-center justify-between gap-2 pb-2 border-b border-border">
      <div class="text-xs text-ink-muted">共 {{ brands.length }} 个品牌，均来自 买车/数据/品牌.yaml</div>
      <label class="inline-flex items-center gap-1.5 text-xs font-medium text-ink cursor-pointer select-none">
        <input v-model="onlyFocus" type="checkbox" class="accent-pine" />
        仅看在选品牌
      </label>
    </div>

    <div class="space-y-3">
      <div
        v-for="b in sortedBrands"
        :key="b.id"
        class="rounded-xl border border-border bg-canvas p-3.5 text-xs space-y-2.5"
      >
        <div class="flex items-start justify-between gap-2">
          <div class="min-w-0">
            <div class="flex flex-wrap items-center gap-1.5">
              <Building2 class="h-3.5 w-3.5 text-pine shrink-0" />
              <span class="text-sm font-semibold text-ink">{{ b.name }}</span>
              <StatusBadge :tone="relationTone(b.huaweiRelation)">{{ b.huaweiRelationLabel }}</StatusBadge>
              <span v-if="activeBrandIds.has(b.id)" class="rounded bg-amber-soft px-1.5 py-0.5 text-[10px] font-semibold text-amber">
                在选品牌
              </span>
            </div>
            <div class="text-[11px] text-ink-muted mt-0.5">{{ b.parentGroup }}</div>
          </div>

          <button
            type="button"
            class="shrink-0 rounded-md border border-border bg-surface px-2 py-1 text-[11px] font-medium text-pine hover:border-pine cursor-pointer"
            @click="emit('filter-brand', b.id)"
          >
            看旗下 {{ carCountByBrand.get(b.id) ?? 0 }} 台
          </button>
        </div>

        <div class="grid grid-cols-2 gap-2 rounded-lg bg-surface p-2.5 border border-border/70">
          <div>
            <div class="text-[10.5px] text-ink-muted">品牌近期月销</div>
            <div
              class="num font-semibold mt-0.5"
              :class="
                b.monthlySales != null && brandSalesWarn !== undefined && b.monthlySales < brandSalesWarn
                  ? 'text-amber'
                  : 'text-ink'
              "
            >
              {{ b.monthlySales ? `${b.monthlySales.toLocaleString()} 台` : '—' }}
              <span v-if="b.salesMonth" class="text-[10.5px] font-normal text-ink-muted">({{ b.salesMonth }})</span>
            </div>
          </div>
          <div>
            <div class="text-[10.5px] text-ink-muted">本地渠道</div>
            <div class="font-medium mt-0.5 flex items-center gap-1" :class="b.hasLocalStore ? 'text-pine' : 'text-ink-secondary'">
              <MapPin class="h-3 w-3 shrink-0" />
              {{ b.hasLocalStore ? '本地有店' : '城区/跨区' }}
            </div>
          </div>
        </div>

        <p v-if="b.salesTrend" class="text-[11.5px] text-ink-secondary leading-relaxed">
          {{ b.salesTrend }}
        </p>

        <div v-if="b.financePolicy" class="rounded-lg border border-pine/20 bg-pine-soft/25 p-2.5 space-y-1">
          <div class="flex items-center justify-between gap-2">
            <span class="inline-flex items-center gap-1 font-semibold text-pine">
              <CreditCard class="h-3.5 w-3.5" />
              品牌金融政策
            </span>
            <span
              v-if="b.financePolicy.validUntil"
              class="num text-[10.5px]"
              :class="b.financePolicy.isExpired ? 'text-rust font-semibold' : 'text-ink-muted'"
            >
              {{ b.financePolicy.isExpired ? '已过期' : `截至 ${formatDate(b.financePolicy.validUntil)}` }}
            </span>
          </div>
          <div class="text-ink leading-relaxed">{{ b.financePolicy.summary }}</div>
          <div class="flex flex-wrap gap-2 text-[10.5px] text-ink-secondary num">
            <span v-if="(b.financePolicy.zeroInterestMonths ?? 0) > 0">
              0息：{{ b.financePolicy.zeroInterestMonths }}期
              <template v-if="b.financePolicy.zeroInterestCapYuan">
                （限额 {{ formatWan(b.financePolicy.zeroInterestCapYuan) }}）
              </template>
            </span>
            <span v-if="b.financePolicy.minDownPaymentYuan !== null && b.financePolicy.minDownPaymentYuan !== undefined">
              最低首付：{{ formatWan(b.financePolicy.minDownPaymentYuan) }}
            </span>
            <span v-if="(b.financePolicy.adasVoucherYuan ?? 0) > 0">
              ADS抵扣：{{ formatWan(b.financePolicy.adasVoucherYuan!) }}
            </span>
          </div>
          <div v-if="b.financePolicy.note" class="text-[10.5px] text-ink-muted">{{ b.financePolicy.note }}</div>
        </div>

        <div v-if="b.warranty" class="flex items-center gap-1.5 text-[11px] text-ink-secondary">
          <ShieldCheck v-if="b.warranty.powertrainLifetime" class="h-3.5 w-3.5 text-pine shrink-0" />
          <CheckCircle2 v-else class="h-3.5 w-3.5 text-ink-muted shrink-0" />
          <span>{{ b.warranty.summary }}</span>
        </div>
      </div>
    </div>
  </DetailDrawer>
</template>
