<script setup lang="ts">
import { computed, ref } from 'vue'
import { useMutation, useQuery } from '@tanstack/vue-query'
import { Activity, Database, RefreshCw, ShieldAlert, Trash2 } from 'lucide-vue-next'
import { fetchAgentObservability, fetchAgentStatus, purgeAgentCache } from '@/api'
import { QUERY_KEYS } from '@/api/queryKeys'
import PageHeader from '@/components/ui/PageHeader.vue'
import SurfaceCard from '@/components/ui/SurfaceCard.vue'
import { queryClient } from '@/queryClient'

const purgeNotice = ref<string | null>(null)

const { data: status } = useQuery({
  queryKey: QUERY_KEYS.agent.status,
  queryFn: ({ signal }) => fetchAgentStatus(signal),
})

const { data: obs, isFetching, refetch } = useQuery({
  queryKey: QUERY_KEYS.agent.observability,
  queryFn: ({ signal }) => fetchAgentObservability(7, signal),
})

const purgeMutation = useMutation({
  mutationFn: purgeAgentCache,
  onSuccess: async (res) => {
    const warmedCount = Object.keys(res.warmed || {}).length
    purgeNotice.value = `已清空缓存库并重新预热 ${warmedCount} 个 L2 领域快照`
    await queryClient.invalidateQueries({ queryKey: QUERY_KEYS.agent.observability })
  },
})

const LAYER_LABELS: Record<string, string> = {
  L1_PREFIX: 'L1 · Prompt 前缀缓存',
  L2_SNAP: 'L2 · 领域物化快照',
  L3_TOOL: 'L3 · 工具结果缓存',
  L3_SPILL: 'L3 · 大结果溢出缓存',
  L3_IDEMP: 'L3 · 写操作幂等重放',
}

const todayBudget = computed(() => {
  const b = obs.value?.budget as Record<string, Record<string, number>> | undefined
  return b?.today ?? { requests: 0, input_tokens: 0, cached_input_tokens: 0, output_tokens: 0, est_cost_cny: 0 }
})

const monthBudget = computed(() => {
  const b = obs.value?.budget as Record<string, Record<string, number>> | undefined
  return b?.month ?? { requests: 0, input_tokens: 0, cached_input_tokens: 0, output_tokens: 0, est_cost_cny: 0 }
})

function pct(v: number): string {
  return `${(v * 100).toFixed(1)}%`
}
</script>

<template>
  <div class="space-y-6">
    <PageHeader
      title="智能体观测与缓存中心"
      subtitle="实时查看 L0 域版本向量、L1–L3 缓存命中率、费用预算水位与工具调用脱敏审计"
    >
      <template #actions>
        <button
          type="button"
          class="inline-flex items-center gap-1.5 rounded-lg border border-border bg-surface px-3 py-1.5 text-xs font-medium text-ink-secondary hover:text-ink cursor-pointer"
          :disabled="isFetching"
          @click="refetch()"
        >
          <RefreshCw class="h-3.5 w-3.5" :class="isFetching ? 'animate-spin' : ''" />
          <span>刷新</span>
        </button>
        <button
          type="button"
          class="inline-flex items-center gap-1.5 rounded-lg bg-pine px-3 py-1.5 text-xs font-medium text-surface hover:opacity-95 disabled:opacity-50 cursor-pointer"
          :disabled="purgeMutation.isPending.value"
          @click="purgeMutation.mutate()"
        >
          <Trash2 class="h-3.5 w-3.5" />
          <span>{{ purgeMutation.isPending.value ? '重建中…' : '清空并预热缓存' }}</span>
        </button>
      </template>
    </PageHeader>

    <div
      v-if="purgeNotice"
      class="rounded-xl border border-pine/30 bg-pine-soft/60 px-4 py-2.5 text-xs text-pine flex items-center justify-between"
    >
      <span>{{ purgeNotice }}</span>
      <button type="button" class="underline cursor-pointer" @click="purgeNotice = null">知道了</button>
    </div>

    <!-- 顶栏核心 KPI -->
    <div class="grid grid-cols-2 lg:grid-cols-4 gap-3">
      <SurfaceCard class="p-4">
        <div class="text-xs text-ink-muted">注册工具 / MCP 状态</div>
        <div class="num text-xl font-semibold text-ink mt-1">{{ status?.toolCount ?? 18 }} 个工具</div>
        <div class="text-[11px] text-ink-secondary mt-1">
          HTTP MCP：{{ status?.mcpHttpEnabled ? '已开启' : '未开启（可用 stdio）' }}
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
        <div class="text-xs text-ink-muted">本月费用 / 月预算熔断</div>
        <div class="num text-xl font-semibold text-ink mt-1">
          ¥{{ Number(monthBudget.est_cost_cny ?? 0).toFixed(4) }}
        </div>
        <div class="text-[11px] text-ink-secondary mt-1">
          月上限 ¥{{ obs?.monthlyBudgetCny ?? 80 }} · 缓存省 {{ monthBudget.cached_input_tokens ?? 0 }} tok
        </div>
      </SurfaceCard>
      <SurfaceCard class="p-4">
        <div class="text-xs text-ink-muted">模型路由与待审提案</div>
        <div class="text-base font-semibold text-ink mt-1 truncate">
          {{ status?.configured ? status.chatModel : '仅离线 MCP 模式' }}
        </div>
        <div class="text-[11px] text-ink-secondary mt-1">
          本地 P0 槽位：{{ status?.localSlotConfigured ? '已接入' : '预留中' }} · 待审 {{ status?.pendingProposalCount ?? 0 }}
        </div>
      </SurfaceCard>
    </div>

    <!-- 缓存层级命中率 -->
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
      <!-- L0 域版本向量 -->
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

      <!-- 最近审计与 DLP 拦截 -->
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
  </div>
</template>
