<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { useMutation, useQueryClient } from '@tanstack/vue-query'
import {
  AlertTriangle,
  Bell,
  CalendarClock,
  Check,
  CheckCircle2,
  ClipboardCopy,
  ExternalLink,
  EyeOff,
  Flame,
  History,
  Loader2,
  Play,
  Radar,
  RefreshCw,
  Settings2,
  Sparkles,
  Star,
  TrendingDown,
  X,
} from 'lucide-vue-next'
import {
  getErrorMessage,
  patchCarRadarItem,
  triggerCarRadarRun,
  updateCarRadarConfig,
} from '@/api'
import { QUERY_KEYS } from '@/api/queryKeys'
import type { CarRadarConfigUpdate, CarRadarItemOut, CarRadarOut } from '@/types'
import DetailDrawer from '@/framework/components/DetailDrawer.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import { formatCurrency, formatDate, formatWan } from '@/utils/format'

const props = defineProps<{
  open: boolean
  radar?: CarRadarOut
  focusCarId?: string | null
  downPayment: number
  plan: string
}>()

const emit = defineEmits<{
  (e: 'close'): void
  (e: 'clear-focus-car'): void
  (e: 'select-car', carId: string): void
  (e: 'refresh'): void
}>()

const queryClient = useQueryClient()

const activeTab = ref<'inbox' | 'settings' | 'runs'>('inbox')
const categoryFilter = ref<string>('all')
const statusFilter = ref<'active' | 'unread' | 'starred' | 'adopted' | 'dismissed' | 'all'>('active')
const onlyHighImpact = ref<boolean>(false)
const copiedId = ref<string | null>(null)
const feedback = ref<{ tone: 'pine' | 'amber' | 'rust'; text: string } | null>(null)

const INTERVAL_PRESETS = [1, 2, 3, 5, 7, 14]

const configForm = reactive({
  enabled: true,
  routineIntervalDays: 3,
  routineRunTime: '08:30',
  monthlyEnabled: true,
  monthlyDay: 12,
  monthlyRunTime: '09:00',
  customFocus: '',
  webhookUrl: '',
})

watch(
  () => props.radar?.config,
  (cfg) => {
    if (!cfg) return
    configForm.enabled = cfg.enabled ?? true
    configForm.routineIntervalDays = cfg.routineIntervalDays ?? 3
    configForm.routineRunTime = cfg.routineRunTime ?? '08:30'
    configForm.monthlyEnabled = cfg.monthlyEnabled ?? true
    configForm.monthlyDay = cfg.monthlyDay ?? 12
    configForm.monthlyRunTime = cfg.monthlyRunTime ?? '09:00'
    configForm.customFocus = cfg.customFocus ?? ''
    configForm.webhookUrl = ''
  },
  { immediate: true },
)

watch(
  () => props.focusCarId,
  (cid) => {
    if (cid) {
      activeTab.value = 'inbox'
      categoryFilter.value = 'all'
      statusFilter.value = 'all'
      onlyHighImpact.value = false
    }
  },
)

const CATEGORY_TABS = [
  { key: 'all', label: '全部维度' },
  { key: 'new_model', label: '新车/变种' },
  { key: 'finance', label: '金融政策' },
  { key: 'promo', label: '价格/优惠' },
  { key: 'policy', label: '国补/政策' },
  { key: 'sales', label: '销量/红线' },
  { key: 'revival', label: '出局复活' },
  { key: 'risk', label: 'OTA/避坑' },
]

const STATUS_TABS: Array<{ key: 'active' | 'unread' | 'starred' | 'adopted' | 'dismissed' | 'all'; label: string }> = [
  { key: 'active', label: '待处理' },
  { key: 'unread', label: '仅未读' },
  { key: 'starred', label: '星标' },
  { key: 'adopted', label: '已采纳' },
  { key: 'dismissed', label: '已忽略' },
  { key: 'all', label: '全部' },
]

const filteredItems = computed(() => {
  const list = props.radar?.items ?? []
  return list.filter((item) => {
    if (props.focusCarId && item.carId !== props.focusCarId) return false
    if (categoryFilter.value !== 'all' && item.category !== categoryFilter.value) return false
    if (onlyHighImpact.value && item.impact !== 'high') return false
    if (statusFilter.value === 'active') {
      return item.status === 'unread' || item.status === 'read' || item.status === 'starred'
    }
    if (statusFilter.value !== 'all' && item.status !== statusFilter.value) return false
    return true
  })
})

