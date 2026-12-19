<script setup lang="ts">
import { computed, ref } from 'vue'
import {
  AlertOctagon,
  ArrowLeft,
  Award,
  Building2,
  CheckCircle2,
  Cpu,
  CreditCard,
  Info,
  Sparkles,
  X,
} from 'lucide-vue-next'
import type { AxisOut, CarBrandOut, CarOut, CarRulesOut } from '@/types'
import SurfaceCard from '@/components/ui/SurfaceCard.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import RadarCompareChart from '@/components/charts/RadarCompareChart.vue'
import CarFinanceOptionPicker from '@/components/car/CarFinanceOptionPicker.vue'
import { formatCurrency, formatDate, formatPercent, formatWan } from '@/utils/format'

const props = defineProps<{
  cars: CarOut[]
  axes: AxisOut[]
  brands: CarBrandOut[]
  rules?: CarRulesOut
  downPayment: number
  plan: string
  bodyTypes: Record<string, string>
}>()

const emit = defineEmits<{
  (e: 'remove', carId: string): void
  (e: 'open-detail', carId: string): void
  (e: 'back-to-prelim'): void
  (e: 'pick-recommended'): void
  (e: 'select-car-finance', carId: string, optionId: string): void
}>()

const onlyDiff = ref(false)
const activeSection = ref<'all' | 'finance' | 'specs' | 'brand'>('all')

const brandMap = computed(() => {
  const m = new Map<string, CarBrandOut>()
  for (const b of props.brands) m.set(b.id, b)
  return m
})

function brandOf(car: CarOut): CarBrandOut | undefined {
  return car.brandId ? brandMap.value.get(car.brandId) : undefined
}

function hasAutoTag(car: CarOut, key: string): boolean {
  return (car.autoTags ?? []).some((t) => t.key === key)
}

interface CompareRow {
  key: string
  label: string
  group: 'finance' | 'specs' | 'brand'
  values: {
    carId: string
    text: string
    sub?: string
    highlight?: 'best' | 'warn' | 'danger' | 'neutral'
    badge?: string
  }[]
  isDifferent: boolean
}

function makeRow(
  key: string,
  label: string,
  group: 'finance' | 'specs' | 'brand',
  builder: (car: CarOut) => {
    text: string
    sub?: string
    num?: number | null
    highlight?: 'best' | 'warn' | 'danger' | 'neutral'
    badge?: string
  },
  bestMode?: 'min' | 'max',
): CompareRow {
  const raw = props.cars.map((car) => ({ carId: car.id, ...builder(car) }))
  let bestVal: number | null = null
  if (bestMode && raw.length >= 2) {
    const nums = raw.map((r) => r.num).filter((n): n is number => typeof n === 'number' && Number.isFinite(n))
    if (nums.length >= 2 && new Set(nums).size > 1) {
      bestVal = bestMode === 'min' ? Math.min(...nums) : Math.max(...nums)
    }
  }
  const values = raw.map((r) => {
    let hl = r.highlight
    if (!hl && bestVal !== null && r.num === bestVal) {
      hl = 'best'
    }
    return {
      carId: r.carId,
      text: r.text,
      sub: r.sub,
      highlight: hl ?? 'neutral',
      badge: r.badge,
    }
  })
  const distinctTexts = new Set(values.map((v) => `${v.text}|${v.sub ?? ''}`))
  return {
    key,
    label,
    group,
    values,
    isDifferent: distinctTexts.size > 1,
  }
}

