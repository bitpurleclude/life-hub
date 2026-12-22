<script setup lang="ts">
import { computed, ref } from 'vue'
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { Check, Cpu, RotateCcw, ShieldCheck, Sparkles, Wand2 } from 'lucide-vue-next'
import {
  createAgentEvolutionTrace,
  decideAgentEvolutionProposal,
  distillAgentEvolution,
  fetchAgentEvolution,
  getErrorMessage,
  probeAgentEdgeNode,
  rollbackAgentSkill,
} from '@/api'
import { QUERY_KEYS } from '@/api/queryKeys'
import SurfaceCard from '@/components/ui/SurfaceCard.vue'
import type { NoticeTone } from '@/composables/useNotice'

const emit = defineEmits<{
  (e: 'notify', message: string, tone?: NoticeTone): void
}>()

const queryClient = useQueryClient()

const traceDomain = ref('ledger')
const traceKind = ref<'category_correction' | 'fact_correction' | 'style_preference' | 'tool_feedback'>('style_preference')
const traceCorrection = ref('')

const { data: evo } = useQuery({
  queryKey: QUERY_KEYS.agent.evolution,
  queryFn: ({ signal }) => fetchAgentEvolution(signal),
})

const pendingProposals = computed(() => (evo.value?.proposals ?? []).filter((p) => p.status === 'pending'))

const recordTraceMutation = useMutation({
  mutationFn: () =>
    createAgentEvolutionTrace({
      domain: traceDomain.value,
      kind: traceKind.value,
      originalOutput: '',
      userCorrection: traceCorrection.value.trim(),
    }),
  onSuccess: async () => {
    traceCorrection.value = ''
    emit('notify', '已记录人工纠错轨迹，可随时点击「立即蒸馏」生成进化提案')
    await queryClient.invalidateQueries({ queryKey: QUERY_KEYS.agent.evolution })
  },
  onError: (err) => emit('notify', getErrorMessage(err, '记录失败'), 'rust'),
})

const distillMutation = useMutation({
  mutationFn: distillAgentEvolution,
  onSuccess: async (res) => {
    emit('notify', res.createdCount > 0 ? `已蒸馏生成 ${res.createdCount} 条进化提案并完成 Eval 门禁校验` : '暂无新的未蒸馏纠错轨迹')
    await queryClient.invalidateQueries({ queryKey: QUERY_KEYS.agent.evolution })
  },
  onError: (err) => emit('notify', getErrorMessage(err, '蒸馏失败'), 'rust'),
})

const decideMutation = useMutation({
  mutationFn: ({ id, decision }: { id: string; decision: 'approved' | 'rejected' }) =>
    decideAgentEvolutionProposal(id, { decision, note: '' }),
  onSuccess: async (res) => {
    emit('notify', res.status === 'approved' ? `已批准并晋升 Skill：${res.skillKey}` : `已驳回提案：${res.title}`)
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: QUERY_KEYS.agent.evolution }),
      queryClient.invalidateQueries({ queryKey: QUERY_KEYS.agent.observability }),
      queryClient.invalidateQueries({ queryKey: QUERY_KEYS.agent.status }),
    ])
  },
  onError: (err) => emit('notify', getErrorMessage(err, '审批失败'), 'rust'),
})

const rollbackMutation = useMutation({
  mutationFn: (skillKey: string) => rollbackAgentSkill(skillKey, {}),
  onSuccess: async (res) => {
    emit('notify', `已将 ${res.skillKey} 回滚并激活至 v${res.version}`)
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: QUERY_KEYS.agent.evolution }),
      queryClient.invalidateQueries({ queryKey: QUERY_KEYS.agent.observability }),
    ])
  },
  onError: (err) => emit('notify', getErrorMessage(err, '无可回滚的历史版本'), 'rust'),
})

const probeMutation = useMutation({
  mutationFn: (nodeId: string) => probeAgentEdgeNode(nodeId),
  onSuccess: async (node) => {
    emit('notify', `节点 ${node.name} 状态：${node.status}${node.latencyMs != null ? `（${node.latencyMs}ms）` : ''}`)
    await queryClient.invalidateQueries({ queryKey: QUERY_KEYS.agent.evolution })
  },
  onError: (err) => emit('notify', getErrorMessage(err, '节点探测失败'), 'rust'),
})

function isEvalPassed(report: Record<string, unknown> | undefined): boolean {
  return Boolean(report && report.passed)
}
</script>