const saveConfigMutation = useMutation({
  mutationFn: (payload: CarRadarConfigUpdate) => updateCarRadarConfig(payload),
  onSuccess: () => {
    feedback.value = { tone: 'pine', text: '巡检周期与关注配置已保存并立即生效' }
    configForm.webhookUrl = ''
    queryClient.invalidateQueries({ queryKey: QUERY_KEYS.car.radarPrefix })
  },
  onError: (err) => {
    feedback.value = { tone: 'rust', text: `保存配置失败：${getErrorMessage(err)}` }
  },
})

const triggerRunMutation = useMutation({
  mutationFn: (mode: 'routine' | 'monthly') => triggerCarRadarRun({ mode }),
  onSuccess: (res) => {
    feedback.value = { tone: 'pine', text: res.message || '已启动联网检索，完成后自动刷新' }
    queryClient.invalidateQueries({ queryKey: QUERY_KEYS.car.radarPrefix })
  },
  onError: (err) => {
    feedback.value = { tone: 'amber', text: getErrorMessage(err) }
  },
})

const patchItemMutation = useMutation({
  mutationFn: ({ id, status }: { id: string; status: CarRadarItemOut['status'] }) =>
    patchCarRadarItem(id, { status }),
  onSuccess: () => {
    queryClient.invalidateQueries({ queryKey: QUERY_KEYS.car.radarPrefix })
  },
  onError: (err) => {
    feedback.value = { tone: 'rust', text: `更新状态失败：${getErrorMessage(err)}` }
  },
})

function handleSaveConfig() {
  const payload: CarRadarConfigUpdate = {
    enabled: configForm.enabled,
    routineIntervalDays: configForm.routineIntervalDays,
    routineRunTime: configForm.routineRunTime,
    monthlyEnabled: configForm.monthlyEnabled,
    monthlyDay: configForm.monthlyDay,
    monthlyRunTime: configForm.monthlyRunTime,
    customFocus: configForm.customFocus,
  }
  if (configForm.webhookUrl.trim()) {
    payload.webhookUrl = configForm.webhookUrl.trim()
  }
  saveConfigMutation.mutate(payload)
}

function handleClearWebhook() {
  saveConfigMutation.mutate({ webhookUrl: '' })
}

async function copyAdoptPrompt(item: CarRadarItemOut) {
  try {
    await navigator.clipboard.writeText(item.adoptPrompt ?? '')
    copiedId.value = item.id
    feedback.value = { tone: 'pine', text: '已复制 AI 采纳指令，可直接粘贴给本地 AI 会话安全合入 YAML 并过 check' }
    setTimeout(() => {
      if (copiedId.value === item.id) copiedId.value = null
    }, 2500)
  } catch {
    feedback.value = { tone: 'amber', text: '浏览器拒绝了剪贴板访问，请手动复制情报内容' }
  }
}

function formatDateTimeShort(iso?: string | null): string {
  if (!iso) return '未安排'
  const clean = iso.replace('T', ' ')
  return clean.slice(5, 16)
}

function impactTone(impact: CarRadarItemOut['impact']) {
  if (impact === 'high') return 'rust' as const
  if (impact === 'medium') return 'amber' as const
  return 'slate' as const
}

function impactLabel(impact: CarRadarItemOut['impact']): string {
  if (impact === 'high') return '高影响'
  if (impact === 'medium') return '中影响'
  return '参考'
}

function confidenceLabel(c: CarRadarItemOut['confidence']): string {
  if (c === 'high') return '高可信'
  if (c === 'medium') return '中可信'
  return '待核实'
}

function tierLabel(tier?: string): string {
  if (tier === 'official') return '官宣'
  if (tier === 'authority') return '权威'
  if (tier === 'media') return '媒体'
  return '社区'
}

function hasPatchChips(item: CarRadarItemOut): boolean {
  const p = item.patch
  if (!p) return false
  return Boolean(
    p.newPriceYuan ||
      p.cashDiscountYuan ||
      p.zeroInterestMonths ||
      p.tradeInBonusYuan ||
      p.adasVoucherYuan ||
      p.modelMonthlySales ||
      p.brandMonthlySales ||
      p.validUntil ||
      p.launchWindow,
  )
}

function runStatusTone(status: string) {
  if (status === 'completed') return 'pine' as const
  if (status === 'running') return 'indigo' as const
  return 'rust' as const
}

function runStatusLabel(status: string): string {
  if (status === 'completed') return '完成'
  if (status === 'running') return '检索中'
  return '失败'
}
</script>