const financeRows = computed<CompareRow[]>(() => [
  makeRow(
    'price',
    '当前参考/权益价',
    'finance',
    (c) => ({
      text: formatWan(c.priceYuan),
      sub:
        c.guidePriceYuan && c.guidePriceYuan > c.priceYuan
          ? `指导价 ${formatWan(c.guidePriceYuan)}（优惠 ${formatWan(c.guidePriceYuan - c.priceYuan)}）`
          : c.guidePriceYuan
            ? `指导价 ${formatWan(c.guidePriceYuan)}`
            : undefined,
      num: c.priceYuan,
    }),
    'min',
  ),
  makeRow('finance_summary', '金融方案政策', 'finance', (c) => {
    const fp = c.effectiveFinancePolicy
    if (!fp || !fp.summary) return { text: '常规汽车金融（基准费率）', sub: '无特殊厂家贴息记录' }
    return {
      text: fp.summary,
      sub: fp.note || undefined,
      badge: fp.inheritedFromBrand ? '沿用品牌政策' : '车型专属政策',
    }
  }),
  makeRow(
    'zero_interest',
    '0 息期数与限额',
    'finance',
    (c) => {
      const fp = c.effectiveFinancePolicy
      const m = fp?.zeroInterestMonths ?? (c.interestFree ? 60 : 0)
      if (m <= 0) return { text: '无 0 息（按基准费率算）', num: 0 }
      const cap = fp?.zeroInterestCapYuan ? `最高 ${formatWan(fp.zeroInterestCapYuan)} 限额` : '不限额 / 见合同'
      return {
        text: m >= 60 ? '5 年 0 息（60 期）' : `前 ${Math.round(m / 12)} 年 0 息（${m} 期）`,
        sub: cap,
        num: m,
      }
    },
    'max',
  ),
  makeRow('promo_validity', '权益有效期状态', 'finance', (c) => {
    const fp = c.effectiveFinancePolicy
    if (!fp?.validUntil) return { text: '未标注截止日' }
    if (fp.isExpired) {
      return {
        text: `已过期（${formatDate(fp.validUntil)}）`,
        sub: `已过窗 ${Math.abs(fp.daysLeft ?? 0)} 天，需核实最新政策`,
        highlight: 'warn',
      }
    }
    const expiringDays = props.rules?.tagRules?.promoExpiringDays
    const isExpiringSoon =
      hasAutoTag(c, 'promo_expiring_soon') ||
      (expiringDays !== undefined && fp.daysLeft !== null && fp.daysLeft !== undefined && fp.daysLeft <= expiringDays)
    return {
      text: `截至 ${formatDate(fp.validUntil)}`,
      sub: fp.daysLeft !== null && fp.daysLeft !== undefined ? `剩余 ${fp.daysLeft} 天` : undefined,
      highlight: isExpiringSoon ? 'warn' : 'neutral',
    }
  }),
  makeRow('discounts', '现金 / 置换 / 智驾包权益', 'finance', (c) => {
    const fp = c.effectiveFinancePolicy
    if (!fp) return { text: '—' }
    const parts: string[] = []
    if ((fp.cashDiscountYuan ?? 0) > 0) parts.push(`现金减 ${formatCurrency(fp.cashDiscountYuan!, { decimals: 0 })}`)
    if ((fp.tradeInBonusYuan ?? 0) > 0) parts.push(`置换补 ${formatCurrency(fp.tradeInBonusYuan!, { decimals: 0 })}`)
    if ((fp.adasVoucherYuan ?? 0) > 0) parts.push(`ADS抵扣 ${formatWan(fp.adasVoucherYuan!)}`)
    return { text: parts.length ? parts.join(' · ') : '见金融方案说明' }
  }),
  makeRow(
    'upfront',
    `签约当天垫付（${formatPercent(props.downPayment, { decimals: 0 })}首付）`,
    'finance',
    (c) => ({
      text: formatWan(c.finance.upfrontCashYuan),
      sub: `首付 ${formatWan(c.finance.downPaymentYuan)} + 税 ${formatCurrency(c.finance.purchaseTaxYuan, { decimals: 0 })} + 保 ${formatCurrency(c.finance.insuranceYuan, { decimals: 0 })}`,
      num: c.finance.upfrontCashYuan,
    }),
    'min',
  ),
  makeRow(
    'first_payment',
    `补贴后首期（方案 ${props.plan}）`,
    'finance',
    (c) => {
      const surplus = c.finance.subsidySurplusYuan ?? Math.max(0, -c.finance.firstPaymentYuan)
      const netFirst = c.finance.netFirstPaymentYuan ?? Math.max(0, c.finance.firstPaymentYuan)
      return {
        text: surplus > 0 ? '¥0' : formatWan(netFirst),
        sub:
          surplus > 0
            ? `补贴倒盈 +${formatCurrency(surplus, { decimals: 0 })}（国补 ${formatWan(c.finance.subsidyYuan)}）`
            : c.finance.subsidyYuan > 0
              ? `国补抵扣 ${formatWan(c.finance.subsidyYuan)}`
              : '不含国补',
        num: c.finance.firstPaymentYuan,
      }
    },
    'min',
  ),
  makeRow(
    'monthly_payment',
    '月供（按当前所选金融方案）',
    'finance',
    (c) => ({
      text: formatCurrency(c.finance.monthlyPaymentYuan, { decimals: 0 }),
      sub:
        c.finance.optionLabel ||
        (c.finance.feeRate === 0 ? '已按 5 年 0 息计' : `按年费率 ${formatPercent(c.finance.feeRate, { decimals: 2 })} 计`),
      num: c.finance.monthlyPaymentYuan,
      highlight: c.finance.paymentOverLimit ? 'danger' : undefined,
    }),
    'min',
  ),
  makeRow(
    'interest_and_saving',
    '5 年利息 / 贴息预计省息',
    'finance',
    (c) => ({
      text:
        c.finance.totalInterestYuan === 0
          ? '¥0（全免息）'
          : formatCurrency(c.finance.totalInterestYuan, { decimals: 0 }),
      sub:
        (c.promoInterestSavingYuan ?? 0) > 0
          ? `贴息政策预计可省约 ${formatCurrency(c.promoInterestSavingYuan!, { decimals: 0 })}`
          : '无额外免息贴息',
      num: c.finance.totalInterestYuan - (c.promoInterestSavingYuan ?? 0),
    }),
    'min',
  ),
  makeRow(
    'monthly_total',
    '月总支出（月供 + 养车）',
    'finance',
    (c) => ({
      text: formatCurrency(c.finance.monthlyTotalYuan, { decimals: 0 }),
      sub: `含养车 ${formatCurrency(c.upkeepMonthlyYuan, { decimals: 0 })} · 占月到手 ${formatPercent(c.finance.incomeRatio)}`,
      num: c.finance.monthlyTotalYuan,
      highlight: c.finance.totalOverLimit ? 'danger' : undefined,
    }),
    'min',
  ),
  makeRow(
    'affordability',
    '买后月结余与攒首付月数',
    'finance',
    (c) => {
      const a = c.affordability
      if (!a) return { text: '—' }
      return {
        text: `月剩 ${formatCurrency(a.monthlyBufferYuan, { decimals: 0, showSign: true })}`,
        sub:
          a.upfrontGapYuan > 0
            ? `垫付差 ${formatWan(a.upfrontGapYuan)}（约攒 ${a.monthsToSaveUpfront ?? '—'} 月）`
            : '当前存款已够签约垫付',
        num: a.monthlyBufferYuan,
        highlight: a.level === 'over_budget' ? 'danger' : a.level === 'tight' ? 'warn' : undefined,
      }
    },
    'max',
  ),
  makeRow('warranty', '三电质保与免费保养', 'finance', (c) => {
    const w = c.effectiveWarranty
    if (!w) return { text: '常规质保' }
    return {
      text: w.summary || (w.powertrainLifetime ? '三电终身质保' : '常规质保'),
      badge: w.inheritedFromBrand ? '品牌政策' : '车型专属',
      highlight: w.powertrainLifetime && (w.freeMaintenanceYears ?? 0) > 0 ? 'best' : 'neutral',
    }
  }),
])

