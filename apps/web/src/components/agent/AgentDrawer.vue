<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import {
  Activity,
  Bot,
  Check,
  Database,
  Loader2,
  Plus,
  Send,
  ShieldCheck,
  Sparkles,
  Square,
  Wrench,
  X,
} from 'lucide-vue-next'
import {
  createAgentSession,
  decideAgentProposal,
  fetchAgentProposals,
  fetchAgentSessionMessages,
  fetchAgentSessions,
  fetchAgentStatus,
  getErrorMessage,
  streamAgentMessage,
} from '@/api'
import { QUERY_KEYS } from '@/api/queryKeys'
import { invalidateAgentDomains } from '@/components/agent/agentHelpers'
import DetailDrawer from '@/framework/components/DetailDrawer.vue'
import type { AgentSseEvent, AgentUiDomain } from '@/types'

const props = defineProps<{
  open: boolean
}>()

const emit = defineEmits<{
  (e: 'close'): void
}>()

const route = useRoute()
const router = useRouter()
const queryClient = useQueryClient()
const activeTab = ref<'chat' | 'proposals'>('chat')
const activeSessionId = ref<string | null>(null)
const inputText = ref('')
const streaming = ref(false)
const streamError = ref<string | null>(null)
const pendingText = ref('')
const activeTools = ref<
  Array<{
    callId: string
    toolName: string
    tier: string
    status: 'running' | 'done'
    cacheOutcome?: string
    spilled?: boolean
    latencyMs?: number
  }>
>([])
const scrollContainer = ref<HTMLElement | null>(null)
let streamAbortController: AbortController | null = null

const AGENT_UI_DOMAINS = new Set<AgentUiDomain>(['ledger', 'car', 'house', 'tasks'])
function isAgentUiDomain(domain: string | undefined): domain is AgentUiDomain {
  return Boolean(domain && AGENT_UI_DOMAINS.has(domain as AgentUiDomain))
}

const { data: statusData } = useQuery({
  queryKey: QUERY_KEYS.agent.status,
  queryFn: ({ signal }) => fetchAgentStatus(signal),
  enabled: computed(() => props.open),
})

const { data: sessionsData } = useQuery({
  queryKey: QUERY_KEYS.agent.sessions,
  queryFn: ({ signal }) => fetchAgentSessions(30, signal),
  enabled: computed(() => props.open),
})

watch(
  () => sessionsData.value?.items,
  (items) => {
    if (!activeSessionId.value && items && items.length > 0) {
      activeSessionId.value = items[0].id
    }
  },
  { immediate: true },
)

const { data: messagesData } = useQuery({
  queryKey: computed(() => QUERY_KEYS.agent.messages(activeSessionId.value)),
  queryFn: ({ signal }) => fetchAgentSessionMessages(activeSessionId.value!, signal),
  enabled: computed(() => props.open && Boolean(activeSessionId.value)),
})

const { data: proposalsData } = useQuery({
  queryKey: computed(() => QUERY_KEYS.agent.proposals('pending')),
  queryFn: ({ signal }) => fetchAgentProposals('pending', signal),
  enabled: computed(() => props.open),
})

const pendingProposals = computed(() => proposalsData.value?.items ?? [])
const sessions = computed(() => sessionsData.value?.items ?? [])
const messages = computed(() => messagesData.value?.items ?? [])

const createSessionMutation = useMutation({
  mutationFn: (title?: string) =>
    createAgentSession({ title: title || '新对话', pageContextKey: route.path }),
  onSuccess: async (sess) => {
    streamError.value = null
    activeSessionId.value = sess.id
    await queryClient.invalidateQueries({ queryKey: QUERY_KEYS.agent.sessions })
  },
  onError: (err) => {
    streamError.value = getErrorMessage(err, '创建会话失败')
  },
})