<template>
  <DetailDrawer
    :open="open"
    title="车市 AI 情报雷达"
    subtitle="DeepSeek 官方联网检索（两段式入库：先评估影响，确认后再合入权威 YAML，绝不发送个人财务隐私）"
    @close="emit('close')"
  >
    <!-- 顶部状态与立即检索控制 bar -->
    <div class="rounded-xl border border-border bg-canvas p-3.5 text-xs space-y-3">
      <div class="flex flex-wrap items-center justify-between gap-2">
        <div class="flex flex-wrap items-center gap-1.5">
          <StatusBadge :tone="radar?.status.apiConfigured ? 'pine' : 'amber'" dot>
            {{ radar?.status.apiConfigured ? 'DeepSeek 联网就绪' : '未配 API Key（演示/仅接收推送）' }}
          </StatusBadge>
          <StatusBadge v-if="radar?.status.isRunning" tone="indigo">
            <span class="inline-flex items-center gap-1">
              <Loader2 class="h-3 w-3 animate-spin" />
              {{ radar.status.activeMode === 'monthly' ? '每月大更新检索中…' : '常规巡检检索中…' }}
            </span>
          </StatusBadge>
          <StatusBadge v-else-if="radar?.status.schedulerActive" tone="pine">定时调度运行中</StatusBadge>
        </div>

        <button
          type="button"
          class="inline-flex items-center gap-1 rounded-md border border-border bg-surface px-2 py-1 text-[11px] text-ink-secondary hover:text-ink cursor-pointer"
          @click="emit('refresh')"
        >
          <RefreshCw class="h-3 w-3" />
          刷新
        </button>
      </div>

      <div class="grid grid-cols-2 gap-2 text-[11px]">
        <div class="rounded-lg bg-surface border border-border/70 px-2.5 py-2">
          <div class="text-ink-muted flex items-center gap-1">
            <CalendarClock class="h-3 w-3 text-pine" />
            下次常规巡检（每 {{ radar?.config.routineIntervalDays ?? 3 }} 天）
          </div>
          <div class="num font-semibold text-ink mt-0.5">
            {{ radar?.config.enabled ? formatDateTimeShort(radar?.status.nextRoutineAt) : '已暂停' }}
          </div>
        </div>
        <div class="rounded-lg bg-surface border border-border/70 px-2.5 py-2">
          <div class="text-ink-muted flex items-center gap-1">
            <Sparkles class="h-3 w-3 text-indigo" />
            下次每月大更新（每月 {{ radar?.config.monthlyDay ?? 12 }} 日）
          </div>
          <div class="num font-semibold text-ink mt-0.5">
            {{ radar?.config.monthlyEnabled ? formatDateTimeShort(radar?.status.nextMonthlyAt) : '已暂停' }}
          </div>
        </div>
      </div>

      <div class="flex flex-wrap items-center gap-2">
        <button
          type="button"
          class="inline-flex items-center gap-1.5 rounded-lg bg-pine px-3 py-1.5 text-xs font-medium text-surface hover:bg-pine-hover disabled:opacity-50 cursor-pointer"
          :disabled="radar?.status.isRunning || triggerRunMutation.isPending.value"
          @click="triggerRunMutation.mutate('routine')"
        >
          <Play class="h-3.5 w-3.5" />
          立即常规巡检
        </button>
        <button
          type="button"
          class="inline-flex items-center gap-1.5 rounded-lg border border-indigo/40 bg-indigo-soft/40 px-3 py-1.5 text-xs font-medium text-indigo hover:bg-indigo-soft disabled:opacity-50 cursor-pointer"
          :disabled="radar?.status.isRunning || triggerRunMutation.isPending.value"
          @click="triggerRunMutation.mutate('monthly')"
        >
          <Sparkles class="h-3.5 w-3.5" />
          立即每月大更新（深度思考）
        </button>
      </div>

      <div
        v-if="feedback"
        class="flex items-center justify-between gap-2 rounded-lg border px-2.5 py-1.5 text-[11.5px]"
        :class="
          feedback.tone === 'pine'
            ? 'border-pine/30 bg-pine-soft/40 text-pine'
            : feedback.tone === 'amber'
              ? 'border-amber/30 bg-amber-soft/50 text-amber'
              : 'border-rust/30 bg-rust-soft/50 text-rust'
        "
      >
        <span>{{ feedback.text }}</span>
        <button type="button" class="cursor-pointer opacity-70 hover:opacity-100" @click="feedback = null">
          <X class="h-3.5 w-3.5" />
        </button>
      </div>
    </div>

    <!-- 三段导航 Tab -->
    <div class="flex items-center gap-1 border-b border-border pb-2 text-xs">
      <button
        type="button"
        class="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-medium transition-colors cursor-pointer"
        :class="activeTab === 'inbox' ? 'bg-ink text-surface' : 'text-ink-secondary hover:bg-surface-hover'"
        @click="activeTab = 'inbox'"
      >
        <Radar class="h-3.5 w-3.5" />
        情报收件箱
        <span
          v-if="(radar?.counts.unread ?? 0) > 0"
          class="num rounded-full px-1.5 py-0.2 text-[10px]"
          :class="activeTab === 'inbox' ? 'bg-surface/20 text-surface' : 'bg-rust text-surface'"
        >
          {{ radar?.counts.unread }}
        </span>
      </button>
      <button
        type="button"
        class="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-medium transition-colors cursor-pointer"
        :class="activeTab === 'settings' ? 'bg-ink text-surface' : 'text-ink-secondary hover:bg-surface-hover'"
        @click="activeTab = 'settings'"
      >
        <Settings2 class="h-3.5 w-3.5" />
        巡检周期设置
      </button>
      <button
        type="button"
        class="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-medium transition-colors cursor-pointer"
        :class="activeTab === 'runs' ? 'bg-ink text-surface' : 'text-ink-secondary hover:bg-surface-hover'"
        @click="activeTab = 'runs'"
      >
        <History class="h-3.5 w-3.5" />
        巡检记录（{{ radar?.runs?.length ?? 0 }}）
      </button>
    </div>

    <!-- Tab 1：情报收件箱 -->
    <div v-if="activeTab === 'inbox'" class="space-y-3">
      <div
        v-if="focusCarId"
        class="flex items-center justify-between gap-2 rounded-lg border border-pine/30 bg-pine-soft/35 px-3 py-2 text-xs text-pine"
      >
        <span>当前仅看关联该车型的雷达情报</span>
        <button
          type="button"
          class="font-medium underline cursor-pointer"
          @click="emit('clear-focus-car')"
        >
          查看全部情报
        </button>
      </div>

      <!-- 筛选条 -->
      <div class="space-y-2">
        <div class="flex flex-wrap items-center gap-1.5">
          <button
            v-for="tab in STATUS_TABS"
            :key="tab.key"
            type="button"
            class="rounded-md px-2 py-1 text-[11px] font-medium transition-colors cursor-pointer"
            :class="statusFilter === tab.key ? 'bg-pine text-surface' : 'bg-canvas border border-border text-ink-secondary'"
            @click="statusFilter = tab.key"
          >
            {{ tab.label }}
          </button>
          <button
            type="button"
            class="ml-auto inline-flex items-center gap-1 rounded-md border px-2 py-1 text-[11px] font-medium transition-colors cursor-pointer"
            :class="onlyHighImpact ? 'border-rust bg-rust text-surface' : 'border-border bg-canvas text-ink-secondary hover:border-rust'"
            @click="onlyHighImpact = !onlyHighImpact"
          >
            <Flame class="h-3 w-3" />
            仅高影响
          </button>
        </div>

        <div class="flex flex-wrap gap-1.5">
          <button
            v-for="cat in CATEGORY_TABS"
            :key="cat.key"
            type="button"
            class="rounded-md px-2 py-0.5 text-[11px] transition-colors cursor-pointer"
            :class="
              categoryFilter === cat.key
                ? 'bg-ink text-surface font-medium'
                : 'bg-canvas border border-border/80 text-ink-secondary hover:text-ink'
            "
            @click="categoryFilter = cat.key"
          >
            {{ cat.label }}
            <span
              v-if="cat.key !== 'all' && (radar?.counts.byCategory?.[cat.key] ?? 0) > 0"
              class="num ml-0.5 opacity-75"
            >
              {{ radar?.counts.byCategory?.[cat.key] }}
            </span>
          </button>
        </div>
      </div>

      <!-- 情报卡片列表 -->
      <div v-if="filteredItems.length === 0" class="rounded-xl border border-border bg-canvas p-8 text-center text-xs text-ink-muted">
        当前筛选条件下暂无雷达情报
      </div>

      <div v-else class="space-y-3">
        <article
          v-for="item in filteredItems"
          :key="item.id"
          class="rounded-xl border p-3.5 text-xs space-y-2.5 transition-colors"
          :class="
            item.status === 'unread'
              ? 'border-pine/45 bg-surface shadow-[var(--shadow-card)]'
              : item.status === 'starred'
                ? 'border-amber/50 bg-amber-soft/15'
                : 'border-border bg-canvas/70'
          "
        >
          <!-- 头部徽标 -->
          <div class="flex flex-wrap items-center justify-between gap-1.5">
            <div class="flex flex-wrap items-center gap-1.5">
              <StatusBadge :tone="impactTone(item.impact)">{{ impactLabel(item.impact) }}</StatusBadge>
              <StatusBadge tone="indigo">{{ item.categoryLabel }}</StatusBadge>
              <span class="rounded bg-surface-muted px-1.5 py-0.5 text-[10px] text-ink-secondary">
                {{ confidenceLabel(item.confidence) }}
              </span>
              <span v-if="item.mode === 'monthly'" class="rounded bg-indigo-soft/60 px-1.5 py-0.5 text-[10px] text-indigo font-medium">
                月度深挖
              </span>
              <span v-if="item.status === 'adopted'" class="rounded bg-pine-soft px-1.5 py-0.5 text-[10px] text-pine font-medium">
                已采纳
              </span>
            </div>
            <span class="num text-[10.5px] text-ink-muted">
              {{ item.publishedAt ? formatDate(item.publishedAt) : formatDateTimeShort(item.discoveredAt) }}
            </span>
          </div>

          <!-- 标题与关联实体 -->
          <div class="space-y-1">
            <div class="flex flex-wrap items-center gap-1.5">
              <button
                v-if="item.carId"
                type="button"
                class="rounded bg-pine-soft/70 px-1.5 py-0.5 text-[10.5px] font-medium text-pine hover:underline cursor-pointer"
                @click="emit('select-car', item.carId)"
              >
                {{ item.carName || item.entityName }}
              </button>
              <span
                v-else-if="item.entityName"
                class="rounded bg-surface-muted px-1.5 py-0.5 text-[10.5px] font-medium text-ink-secondary"
              >
                {{ item.entityName }}
              </span>
            </div>
            <h3 class="text-[13.5px] font-semibold text-ink leading-snug">{{ item.title }}</h3>
            <p class="text-[12px] text-ink-secondary leading-relaxed">{{ item.summary }}</p>
          </div>

          <!-- 去水拆解后的结构化字段 -->
          <div
            v-if="hasPatchChips(item) && item.patch"
            class="flex flex-wrap gap-1.5 num text-[10.5px]"
          >
            <span v-if="item.patch.newPriceYuan" class="rounded-md border border-pine/30 bg-pine-soft/35 px-2 py-0.5 text-pine font-medium">
              新价 {{ formatWan(item.patch.newPriceYuan) }}
            </span>
            <span v-if="item.patch.cashDiscountYuan" class="rounded-md border border-pine/30 bg-pine-soft/35 px-2 py-0.5 text-pine font-medium">
              真现金 -{{ formatCurrency(item.patch.cashDiscountYuan, { decimals: 0 }) }}
            </span>
            <span v-if="item.patch.zeroInterestMonths" class="rounded-md border border-indigo/30 bg-indigo-soft/40 px-2 py-0.5 text-indigo font-medium">
              {{ item.patch.zeroInterestMonths }}期0息
              <template v-if="item.patch.zeroInterestCapYuan">（限{{ formatWan(item.patch.zeroInterestCapYuan) }}）</template>
            </span>
            <span v-if="item.patch.tradeInBonusYuan" class="rounded-md border border-border bg-surface px-2 py-0.5 text-ink-secondary">
              置换 +{{ formatCurrency(item.patch.tradeInBonusYuan, { decimals: 0 }) }}
            </span>
            <span v-if="item.patch.adasVoucherYuan" class="rounded-md border border-border bg-surface px-2 py-0.5 text-ink-secondary">
              ADS券 {{ formatWan(item.patch.adasVoucherYuan) }}
            </span>
            <span v-if="item.patch.modelMonthlySales" class="rounded-md border border-border bg-surface px-2 py-0.5 text-ink">
              单车月销 {{ item.patch.modelMonthlySales.toLocaleString() }} 台
              <template v-if="item.patch.salesMonth">({{ item.patch.salesMonth }})</template>
            </span>
            <span v-if="item.patch.brandMonthlySales" class="rounded-md border border-border bg-surface px-2 py-0.5 text-ink-secondary">
              品牌月销 {{ item.patch.brandMonthlySales.toLocaleString() }} 台
            </span>
            <span v-if="item.patch.launchWindow" class="rounded-md border border-amber/30 bg-amber-soft/40 px-2 py-0.5 text-amber">
              预计 {{ item.patch.launchWindow }}
            </span>
            <span v-if="item.patch.validUntil" class="rounded-md border border-border bg-surface px-2 py-0.5 text-ink-muted">
              截止 {{ item.patch.validUntil }}
            </span>
          </div>

          <!-- 本地内核实时影响测算 -->
          <div
            v-if="item.impactEstimate?.summary"
            class="rounded-lg border px-2.5 py-2 text-[11.5px] flex items-start gap-2"
            :class="
              item.impactEstimate.redLineChange === 'worsened' || item.impactEstimate.redLineChange === 'over_limit'
                ? 'border-rust/30 bg-rust-soft/35 text-rust'
                : 'border-pine/25 bg-pine-soft/30 text-pine'
            "
          >
            <AlertTriangle
              v-if="item.impactEstimate.redLineChange === 'worsened' || item.impactEstimate.redLineChange === 'over_limit'"
              class="h-3.5 w-3.5 shrink-0 mt-0.5"
            />
            <TrendingDown v-else class="h-3.5 w-3.5 shrink-0 mt-0.5" />
            <div class="min-w-0">
              <div class="font-medium leading-relaxed num">{{ item.impactEstimate.summary }}</div>
              <div class="text-[10.5px] opacity-80 mt-0.5">
                按当前 {{ Math.round(downPayment * 100) }}% 首付 · 方案 {{ plan }} 由本地计算内核实时估算
              </div>
            </div>
          </div>

          <!-- 建议动作 -->
          <div v-if="item.actionHint" class="text-[11.5px] text-ink-secondary bg-canvas rounded-lg px-2.5 py-1.5 border border-border/70">
            <span class="font-medium text-ink">建议：</span>{{ item.actionHint }}
          </div>

          <!-- 信源链接 -->
          <div v-if="(item.sources?.length ?? 0) > 0" class="flex flex-wrap gap-2 text-[11px]">
            <a
              v-for="(src, idx) in item.sources ?? []"
              :key="idx"
              :href="src.url"
              target="_blank"
              rel="noopener noreferrer"
              class="inline-flex items-center gap-1 text-pine hover:underline"
            >
              <span class="rounded bg-surface-muted px-1 py-0.2 text-[10px] text-ink-secondary">{{ tierLabel(src.tier) }}</span>
              <span class="truncate max-w-[220px]">{{ src.title }}</span>
              <ExternalLink class="h-3 w-3 shrink-0" />
            </a>
          </div>

          <!-- 操作按钮 -->
          <div class="flex flex-wrap items-center gap-1.5 pt-2 border-t border-border/70">
            <button
              type="button"
              class="inline-flex items-center gap-1 rounded-md border px-2 py-1 text-[11px] font-medium cursor-pointer transition-colors"
              :class="
                item.status === 'starred'
                  ? 'border-amber bg-amber text-surface'
                  : 'border-border bg-surface text-ink-secondary hover:border-amber hover:text-amber'
              "
              @click="patchItemMutation.mutate({ id: item.id, status: item.status === 'starred' ? 'read' : 'starred' })"
            >
              <Star class="h-3 w-3" />
              {{ item.status === 'starred' ? '已星标' : '星标' }}
            </button>

            <button
              v-if="item.status === 'unread'"
              type="button"
              class="inline-flex items-center gap-1 rounded-md border border-border bg-surface px-2 py-1 text-[11px] text-ink-secondary hover:text-ink cursor-pointer"
              @click="patchItemMutation.mutate({ id: item.id, status: 'read' })"
            >
              <Check class="h-3 w-3" />
              标已读
            </button>

            <button
              type="button"
              class="inline-flex items-center gap-1 rounded-md border border-pine/30 bg-pine-soft/40 px-2 py-1 text-[11px] font-medium text-pine hover:bg-pine-soft cursor-pointer"
              @click="copyAdoptPrompt(item)"
            >
              <Check v-if="copiedId === item.id" class="h-3 w-3" />
              <ClipboardCopy v-else class="h-3 w-3" />
              {{ copiedId === item.id ? '已复制指令' : '复制 AI 采纳指令' }}
            </button>

            <button
              v-if="item.status !== 'adopted'"
              type="button"
              class="inline-flex items-center gap-1 rounded-md border border-border bg-surface px-2 py-1 text-[11px] text-pine hover:border-pine cursor-pointer"
              @click="patchItemMutation.mutate({ id: item.id, status: 'adopted' })"
            >
              <CheckCircle2 class="h-3 w-3" />
              标记已采纳
            </button>

            <button
              v-if="item.status !== 'dismissed'"
              type="button"
              class="ml-auto inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11px] text-ink-muted hover:text-rust cursor-pointer"
              @click="patchItemMutation.mutate({ id: item.id, status: 'dismissed' })"
            >
              <EyeOff class="h-3 w-3" />
              忽略
            </button>
          </div>
        </article>
      </div>
    </div>

    <!-- Tab 2：巡检周期与关注设置 -->
    <div v-else-if="activeTab === 'settings'" class="space-y-4 text-xs">
      <!-- 常规巡检配置 -->
      <div class="rounded-xl border border-border bg-canvas p-3.5 space-y-3">
        <div class="flex items-center justify-between gap-2">
          <div>
            <div class="text-sm font-semibold text-ink">常规巡检（可调周期）</div>
            <div class="text-[11px] text-ink-muted mt-0.5">
              使用 DeepSeek 普通联网搜索，快速扫金融政策、限时优惠、新变种与地方补贴
            </div>
          </div>
          <label class="inline-flex items-center gap-1.5 cursor-pointer select-none">
            <input v-model="configForm.enabled" type="checkbox" class="accent-pine h-4 w-4" />
            <span class="font-medium text-ink">{{ configForm.enabled ? '已开启' : '已暂停' }}</span>
          </label>
        </div>

        <div class="space-y-2">
          <div class="text-ink-secondary font-medium">巡检间隔（天）</div>
          <div class="flex flex-wrap items-center gap-1.5">
            <button
              v-for="d in INTERVAL_PRESETS"
              :key="d"
              type="button"
              class="num rounded-md px-2.5 py-1 text-xs font-medium transition-colors cursor-pointer"
              :class="
                configForm.routineIntervalDays === d
                  ? 'bg-pine text-surface'
                  : 'border border-border bg-surface text-ink-secondary hover:border-pine'
              "
              @click="configForm.routineIntervalDays = d"
            >
              每 {{ d }} 天
            </button>
            <input
              v-model.number="configForm.routineIntervalDays"
              type="number"
              min="1"
              max="30"
              class="num w-16 rounded-md border border-border bg-surface px-2 py-1 text-xs text-ink"
            />
          </div>
        </div>

        <label class="block space-y-1">
          <span class="text-ink-secondary font-medium">执行时刻（北京时间）</span>
          <input
            v-model="configForm.routineRunTime"
            type="time"
            class="num rounded-md border border-border bg-surface px-2.5 py-1.5 text-xs text-ink"
          />
        </label>
      </div>

      <!-- 每月大更新配置 -->
      <div class="rounded-xl border border-border bg-canvas p-3.5 space-y-3">
        <div class="flex items-center justify-between gap-2">
          <div>
            <div class="text-sm font-semibold text-ink">每月大更新（深度思考搜索）</div>
            <div class="text-[11px] text-ink-muted mt-0.5">
              4 路深度思考全盘扫描：月销红线盘点 + 全量扫新车 + 金融与复活体检 + 国补/OTA 核查
            </div>
          </div>
          <label class="inline-flex items-center gap-1.5 cursor-pointer select-none">
            <input v-model="configForm.monthlyEnabled" type="checkbox" class="accent-pine h-4 w-4" />
            <span class="font-medium text-ink">{{ configForm.monthlyEnabled ? '已开启' : '已暂停' }}</span>
          </label>
        </div>

        <div class="grid grid-cols-2 gap-3">
          <label class="space-y-1">
            <span class="text-ink-secondary font-medium">每月几日执行（推荐 12 日，销量出齐）</span>
            <input
              v-model.number="configForm.monthlyDay"
              type="number"
              min="1"
              max="28"
              class="num w-full rounded-md border border-border bg-surface px-2.5 py-1.5 text-xs text-ink"
            />
          </label>
          <label class="space-y-1">
            <span class="text-ink-secondary font-medium">执行时刻（北京时间）</span>
            <input
              v-model="configForm.monthlyRunTime"
              type="time"
              class="num w-full rounded-md border border-border bg-surface px-2.5 py-1.5 text-xs text-ink"
            />
          </label>
        </div>
      </div>

      <!-- 自定义重点关注 + 可选 Webhook -->
      <div class="rounded-xl border border-border bg-canvas p-3.5 space-y-3">
        <label class="block space-y-1">
          <span class="text-sm font-semibold text-ink">临时重点关注词 / 特别指令</span>
          <p class="text-[11px] text-ink-muted">
            每次巡检都会附加到检索指令中（请勿输入任何个人存款、工资等隐私信息）
          </p>
          <textarea
            v-model="configForm.customFocus"
            rows="3"
            placeholder="例如：重点追踪目标车型新款发布、2027年以旧换新地方补贴续期政策、候选车型最新单月交付销量"
            class="w-full rounded-lg border border-border bg-surface p-2.5 text-xs text-ink leading-relaxed"
          />
        </label>

        <div class="space-y-1.5 pt-2 border-t border-border/70">
          <div class="flex items-center justify-between">
            <span class="font-medium text-ink flex items-center gap-1">
              <Bell class="h-3.5 w-3.5 text-pine" />
              可选：高优情报 Webhook 推送
            </span>
            <button
              v-if="radar?.config.webhookConfigured"
              type="button"
              class="text-[11px] text-rust hover:underline cursor-pointer"
              @click="handleClearWebhook"
            >
              清空已保存地址
            </button>
          </div>
          <p class="text-[11px] text-ink-muted">
            支持飞书、企业微信、钉钉、Bark 或通用 JSON Webhook；仅在新增高影响情报或月度大更新时推送，留空则仅网页展示。
            <template v-if="radar?.config.webhookConfigured">
              当前已配置：<span class="num text-ink">{{ radar.config.webhookUrlMasked }}</span>
            </template>
          </p>
          <input
            v-model="configForm.webhookUrl"
            type="url"
            placeholder="输入新的 Webhook URL（留空表示保持现状）"
            class="w-full rounded-lg border border-border bg-surface px-2.5 py-1.5 text-xs text-ink"
          />
        </div>
      </div>

      <!-- 脱敏检索画像预览 -->
      <div v-if="radar?.config.targetProfile" class="rounded-xl border border-border/70 bg-surface p-3 space-y-1 text-[11px] text-ink-muted">
        <div class="font-medium text-ink-secondary">当前脱敏检索画像（来源：买车/雷达配置.yaml）</div>
        <div>地区：{{ radar.config.region || '未限定' }} · 价格带：{{ formatWan(radar.config.priceMinYuan) }} ~ {{ formatWan(radar.config.priceMaxYuan) }}</div>
        <div>{{ radar.config.targetProfile }}</div>
      </div>

      <div class="flex justify-end">
        <button
          type="button"
          class="inline-flex items-center gap-1.5 rounded-lg bg-pine px-4 py-2 text-xs font-medium text-surface hover:bg-pine-hover disabled:opacity-50 cursor-pointer"
          :disabled="saveConfigMutation.isPending.value"
          @click="handleSaveConfig"
        >
          <Check class="h-3.5 w-3.5" />
          保存并立即生效
        </button>
      </div>
    </div>

    <!-- Tab 3：巡检记录 -->
    <div v-else class="space-y-2.5 text-xs">
      <div v-if="(radar?.runs?.length ?? 0) === 0" class="rounded-xl border border-border bg-canvas p-8 text-center text-ink-muted">
        暂无巡检执行记录
      </div>
      <div
        v-for="run in radar?.runs ?? []"
        :key="run.id"
        class="rounded-xl border border-border bg-canvas p-3 space-y-1.5"
      >
        <div class="flex flex-wrap items-center justify-between gap-2">
          <div class="flex items-center gap-1.5">
            <StatusBadge :tone="runStatusTone(run.status)">{{ runStatusLabel(run.status) }}</StatusBadge>
            <StatusBadge :tone="run.mode === 'monthly' ? 'indigo' : 'slate'">
              {{ run.mode === 'monthly' ? '每月大更新' : '常规巡检' }}
            </StatusBadge>
            <span class="text-[11px] text-ink-muted">{{ run.model || '—' }}</span>
          </div>
          <span class="num text-[11px] text-ink-muted">{{ formatDateTimeShort(run.startedAt) }}</span>
        </div>

        <div class="flex flex-wrap gap-3 num text-[11px] text-ink-secondary">
          <span>抓取 {{ run.fetchedCount }} 条</span>
          <span class="text-pine font-medium">新增 {{ run.insertedCount }} 条</span>
          <span>去重 {{ run.dedupedCount }} 条</span>
          <span v-if="run.promptTokens + run.completionTokens > 0" class="text-ink-muted">
            Token {{ (run.promptTokens + run.completionTokens).toLocaleString() }}
          </span>
        </div>

        <p v-if="run.summary" class="text-[11.5px] text-ink-secondary leading-relaxed">{{ run.summary }}</p>
        <p v-if="run.error" class="text-[11.5px] text-rust leading-relaxed">错误：{{ run.error }}</p>
      </div>
    </div>
  </DetailDrawer>
</template>