const specsRows = computed<CompareRow[]>(() => [
  makeRow('form', '车型形态与座位数', 'specs', (c) => {
    const tr = props.rules?.tagRules
    const isPreferred = tr
      ? c.powertrainKind === tr.preferredPowertrain && c.seats === tr.preferredSeats
      : hasAutoTag(c, 'form_preferred')
    return {
      text: `${props.bodyTypes[c.bodyType] ?? c.bodyType}${c.seats != null ? ` · ${c.seats} 座` : ''}`,
      sub: c.powertrain,
      highlight: isPreferred ? 'best' : 'warn',
    }
  }),
  makeRow('adas', '智驾体系与档位', 'specs', (c) => {
    const tr = props.rules?.tagRules
    const meetsAdas = tr
      ? (!tr.preferHuaweiAdas || c.adasVendor === 'huawei') && (!tr.requireCityNca || Boolean(c.cityNca))
      : hasAutoTag(c, 'adas_huawei_nca')
    return {
      text: `${c.adasTier || '—'}${c.cityNca ? ' · 支持城区NCA' : ' · 无城区NCA'}`,
      sub: c.adasDesc || undefined,
      highlight: meetsAdas ? 'best' : 'warn',
    }
  }),
  makeRow('lidar', '激光雷达与感知硬件', 'specs', (c) => ({
    text: c.lidar || '未标注',
  })),
  makeRow(
    'cltc',
    'CLTC 纯电续航',
    'specs',
    (c) => ({
      text: c.specs?.cltcKm ? `${c.specs.cltcKm} km` : '待公布',
      sub: c.specs?.batteryKwh || undefined,
      num: c.specs?.cltcKm ?? null,
    }),
    'max',
  ),
  makeRow('voltage', '电压平台与快充倍率', 'specs', (c) => ({
    text: c.specs?.voltagePlatform || '—',
    sub: c.specs?.chargeRate || undefined,
    highlight: hasAutoTag(c, 'ev_high_voltage') ? 'best' : 'neutral',
  })),
  makeRow(
    'accel',
    '零百加速',
    'specs',
    (c) => ({
      text: c.specs?.zeroToHundredS ? `${c.specs.zeroToHundredS} s` : '—',
      num: c.specs?.zeroToHundredS ?? null,
    }),
    'min',
  ),
  makeRow(
    'size',
    '车身尺寸与轴距',
    'specs',
    (c) => ({
      text: c.specs?.wheelbaseMm ? `轴距 ${c.specs.wheelbaseMm} mm` : '—',
      sub: c.specs?.dimensionsMm || undefined,
      num: c.specs?.wheelbaseMm ?? null,
    }),
    'max',
  ),
  makeRow('cockpit', '智能座舱与音响', 'specs', (c) => ({
    text: c.specs?.cockpit || '—',
  })),
  makeRow('chassis', '底盘与悬架', 'specs', (c) => ({
    text: c.specs?.chassis || '—',
  })),
  makeRow('comfort', '舒适与豪华亮点', 'specs', (c) => ({
    text: c.specs?.comfort || '—',
  })),
  makeRow('trunk', '前后备厢储物', 'specs', (c) => ({
    text: c.specs?.trunkL || '—',
  })),
  makeRow('lifecycle', '市场阶段与 2027 改款预期', 'specs', (c) => ({
    text: c.launchWindow ? `${c.marketStageLabel}（${c.launchWindow}）` : c.marketStageLabel || '在售',
    sub: c.faceliftNote || undefined,
    highlight: c.marketStage === 'discontinued' ? 'danger' : c.marketStage === 'upcoming' ? 'warn' : 'neutral',
  })),
])