const decideMutation = useMutation({
  mutationFn: ({ id, decision }: { id: string; decision: 'approved' | 'rejected' }) =>
    decideAgentProposal(id, { decision, note: '' }),
  onSuccess: async (prop) => {
    streamError.value = null
    const tasks: Array<Promise<unknown>> = [
      queryClient.invalidateQueries({ queryKey: QUERY_KEYS.agent.proposals('pending') }),
      queryClient.invalidateQueries({ queryKey: QUERY_KEYS.agent.status }),
      queryClient.invalidateQueries({ queryKey: QUERY_KEYS.checks }),
      queryClient.invalidateQueries({ queryKey: QUERY_KEYS.agent.observability }),
    ]
    if (isAgentUiDomain(prop.domain)) {
      tasks.push(invalidateAgentDomains(queryClient, [prop.domain]))
    }
    await Promise.all(tasks)
  },
  onError: (err) => {
    streamError.value = getErrorMessage(err, '审批提案失败')
  },
})

const QUICK_PROMPTS = [
  '总结当前个人事实基线与待拍板事项',
  '对比近几个月收支与待确认交易队列',
  '先买主推车对买房落地月推迟几个月？',
]

function scrollToBottom() {
  void nextTick(() => {
    const el = scrollContainer.value
    if (el) el.scrollTop = el.scrollHeight
  })
}

function stopStreaming() {
  if (streamAbortController) {
    streamAbortController.abort()
    streamAbortController = null
  }
}

onBeforeUnmount(() => {
  stopStreaming()
})

async function handleSend(overrideText?: string) {
  const text = (overrideText ?? inputText.value).trim()
  if (!text || streaming.value) return
  streamError.value = null

  let sid = activeSessionId.value
  if (!sid) {
    try {
      const created = await createSessionMutation.mutateAsync(text.slice(0, 24))
      sid = created.id
    } catch {
      return
    }
  }

  inputText.value = ''
  streaming.value = true
  pendingText.value = ''
  activeTools.value = []
  scrollToBottom()

  const controller = new AbortController()
  streamAbortController = controller

  try {
    await streamAgentMessage(
      sid,
      { content: text, pageContextKey: route.path },
      (ev: AgentSseEvent) => {
        if (ev.type === 'tool_start') {
          activeTools.value = [
            ...activeTools.value,
            { callId: ev.callId, toolName: ev.toolName, tier: ev.tier, status: 'running' },
          ]
          scrollToBottom()
        } else if (ev.type === 'tool_end') {
          activeTools.value = activeTools.value.map((t) =>
            t.callId === ev.callId
              ? {
                  ...t,
                  status: 'done',
                  cacheOutcome: ev.cacheOutcome,
                  spilled: ev.spilled,
                  latencyMs: ev.latencyMs,
                }
              : t,
          )
        } else if (ev.type === 'text_delta') {
          pendingText.value += ev.delta
          scrollToBottom()
        } else if (ev.type === 'proposal_created') {
          void queryClient.invalidateQueries({ queryKey: QUERY_KEYS.agent.proposals('pending') })
          void queryClient.invalidateQueries({ queryKey: QUERY_KEYS.agent.status })
        } else if (ev.type === 'ui_invalidate') {
          void invalidateAgentDomains(queryClient, ev.domains)
        } else if (ev.type === 'error') {
          streamError.value = ev.message
        }
      },
      controller.signal,
    )
  } catch (err) {
    if (!controller.signal.aborted) {
      streamError.value = getErrorMessage(err, '发送消息失败')
    }
  } finally {
    if (streamAbortController === controller) {
      streamAbortController = null
    }
    streaming.value = false
    pendingText.value = ''
    activeTools.value = []
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: QUERY_KEYS.agent.messages(sid) }),
      queryClient.invalidateQueries({ queryKey: QUERY_KEYS.agent.sessions }),
      queryClient.invalidateQueries({ queryKey: QUERY_KEYS.agent.status }),
      queryClient.invalidateQueries({ queryKey: QUERY_KEYS.agent.observability }),
    ])
    scrollToBottom()
  }
}

function openObservability() {
  emit('close')
  void router.push('/agent/observability')
}

function formatTraceSummary(trace: Record<string, unknown> | undefined): string {
  if (!trace) return ''
  const tools = Array.isArray(trace.tools) ? trace.tools : []
  const hits = tools.filter(
    (t) =>
      typeof t === 'object' &&
      t !== null &&
      ['l2_hit', 'l3_hit', 'l3_stale', 'idemp_replay'].includes(String((t as Record<string, unknown>).cacheOutcome)),
  ).length
  const parts: string[] = []
  if (trace.model) parts.push(String(trace.model))
  if (tools.length > 0) parts.push(`工具 ${tools.length} 次（缓存命中 ${hits}）`)
  if (trace.prefixHash) parts.push(`L1:${String(trace.prefixHash).slice(0, 6)}`)
  return parts.join(' · ')
}
</script>

