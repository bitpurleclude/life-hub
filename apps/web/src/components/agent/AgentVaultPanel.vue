<script setup lang="ts">
import { computed, ref } from 'vue'
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { FileText, HeartPulse, Search, Trash2, Upload } from 'lucide-vue-next'
import {
  deleteAgentVaultDocument,
  fetchAgentVault,
  getErrorMessage,
  searchAgentVault,
  uploadAgentVaultDocument,
} from '@/api'
import { QUERY_KEYS } from '@/api/queryKeys'
import SurfaceCard from '@/components/ui/SurfaceCard.vue'
import type { NoticeTone } from '@/composables/useNotice'
import type { VaultSearchHitOut } from '@/types'

const emit = defineEmits<{
  (e: 'notify', message: string, tone?: NoticeTone): void
}>()

const queryClient = useQueryClient()

const selectedDomain = ref<string>('')
const uploadDomain = ref<string>('health')
const uploadDate = ref<string>('')
const uploadTags = ref<string>('')
const searchQuery = ref<string>('')
const searchHits = ref<VaultSearchHitOut[]>([])
const searching = ref(false)
const fileInput = ref<HTMLInputElement | null>(null)

const DOMAIN_LABELS: Record<string, string> = {
  health: '健康 / 体检',
  insurance: '保险 / 保单',
  subscription: '订阅 / 合同',
  general: '通用文档',
}

const { data: vault } = useQuery({
  queryKey: computed(() => QUERY_KEYS.agent.vault(selectedDomain.value || undefined)),
  queryFn: ({ signal }) => fetchAgentVault(selectedDomain.value || undefined, signal),
})

const uploadMutation = useMutation({
  mutationFn: (file: File) =>
    uploadAgentVaultDocument(file, {
      domain: uploadDomain.value,
      docDate: uploadDate.value || undefined,
      tags: uploadTags.value || undefined,
    }),
  onSuccess: async (doc) => {
    const casLabel = doc.casHit ? '命中 L4 CAS 零重复解析' : '首次解析并写入 L4 CAS'
    emit('notify', `已归档 ${doc.filename}（${casLabel}）`)
    if (fileInput.value) fileInput.value.value = ''
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: QUERY_KEYS.agent.vault() }),
      queryClient.invalidateQueries({ queryKey: QUERY_KEYS.agent.observability }),
      queryClient.invalidateQueries({ queryKey: QUERY_KEYS.agent.status }),
    ])
  },
  onError: (err) => {
    emit('notify', getErrorMessage(err, '上传文档失败'), 'rust')
  },
})

const deleteMutation = useMutation({
  mutationFn: (docId: string) => deleteAgentVaultDocument(docId),
  onSuccess: async (_res, docId) => {
    searchHits.value = searchHits.value.filter((hit) => hit.docId !== docId)
    emit('notify', '已删除文档及其全文索引')
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: QUERY_KEYS.agent.vault() }),
      queryClient.invalidateQueries({ queryKey: QUERY_KEYS.agent.status }),
    ])
    if (searchQuery.value.trim()) {
      await runSearch()
    }
  },
  onError: (err) => {
    emit('notify', getErrorMessage(err, '删除文档失败'), 'rust')
  },
})

function handleFileChange(ev: Event) {
  const target = ev.target as HTMLInputElement
  const f = target.files?.[0]
  if (!f) return
  uploadMutation.mutate(f)
}

async function runSearch() {
  const q = searchQuery.value.trim()
  if (!q) {
    searchHits.value = []
    return
  }
  searching.value = true
  try {
    const res = await searchAgentVault(q, selectedDomain.value || undefined)
    searchHits.value = res.hits
  } catch (err) {
    emit('notify', getErrorMessage(err, '检索失败'), 'rust')
  } finally {
    searching.value = false
  }
}

const indexedDocsCount = computed(() => {
  const stats = vault.value?.casStats as Record<string, unknown> | undefined
  return Number(stats?.indexed_docs ?? 0)
})

const healthMetrics = computed(() => {
  const ht = vault.value?.healthTrends as
    | {
        metrics?: Array<{
          key: string
          label: string
          unit: string
          latest_value: number
          latest_date: string
          latest_flag: string
          delta: number | null
          trend: string
        }>
      }
    | undefined
  return Array.isArray(ht?.metrics) ? ht.metrics : []
})
</script>