const brandRows = computed<CompareRow[]>(() => [
  makeRow('brand_bg', '品牌背景与华为合作', 'brand', (c) => {
    const b = brandOf(c)
    return {
      text: b ? `${b.name} · ${b.huaweiRelationLabel}` : c.brandName || '—',
      sub: b?.parentGroup || undefined,
    }
  }),
  makeRow(
    'brand_sales',
    '品牌近期月销',
    'brand',
    (c) => {
      const b = brandOf(c)
      if (!b?.monthlySales) return { text: '暂无统计' }
      const warnThreshold = props.rules?.tagRules?.brandSalesWarn
      const isLow =
        hasAutoTag(c, 'brand_sales_low') ||
        (warnThreshold !== undefined && b.monthlySales < warnThreshold)
      return {
        text: `${b.monthlySales.toLocaleString()} 台${b.salesMonth ? `（${b.salesMonth}）` : ''}`,
        sub: b.salesTrend || undefined,
        num: b.monthlySales,
        highlight: isLow ? 'warn' : undefined,
      }
    },
    'max',
  ),
  makeRow(
    'model_sales',
    '单车型近期月销',
    'brand',
    (c) => {
      if (c.salesStatus === 'pending_new_model') {
        return {
          text: c.modelMonthlySales ? `老款约 ${c.modelMonthlySales.toLocaleString()} 台 · 新款待验证` : '新款/未上市待验证',
          highlight: 'warn',
        }
      }
      if (!c.modelMonthlySales) return { text: '未录入' }
      const dangerThreshold = props.rules?.tagRules?.modelSalesDanger
      const isDanger =
        hasAutoTag(c, 'model_sales_danger') ||
        (dangerThreshold !== undefined && c.modelMonthlySales < dangerThreshold)
      return {
        text: `${c.modelMonthlySales.toLocaleString()} 台${c.salesMonth ? `（${c.salesMonth}）` : ''}`,
        num: c.modelMonthlySales,
        highlight: isDanger ? 'danger' : undefined,
      }
    },
    'max',
  ),
  makeRow('dealer', '本地门店渠道', 'brand', (c) => {
    const b = brandOf(c)
    return {
      text: b?.hasLocalStore ? '本地有店（试驾/维保便利）' : '周边城区有店 / 跨区',
      sub: b?.dealerNote || undefined,
      highlight: b?.hasLocalStore ? 'best' : 'neutral',
    }
  }),
])

