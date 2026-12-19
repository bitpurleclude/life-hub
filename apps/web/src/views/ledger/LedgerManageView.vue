<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useMutation, useQuery } from '@tanstack/vue-query'
import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  FileSpreadsheet,
  Lock,
  Package,
  Play,
  Plus,
  Power,
  RefreshCw,
  SlidersHorizontal,
  Trash2,
  UploadCloud,
} from 'lucide-vue-next'
import {
  createLedgerRule,
  deleteLedgerRule,
  fetchLedgerCategories,
  fetchLedgerImports,
  fetchLedgerRules,
  fetchMeta,
  generateLedgerReport,
  getErrorMessage,
  runLedgerImport,
  runLedgerRecon,
  toggleLedgerRule,
  uploadLedgerFiles,
} from '@/api'
import { QUERY_KEYS } from '@/api/queryKeys'
import { LEDGER_QUERY_KEYS, useLedgerMutations } from '@/composables/useLedgerMutations'
import { useConfirm } from '@/composables/useConfirm'
import { useNotice } from '@/composables/useNotice'
import PageFrame from '@/framework/components/PageFrame.vue'
import SurfaceCard from '@/components/ui/SurfaceCard.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'

type ManageTab = 'import' | 'rules'

function resolveTab(raw: unknown): ManageTab {
  return raw === 'rules' ? 'rules' : 'import'
}

const route = useRoute()
const router = useRouter()
const { invalidateLedger } = useLedgerMutations()
const { notice, showNotice, dismissNotice } = useNotice()
const { confirm } = useConfirm()

const activeTab = ref<ManageTab>(resolveTab(route.query.tab))

watch(
  () => route.query.tab,
  (val) => {
    activeTab.value = resolveTab(val)
  },
)

function switchTab(next: ManageTab) {
  if (activeTab.value === next) return
  activeTab.value = next
  router.replace({ query: { ...route.query, tab: next } })
}

const { data: meta } = useQuery({
  queryKey: QUERY_KEYS.meta,
  queryFn: fetchMeta,
})

// ==================== 1. 账单导入与勾稽 ====================
const fileInputRef = ref<HTMLInputElement | null>(null)

const {
  data: importData,
  isLoading: importLoading,
  error: importError,
  refetch: refetchImports,
} = useQuery({
  queryKey: LEDGER_QUERY_KEYS.imports,
  queryFn: fetchLedgerImports,
  enabled: computed(() => activeTab.value === 'import'),
})

const isRealMode = computed(() => meta.value?.dataMode === 'real')
const inboxCount = computed(() => importData.value?.inbox.length ?? 0)
const canRunImport = computed(() => inboxCount.value > 0 || isRealMode.value)
const runImportLabel = computed(() => {
  if (importMutation.isPending.value) return '导入处理中…'
  if (inboxCount.value > 0) return `导入待处理队列（${inboxCount.value}）`
  if (isRealMode.value) return '重读归档报表（免重启）'
  return '开始导入'
})

const uploadMutation = useMutation({
  mutationFn: (files: File[]) => uploadLedgerFiles(files),
  onSuccess: (res) => {
    invalidateLedger()
    showNotice('pine', `已上传 ${res.stored.length} 份账单文件至待处理队列`)
  },
  onError: (err) => showNotice('rust', getErrorMessage(err)),
})

const importMutation = useMutation({
  mutationFn: runLedgerImport,
  onSuccess: (res) => {
    invalidateLedger()
    showNotice('pine', res.message || `导入完成：新增 ${res.rowsNew} 笔，跳过重复 ${res.rowsDup} 笔`)
  },
  onError: (err) => showNotice('rust', getErrorMessage(err)),
})

const reconMutation = useMutation({
  mutationFn: runLedgerRecon,
  onSuccess: (res) => {
    invalidateLedger()
    showNotice('pine', `重新勾稽完成（${res.ts}），共 ${res.findings.length} 条核查项`)
  },
  onError: (err) => showNotice('rust', getErrorMessage(err)),
})

const generateMutation = useMutation({
  mutationFn: (kind: 'excel' | 'review-pack') => generateLedgerReport(kind),
  onSuccess: (file) => {
    invalidateLedger()
    showNotice('pine', `已生成文件：${file.name}`)
  },
  onError: (err) => showNotice('rust', getErrorMessage(err)),
})

