<script setup lang="ts">
import { ref } from 'vue'
import { useMutation, useQuery } from '@tanstack/vue-query'
import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  FileSpreadsheet,
  Package,
  Play,
  RefreshCw,
  UploadCloud,
} from 'lucide-vue-next'
import {
  fetchLedgerImports,
  generateLedgerReport,
  getErrorMessage,
  runLedgerImport,
  runLedgerRecon,
  uploadLedgerFiles,
} from '@/api'
import { LEDGER_QUERY_KEYS, useLedgerMutations } from '@/composables/useLedgerMutations'
import PageFrame from '@/framework/components/PageFrame.vue'
import SurfaceCard from '@/components/ui/SurfaceCard.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'

const { invalidateLedger } = useLedgerMutations()
const fileInputRef = ref<HTMLInputElement | null>(null)
const notice = ref<{ tone: 'pine' | 'rust'; text: string } | null>(null)

const { data, isLoading, error, refetch } = useQuery({
  queryKey: LEDGER_QUERY_KEYS.imports,
  queryFn: fetchLedgerImports,
})

function setNotice(tone: 'pine' | 'rust', text: string) {
  notice.value = { tone, text }
}

const uploadMutation = useMutation({
  mutationFn: (files: File[]) => uploadLedgerFiles(files),
  onSuccess: (res) => {
    invalidateLedger()
    setNotice('pine', `已上传 ${res.stored.length} 份账单文件至待处理队列`)
  },
  onError: (err) => setNotice('rust', getErrorMessage(err)),
})

const importMutation = useMutation({
  mutationFn: runLedgerImport,
  onSuccess: (res) => {
    invalidateLedger()
    setNotice('pine', res.message || `导入完成：新增 ${res.rowsNew} 笔，跳过重复 ${res.rowsDup} 笔`)
  },
  onError: (err) => setNotice('rust', getErrorMessage(err)),
})

const reconMutation = useMutation({
  mutationFn: runLedgerRecon,
  onSuccess: (res) => {
    invalidateLedger()
    setNotice('pine', `重新勾稽完成（${res.ts}），共 ${res.findings.length} 条核查项`)
  },
  onError: (err) => setNotice('rust', getErrorMessage(err)),
})

const generateMutation = useMutation({
  mutationFn: (kind: 'excel' | 'review-pack') => generateLedgerReport(kind),
  onSuccess: (file) => {
    invalidateLedger()
    setNotice('pine', `已生成文件：${file.name}`)
  },
  onError: (err) => setNotice('rust', getErrorMessage(err)),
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
</script>

<template>
  <PageFrame
    eyebrow="Ledger · Import & Reconcile"
    title="账单导入与勾稽"
    subtitle="上传各平台账单、执行导入与跨渠道勾稽、生成统一报表与 AI 复核交付包"
    :loading="isLoading && !data"
    :error="error"
    :notice="notice"
    @retry="refetch()"
    @dismiss-notice="notice = null"
  >
    <template v-if="data">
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
            <div class="flex items-center justify-between gap-2 mb-3">
              <div>
                <h2 class="text-[15px] font-semibold text-ink">待处理文件队列</h2>
                <p class="text-xs text-ink-muted mt-0.5">共 {{ data.inbox.length }} 份文件等待导入</p>
              </div>
              <div class="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  class="inline-flex items-center gap-1.5 rounded-lg border border-pine/40 bg-pine-soft/45 px-3 py-2 text-xs font-medium text-pine hover:bg-pine-soft disabled:opacity-45 transition-colors cursor-pointer"
                  :disabled="importMutation.isPending.value"
                  @click="importMutation.mutate()"
                >
                  <RefreshCw class="h-3.5 w-3.5" :class="importMutation.isPending.value ? 'animate-spin' : ''" />
                  重读归档报表（免重启）
                </button>
                <button
                  type="button"
                  class="inline-flex items-center gap-1.5 rounded-lg bg-pine px-3.5 py-2 text-xs font-medium text-surface hover:bg-pine-hover disabled:opacity-45 transition-colors cursor-pointer"
                  :disabled="data.inbox.length === 0 || importMutation.isPending.value"
                  @click="importMutation.mutate()"
                >
                  <Play class="h-3.5 w-3.5" />
                  {{ importMutation.isPending.value ? '导入中…' : '开始导入' }}
                </button>
              </div>
            </div>

            <div v-if="data.inbox.length === 0" class="rounded-lg bg-canvas py-10 text-center text-xs text-ink-muted">
              待处理区已清空，可从左侧上传新账单。
            </div>

            <ul v-else class="divide-y divide-border">
              <li
                v-for="f in data.inbox"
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
                  v-if="data.lastRecon"
                  :tone="data.lastRecon.ok ? 'pine' : 'rust'"
                  dot
                >
                  {{ data.lastRecon.ok ? '核平通过' : '存在错误' }}
                </StatusBadge>
              </div>
              <p v-if="data.lastRecon" class="num text-xs text-ink-muted mt-0.5">
                上次运行 {{ data.lastRecon.ts }}
              </p>
            </div>
            <button
              type="button"
              class="inline-flex items-center gap-1.5 rounded-lg border border-border bg-canvas px-3 py-1.5 text-xs font-medium text-ink hover:border-border-strong cursor-pointer"
              :disabled="reconMutation.isPending.value"
              @click="reconMutation.mutate()"
            >
              <RefreshCw class="h-3.5 w-3.5" :class="reconMutation.isPending.value ? 'animate-spin' : ''" />
              重新勾稽
            </button>
          </div>

          <div v-if="!data.lastRecon || data.lastRecon.findings.length === 0" class="py-6 text-center text-xs text-ink-muted">
            暂无勾稽记录
          </div>

          <ul v-else class="space-y-2.5">
            <li
              v-for="(iss, idx) in data.lastRecon.findings"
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
                v-if="data.capabilities.excel_report"
                type="button"
                class="rounded-lg bg-ink px-2.5 py-1.5 text-xs font-medium text-surface hover:opacity-90 cursor-pointer disabled:opacity-50"
                :disabled="generateMutation.isPending.value"
                @click="generateMutation.mutate('excel')"
              >
                生成 Excel
              </button>
              <button
                v-if="data.capabilities.review_pack"
                type="button"
                class="rounded-lg border border-border bg-canvas px-2.5 py-1.5 text-xs font-medium text-ink hover:border-border-strong cursor-pointer disabled:opacity-50"
                :disabled="generateMutation.isPending.value"
                @click="generateMutation.mutate('review-pack')"
              >
                生成复核包
              </button>
            </div>
          </div>

          <div v-if="data.files.length === 0" class="py-6 text-center text-xs text-ink-muted">
            尚未生成报表文件
          </div>

          <ul v-else class="space-y-2.5">
            <li
              v-for="file in data.files"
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
          <p class="text-[11px] text-ink-muted mt-3">
            注：当前后端契约返回已生成文件清单，二进制下载接口将在真实账本并入后开放。
          </p>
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
              <tr v-for="h in data.history" :key="h.id" class="hover:bg-surface-hover">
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
  </PageFrame>
</template>