const visibleGroups = computed(() => {
  const filterRows = (rows: CompareRow[]) => (onlyDiff.value ? rows.filter((r) => r.isDifferent) : rows)
  const sections: { id: 'finance' | 'specs' | 'brand'; title: string; subtitle: string; rows: CompareRow[] }[] = [
    {
      id: 'finance',
      title: '一、金融政策与购车成本对比',
      subtitle: '自动合并品牌通用政策与车型专属覆盖；绿色高亮该行最优项，红色标出超红线项',
      rows: filterRows(financeRows.value),
    },
    {
      id: 'specs',
      title: '二、车辆核心配置与 2027 改款预期',
      subtitle: '覆盖智驾硬件、电池续航、800V快充、底盘悬架与舒适配置',
      rows: filterRows(specsRows.value),
    },
    {
      id: 'brand',
      title: '三、品牌存续与渠道条件',
      subtitle: '直接读取品牌条件库（品牌.yaml），单处更新自动联动全品牌车型',
      rows: filterRows(brandRows.value),
    },
  ]
  if (activeSection.value === 'all') return sections
  return sections.filter((s) => s.id === activeSection.value)
})

function tagToneClass(cat: string) {
  if (cat === 'danger') return 'bg-rust-soft border-rust/30 text-rust'
  if (cat === 'warning') return 'bg-amber-soft border-amber/35 text-amber'
  if (cat === 'info') return 'bg-indigo-soft border-indigo/25 text-indigo'
  return 'bg-pine-soft/75 border-pine/25 text-pine'
}
</script>

