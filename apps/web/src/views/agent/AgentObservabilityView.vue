<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import {
  Activity,
  Bell,
  CalendarClock,
  Check,
  Database,
  FileText,
  Play,
  RefreshCw,
  Repeat,
  ShieldAlert,
  Sparkles,
  Trash2,
} from 'lucide-vue-next'
import {
  fetchAgentObservability,
  fetchAgentProactive,
  fetchAgentStatus,
  getErrorMessage,
  patchAgentProactiveAlert,
  purgeAgentCache,
  triggerAgentProactiveRun,
  updateAgentProactiveConfig,
} from '@/api'
import { QUERY_KEYS } from '@/api/queryKeys'
import AgentEvolutionPanel from '@/components/agent/AgentEvolutionPanel.vue'
import AgentVaultPanel from '@/components/agent/AgentVaultPanel.vue'
import PageHeader from '@/components/ui/PageHeader.vue'
import SurfaceCard from '@/components/ui/SurfaceCard.vue'
import { useNotice, type NoticeTone } from '@/composables/useNotice'
import WorkspaceSectionTabs, {
  type WorkspaceSectionTab,
} from '@/framework/components/WorkspaceSectionTabs.vue'
import { useRouteQueryState } from '@/framework/composables/useRouteQueryState'

type AgentObservabilityTab = 'cache' | 'proactive' | 'vault' | 'evolution'

function parseAgentTab(raw: unknown): AgentObservabilityTab {
  if (raw === 'proactive' || raw === 'vault' || raw === 'evolution') return raw
  return 'cache'
}

const queryClient = useQueryClient()
const { state: activeTab, setState: setActiveTab } = useRouteQueryState<AgentObservabilityTab>('tab', {
  defaultValue: 'cache',
  parse: parseAgentTab,
  omitDefault: true,
})
const { notice, showNotice, dismissNotice } = useNotice()

function handlePanelNotify(message: string, tone: NoticeTone = 'pine') {
  showNotice(tone, message)
}

const { data: status } = useQuery({
  queryKey: QUERY_KEYS.agent.status,
  queryFn: ({ signal }) => fetchAgentStatus(signal),
})

const { data: obs, isFetching: obsFetching, refetch: refetchObs } = useQuery({
  queryKey: QUERY_KEYS.agent.observability,
  queryFn: ({ signal }) => fetchAgentObservability(7, signal),
})

const { data: proactive, isFetching: proFetching, refetch: refetchPro } = useQuery({
  queryKey: computed(() => QUERY_KEYS.agent.proactive('active')),
  queryFn: ({ signal }) => fetchAgentProactive('active', signal),
})

const cfgEnabled = ref(true)
const cfgDailyTime = ref('09:30')
const cfgWeeklyEnabled = ref(true)
const cfgWeeklyDay = ref(6)
const cfgWeeklyTime = ref('20:00')

watch(
  () => proactive.value?.config,
  (cfg) => {
    if (!cfg) return
    cfgEnabled.value = cfg.enabled
    cfgDailyTime.value = cfg.dailyScanTime
    cfgWeeklyEnabled.value = cfg.weeklyDigestEnabled
    cfgWeeklyDay.value = cfg.weeklyDigestDay
    cfgWeeklyTime.value = cfg.weeklyDigestTime
  },
  { immediate: true },
)

const purgeMutation = useMutation({
  mutationFn: purgeAgentCache,
  onSuccess: async (res) => {
    const warmedCount = Object.keys(res.warmed || {}).length
    showNotice('pine', `已清空缓存库并重新预热 ${warmedCount} 个 L2 领域快照`)
    await queryClient.invalidateQueries({ queryKey: QUERY_KEYS.agent.observability })
  },
  onError: (err) => {
    showNotice('rust', getErrorMessage(err, '清空并预热缓存失败'))
  },
})

const runProactiveMutation = useMutation({
  mutationFn: (mode: 'anomaly_scan' | 'weekly_digest') => triggerAgentProactiveRun({ mode, notify: true }),
  onSuccess: async (res) => {
    showNotice('pine', res.summary || '巡检已完成')
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: QUERY_KEYS.agent.proactive('active') }),
      queryClient.invalidateQueries({ queryKey: QUERY_KEYS.agent.status }),
    ])
  },
  onError: (err) => {
    showNotice('rust', getErrorMessage(err, '执行巡检失败'))
  },
})