<template>
  <div class="space-y-4">
    <!-- 上传与检索栏 -->
    <div class="grid grid-cols-1 lg:grid-cols-2 gap-4">
      <SurfaceCard class="p-4 space-y-3">
        <div class="flex items-center justify-between">
          <div class="flex items-center gap-2 text-sm font-semibold text-ink">
            <Upload class="h-4 w-4 text-pine" />
            <span>上传原件至轻量文档库（L4 CAS 内容寻址）</span>
          </div>
          <span class="text-[11px] text-ink-muted">支持 PDF / MD / TXT / CSV / YAML</span>
        </div>
        <div class="grid grid-cols-2 sm:grid-cols-3 gap-2">
          <select v-model="uploadDomain" class="rounded-lg border border-border bg-canvas px-2.5 py-1.5 text-xs text-ink">
            <option v-for="d in vault?.domains ?? ['health', 'insurance', 'subscription', 'general']" :key="d" :value="d">
              {{ DOMAIN_LABELS[d] ?? d }}
            </option>
          </select>
          <input
            v-model="uploadDate"
            type="date"
            class="rounded-lg border border-border bg-canvas px-2.5 py-1.5 text-xs text-ink num"
            title="文档日期（可选，自动识别）"
          />
          <input
            v-model="uploadTags"
            type="text"
            placeholder="标签（逗号分隔）"
            class="col-span-2 sm:col-span-1 rounded-lg border border-border bg-canvas px-2.5 py-1.5 text-xs text-ink"
          />
        </div>
        <div class="flex items-center gap-2">
          <input
            ref="fileInput"
            type="file"
            accept=".pdf,.md,.txt,.csv,.json,.yaml,.yml"
            class="text-xs text-ink-secondary file:mr-2 file:rounded-lg file:border-0 file:bg-pine file:px-3 file:py-1.5 file:text-xs file:font-medium file:text-surface hover:file:opacity-95 cursor-pointer"
            :disabled="uploadMutation.isPending.value"
            @change="handleFileChange"
          />
          <span v-if="uploadMutation.isPending.value" class="text-xs text-pine">解析入库中…</span>
        </div>
      </SurfaceCard>

      <SurfaceCard class="p-4 space-y-3">
        <div class="flex items-center justify-between">
          <div class="flex items-center gap-2 text-sm font-semibold text-ink">
            <Search class="h-4 w-4 text-pine" />
            <span>全文混合检索（FTS5 + 关键词）</span>
          </div>
          <span class="text-[11px] text-ink-muted num">
            已索引 {{ indexedDocsCount }} 份
          </span>
        </div>
        <form class="flex items-center gap-2" @submit.prevent="runSearch">
          <input
            v-model="searchQuery"
            type="text"
            placeholder="搜体检指标（如 血糖 / LDL）、保单条款、免赔额…"
            class="flex-1 rounded-lg border border-border bg-canvas px-3 py-1.5 text-xs text-ink"
          />
          <button
            type="submit"
            :disabled="searching"
            class="rounded-lg bg-pine text-surface px-3 py-1.5 text-xs font-medium hover:opacity-95 cursor-pointer"
          >
            {{ searching ? '检索中…' : '检索' }}
          </button>
        </form>
        <div v-if="searchHits.length > 0" class="space-y-1.5 max-h-[150px] overflow-y-auto">
          <div
            v-for="hit in searchHits"
            :key="`${hit.docId}-${hit.snippet.slice(0, 12)}`"
            class="rounded-lg border border-border bg-canvas/50 px-2.5 py-2 text-xs"
          >
            <div class="font-medium text-ink flex items-center justify-between">
              <span>{{ hit.title }}</span>
              <span class="text-[10px] text-pine">{{ DOMAIN_LABELS[hit.domain] ?? hit.domain }}</span>
            </div>
            <div class="text-[11px] text-ink-secondary mt-0.5 line-clamp-2">{{ hit.snippet }}</div>
          </div>
        </div>
      </SurfaceCard>
    </div>

    <!-- 体检跨年指标趋势 -->
    <SurfaceCard v-if="healthMetrics.length > 0" class="p-4 space-y-3">
      <div class="flex items-center gap-2 text-sm font-semibold text-ink">
        <HeartPulse class="h-4 w-4 text-pine" />
        <span>体检报告跨年指标趋势（确定性结构化抽取）</span>
      </div>
      <div class="overflow-x-auto">
        <table class="w-full text-xs">
          <thead>
            <tr class="border-b border-border text-left text-ink-muted">
              <th class="py-2 pr-3 font-medium">指标</th>
              <th class="py-2 pr-3 font-medium">最新值</th>
              <th class="py-2 pr-3 font-medium">较上次变化</th>
              <th class="py-2 pr-3 font-medium">最近体检日</th>
              <th class="py-2 font-medium">状态</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-border/60">
            <tr v-for="m in healthMetrics" :key="m.key">
              <td class="py-2 pr-3 font-medium text-ink">{{ m.label }}</td>
              <td class="py-2 pr-3 num font-semibold text-ink">{{ m.latest_value }} {{ m.unit }}</td>
              <td class="py-2 pr-3 num text-ink-secondary">
                {{ m.delta === null ? '首次记录' : `${m.delta > 0 ? '+' : ''}${m.delta} ${m.unit}` }}
              </td>
              <td class="py-2 pr-3 num text-ink-muted">{{ m.latest_date }}</td>
              <td class="py-2">
                <span
                  class="rounded-full px-2 py-0.5 text-[10px] font-medium"
                  :class="
                    m.latest_flag === 'high'
                      ? 'bg-rust-soft text-rust'
                      : m.latest_flag === 'low'
                        ? 'bg-amber-soft text-amber'
                        : 'bg-pine-soft text-pine'
                  "
                >
                  {{ m.latest_flag === 'high' ? '偏高' : m.latest_flag === 'low' ? '偏低' : '正常' }}
                </span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </SurfaceCard>

    <!-- 已归档原件清单 -->
    <SurfaceCard class="p-4 space-y-3">
      <div class="flex items-center justify-between gap-2 flex-wrap">
        <div class="flex items-center gap-2 text-sm font-semibold text-ink">
          <FileText class="h-4 w-4 text-pine" />
          <span>已归档文档原件（{{ vault?.documents?.length ?? 0 }} 份）</span>
        </div>
        <select v-model="selectedDomain" class="rounded-lg border border-border bg-canvas px-2.5 py-1 text-xs text-ink">
          <option value="">全部领域</option>
          <option v-for="d in vault?.domains ?? ['health', 'insurance', 'subscription', 'general']" :key="d" :value="d">
            {{ DOMAIN_LABELS[d] ?? d }}
          </option>
        </select>
      </div>

      <div v-if="(vault?.documents?.length ?? 0) === 0" class="py-8 text-center text-xs text-ink-muted">
        暂无归档文档，上方可上传历年体检报告或保单原件。
      </div>
      <div v-else class="space-y-2">
        <article
          v-for="doc in vault?.documents ?? []"
          :key="doc.id"
          class="rounded-xl border border-border bg-canvas/40 p-3 flex items-start justify-between gap-3"
        >
          <div class="space-y-1 min-w-0">
            <div class="flex items-center gap-1.5 flex-wrap">
              <span class="rounded-full bg-pine-soft text-pine px-2 py-0.5 text-[10px] font-medium">
                {{ DOMAIN_LABELS[doc.domain] ?? doc.domain }}
              </span>
              <span class="text-xs font-semibold text-ink truncate">{{ doc.filename }}</span>
              <span v-if="doc.casHit" class="rounded bg-canvas border border-border px-1.5 py-0.5 text-[10px] text-pine">
                CAS 复用
              </span>
            </div>
            <p class="text-xs text-ink-secondary line-clamp-2">{{ doc.summary }}</p>
            <div class="text-[11px] text-ink-muted num">
              日期 {{ doc.docDate || '—' }} · {{ (doc.sizeBytes / 1024).toFixed(1) }} KB · SHA {{ doc.sha256.slice(0, 10) }}
            </div>
          </div>
          <button
            type="button"
            class="h-7 w-7 rounded-md border border-border bg-surface flex items-center justify-center text-ink-muted hover:text-rust cursor-pointer shrink-0"
            title="删除文档"
            @click="deleteMutation.mutate(doc.id)"
          >
            <Trash2 class="h-3.5 w-3.5" />
          </button>
        </article>
      </div>
    </SurfaceCard>
  </div>
</template>