<template>
  <div class="space-y-5 min-w-0">
    <!-- 空态：未勾选足够决赛车 -->
    <SurfaceCard v-if="cars.length === 0">
      <div class="py-10 text-center space-y-3">
        <Award class="h-10 w-10 text-pine mx-auto opacity-80" />
        <div class="text-base font-semibold text-ink">决赛圈还是空的</div>
        <p class="text-xs text-ink-muted max-w-md mx-auto">
          请先在「初赛圈海选」勾选 2–6 台心仪车型，即可在这里并排深度对比金融政策、三电配置、智驾硬件、品牌月销与自动判定依据。
        </p>
        <div class="flex flex-wrap justify-center gap-2 pt-2">
          <button
            type="button"
            class="inline-flex items-center gap-1.5 rounded-lg bg-pine px-3.5 py-2 text-xs font-medium text-surface hover:bg-pine-hover cursor-pointer"
            @click="emit('back-to-prelim')"
          >
            <ArrowLeft class="h-3.5 w-3.5" />
            返回初赛圈勾选车型
          </button>
          <button
            type="button"
            class="inline-flex items-center gap-1.5 rounded-lg border border-border bg-canvas px-3.5 py-2 text-xs font-medium text-ink hover:border-pine cursor-pointer"
            @click="emit('pick-recommended')"
          >
            <Sparkles class="h-3.5 w-3.5 text-pine" />
            一键带入热门对比组
          </button>
        </div>
      </div>
    </SurfaceCard>

    <template v-else>
      <!-- 顶部：决赛车总览卡 + 雷达图 -->
      <div class="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start min-w-0">
        <SurfaceCard class="lg:col-span-7 min-w-0">
          <div class="flex flex-wrap items-center justify-between gap-2 mb-3.5">
            <div>
              <div class="flex items-center gap-2">
                <Award class="h-4 w-4 text-pine" />
                <h2 class="text-[15px] font-semibold text-ink">决赛圈入围车型（{{ cars.length }} / 6 台）</h2>
              </div>
              <p class="text-xs text-ink-muted mt-0.5">
                所有财务与红线标签均随上方首付比例（{{ formatPercent(downPayment, { decimals: 0 }) }}）与补贴方案（{{ plan }}）实时重算
              </p>
            </div>
            <button
              type="button"
              class="inline-flex items-center gap-1 rounded-lg border border-border bg-canvas px-2.5 py-1.5 text-xs font-medium text-ink-secondary hover:text-pine hover:border-pine cursor-pointer"
              @click="emit('back-to-prelim')"
            >
              <ArrowLeft class="h-3.5 w-3.5" />
              去初赛圈增减车型
            </button>
          </div>

          <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div
              v-for="car in cars"
              :key="car.id"
              class="rounded-xl border border-pine/30 bg-canvas/70 p-3.5 flex flex-col justify-between gap-2.5"
            >
              <div class="flex items-start justify-between gap-2">
                <div class="min-w-0">
                  <div class="flex flex-wrap items-center gap-1.5">
                    <span v-if="car.brandName" class="rounded bg-surface-muted px-1.5 py-0.5 text-[10.5px] font-medium text-ink-secondary">
                      {{ car.brandName }}
                    </span>
                    <span class="text-sm font-semibold text-ink break-words">{{ car.name }}</span>
                  </div>
                  <div class="num text-xs text-ink-secondary mt-1 flex flex-wrap items-center gap-x-2">
                    <span class="font-semibold text-ink">{{ formatWan(car.priceYuan) }}</span>
                    <span>·</span>
                    <span>加权 <strong class="text-pine">{{ car.weighted.toFixed(2) }}</strong></span>
                    <span>·</span>
                    <span :class="car.finance.paymentOverLimit ? 'text-rust font-semibold' : ''">
                      月供 {{ formatCurrency(car.finance.monthlyPaymentYuan, { decimals: 0 }) }}
                    </span>
                  </div>
                </div>
                <button
                  type="button"
                  title="移出决赛圈"
                  class="rounded-md p-1 text-ink-muted hover:text-rust hover:bg-rust-soft/60 cursor-pointer shrink-0"
                  @click="emit('remove', car.id)"
                >
                  <X class="h-3.5 w-3.5" />
                </button>
              </div>

              <div
                v-if="(car.financeOptions ?? []).length > 0"
                class="flex items-center justify-between gap-2 pt-2 border-t border-border/60"
                @click.stop
              >
                <span class="text-[11px] text-ink-muted shrink-0">金融方案</span>
                <CarFinanceOptionPicker
                  compact
                  :options="car.financeOptions ?? []"
                  :model-value="car.activeFinanceOptionId ?? 'standard'"
                  @update:model-value="emit('select-car-finance', car.id, $event)"
                />
              </div>

              <div class="flex flex-wrap gap-1">
                <span
                  v-for="tag in (car.autoTags ?? []).slice(0, 6)"
                  :key="tag.key"
                  :title="tag.reason"
                  class="inline-flex items-center gap-0.5 rounded border px-1.5 py-0.5 text-[10.5px] leading-4"
                  :class="tagToneClass(tag.category)"
                >
                  <AlertOctagon v-if="tag.category === 'danger'" class="h-2.5 w-2.5 shrink-0" />
                  {{ tag.label }}
                </span>
              </div>

              <div class="flex items-center justify-between pt-2 border-t border-border/70 text-[11px]">
                <span class="text-ink-muted truncate pr-2">
                  {{ car.effectiveFinancePolicy?.summary || '常规低息方案' }}
                </span>
                <button
                  type="button"
                  class="shrink-0 inline-flex items-center gap-0.5 font-medium text-pine hover:underline cursor-pointer"
                  @click="emit('open-detail', car.id)"
                >
                  <Info class="h-3 w-3" />
                  详情
                </button>
              </div>
            </div>
          </div>
        </SurfaceCard>

        <SurfaceCard class="lg:col-span-5 min-w-0">
          <div class="flex items-center justify-between mb-3">
            <div>
              <h2 class="text-[15px] font-semibold text-ink">{{ axes.length }} 维雷达图对比</h2>
              <p class="text-xs text-ink-muted mt-0.5">悬停或点击图例高亮单台决赛车型</p>
            </div>
            <StatusBadge tone="pine">{{ cars.length }} 台同台</StatusBadge>
          </div>
          <RadarCompareChart v-if="cars.length >= 2" :axes="axes" :cars="cars" />
          <div v-else class="py-12 text-center text-xs text-ink-muted">
            再从初赛圈勾选 1 台即可渲染多维雷达图对比
          </div>
        </SurfaceCard>
      </div>

      <!-- 对比维度控制条 -->
      <SurfaceCard>
        <div class="flex flex-wrap items-center justify-between gap-3">
          <div class="flex flex-wrap items-center gap-1.5 text-xs">
            <button
              type="button"
              class="inline-flex items-center gap-1 rounded-lg px-3 py-1.5 font-medium border cursor-pointer transition-colors"
              :class="activeSection === 'all' ? 'bg-ink text-surface border-ink' : 'bg-canvas text-ink-secondary border-border'"
              @click="activeSection = 'all'"
            >
              全部维度
            </button>
            <button
              type="button"
              class="inline-flex items-center gap-1 rounded-lg px-3 py-1.5 font-medium border cursor-pointer transition-colors"
              :class="activeSection === 'finance' ? 'bg-pine text-surface border-pine' : 'bg-canvas text-ink-secondary border-border'"
              @click="activeSection = 'finance'"
            >
              <CreditCard class="h-3.5 w-3.5" />
              金融与成本
            </button>
            <button
              type="button"
              class="inline-flex items-center gap-1 rounded-lg px-3 py-1.5 font-medium border cursor-pointer transition-colors"
              :class="activeSection === 'specs' ? 'bg-pine text-surface border-pine' : 'bg-canvas text-ink-secondary border-border'"
              @click="activeSection = 'specs'"
            >
              <Cpu class="h-3.5 w-3.5" />
              配置与三电
            </button>
            <button
              type="button"
              class="inline-flex items-center gap-1 rounded-lg px-3 py-1.5 font-medium border cursor-pointer transition-colors"
              :class="activeSection === 'brand' ? 'bg-pine text-surface border-pine' : 'bg-canvas text-ink-secondary border-border'"
              @click="activeSection = 'brand'"
            >
              <Building2 class="h-3.5 w-3.5" />
              品牌与存续
            </button>
          </div>

          <label class="inline-flex items-center gap-2 text-xs text-ink font-medium cursor-pointer select-none">
            <input v-model="onlyDiff" type="checkbox" class="accent-pine h-3.5 w-3.5" />
            仅看有差异的行
          </label>
        </div>
      </SurfaceCard>

      <!-- 横向全面对比矩阵 -->
      <SurfaceCard v-for="sec in visibleGroups" :key="sec.id" class="overflow-hidden">
        <div class="mb-3">
          <h3 class="text-[14.5px] font-semibold text-ink">{{ sec.title }}</h3>
          <p class="text-xs text-ink-muted mt-0.5">{{ sec.subtitle }}</p>
        </div>

        <div class="overflow-x-auto -mx-4 px-4 sm:-mx-5 sm:px-5">
          <table class="w-full text-xs border-collapse" :style="{ minWidth: `${Math.max(680, 170 + cars.length * 210)}px` }">
            <thead>
              <tr class="border-b border-border bg-canvas/80">
                <th class="py-2.5 px-3 text-left font-semibold text-ink-secondary w-[160px] sticky left-0 bg-canvas z-10 border-r border-border/60">
                  对比项
                </th>
                <th
                  v-for="car in cars"
                  :key="car.id"
                  class="py-2.5 px-3 text-left font-semibold text-ink align-top min-w-[195px]"
                >
                  <div class="flex items-center justify-between gap-1">
                    <span class="break-words">{{ car.name }}</span>
                    <span class="num text-[11px] font-medium text-pine shrink-0">{{ car.weighted.toFixed(2) }}</span>
                  </div>
                  <div class="text-[10.5px] font-normal text-ink-muted mt-0.5">
                    {{ car.brandName || '—' }} · {{ formatWan(car.priceYuan) }}
                  </div>
                </th>
              </tr>
            </thead>
            <tbody class="divide-y divide-border/70">
              <tr v-for="row in sec.rows" :key="row.key" class="hover:bg-canvas/45 transition-colors">
                <td class="py-2.5 px-3 font-medium text-ink-secondary align-top sticky left-0 bg-surface z-10 border-r border-border/60">
                  {{ row.label }}
                </td>
                <td
                  v-for="cell in row.values"
                  :key="cell.carId"
                  class="py-2.5 px-3 align-top leading-relaxed"
                  :class="
                    cell.highlight === 'best'
                      ? 'bg-pine-soft/25'
                      : cell.highlight === 'danger'
                        ? 'bg-rust-soft/30'
                        : cell.highlight === 'warn'
                          ? 'bg-amber-soft/25'
                          : ''
                  "
                >
                  <div class="flex flex-wrap items-center gap-1.5">
                    <CheckCircle2 v-if="cell.highlight === 'best'" class="h-3.5 w-3.5 text-pine shrink-0" />
                    <AlertOctagon v-else-if="cell.highlight === 'danger'" class="h-3.5 w-3.5 text-rust shrink-0" />
                    <span
                      class="num break-words"
                      :class="
                        cell.highlight === 'best'
                          ? 'font-semibold text-pine'
                          : cell.highlight === 'danger'
                            ? 'font-semibold text-rust'
                            : cell.highlight === 'warn'
                              ? 'font-medium text-amber'
                              : 'text-ink font-medium'
                      "
                    >
                      {{ cell.text }}
                    </span>
                    <span
                      v-if="cell.badge"
                      class="rounded bg-surface-muted border border-border px-1.5 py-0 text-[10px] text-ink-muted"
                    >
                      {{ cell.badge }}
                    </span>
                  </div>
                  <div v-if="cell.sub" class="text-[11px] text-ink-muted mt-0.5 break-words leading-snug">
                    {{ cell.sub }}
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </SurfaceCard>

      <!-- 四、自动判定标签与触发依据逐条对比 -->
      <SurfaceCard>
        <div class="mb-3">
          <h3 class="text-[14.5px] font-semibold text-ink">四、自动判定标签与规则触发依据</h3>
          <p class="text-xs text-ink-muted mt-0.5">
            每条标签均由规则引擎按品牌条件、车型参数、首付方案与当前日期实时判定，无固定硬编码标签
          </p>
        </div>

        <div class="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
          <div
            v-for="car in cars"
            :key="car.id"
            class="rounded-xl border border-border bg-canvas/55 p-3.5 space-y-2.5"
          >
            <div class="flex items-center justify-between gap-2 pb-2 border-b border-border/70">
              <span class="text-sm font-semibold text-ink">{{ car.name }}</span>
              <span class="num text-xs font-semibold text-pine">{{ formatWan(car.priceYuan) }}</span>
            </div>

            <div class="space-y-1.5">
              <div
                v-for="tag in car.autoTags ?? []"
                :key="tag.key"
                class="rounded-lg border px-2.5 py-1.5 text-[11px] space-y-0.5"
                :class="tagToneClass(tag.category)"
              >
                <div class="flex items-center justify-between gap-2 font-semibold">
                  <span>{{ tag.label }}</span>
                  <span class="text-[10px] opacity-75 font-normal">
                    {{
                      tag.source === 'finance'
                        ? '财务规则'
                        : tag.source === 'policy'
                          ? '金融/质保'
                          : tag.source === 'brand'
                            ? '品牌条件'
                            : tag.source === 'model'
                              ? '车型条件'
                              : tag.source === 'market'
                                ? '周期阶段'
                                : '人工提醒'
                    }}
                  </span>
                </div>
                <div class="text-[10.5px] opacity-90 leading-snug break-words">{{ tag.reason }}</div>
              </div>
            </div>
          </div>
        </div>
      </SurfaceCard>
    </template>
  </div>
</template>