const saveCfgMutation = useMutation({
  mutationFn: () =>
    updateAgentProactiveConfig({
      enabled: cfgEnabled.value,
      dailyScanTime: cfgDailyTime.value,
      weeklyDigestEnabled: cfgWeeklyEnabled.value,
      weeklyDigestDay: cfgWeeklyDay.value,
      weeklyDigestTime: cfgWeeklyTime.value,
    }),
  onSuccess: async () => {
    showNotice('pine', '主动巡检调度配置已保存并生效')
    await queryClient.invalidateQueries({ queryKey: QUERY_KEYS.agent.proactive('active') })
  },
  onError: (err) => {
    showNotice('rust', getErrorMessage(err, '保存调度设置失败'))
  },
})

const alertPatchMutation = useMutation({
  mutationFn: ({ id, status: st }: { id: string; status: 'resolved' | 'dismissed' | 'read' }) =>
    patchAgentProactiveAlert(id, { status: st }),
  onSuccess: async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: QUERY_KEYS.agent.proactive('active') }),
      queryClient.invalidateQueries({ queryKey: QUERY_KEYS.agent.status }),
    ])
  },
  onError: (err) => {
    showNotice('rust', getErrorMessage(err, '更新告警状态失败'))
  },
})

const tabs = computed<WorkspaceSectionTab[]>(() => [
  {
    key: 'cache',
    label: '缓存与预算观测',
    icon: Database,
  },
  {
    key: 'proactive',
    label: '主动巡检与周报',
    icon: Bell,
    badge: (proactive.value?.unreadCount ?? 0) > 0 ? proactive.value?.unreadCount : undefined,
    badgeTone: 'amber',
  },
  {
    key: 'vault',
    label: '文档库与健康趋势',
    icon: FileText,
  },
  {
    key: 'evolution',
    label: '受控进化与边缘',
    icon: Sparkles,
  },
])

const LAYER_LABELS: Record<string, string> = {
  L1_PREFIX: 'L1 · Prompt 前缀缓存',
  L2_SNAP: 'L2 · 领域物化快照',
  L3_TOOL: 'L3 · 工具结果缓存',
  L3_SPILL: 'L3 · 大结果溢出缓存',
  L3_IDEMP: 'L3 · 写操作幂等重放',
  L4_DOC_CAS: 'L4 · 文档内容寻址缓存',
  L7_EDGE: 'L7 · 边缘断网降级快照',
}

const WEEKDAY_OPTIONS = [
  { value: 0, label: '每周一' },
  { value: 1, label: '每周二' },
  { value: 2, label: '每周三' },
  { value: 3, label: '每周四' },
  { value: 4, label: '每周五' },
  { value: 5, label: '每周六' },
  { value: 6, label: '每周日' },
]

const todayBudget = computed(() => {
  const b = obs.value?.budget as Record<string, Record<string, number>> | undefined
  return b?.today ?? { requests: 0, input_tokens: 0, cached_input_tokens: 0, output_tokens: 0, est_cost_cny: 0 }
})

const monthBudget = computed(() => {
  const b = obs.value?.budget as Record<string, Record<string, number>> | undefined
  return b?.month ?? { requests: 0, input_tokens: 0, cached_input_tokens: 0, output_tokens: 0, est_cost_cny: 0 }
})

const digestLines = computed<string[]>(() => {
  const d = proactive.value?.weeklyDigest as { summary_lines?: string[] } | undefined
  return Array.isArray(d?.summary_lines) ? d.summary_lines : []
})

function pct(v: number): string {
  return `${(v * 100).toFixed(1)}%`
}

function handleRefresh() {
  if (activeTab.value === 'cache') {
    void refetchObs()
  } else if (activeTab.value === 'proactive') {
    void refetchPro()
  } else if (activeTab.value === 'vault') {
    void queryClient.invalidateQueries({ queryKey: QUERY_KEYS.agent.vault() })
  } else {
    void queryClient.invalidateQueries({ queryKey: QUERY_KEYS.agent.evolution })
  }
}
</script>