<template>
  <div class="space-y-4">
    <!-- 纠错录入与一键蒸馏 -->
    <SurfaceCard class="p-4 space-y-3">
      <div class="flex items-center justify-between gap-2 flex-wrap">
        <div class="flex items-center gap-2 text-sm font-semibold text-ink">
          <Wand2 class="h-4 w-4 text-pine" />
          <span>受控自进化：观察 → 蒸馏 → Eval 门禁 → 人工晋升</span>
        </div>
        <button
          type="button"
          class="inline-flex items-center gap-1.5 rounded-lg bg-pine px-3 py-1.5 text-xs font-medium text-surface hover:opacity-95 disabled:opacity-50 cursor-pointer"
          :disabled="distillMutation.isPending.value"
          @click="distillMutation.mutate()"
        >
          <Sparkles class="h-3.5 w-3.5" />
          <span>{{ distillMutation.isPending.value ? '蒸馏中…' : '立即蒸馏待处理轨迹' }}</span>
        </button>
      </div>
      <form
        class="grid grid-cols-1 sm:grid-cols-12 gap-2"
        @submit.prevent="traceCorrection.trim() && recordTraceMutation.mutate()"
      >
        <select v-model="traceDomain" class="sm:col-span-2 rounded-lg border border-border bg-canvas px-2.5 py-1.5 text-xs text-ink">
          <option value="ledger">收支</option>
          <option value="car">买车</option>
          <option value="house">房产</option>
          <option value="health">健康</option>
        </select>
        <select v-model="traceKind" class="sm:col-span-3 rounded-lg border border-border bg-canvas px-2.5 py-1.5 text-xs text-ink">
          <option value="style_preference">表达与输出偏好</option>
          <option value="category_correction">账本分类纠偏</option>
          <option value="fact_correction">口径与事实偏好</option>
          <option value="tool_feedback">工具调用反馈</option>
        </select>
        <input
          v-model="traceCorrection"
          type="text"
          placeholder="记录一条给助手的长期纠偏（例如：汇报月度支出时先列前三超支类目）…"
          class="sm:col-span-5 rounded-lg border border-border bg-canvas px-3 py-1.5 text-xs text-ink"
        />
        <button
          type="submit"
          :disabled="!traceCorrection.trim() || recordTraceMutation.isPending.value"
          class="sm:col-span-2 rounded-lg border border-pine/40 bg-pine-soft text-pine px-3 py-1.5 text-xs font-medium hover:bg-pine hover:text-surface disabled:opacity-45 cursor-pointer"
        >
          记录轨迹
        </button>
      </form>
    </SurfaceCard>

    <div class="grid grid-cols-1 lg:grid-cols-2 gap-4">
      <!-- 待审批进化提案 -->
      <SurfaceCard class="p-4 space-y-3">
        <div class="flex items-center gap-2 text-sm font-semibold text-ink">
          <ShieldCheck class="h-4 w-4 text-pine" />
          <span>待审批 Skill 进化提案（{{ pendingProposals.length }}）</span>
        </div>
        <div v-if="pendingProposals.length === 0" class="py-6 text-center text-xs text-ink-muted">
          当前没有待审批的进化提案。
        </div>
        <div v-else class="space-y-3">
          <article
            v-for="prop in pendingProposals"
            :key="prop.id"
            class="rounded-xl border border-border bg-canvas/40 p-3 space-y-2"
          >
            <div class="flex items-start justify-between gap-2">
              <div>
                <div class="text-xs font-semibold text-ink">{{ prop.title }}</div>
                <div class="text-[11px] font-mono text-ink-muted">{{ prop.skillKey }} · {{ prop.domain }}</div>
              </div>
              <span
                class="rounded-full px-2 py-0.5 text-[10px] font-medium"
                :class="isEvalPassed(prop.evalReport) ? 'bg-pine-soft text-pine' : 'bg-rust-soft text-rust'"
              >
                {{ isEvalPassed(prop.evalReport) ? 'Eval 门禁通过' : 'Eval 拦截' }}
              </span>
            </div>
            <pre class="rounded-lg bg-surface border border-border p-2 text-[11px] font-mono text-ink whitespace-pre-wrap max-h-[160px] overflow-y-auto">{{ prop.proposedMd }}</pre>
            <div class="flex items-center justify-end gap-2">
              <button
                type="button"
                class="px-2.5 py-1 rounded-md border border-border text-xs text-ink-secondary hover:text-rust cursor-pointer"
                @click="decideMutation.mutate({ id: prop.id, decision: 'rejected' })"
              >
                驳回
              </button>
              <button
                type="button"
                class="px-2.5 py-1 rounded-md bg-pine text-surface text-xs font-medium inline-flex items-center gap-1 hover:opacity-95 cursor-pointer"
                @click="decideMutation.mutate({ id: prop.id, decision: 'approved' })"
              >
                <Check class="h-3 w-3" />
                <span>批准晋升</span>
              </button>
            </div>
          </article>
        </div>
      </SurfaceCard>

      <!-- 已激活 Skill 目录 -->
      <SurfaceCard class="p-4 space-y-3">
        <div class="flex items-center gap-2 text-sm font-semibold text-ink">
          <Sparkles class="h-4 w-4 text-pine" />
          <span>已激活渐进式 Skill（注入 L1 目录）</span>
        </div>
        <div v-if="(evo?.skills?.length ?? 0) === 0" class="py-6 text-center text-xs text-ink-muted">
          尚未激活私有 Skill。
        </div>
        <div v-else class="space-y-2.5">
          <article
            v-for="sk in evo?.skills ?? []"
            :key="sk.id"
            class="rounded-xl border border-border bg-canvas/40 p-3 space-y-1.5"
          >
            <div class="flex items-start justify-between gap-2">
              <div>
                <div class="text-xs font-semibold text-ink">
                  {{ sk.title }}
                  <span class="num text-pine font-mono ml-1">v{{ sk.version }}</span>
                </div>
                <div class="text-[11px] font-mono text-ink-muted">{{ sk.skillKey }} · 触发：{{ sk.triggerHint }}</div>
              </div>
              <button
                v-if="sk.version > 1"
                type="button"
                class="inline-flex items-center gap-1 rounded-md border border-border bg-surface px-2 py-1 text-[11px] text-ink-secondary hover:text-amber cursor-pointer"
                @click="rollbackMutation.mutate(sk.skillKey)"
              >
                <RotateCcw class="h-3 w-3" />
                <span>回滚</span>
              </button>
            </div>
            <pre class="rounded-lg bg-surface border border-border p-2 text-[11px] text-ink-secondary whitespace-pre-wrap max-h-[120px] overflow-y-auto">{{ sk.contentMd }}</pre>
          </article>
        </div>
      </SurfaceCard>
    </div>

    <!-- L7 边缘与本地 P0 模型节点 -->
    <SurfaceCard class="p-4 space-y-3">
      <div class="flex items-center justify-between">
        <div class="flex items-center gap-2 text-sm font-semibold text-ink">
          <Cpu class="h-4 w-4 text-pine" />
          <span>L7 边缘节点与本地 P0 算力槽位</span>
        </div>
        <span class="text-xs text-ink-muted">
          Outbox 待重放 {{ (evo?.edgeOutbox ?? []).filter((o) => o.status === 'pending').length }} 条
        </span>
      </div>
      <div v-if="(evo?.edgeNodes?.length ?? 0) === 0" class="py-5 text-center text-xs text-ink-muted">
        当前未注册边缘节点；配置 <code class="font-mono">LIFEHUB_AGENT_LOCAL_BASE_URL</code> 后将自动接入 P0 本地隐私推理节点。
      </div>
      <div v-else class="grid grid-cols-1 md:grid-cols-2 gap-3">
        <div
          v-for="node in evo?.edgeNodes ?? []"
          :key="node.nodeId"
          class="rounded-xl border border-border bg-canvas/40 p-3 flex items-center justify-between gap-2"
        >
          <div class="min-w-0">
            <div class="text-xs font-semibold text-ink">{{ node.name }}</div>
            <div class="text-[11px] font-mono text-ink-muted truncate">{{ node.role }} · {{ node.baseUrl || '未配地址' }}</div>
            <div class="text-[11px] text-ink-secondary mt-0.5">
              状态：{{ node.status }}{{ node.latencyMs != null ? ` · ${node.latencyMs}ms` : '' }}
            </div>
          </div>
          <button
            type="button"
            class="rounded-md border border-border bg-surface px-2.5 py-1 text-xs text-ink-secondary hover:text-pine cursor-pointer shrink-0"
            :disabled="probeMutation.isPending.value"
            @click="probeMutation.mutate(node.nodeId)"
          >
            探测
          </button>
        </div>
      </div>
    </SurfaceCard>
  </div>
</template>