function onFileChange(event: Event) {
  const input = event.target as HTMLInputElement
  if (!input.files || input.files.length === 0) return
  uploadMutation.mutate(Array.from(input.files))
  input.value = ''
}

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / 1024 / 1024).toFixed(2)} MB`
}

// ==================== 2. 规则与类目 ====================
const showAddForm = ref(false)

const {
  data: rulesData,
  isLoading: rulesLoading,
  error: rulesError,
  refetch: refetchRules,
} = useQuery({
  queryKey: LEDGER_QUERY_KEYS.rules,
  queryFn: fetchLedgerRules,
  enabled: computed(() => activeTab.value === 'rules'),
})

const { data: catData, isLoading: catLoading } = useQuery({
  queryKey: LEDGER_QUERY_KEYS.categories,
  queryFn: fetchLedgerCategories,
  enabled: computed(() => activeTab.value === 'rules'),
})

const newRule = reactive({
  platform: 'any',
  scope: 'counterparty',
  pattern: '',
  category: '',
  note: '',
  priority: 80,
})

watch(
  catData,
  (val) => {
    if (val && val.items.length > 0 && !newRule.category) {
      newRule.category = val.items[0]!.name
    }
  },
  { immediate: true },
)

const createMutation = useMutation({
  mutationFn: createLedgerRule,
  onSuccess: () => {
    showNotice('pine', '已新增分类规则')
    invalidateLedger()
    newRule.pattern = ''
    newRule.note = ''
    showAddForm.value = false
  },
  onError: (err) => {
    showNotice('rust', getErrorMessage(err))
  },
})

const toggleMutation = useMutation({
  mutationFn: ({ id, enabled }: { id: number; enabled: boolean }) => toggleLedgerRule(id, enabled),
  onSuccess: () => {
    invalidateLedger()
  },
  onError: (err) => {
    showNotice('rust', getErrorMessage(err))
  },
})

const deleteMutation = useMutation({
  mutationFn: (id: number) => deleteLedgerRule(id),
  onSuccess: () => {
    showNotice('pine', '已删除分类规则')
    invalidateLedger()
  },
  onError: (err) => {
    showNotice('rust', getErrorMessage(err))
  },
})

function submitRule() {
  if (!newRule.pattern.trim() || !newRule.category) return
  createMutation.mutate({
    platform: newRule.platform,
    scope: newRule.scope,
    pattern: newRule.pattern.trim(),
    category: newRule.category,
    note: newRule.note.trim(),
    priority: newRule.priority,
  })
}

async function handleDeleteRule(id: number, pattern: string) {
  const ok = await confirm({
    title: '删除分类规则',
    message: `确定删除自定义分类规则「${pattern}」吗？`,
    confirmText: '确认删除',
    tone: 'rust',
  })
  if (!ok) return
  deleteMutation.mutate(id)
}

function kindLabel(kind: string): string {
  if (kind === 'income') return '收入'
  if (kind === 'transfer') return '划转还款'
  return '支出'
}

function kindTone(kind: string) {
  if (kind === 'income') return 'pine' as const
  if (kind === 'transfer') return 'indigo' as const
  return 'rust' as const
}

const activeLoading = computed(() =>
  activeTab.value === 'import'
    ? importLoading.value && !importData.value
    : (rulesLoading.value || catLoading.value) && (!rulesData.value || !catData.value),
)

const activeError = computed(() =>
  activeTab.value === 'import' ? importError.value : rulesError.value,
)

function retryActive() {
  if (activeTab.value === 'import') return refetchImports()
  return refetchRules()
}
</script>

<template>
  <PageFrame
    eyebrow="收支账本 · 导入与规则"
    title="导入与规则"
    subtitle="上传各平台账单、执行导入与跨渠道勾稽、生成报表，以及维护自动归类规则与统一收支类目"
    :loading="activeLoading"
    :error="activeError"
    :notice="notice"
    @retry="retryActive()"
    @dismiss-notice="dismissNotice"
  >
    <template v-if="activeTab === 'rules'" #actions>
      <button
        type="button"
        class="inline-flex items-center gap-1.5 rounded-lg bg-pine px-3.5 py-2 text-xs font-medium text-surface hover:bg-pine-hover cursor-pointer"
        @click="showAddForm = !showAddForm"
      >
        <Plus class="h-3.5 w-3.5" />
        {{ showAddForm ? '收起表单' : '新增规则' }}
      </button>
    </template>

    <!-- 二级功能切换栏 -->
    <div class="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border bg-surface p-1.5 shadow-[var(--shadow-card)]">
      <div class="flex items-center gap-1">
        <button
          type="button"
          class="inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-xs font-medium transition-colors cursor-pointer"
          :class="
            activeTab === 'import'
              ? 'bg-pine text-surface shadow-2xs'
              : 'text-ink-secondary hover:text-ink hover:bg-surface-muted/70'
          "
          @click="switchTab('import')"
        >
          <UploadCloud class="h-3.5 w-3.5" />
          <span>账单导入与勾稽</span>
        </button>
        <button
          type="button"
          class="inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-xs font-medium transition-colors cursor-pointer"
          :class="
            activeTab === 'rules'
              ? 'bg-pine text-surface shadow-2xs'
              : 'text-ink-secondary hover:text-ink hover:bg-surface-muted/70'
          "
          @click="switchTab('rules')"
        >
          <SlidersHorizontal class="h-3.5 w-3.5" />
          <span>规则与类目</span>
        </button>
      </div>
    </div>

    <!-- ==================== Tab 1: 账单导入与勾稽 ==================== -->
    <template v-if="activeTab === 'import' && importData">
      <div class="grid grid-cols-1 lg:grid-cols-12 gap-5">
        <SurfaceCard class="lg:col-span-5 flex flex-col justify-between gap-4">
          <div>
            <h2 class="text-[15px] font-semibold text-ink mb-1">上传账单文件</h2>
            <p class="text-xs text-ink-muted mb-4">
              支持支付宝 ZIP/CSV、微信 XLSX、银行 PDF、京东与美团账单（后端自动识别平台，单文件 ≤ 50MB）
            </p>

            <input
              ref="fileInputRef"
              type="file"
              multiple
              accept=".csv,.xlsx,.xls,.zip,.pdf"
              class="hidden"
              @change="onFileChange"
            />
            <button
              type="button"
              class="w-full rounded-xl border border-dashed border-border-strong bg-canvas/70 px-4 py-8 text-center hover:border-pine hover:bg-pine-soft/25 transition-colors cursor-pointer disabled:opacity-50"
              :disabled="uploadMutation.isPending.value"
              @click="fileInputRef?.click()"
            >
              <UploadCloud class="h-7 w-7 text-pine mx-auto mb-2" />
              <div class="text-sm font-medium text-ink">
                {{ uploadMutation.isPending.value ? '正在上传…' : '点击选择本地账单文件' }}
              </div>
              <div class="text-xs text-ink-muted mt-1">支持多选 .zip / .csv / .xlsx / .pdf</div>
            </button>
          </div>
        </SurfaceCard>

        <SurfaceCard class="lg:col-span-7 flex flex-col justify-between gap-4">
          <div>
            <div class="flex flex-wrap items-center justify-between gap-2 mb-3">
              <div>
                <h2 class="text-[15px] font-semibold text-ink">待处理文件队列</h2>
                <p class="text-xs text-ink-muted mt-0.5">
                  共 {{ importData.inbox.length }} 份文件等待导入
                  <span v-if="isRealMode && importData.inbox.length === 0"> · 可直接热重读最新归档报表</span>
                </p>
              </div>
              <button
                type="button"
                class="inline-flex items-center gap-1.5 rounded-lg bg-pine px-3.5 py-2 text-xs font-medium text-surface hover:bg-pine-hover disabled:opacity-45 transition-colors cursor-pointer"
                :disabled="!canRunImport || importMutation.isPending.value"
                @click="importMutation.mutate()"
              >
                <RefreshCw
                  v-if="inboxCount === 0 && isRealMode"
                  class="h-3.5 w-3.5"
                  :class="importMutation.isPending.value ? 'animate-spin' : ''"
                />
                <Play v-else class="h-3.5 w-3.5" />
                {{ runImportLabel }}
              </button>
            </div>

            <div v-if="importData.inbox.length === 0" class="rounded-lg bg-canvas py-10 text-center text-xs text-ink-muted">
              待处理区已清空，可从左侧上传新账单{{ isRealMode ? '，或点击右上角热重读归档报表' : '' }}。
            </div>

            <ul v-else class="divide-y divide-border">
              <li
                v-for="f in importData.inbox"
                :key="`${f.platform}-${f.name}`"
                class="py-3 first:pt-1 last:pb-1 flex items-center justify-between gap-3 text-xs"
              >
                <div class="min-w-0">
                  <div class="flex items-center gap-2">
                    <span class="font-medium text-ink truncate">{{ f.name }}</span>
                    <StatusBadge tone="slate">{{ f.platformLabel }}</StatusBadge>
                  </div>
                  <div class="num text-ink-muted mt-0.5">{{ formatSize(f.sizeBytes) }}</div>
                </div>
                <StatusBadge tone="pine">{{ f.status }}</StatusBadge>
              </li>
            </ul>
          </div>
        </SurfaceCard>
      </div>

      <div class="grid grid-cols-1 lg:grid-cols-12 gap-5">
        <SurfaceCard class="lg:col-span-7">
          <div class="flex flex-wrap items-center justify-between gap-2 mb-3.5">
            <div>
              <div class="flex items-center gap-2">
                <h2 class="text-[15px] font-semibold text-ink">跨平台勾稽报告</h2>
                <StatusBadge
                  v-if="importData.lastRecon"
                  :tone="importData.lastRecon.ok ? 'pine' : 'rust'"
                  dot
                >
                  {{ importData.lastRecon.ok ? '核平通过' : '存在错误' }}
                </StatusBadge>
              </div>
              <p v-if="importData.lastRecon" class="num text-xs text-ink-muted mt-0.5">
                上次运行 {{ importData.lastRecon.ts }}
              </p>
            </div>
            <button
              v-if="!isRealMode"
              type="button"
              class="inline-flex items-center gap-1.5 rounded-lg border border-border bg-canvas px-3 py-1.5 text-xs font-medium text-ink hover:border-border-strong cursor-pointer"
              :disabled="reconMutation.isPending.value"
              @click="reconMutation.mutate()"
            >
              <RefreshCw class="h-3.5 w-3.5" :class="reconMutation.isPending.value ? 'animate-spin' : ''" />
              重新勾稽
            </button>
          </div>

          <div v-if="!importData.lastRecon || importData.lastRecon.findings.length === 0" class="py-6 text-center text-xs text-ink-muted">
            暂无勾稽记录
          </div>

          <ul v-else class="space-y-2.5">
            <li
              v-for="(iss, idx) in importData.lastRecon.findings"
              :key="`${iss.code}-${idx}`"
              class="rounded-lg border border-border bg-canvas/60 p-3 flex items-start gap-2.5 text-xs"
            >
              <CheckCircle2 v-if="iss.level === 'ok'" class="h-4 w-4 text-pine shrink-0 mt-0.5" />
              <AlertCircle v-else-if="iss.level === 'error'" class="h-4 w-4 text-rust shrink-0 mt-0.5" />
              <AlertTriangle v-else class="h-4 w-4 text-amber shrink-0 mt-0.5" />
              <div class="min-w-0">
                <div class="flex items-center gap-2">
                  <span class="font-medium text-ink">{{ iss.message }}</span>
                  <code class="text-[10.5px] text-ink-muted">{{ iss.code }}</code>
                </div>
              </div>
            </li>
          </ul>
        </SurfaceCard>

        <SurfaceCard class="lg:col-span-5">
          <div class="flex flex-wrap items-center justify-between gap-2 mb-3.5">
            <div>
              <h2 class="text-[15px] font-semibold text-ink">报表与复核包</h2>
              <p class="text-xs text-ink-muted mt-0.5">按需生成 Excel 报表或 AI 复核交付包</p>
            </div>
            <div class="flex items-center gap-1.5">
              <button
                v-if="importData.capabilities.excel_report"
                type="button"
                class="rounded-lg bg-ink px-2.5 py-1.5 text-xs font-medium text-surface hover:opacity-90 cursor-pointer disabled:opacity-50"
                :disabled="generateMutation.isPending.value"
                @click="generateMutation.mutate('excel')"
              >
                生成 Excel
              </button>
              <button
                v-if="importData.capabilities.review_pack"
                type="button"
                class="rounded-lg border border-border bg-canvas px-2.5 py-1.5 text-xs font-medium text-ink hover:border-border-strong cursor-pointer disabled:opacity-50"
                :disabled="generateMutation.isPending.value"
                @click="generateMutation.mutate('review-pack')"
              >
                生成复核包
              </button>
            </div>
          </div>

          <div v-if="importData.files.length === 0" class="py-6 text-center text-xs text-ink-muted">
            尚未生成报表文件
          </div>

          <ul v-else class="space-y-2.5">
            <li
              v-for="file in importData.files"
              :key="file.name"
              class="rounded-lg border border-border bg-canvas/70 p-3 flex items-center justify-between gap-3"
            >
              <div class="flex items-center gap-2.5 min-w-0">
                <component
                  :is="file.kind === 'excel' ? FileSpreadsheet : Package"
                  class="h-4.5 w-4.5 text-pine shrink-0"
                />
                <div class="min-w-0">
                  <div class="text-xs font-medium text-ink truncate">{{ file.name }}</div>
                  <div class="num text-[11px] text-ink-muted">
                    {{ formatSize(file.sizeBytes) }} · {{ file.kind }}
                    <span v-if="file.demo"> · 演示占位</span>
                  </div>
                </div>
              </div>
              <StatusBadge tone="slate">已生成</StatusBadge>
            </li>
          </ul>
        </SurfaceCard>
      </div>

      <SurfaceCard :padded="false">
        <div class="p-4 sm:p-5 border-b border-border">
          <h2 class="text-[15px] font-semibold text-ink">导入历史记录</h2>
        </div>
        <div class="overflow-x-auto">
          <table class="w-full min-w-[660px] border-collapse text-left text-[13px]">
            <thead>
              <tr class="bg-surface-muted/80 text-xs font-medium text-ink-secondary border-b border-border">
                <th class="py-2.5 pl-4 pr-3">导入时间</th>
                <th class="py-2.5 px-3">平台</th>
                <th class="py-2.5 px-3">文件名</th>
                <th class="py-2.5 px-3 text-right">新增</th>
                <th class="py-2.5 px-3 text-right">跳过重复</th>
                <th class="py-2.5 pl-3 pr-4 text-right">状态</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-border">
              <tr v-for="h in importData.history" :key="h.id" class="hover:bg-surface-hover">
                <td class="py-2.5 pl-4 pr-3 num text-xs text-ink whitespace-nowrap">{{ h.ts }}</td>
                <td class="py-2.5 px-3"><StatusBadge tone="slate">{{ h.platformLabel }}</StatusBadge></td>
                <td class="py-2.5 px-3 text-xs text-ink-secondary">
                  <div>{{ h.name }}</div>
                  <div v-if="h.message" class="text-[11px] text-ink-muted">{{ h.message }}</div>
                </td>
                <td class="py-2.5 px-3 text-right num font-medium text-ink">{{ h.rowsNew }}</td>
                <td class="py-2.5 px-3 text-right num text-ink-secondary">{{ h.rowsDup }}</td>
                <td class="py-2.5 pl-3 pr-4 text-right">
                  <StatusBadge :tone="h.status === 'ok' ? 'pine' : 'rust'">{{ h.status }}</StatusBadge>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </SurfaceCard>
    </template>

    <!-- ==================== Tab 2: 规则与类目 ==================== -->
    <template v-else-if="activeTab === 'rules' && rulesData && catData">
      <SurfaceCard v-if="showAddForm">
        <h2 class="text-[15px] font-semibold text-ink mb-3.5">添加分类规则</h2>
        <form class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-3 text-xs" @submit.prevent="submitRule">
          <label class="space-y-1">
            <span class="text-ink-secondary">适用平台</span>
            <select
              v-model="newRule.platform"
              class="w-full rounded-lg border border-border bg-canvas px-2.5 py-2 text-xs text-ink focus:outline-none focus:border-pine"
            >
              <option value="any">任意平台</option>
              <option value="alipay">支付宝</option>
              <option value="wechat">微信支付</option>
              <option value="bank">银行卡</option>
              <option value="jd">京东</option>
              <option value="meituan">美团</option>
            </select>
          </label>

          <label class="space-y-1">
            <span class="text-ink-secondary">匹配字段</span>
            <select
              v-model="newRule.scope"
              class="w-full rounded-lg border border-border bg-canvas px-2.5 py-2 text-xs text-ink focus:outline-none focus:border-pine"
            >
              <option value="counterparty">对方</option>
              <option value="any">全部文本</option>
              <option value="item">商品</option>
              <option value="summary">摘要</option>
              <option value="pay">支付方式</option>
            </select>
          </label>

          <label class="space-y-1 lg:col-span-2">
            <span class="text-ink-secondary">匹配关键词（包含即命中）</span>
            <input
              v-model="newRule.pattern"
              type="text"
              required
              placeholder="如：示例书店"
              class="w-full rounded-lg border border-border bg-canvas px-2.5 py-2 text-xs text-ink focus:outline-none focus:border-pine"
            />
          </label>

          <label class="space-y-1 lg:col-span-2">
            <span class="text-ink-secondary">目标类目</span>
            <select
              v-model="newRule.category"
              class="w-full rounded-lg border border-border bg-canvas px-2.5 py-2 text-xs text-ink focus:outline-none focus:border-pine"
            >
              <option v-for="c in catData.items" :key="c.name" :value="c.name">
                {{ c.name }}（{{ kindLabel(c.kind) }}）
              </option>
            </select>
          </label>

          <label class="space-y-1">
            <span class="text-ink-secondary">优先级（小先匹配）</span>
            <input
              v-model.number="newRule.priority"
              type="number"
              min="0"
              max="1000"
              class="num w-full rounded-lg border border-border bg-canvas px-2.5 py-2 text-xs text-ink focus:outline-none focus:border-pine"
            />
          </label>

          <label class="space-y-1 lg:col-span-2">
            <span class="text-ink-secondary">备注（可选）</span>
            <input
              v-model="newRule.note"
              type="text"
              placeholder="说明用途"
              class="w-full rounded-lg border border-border bg-canvas px-2.5 py-2 text-xs text-ink focus:outline-none focus:border-pine"
            />
          </label>

          <div class="flex items-end gap-2 lg:col-span-3">
            <button
              type="submit"
              class="rounded-lg bg-pine px-4 py-2 text-xs font-medium text-surface hover:bg-pine-hover cursor-pointer disabled:opacity-50"
              :disabled="createMutation.isPending.value"
            >
              保存规则
            </button>
            <button
              type="button"
              class="rounded-lg border border-border bg-canvas px-3 py-2 text-xs text-ink-secondary hover:text-ink cursor-pointer"
              @click="showAddForm = false"
            >
              取消
            </button>
          </div>
        </form>
      </SurfaceCard>

      <SurfaceCard :padded="false">
        <div class="p-4 sm:p-5 border-b border-border flex items-center justify-between">
          <div>
            <h2 class="text-[15px] font-semibold text-ink">自动分类规则</h2>
            <p class="text-xs text-ink-muted mt-0.5">
              共 {{ rulesData.items.length }} 条规则 · 内置规则仅可停用，自定义规则可删除
            </p>
          </div>
        </div>
        <div class="overflow-x-auto">
          <table class="w-full min-w-[760px] border-collapse text-left text-[13px]">
            <thead>
              <tr class="bg-surface-muted/80 text-xs font-medium text-ink-secondary border-b border-border">
                <th class="py-2.5 pl-4 pr-3">优先级</th>
                <th class="py-2.5 px-3">平台 / 字段</th>
                <th class="py-2.5 px-3">关键词与备注</th>
                <th class="py-2.5 px-3">目标类目</th>
                <th class="py-2.5 px-3">状态</th>
                <th class="py-2.5 pl-3 pr-4 text-right">操作</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-border">
              <tr
                v-for="rule in rulesData.items"
                :key="rule.id"
                class="transition-colors"
                :class="rule.enabled ? 'hover:bg-surface-hover' : 'opacity-60 bg-surface-muted/35'"
              >
                <td class="py-2.5 pl-4 pr-3 num text-xs text-ink-muted">#{{ rule.priority }}</td>
                <td class="py-2.5 px-3 text-xs text-ink-secondary whitespace-nowrap">
                  <StatusBadge tone="slate">{{ rule.platformLabel }}</StatusBadge>
                  <span class="ml-1.5">{{ rule.scopeLabel }}</span>
                </td>
                <td class="py-2.5 px-3">
                  <code class="rounded bg-surface-muted px-1.5 py-0.5 text-xs text-ink">{{ rule.pattern }}</code>
                  <span v-if="rule.note" class="ml-2 text-xs text-ink-muted">{{ rule.note }}</span>
                </td>
                <td class="py-2.5 px-3">
                  <StatusBadge tone="indigo">{{ rule.category }}</StatusBadge>
                </td>
                <td class="py-2.5 px-3">
                  <div class="flex items-center gap-1.5">
                    <StatusBadge :tone="rule.enabled ? 'pine' : 'slate'" dot>
                      {{ rule.enabled ? '启用中' : '已停用' }}
                    </StatusBadge>
                    <StatusBadge v-if="rule.builtin" tone="slate">
                      <Lock class="h-2.5 w-2.5" />
                      内置
                    </StatusBadge>
                  </div>
                </td>
                <td class="py-2.5 pl-3 pr-4 text-right whitespace-nowrap">
                  <div class="inline-flex items-center gap-1.5">
                    <button
                      type="button"
                      class="inline-flex items-center gap-1 rounded-md border border-border bg-canvas px-2 py-1 text-xs text-ink-secondary hover:text-ink cursor-pointer"
                      @click="toggleMutation.mutate({ id: rule.id, enabled: !rule.enabled })"
                    >
                      <Power class="h-3 w-3" />
                      {{ rule.enabled ? '停用' : '启用' }}
                    </button>
                    <button
                      type="button"
                      :disabled="rule.builtin"
                      :title="rule.builtin ? '内置规则不能删除，只能停用' : '删除规则'"
                      class="inline-flex items-center gap-1 rounded-md border border-border bg-canvas px-2 py-1 text-xs text-rust hover:border-rust/40 hover:bg-rust-soft/40 cursor-pointer disabled:opacity-35 disabled:cursor-not-allowed"
                      @click="handleDeleteRule(rule.id, rule.pattern)"
                    >
                      <Trash2 class="h-3 w-3" />
                      删除
                    </button>
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </SurfaceCard>

      <SurfaceCard :padded="false">
        <div class="p-4 sm:p-5 border-b border-border">
          <h2 class="text-[15px] font-semibold text-ink">收支类目表</h2>
          <p class="text-xs text-ink-muted mt-0.5">全站统一核算类目与口径说明（共 {{ catData.items.length }} 类）</p>
        </div>
        <div class="overflow-x-auto">
          <table class="w-full min-w-[520px] border-collapse text-left text-[13px]">
            <thead>
              <tr class="bg-surface-muted/80 text-xs font-medium text-ink-secondary border-b border-border">
                <th class="py-2.5 pl-4 pr-3">排序</th>
                <th class="py-2.5 px-3">类目名称</th>
                <th class="py-2.5 px-3">收支方向</th>
                <th class="py-2.5 pl-3 pr-4">口径说明</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-border">
              <tr v-for="cat in catData.items" :key="cat.name" class="hover:bg-surface-hover">
                <td class="py-2.5 pl-4 pr-3 num text-xs text-ink-muted">{{ cat.displayOrder + 1 }}</td>
                <td class="py-2.5 px-3 font-medium text-ink">{{ cat.name }}</td>
                <td class="py-2.5 px-3">
                  <StatusBadge :tone="kindTone(cat.kind)">{{ kindLabel(cat.kind) }}</StatusBadge>
                </td>
                <td class="py-2.5 pl-3 pr-4 text-xs text-ink-secondary">{{ cat.note || '—' }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </SurfaceCard>
    </template>
  </PageFrame>
</template>