<template>
  <div class="space-y-6">
    <PageHeader
      title="智能体观测与主动巡检中心"
      subtitle="统一管理 L0–L3 分层缓存、预算审计、账单异动/重复订阅巡检、每周简报与飞书通道"
    >
      <template #actions>
        <button
          type="button"
          class="inline-flex items-center gap-1.5 rounded-lg border border-border bg-surface px-3 py-1.5 text-xs font-medium text-ink-secondary hover:text-ink cursor-pointer"
          :disabled="obsFetching || proFetching"
          @click="handleRefresh"
        >
          <RefreshCw class="h-3.5 w-3.5" :class="obsFetching || proFetching ? 'animate-spin' : ''" />
          <span>刷新</span>
        </button>
        <button
          v-if="activeTab === 'cache'"
          type="button"
          class="inline-flex items-center gap-1.5 rounded-lg bg-pine px-3 py-1.5 text-xs font-medium text-surface hover:opacity-95 disabled:opacity-50 cursor-pointer"
          :disabled="purgeMutation.isPending.value"
          @click="purgeMutation.mutate()"
        >
          <Trash2 class="h-3.5 w-3.5" />
          <span>{{ purgeMutation.isPending.value ? '重建中…' : '清空并预热缓存' }}</span>
        </button>
        <button
          v-else-if="activeTab === 'proactive'"
          type="button"
          class="inline-flex items-center gap-1.5 rounded-lg bg-pine px-3 py-1.5 text-xs font-medium text-surface hover:opacity-95 disabled:opacity-50 cursor-pointer"
          :disabled="runProactiveMutation.isPending.value"
          @click="runProactiveMutation.mutate('anomaly_scan')"
        >
          <Play class="h-3.5 w-3.5" />
          <span>{{ runProactiveMutation.isPending.value ? '巡检中…' : '立即执行巡检' }}</span>
        </button>
      </template>
    </PageHeader>

    <div
      v-if="notice"
      class="rounded-xl border px-4 py-2.5 text-xs font-medium flex items-center justify-between gap-2"
      :class="
        notice.tone === 'pine'
          ? 'border-pine/30 bg-pine-soft text-pine'
          : notice.tone === 'amber'
            ? 'border-amber/30 bg-amber-soft text-amber'
            : 'border-rust/30 bg-rust-soft text-rust'
      "
    >
      <span class="min-w-0 break-words">{{ notice.text }}</span>
      <button type="button" class="shrink-0 underline cursor-pointer" @click="dismissNotice">知道了</button>
    </div>

    <!-- 顶栏核心 KPI -->
    <div class="grid grid-cols-2 lg:grid-cols-4 gap-3">
      <SurfaceCard class="p-4">
        <div class="text-xs text-ink-muted">注册工具 / 通道状态</div>
        <div class="num text-xl font-semibold text-ink mt-1">{{ status?.toolCount ?? 26 }} 个工具</div>
        <div class="text-[11px] text-ink-secondary mt-1">
          文档 {{ status?.vaultDocCount ?? 0 }} · Skill {{ status?.activeSkillCount ?? 0 }} · 飞书 {{ status?.feishuEnabled ? '开' : '关' }}
        </div>
      </SurfaceCard>
      <SurfaceCard class="p-4">
        <div class="text-xs text-ink-muted">今日费用 / 日预算熔断</div>
        <div class="num text-xl font-semibold text-ink mt-1">
          ¥{{ Number(todayBudget.est_cost_cny ?? 0).toFixed(4) }}
        </div>
        <div class="text-[11px] text-ink-secondary mt-1">
          日上限 ¥{{ obs?.dailyBudgetCny ?? 5 }} · 请求 {{ todayBudget.requests ?? 0 }} 次
        </div>
      </SurfaceCard>
      <SurfaceCard class="p-4">
        <div class="text-xs text-ink-muted">本月费用 / 缓存省 Token</div>
        <div class="num text-xl font-semibold text-ink mt-1">
          ¥{{ Number(monthBudget.est_cost_cny ?? 0).toFixed(4) }}
        </div>
        <div class="text-[11px] text-ink-secondary mt-1">
          月上限 ¥{{ obs?.monthlyBudgetCny ?? 80 }} · 省 {{ monthBudget.cached_input_tokens ?? 0 }} tok
        </div>
      </SurfaceCard>
      <SurfaceCard class="p-4">
        <div class="text-xs text-ink-muted">主动告警 / 待审提案</div>
        <div class="num text-xl font-semibold text-ink mt-1">
          {{ status?.unreadAlertCount ?? 0 }} 未读 · {{ status?.pendingProposalCount ?? 0 }} 提案
        </div>
        <div class="text-[11px] text-ink-secondary mt-1">
          模型：{{ status?.configured ? status.chatModel : '仅离线 MCP 模式' }}
        </div>
      </SurfaceCard>
    </div>

    <!-- 视图切换 Tab -->
    <WorkspaceSectionTabs
      :tabs="tabs"
      :model-value="activeTab"
      aria-label="智能体观测功能分区"
      @update:model-value="setActiveTab(parseAgentTab($event))"
    />

    <!-- TAB 1: 缓存与预算观测 -->
    <template v-if="activeTab === 'cache'">
      <SurfaceCard class="p-4 space-y-3">
        <div class="flex items-center justify-between">
          <div class="flex items-center gap-2 text-sm font-semibold text-ink">
            <Database class="h-4 w-4 text-pine" />
            <span>近 7 天分层缓存命中统计</span>
          </div>
          <span class="text-xs text-ink-muted">cache.db 为可重建缓存，绝不进备份</span>
        </div>
        <div class="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-5 gap-3">
          <div
            v-for="layer in obs?.cacheLayers ?? []"
            :key="layer.layer"
            class="rounded-xl border border-border bg-canvas/50 p-3 space-y-1.5"
          >
            <div class="text-xs font-medium text-ink">{{ LAYER_LABELS[layer.layer] ?? layer.layer }}</div>
            <div class="num text-lg font-semibold text-pine">{{ pct(layer.hitRate) }}</div>
            <div class="text-[11px] text-ink-muted num">
              命中 {{ layer.hits }} · 软命中 {{ layer.staleHits }} · 未中 {{ layer.misses }}
            </div>
            <div class="text-[11px] text-ink-secondary num">
              估算省 {{ layer.savedTokensEst.toLocaleString() }} tok
            </div>
          </div>
        </div>
      </SurfaceCard>

      <div class="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <SurfaceCard class="p-4 space-y-3">
          <div class="flex items-center gap-2 text-sm font-semibold text-ink">
            <Activity class="h-4 w-4 text-pine" />
            <span>L0 域版本向量（EpochVector）</span>
          </div>
          <div class="overflow-x-auto">
            <table class="w-full text-xs">
              <thead>
                <tr class="border-b border-border text-left text-ink-muted">
                  <th class="py-2 pr-3 font-medium">域 Key</th>
                  <th class="py-2 pr-3 font-medium">版本</th>
                  <th class="py-2 pr-3 font-medium">指纹</th>
                  <th class="py-2 font-medium">更新时间</th>
                </tr>
              </thead>
              <tbody class="divide-y divide-border/60">
                <tr v-for="ep in obs?.epochs ?? []" :key="ep.epochKey">
                  <td class="py-2 pr-3 font-mono text-ink">{{ ep.epochKey }}</td>
                  <td class="py-2 pr-3 num font-semibold text-pine">v{{ ep.version }}</td>
                  <td class="py-2 pr-3 font-mono text-[11px] text-ink-muted truncate max-w-[140px]">
                    {{ ep.fingerprint || '—' }}
                  </td>
                  <td class="py-2 num text-[11px] text-ink-muted">{{ ep.updatedAt }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </SurfaceCard>

        <SurfaceCard class="p-4 space-y-3">
          <div class="flex items-center gap-2 text-sm font-semibold text-ink">
            <ShieldAlert class="h-4 w-4 text-pine" />
            <span>最近工具调用与出网脱敏审计</span>
          </div>
          <div v-if="(obs?.recentAudit?.length ?? 0) === 0" class="py-8 text-center text-xs text-ink-muted">
            暂无工具调用审计记录
          </div>
          <div v-else class="overflow-x-auto max-h-[320px] overflow-y-auto">
            <table class="w-full text-xs">
              <thead>
                <tr class="border-b border-border text-left text-ink-muted">
                  <th class="py-2 pr-2 font-medium">工具</th>
                  <th class="py-2 pr-2 font-medium">级别</th>
                  <th class="py-2 pr-2 font-medium">缓存</th>
                  <th class="py-2 pr-2 font-medium">脱敏</th>
                  <th class="py-2 font-medium">耗时</th>
                </tr>
              </thead>
              <tbody class="divide-y divide-border/60">
                <tr v-for="a in obs?.recentAudit ?? []" :key="a.id">
                  <td class="py-2 pr-2 font-mono text-[11px] text-ink">{{ a.toolName }}</td>
                  <td class="py-2 pr-2 text-[11px]">{{ a.tier }}/{{ a.privacyLevel }}</td>
                  <td class="py-2 pr-2 text-[11px] text-pine">{{ a.cacheOutcome }}</td>
                  <td class="py-2 pr-2 num text-[11px]" :class="a.dlpRedactions > 0 ? 'text-amber font-semibold' : 'text-ink-muted'">
                    {{ a.dlpRedactions }}
                  </td>
                  <td class="py-2 num text-[11px] text-ink-muted">{{ a.latencyMs }}ms</td>
                </tr>
              </tbody>
            </table>
          </div>
        </SurfaceCard>
      </div>
    </template>

    <!-- TAB 2: 主动巡检、订阅识别与每周简报 -->
    <template v-else-if="activeTab === 'proactive'">
      <div class="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <!-- 活跃告警清单 -->
        <SurfaceCard class="p-4 lg:col-span-2 space-y-3">
          <div class="flex items-center justify-between">
            <div class="flex items-center gap-2 text-sm font-semibold text-ink">
              <Bell class="h-4 w-4 text-pine" />
              <span>活跃巡检告警（按 fingerprint 自动去重）</span>
            </div>
            <button
              type="button"
              class="text-xs text-pine hover:underline cursor-pointer"
              :disabled="runProactiveMutation.isPending.value"
              @click="runProactiveMutation.mutate('weekly_digest')"
            >
              生成并推送本周简报
            </button>
          </div>
          <div v-if="(proactive?.alerts?.length ?? 0) === 0" class="py-8 text-center text-xs text-ink-muted">
            当前暂无未处理的巡检告警，财务与待办状态良好。
          </div>
          <div v-else class="space-y-2.5">
            <article
              v-for="al in proactive?.alerts ?? []"
              :key="al.id"
              class="rounded-xl border border-border bg-canvas/40 p-3 flex items-start justify-between gap-3"
            >
              <div class="space-y-1 min-w-0">
                <div class="flex items-center gap-1.5 flex-wrap">
                  <span
                    class="rounded-full px-2 py-0.5 text-[10px] font-medium"
                    :class="
                      al.severity === 'high'
                        ? 'bg-rust-soft text-rust'
                        : al.severity === 'medium'
                          ? 'bg-amber-soft text-amber'
                          : 'bg-pine-soft text-pine'
                    "
                  >
                    {{ al.severity.toUpperCase() }}
                  </span>
                  <span class="text-xs font-semibold text-ink">{{ al.title }}</span>
                </div>
                <p class="text-xs text-ink-secondary leading-relaxed">{{ al.summary }}</p>
                <div class="text-[11px] text-ink-muted num">{{ al.domain }} · {{ al.createdAt }}</div>
              </div>
              <div class="flex items-center gap-1.5 shrink-0">
                <button
                  type="button"
                  class="px-2 py-1 rounded-md border border-border bg-surface text-[11px] text-ink-secondary hover:text-pine cursor-pointer inline-flex items-center gap-1"
                  @click="alertPatchMutation.mutate({ id: al.id, status: 'resolved' })"
                >
                  <Check class="h-3 w-3" />
                  <span>已处理</span>
                </button>
                <button
                  type="button"
                  class="px-2 py-1 rounded-md border border-border bg-surface text-[11px] text-ink-muted hover:text-rust cursor-pointer"
                  @click="alertPatchMutation.mutate({ id: al.id, status: 'dismissed' })"
                >
                  忽略
                </button>
              </div>
            </article>
          </div>
        </SurfaceCard>

        <!-- 确定性本周简报预览 -->
        <SurfaceCard class="p-4 space-y-3">
          <div class="flex items-center gap-2 text-sm font-semibold text-ink">
            <CalendarClock class="h-4 w-4 text-pine" />
            <span>每周收支与决策复盘简报</span>
          </div>
          <div class="rounded-xl border border-border bg-canvas/50 p-3 space-y-1.5 text-xs text-ink leading-relaxed">
            <div v-for="(line, i) in digestLines" :key="i">{{ line }}</div>
          </div>

          <div class="pt-2 border-t border-border space-y-2.5">
            <div class="text-xs font-semibold text-ink">定时巡检与周报设置</div>
            <label class="flex items-center justify-between text-xs text-ink-secondary">
              <span>开启主动定时巡检</span>
              <input v-model="cfgEnabled" type="checkbox" class="accent-pine" />
            </label>
            <label class="flex items-center justify-between text-xs text-ink-secondary">
              <span>每日异常巡检时刻</span>
              <input v-model="cfgDailyTime" type="time" class="rounded border border-border bg-canvas px-2 py-1 text-xs num" />
            </label>
            <label class="flex items-center justify-between text-xs text-ink-secondary">
              <span>开启每周复盘简报</span>
              <input v-model="cfgWeeklyEnabled" type="checkbox" class="accent-pine" />
            </label>
            <div class="flex items-center justify-between gap-2 text-xs text-ink-secondary">
              <select v-model.number="cfgWeeklyDay" class="rounded border border-border bg-canvas px-2 py-1 text-xs">
                <option v-for="w in WEEKDAY_OPTIONS" :key="w.value" :value="w.value">{{ w.label }}</option>
              </select>
              <input v-model="cfgWeeklyTime" type="time" class="rounded border border-border bg-canvas px-2 py-1 text-xs num" />
            </div>
            <button
              type="button"
              class="w-full rounded-lg bg-pine text-surface py-1.5 text-xs font-medium hover:opacity-95 disabled:opacity-50 cursor-pointer"
              :disabled="saveCfgMutation.isPending.value"
              @click="saveCfgMutation.mutate()"
            >
              {{ saveCfgMutation.isPending.value ? '保存中…' : '保存调度设置' }}
            </button>
          </div>
        </SurfaceCard>
      </div>

      <!-- 周期性固定扣费 / 疑似重复订阅表 -->
      <SurfaceCard class="p-4 space-y-3">
        <div class="flex items-center gap-2 text-sm font-semibold text-ink">
          <Repeat class="h-4 w-4 text-pine" />
          <span>识别出的周期性固定扣费 / 订阅清单（近 120 天）</span>
        </div>
        <div v-if="(proactive?.subscriptions?.length ?? 0) === 0" class="py-6 text-center text-xs text-ink-muted">
          近 120 天未识别出跨月同金额周期扣费
        </div>
        <div v-else class="overflow-x-auto">
          <table class="w-full text-xs">
            <thead>
              <tr class="border-b border-border text-left text-ink-muted">
                <th class="py-2 pr-3 font-medium">商户 / 服务</th>
                <th class="py-2 pr-3 font-medium">类目</th>
                <th class="py-2 pr-3 font-medium">月均扣费</th>
                <th class="py-2 pr-3 font-medium">估算年化</th>
                <th class="py-2 pr-3 font-medium">扣款次数</th>
                <th class="py-2 font-medium">风险提示</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-border/60">
              <tr v-for="sub in proactive?.subscriptions ?? []" :key="String(sub.merchant_key)">
                <td class="py-2 pr-3 font-medium text-ink">{{ sub.label }}</td>
                <td class="py-2 pr-3 text-ink-secondary">{{ sub.category }}</td>
                <td class="py-2 pr-3 num text-ink">¥{{ sub.avg_monthly_yuan }}</td>
                <td class="py-2 pr-3 num font-semibold text-pine">¥{{ sub.est_annual_yuan }}</td>
                <td class="py-2 pr-3 num text-ink-muted">{{ sub.occurrences }} 次（最近 {{ sub.last_day }}）</td>
                <td class="py-2">
                  <span
                    v-if="sub.possible_duplicate"
                    class="rounded-full bg-rust-soft text-rust px-2 py-0.5 text-[10px] font-medium"
                  >
                    疑似跨平台重复扣费
                  </span>
                  <span v-else class="text-ink-muted">正常周期</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </SurfaceCard>
    </template>

    <!-- TAB 3: 轻量文档域与健康趋势 -->
    <AgentVaultPanel v-else-if="activeTab === 'vault'" @notify="handlePanelNotify" />

    <!-- TAB 4: 受控自进化与 L7 边缘节点 -->
    <AgentEvolutionPanel v-else @notify="handlePanelNotify" />
  </div>
</template>