<template>
  <DetailDrawer
    :open="open"
    title="智能助手抽屉"
    max-width-class="max-w-[460px]"
    :scrollable="false"
    body-class="p-0"
    @close="emit('close')"
  >
    <template #header>
      <!-- 顶部栏 -->
      <header class="px-4 py-3 border-b border-border flex items-center justify-between gap-2 bg-canvas/60 shrink-0">
        <div class="flex items-center gap-2 min-w-0">
          <span class="h-8 w-8 rounded-lg bg-pine text-surface flex items-center justify-center shrink-0">
            <Bot class="h-4 w-4" :stroke-width="2" />
          </span>
          <div class="min-w-0">
            <div class="text-sm font-semibold text-ink flex items-center gap-1.5">
              <span>life-hub 助手</span>
              <span
                class="rounded-full px-1.5 py-0.5 text-[10px] font-medium"
                :class="statusData?.configured ? 'bg-pine-soft text-pine' : 'bg-amber-soft text-amber'"
              >
                {{ statusData?.configured ? statusData.chatModel : '未配密钥' }}
              </span>
            </div>
            <div class="text-[11px] text-ink-muted truncate">
              上下文：{{ route.path }} · 今日 ¥{{ (statusData?.todayCostCny ?? 0).toFixed(4) }} / ¥{{ statusData?.dailyBudgetCny ?? 5 }}
            </div>
          </div>
        </div>
        <div class="flex items-center gap-1 shrink-0">
          <button
            type="button"
            class="h-8 px-2 rounded-lg text-xs text-ink-secondary hover:bg-surface-hover hover:text-ink inline-flex items-center gap-1 cursor-pointer"
            title="查看缓存命中与预算观测"
            @click="openObservability"
          >
            <Activity class="h-3.5 w-3.5" />
            <span>观测</span>
          </button>
          <button
            type="button"
            class="h-8 w-8 rounded-lg flex items-center justify-center text-ink-secondary hover:bg-surface-hover cursor-pointer"
            aria-label="关闭助手抽屉"
            @click="emit('close')"
          >
            <X class="h-4 w-4" />
          </button>
        </div>
      </header>

      <!-- Tab 切换：对话 / 待审批提案 -->
      <div class="px-4 py-2 border-b border-border flex items-center justify-between gap-2 bg-surface shrink-0">
        <div class="inline-flex rounded-lg bg-canvas p-0.5 border border-border">
          <button
            type="button"
            class="px-3 py-1 rounded-md text-xs font-medium transition-colors cursor-pointer"
            :class="activeTab === 'chat' ? 'bg-surface text-pine shadow-xs' : 'text-ink-secondary hover:text-ink'"
            @click="activeTab = 'chat'"
          >
            对话
          </button>
          <button
            type="button"
            class="px-3 py-1 rounded-md text-xs font-medium transition-colors inline-flex items-center gap-1 cursor-pointer"
            :class="activeTab === 'proposals' ? 'bg-surface text-pine shadow-xs' : 'text-ink-secondary hover:text-ink'"
            @click="activeTab = 'proposals'"
          >
            <span>审批提案</span>
            <span
              v-if="pendingProposals.length > 0"
              class="num rounded-full bg-amber text-surface px-1.5 py-0.2 text-[10px]"
            >
              {{ pendingProposals.length }}
            </span>
          </button>
        </div>

        <div v-if="activeTab === 'chat'" class="flex items-center gap-1.5 min-w-0">
          <select
            v-model="activeSessionId"
            class="max-w-[165px] rounded-md border border-border bg-canvas px-2 py-1 text-xs text-ink truncate disabled:opacity-50"
            aria-label="切换历史会话"
            :disabled="streaming || createSessionMutation.isPending.value"
          >
            <option v-for="s in sessions" :key="s.id" :value="s.id">
              {{ s.title }}
            </option>
          </select>
          <button
            type="button"
            class="h-7 w-7 rounded-md border border-border bg-canvas flex items-center justify-center text-ink-secondary hover:text-pine hover:border-pine/40 disabled:opacity-45 cursor-pointer"
            title="新建对话"
            aria-label="新建对话"
            :disabled="streaming || createSessionMutation.isPending.value"
            @click="createSessionMutation.mutate(undefined)"
          >
            <Plus class="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      <!-- 统一错误提示条（对话与审批提案标签页均可见） -->
      <div
        v-if="streamError"
        class="px-4 py-2 border-b border-rust/25 bg-rust-soft text-xs text-rust flex items-start justify-between gap-2 shrink-0"
        role="alert"
      >
        <span class="min-w-0 break-words">{{ streamError }}</span>
        <button
          type="button"
          class="shrink-0 text-rust/80 hover:text-rust cursor-pointer"
          aria-label="关闭错误提示"
          @click="streamError = null"
        >
          <X class="h-3.5 w-3.5" />
        </button>
      </div>
    </template>

    <!-- Tab 1: 对话内容 -->
    <div
      v-if="activeTab === 'chat'"
      ref="scrollContainer"
      class="flex-1 min-h-0 overflow-y-auto px-4 py-4 space-y-3 bg-canvas/35"
    >
      <div v-if="messages.length === 0 && !streaming" class="space-y-3 py-4">
        <div class="rounded-xl border border-border bg-surface p-3.5 text-xs text-ink-secondary leading-relaxed">
          <div class="font-medium text-ink mb-1 flex items-center gap-1.5">
            <Sparkles class="h-3.5 w-3.5 text-pine" />
            <span>确定性内核 + 分层缓存已就绪</span>
          </div>
          <p>所有账本统计、买车月供、购房落地月均通过后端确定性工具实时计算，支持 L1/L2/L3 缓存加速与出网隐私脱敏。</p>
        </div>
        <div class="space-y-1.5">
          <div class="text-[11px] text-ink-muted px-1">快捷提问</div>
          <button
            v-for="q in QUICK_PROMPTS"
            :key="q"
            type="button"
            class="w-full text-left rounded-lg border border-border bg-surface hover:border-pine/40 hover:bg-pine-soft/30 px-3 py-2 text-xs text-ink transition-colors disabled:opacity-50 cursor-pointer"
            :disabled="streaming"
            @click="handleSend(q)"
          >
            {{ q }}
          </button>
        </div>
      </div>

      <div
        v-for="m in messages"
        :key="m.id"
        class="flex flex-col gap-1"
        :class="m.role === 'user' ? 'items-end' : 'items-start'"
      >
        <div
          class="max-w-[90%] rounded-xl px-3.5 py-2.5 text-xs leading-relaxed whitespace-pre-wrap break-words"
          :class="
            m.role === 'user'
              ? 'bg-pine text-surface'
              : 'bg-surface border border-border text-ink shadow-2xs'
          "
        >
          {{ m.content }}
        </div>
        <div
          v-if="m.role === 'assistant' && formatTraceSummary(m.trace)"
          class="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full bg-surface border border-border text-[10px] text-ink-muted num"
        >
          <Database class="h-2.5 w-2.5 text-pine" />
          <span>{{ formatTraceSummary(m.trace) }}</span>
        </div>
      </div>

      <!-- 正在执行的工具与流式文本 -->
      <div v-if="streaming" class="space-y-2">
        <div
          v-for="t in activeTools"
          :key="t.callId"
          class="inline-flex items-center gap-1.5 rounded-lg border border-border bg-surface px-2.5 py-1.5 text-[11px] text-ink-secondary mr-1.5"
        >
          <Loader2 v-if="t.status === 'running'" class="h-3 w-3 animate-spin text-pine" />
          <Wrench v-else class="h-3 w-3 text-pine" />
          <span class="font-mono text-[10.5px]">{{ t.toolName }}</span>
          <span class="rounded bg-canvas px-1 text-[10px]">{{ t.tier }}</span>
          <span v-if="t.cacheOutcome" class="text-[10px] text-pine">{{ t.cacheOutcome }}</span>
        </div>
        <div
          v-if="pendingText"
          class="max-w-[90%] rounded-xl px-3.5 py-2.5 text-xs leading-relaxed whitespace-pre-wrap break-words bg-surface border border-border text-ink"
        >
          {{ pendingText }}
        </div>
        <div v-else class="inline-flex items-center gap-1.5 text-xs text-ink-muted">
          <Loader2 class="h-3.5 w-3.5 animate-spin text-pine" />
          <span>思考与调用工具中…</span>
        </div>
      </div>
    </div>

    <!-- Tab 2: Tier 2 变更提案审批 -->
    <div v-else class="flex-1 min-h-0 overflow-y-auto p-4 space-y-3 bg-canvas/35">
      <div v-if="pendingProposals.length === 0" class="rounded-xl border border-border bg-surface p-6 text-center text-xs text-ink-muted">
        <ShieldCheck class="h-6 w-6 mx-auto mb-2 text-pine/70" />
        <div>当前没有待审批的 Tier 2 变更提案</div>
        <div class="mt-1 text-[11px]">所有对只读数据仓 YAML 的修改提议都会在此等待你的确认。</div>
      </div>

      <article
        v-for="prop in pendingProposals"
        :key="prop.id"
        class="rounded-xl border border-border bg-surface p-3.5 space-y-2.5"
      >
        <div class="flex items-start justify-between gap-2">
          <div>
            <div class="text-xs font-semibold text-ink">{{ prop.title }}</div>
            <div class="text-[11px] font-mono text-ink-muted mt-0.5">{{ prop.targetPath }}</div>
          </div>
          <span class="rounded-full bg-amber-soft text-amber px-2 py-0.5 text-[10px] font-medium">
            {{ prop.domain }}
          </span>
        </div>
        <p v-if="prop.rationale" class="text-xs text-ink-secondary">{{ prop.rationale }}</p>
        <pre class="rounded-lg bg-canvas border border-border p-2 text-[11px] font-mono text-ink overflow-x-auto">{{ JSON.stringify(prop.diff, null, 2) }}</pre>
        <div class="flex items-center justify-end gap-2 pt-1">
          <button
            type="button"
            class="px-2.5 py-1 rounded-md border border-border text-xs text-ink-secondary hover:bg-rust-soft hover:text-rust disabled:opacity-50 cursor-pointer"
            :disabled="decideMutation.isPending.value"
            @click="decideMutation.mutate({ id: prop.id, decision: 'rejected' })"
          >
            驳回
          </button>
          <button
            type="button"
            class="px-2.5 py-1 rounded-md bg-pine text-surface text-xs font-medium inline-flex items-center gap-1 hover:opacity-95 disabled:opacity-50 cursor-pointer"
            :disabled="decideMutation.isPending.value"
            @click="decideMutation.mutate({ id: prop.id, decision: 'approved' })"
          >
            <Check class="h-3 w-3" />
            <span>批准提案</span>
          </button>
        </div>
      </article>
    </div>

    <template #footer>
      <form
        v-if="activeTab === 'chat'"
        class="p-3 border-t border-border bg-surface flex items-end gap-2"
        @submit.prevent="handleSend()"
      >
        <textarea
          v-model="inputText"
          rows="2"
          placeholder="问账本、算车房联动、查待办，或提议修改事实…"
          class="flex-1 resize-none rounded-lg border border-border bg-canvas px-3 py-2 text-xs text-ink placeholder:text-ink-muted focus:outline-none focus:border-pine"
          :disabled="streaming"
          @keydown.enter.exact.prevent="handleSend()"
        />
        <button
          v-if="streaming"
          type="button"
          class="h-9 px-3 rounded-lg border border-rust/40 bg-rust-soft text-rust text-xs font-medium inline-flex items-center gap-1.5 hover:opacity-95 cursor-pointer shrink-0"
          @click="stopStreaming"
        >
          <Square class="h-3 w-3 fill-current" />
          <span>停止生成</span>
        </button>
        <button
          v-else
          type="submit"
          :disabled="!inputText.trim()"
          class="h-9 px-3 rounded-lg bg-pine text-surface text-xs font-medium inline-flex items-center gap-1.5 hover:opacity-95 disabled:opacity-45 cursor-pointer shrink-0"
        >
          <Send class="h-3.5 w-3.5" />
          <span>发送</span>
        </button>
      </form>
    </template>
  </DetailDrawer>
</template>
