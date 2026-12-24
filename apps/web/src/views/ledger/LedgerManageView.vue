<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useMutation, useQuery } from '@tanstack/vue-query'
import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  CreditCard,
  Eye,
  EyeOff,
  FileSpreadsheet,
  ImagePlus,
  KeyRound,
  Lock,
  Mail,
  Package,
  Plus,
  Power,
  RefreshCw,
  RotateCcw,
  ShieldCheck,
  SlidersHorizontal,
  Trash2,
  Unlock,
  UploadCloud,
  Wallet,
} from 'lucide-vue-next'
import {
  createLedgerAccount,
  createLedgerRule,
  createLedgerSecret,
  deleteLedgerRule,
  deleteLedgerSecret,
  fetchLedgerBills,
  fetchLedgerCategories,
  fetchLedgerRules,
  fetchLedgerSecrets,
  fetchMeta,
  generateLedgerReport,
  getErrorMessage,
  reparseLedgerBill,
  runLedgerImport,
  runLedgerRecon,
  syncLedgerBillsMail,
  toggleLedgerRule,
  unlockLedgerBill,
  uploadLedgerBills,
} from '@/api'
import { QUERY_KEYS } from '@/api/queryKeys'
import { LEDGER_QUERY_KEYS, useLedgerMutations } from '@/composables/useLedgerMutations'
import { useConfirm } from '@/composables/useConfirm'
import { useNotice } from '@/composables/useNotice'
import { useRouteQueryState } from '@/framework/composables/useRouteQueryState'
import PageFrame from '@/framework/components/PageFrame.vue'
import GroupedSelect from '@/framework/components/GroupedSelect.vue'
import { buildLedgerCategoryGroups } from '@/utils/ledgerCategoryGroups'
import SurfaceCard from '@/components/ui/SurfaceCard.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import { MODULE_PATHS } from '@/framework/modules'

type ManageTab = 'import' | 'accounts' | 'rules'

function resolveTab(raw: unknown): ManageTab {
  if (raw === 'rules') return 'rules'
  if (raw === 'accounts') return 'accounts'
  return 'import'
}

const router = useRouter()
const { invalidateLedger } = useLedgerMutations()
const { notice, showNotice, dismissNotice } = useNotice()
const { confirm } = useConfirm()

const { state: activeTab, setState: switchTab } = useRouteQueryState<ManageTab>('tab', {
  defaultValue: 'import',
  parse: resolveTab,
})

const { data: meta } = useQuery({
  queryKey: QUERY_KEYS.meta,
  queryFn: fetchMeta,
})

const isRealMode = computed(() => meta.value?.dataMode === 'real')

// ==================== 1. 全渠道账单中心 ====================
const fileInputRef = ref<HTMLInputElement | null>(null)
const screenshotInputRef = ref<HTMLInputElement | null>(null)
const isDragging = ref(false)
const channelFilter = ref<string>('all')

const stagedPassword = ref('')
const stagedShowPassword = ref(false)
const stagedSaveSecret = ref(false)
const stagedSecretLabel = ref('')
const stagedPasswordImages = ref<File[]>([])

const unlockInputs = reactive<Record<number, { password: string; show: boolean; save: boolean; label: string }>>({})
const activeUnlockDocId = ref<number | null>(null)
const unlockImgInputRef = ref<HTMLInputElement | null>(null)

function getUnlockDraft(docId: number) {
  if (!unlockInputs[docId]) {
    unlockInputs[docId] = { password: '', show: false, save: false, label: '' }
  }
  return unlockInputs[docId]
}

const {
  data: billsData,
  isLoading: billsLoading,
  error: billsError,
  refetch: refetchBills,
} = useQuery({
  queryKey: LEDGER_QUERY_KEYS.bills,
  queryFn: fetchLedgerBills,
  enabled: computed(() => activeTab.value === 'import' || activeTab.value === 'accounts'),
})

const filteredDocs = computed(() => {
  const docs = billsData.value?.documents ?? []
  if (channelFilter.value === 'all') return docs
  return docs.filter((d) => d.channel === channelFilter.value)
})

const uploadMutation = useMutation({
  mutationFn: uploadLedgerBills,
  onSuccess: (res) => {
    invalidateLedger()
    stagedPassword.value = ''
    stagedSaveSecret.value = false
    stagedSecretLabel.value = ''
    stagedPasswordImages.value = []
    const tone = res.failedCount > 0 ? 'amber' : res.needsPasswordCount > 0 ? 'amber' : 'pine'
    showNotice(tone, res.summary || '账单处理完成')
  },
  onError: (err) => showNotice('rust', getErrorMessage(err)),
})

const unlockMutation = useMutation({
  mutationFn: (payload: {
    docId: number
    password?: string
    passwordImage?: File | null
    saveToVault?: boolean
    secretLabel?: string
  }) =>
    unlockLedgerBill(payload.docId, {
      password: payload.password,
      passwordImage: payload.passwordImage,
      saveToVault: payload.saveToVault,
      secretLabel: payload.secretLabel,
    }),
  onSuccess: (res, vars) => {
    invalidateLedger()
    if (res.status === 'imported') {
      delete unlockInputs[vars.docId]
      showNotice('pine', res.message || '解锁并入账成功')
    } else if (res.status === 'needs_password') {
      showNotice('amber', res.message || '密码未匹配，请核对后重试')
    } else {
      showNotice('amber', res.message || `状态：${res.status}`)
    }
  },
  onError: (err) => showNotice('rust', getErrorMessage(err)),
})

const reparseMutation = useMutation({
  mutationFn: (docId: number) => reparseLedgerBill(docId),
  onSuccess: (res) => {
    invalidateLedger()
    showNotice(res.status === 'imported' ? 'pine' : 'amber', res.message || '重解析完成')
  },
  onError: (err) => showNotice('rust', getErrorMessage(err)),
})

const syncMailMutation = useMutation({
  mutationFn: syncLedgerBillsMail,
  onSuccess: (res) => {
    invalidateLedger()
    showNotice(res.statementsFailed > 0 ? 'amber' : 'pine', res.summary || '邮箱同步完成')
  },
  onError: (err) => showNotice('rust', getErrorMessage(err)),
})

const archiveReloadMutation = useMutation({
  mutationFn: runLedgerImport,
  onSuccess: (res) => {
    invalidateLedger()
    showNotice('pine', res.message || `归档报表重读完成：${res.rowsNew} 笔`)
  },
  onError: (err) => showNotice('rust', getErrorMessage(err)),
})

const reconMutation = useMutation({
  mutationFn: runLedgerRecon,
  onSuccess: (res) => {
    invalidateLedger()
    showNotice(res.ok ? 'pine' : 'amber', `全渠道勾稽完成（${res.ts}），共 ${res.findings.length} 条核查项`)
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

function submitSelectedFiles(files: File[]) {
  if (!files.length) return
  const passwords: Record<string, string> = {}
  if (stagedPassword.value.trim()) {
    passwords['*'] = stagedPassword.value.trim()
  }
  uploadMutation.mutate({
    files,
    passwords,
    passwordImages: stagedPasswordImages.value,
    saveSecret: stagedSaveSecret.value,
    secretLabel: stagedSecretLabel.value.trim() || undefined,
  })
}

function onFileChange(event: Event) {
  const input = event.target as HTMLInputElement
  if (!input.files || input.files.length === 0) return
  submitSelectedFiles(Array.from(input.files))
  input.value = ''
}

function onScreenshotPick(event: Event) {
  const input = event.target as HTMLInputElement
  if (!input.files || input.files.length === 0) return
  const imgs = Array.from(input.files)
  // 若队列已有待解锁账单且未选新账单，直接把密码截图送后端自动解锁队列
  if ((billsData.value?.pendingUnlockCount ?? 0) > 0 && stagedPasswordImages.value.length === 0) {
    uploadMutation.mutate({
      files: imgs,
      saveSecret: stagedSaveSecret.value,
      secretLabel: stagedSecretLabel.value.trim() || undefined,
    })
  } else {
    stagedPasswordImages.value = [...stagedPasswordImages.value, ...imgs]
    showNotice('pine', `已附带 ${stagedPasswordImages.value.length} 张密码截图，拖入或选择加密账单即可自动配对解锁`)
  }
  input.value = ''
}

function onDropFiles(event: DragEvent) {
  isDragging.value = false
  const dropped = Array.from(event.dataTransfer?.files ?? [])
  if (!dropped.length) return
  submitSelectedFiles(dropped)
}

function triggerUnlockImagePick(docId: number) {
  activeUnlockDocId.value = docId
  unlockImgInputRef.value?.click()
}

function onUnlockImageChange(event: Event) {
  const input = event.target as HTMLInputElement
  const img = input.files?.[0]
  const docId = activeUnlockDocId.value
  input.value = ''
  if (!img || docId === null) return
  const draft = getUnlockDraft(docId)
  unlockMutation.mutate({
    docId,
    passwordImage: img,
    saveToVault: draft.save,
    secretLabel: draft.label.trim() || undefined,
  })
}

function submitUnlockPassword(docId: number) {
  const draft = getUnlockDraft(docId)
  if (!draft.password.trim()) {
    showNotice('amber', '请先输入密码，或点击右侧上传/粘贴密码截图')
    return
  }
  unlockMutation.mutate({
    docId,
    password: draft.password.trim(),
    saveToVault: draft.save,
    secretLabel: draft.label.trim() || undefined,
  })
}

function handleGlobalPaste(event: ClipboardEvent) {
  if (activeTab.value !== 'import') return
  const items = Array.from(event.clipboardData?.items ?? [])
  const imgFiles: File[] = []
  for (const item of items) {
    if (item.type.startsWith('image/')) {
      const f = item.getAsFile()
      if (f) {
        const ext = item.type.split('/')[1] || 'png'
        imgFiles.push(new File([f], `paste_password_${Date.now()}.${ext}`, { type: item.type }))
      }
    }
  }
  if (!imgFiles.length) return
  event.preventDefault()

  // 如果聚焦在某个待解锁卡片里，或者队列里正好有待解锁账单，直接用截图解锁！
  const pending = billsData.value?.pendingUnlock ?? []
  if (activeUnlockDocId.value !== null && pending.some((d) => d.id === activeUnlockDocId.value)) {
    const docId = activeUnlockDocId.value
    const draft = getUnlockDraft(docId)
    unlockMutation.mutate({
      docId,
      passwordImage: imgFiles[0],
      saveToVault: draft.save,
      secretLabel: draft.label.trim() || undefined,
    })
    return
  }
  if (pending.length > 0) {
    uploadMutation.mutate({
      files: imgFiles,
      saveSecret: stagedSaveSecret.value,
      secretLabel: stagedSecretLabel.value.trim() || undefined,
    })
    return
  }
  stagedPasswordImages.value = [...stagedPasswordImages.value, ...imgFiles]
  showNotice('pine', `已粘贴 ${imgFiles.length} 张密码截图，拖入或选择加密账单即可自动识别配对解锁`)
}

onMounted(() => {
  window.addEventListener('paste', handleGlobalPaste)
})
onBeforeUnmount(() => {
  window.removeEventListener('paste', handleGlobalPaste)
})

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / 1024 / 1024).toFixed(2)} MB`
}

function docStatusLabel(status: string): string {
  const map: Record<string, string> = {
    imported: '已核平入账',
    needs_password: '待解锁',
    parse_failed: '解析异常',
    reconcile_mismatch: '金额未核平',
    superseded: '已被修订替代',
  }
  return map[status] || status
}

function docStatusTone(status: string) {
  if (status === 'imported') return 'pine' as const
  if (status === 'needs_password') return 'indigo' as const
  if (status === 'superseded') return 'slate' as const
  return 'rust' as const
}

function unlockMethodLabel(method: string): string {
  const map: Record<string, string> = {
    none: '无密',
    manual_input: '手填解锁',
    vlm_screenshot: '截图提密',
    vault_auto: '密码簿自动',
    envelope: '信封重解',
  }
  return map[method] || method
}

function openDocumentTxs(docId: number) {
  router.push({ path: MODULE_PATHS.ledgerTransactions, query: { documentId: String(docId) } })
}

// ==================== 2. 账户与加密密码簿 ====================
const showAddAccount = ref(false)
const showAddSecret = ref(false)

const {
  data: secretsData,
  isLoading: secretsLoading,
  error: secretsError,
  refetch: refetchSecrets,
} = useQuery({
  queryKey: LEDGER_QUERY_KEYS.secrets,
  queryFn: fetchLedgerSecrets,
  enabled: computed(() => activeTab.value === 'accounts'),
})

const newAccount = reactive({
  accountKey: '',
  institution: '',
  accountType: 'debit' as 'debit' | 'credit' | 'wallet' | 'credit_line',
  displayName: '',
  cardLast4: '',
})

const newSecret = reactive({
  scope: 'account' as 'account' | 'institution' | 'global',
  accountId: '' as string,
  institution: '',
  label: '',
  password: '',
  hint: '',
})

const createAccountMutation = useMutation({
  mutationFn: createLedgerAccount,
  onSuccess: () => {
    invalidateLedger()
    showNotice('pine', '已保存资金账户')
    newAccount.accountKey = ''
    newAccount.institution = ''
    newAccount.displayName = ''
    newAccount.cardLast4 = ''
    showAddAccount.value = false
  },
  onError: (err) => showNotice('rust', getErrorMessage(err)),
})

const createSecretMutation = useMutation({
  mutationFn: createLedgerSecret,
  onSuccess: () => {
    invalidateLedger()
    showNotice('pine', '已加密存入常用密码簿（仅服务端可用，前端不回显明文）')
    newSecret.label = ''
    newSecret.password = ''
    newSecret.hint = ''
    showAddSecret.value = false
  },
  onError: (err) => showNotice('rust', getErrorMessage(err)),
})

const deleteSecretMutation = useMutation({
  mutationFn: (id: number) => deleteLedgerSecret(id),
  onSuccess: () => {
    invalidateLedger()
    showNotice('pine', '已删除密码簿条目')
  },
  onError: (err) => showNotice('rust', getErrorMessage(err)),
})

function submitAccount() {
  if (!newAccount.displayName.trim()) return
  const key =
    newAccount.accountKey.trim() ||
    `${newAccount.accountType}:${(newAccount.institution || 'bank').trim().toLowerCase()}:${newAccount.cardLast4.trim() || Date.now().toString().slice(-4)}`
  createAccountMutation.mutate({
    accountKey: key,
    institution: newAccount.institution.trim(),
    accountType: newAccount.accountType,
    displayName: newAccount.displayName.trim(),
    cardLast4: newAccount.cardLast4.trim(),
    currency: 'CNY',
  })
}

function submitSecret() {
  if (!newSecret.label.trim() || !newSecret.password.trim()) return
  createSecretMutation.mutate({
    scope: newSecret.scope,
    accountId: newSecret.scope === 'account' && newSecret.accountId ? Number(newSecret.accountId) : null,
    institution: newSecret.institution.trim(),
    label: newSecret.label.trim(),
    password: newSecret.password.trim(),
    hint: newSecret.hint.trim(),
  })
}

async function handleDeleteSecret(id: number, label: string) {
  const ok = await confirm({
    title: '删除密码簿条目',
    message: `确定删除加密密码「${label}」吗？删除后该密码将不再用于自动试解加密账单。`,
    confirmText: '确认删除',
    tone: 'rust',
  })
  if (!ok) return
  deleteSecretMutation.mutate(id)
}

function accountTypeLabel(t: string): string {
  const map: Record<string, string> = { debit: '储蓄卡', credit: '信用卡', wallet: '支付钱包', credit_line: '信用额度' }
  return map[t] || t
}

// ==================== 3. 规则与类目 ====================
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
  onError: (err) => showNotice('rust', getErrorMessage(err)),
})

const toggleMutation = useMutation({
  mutationFn: ({ id, enabled }: { id: number; enabled: boolean }) => toggleLedgerRule(id, enabled),
  onSuccess: () => invalidateLedger(),
  onError: (err) => showNotice('rust', getErrorMessage(err)),
})

const deleteMutation = useMutation({
  mutationFn: (id: number) => deleteLedgerRule(id),
  onSuccess: () => {
    showNotice('pine', '已删除分类规则')
    invalidateLedger()
  },
  onError: (err) => showNotice('rust', getErrorMessage(err)),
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

const activeLoading = computed(() => {
  if (activeTab.value === 'import') return billsLoading.value && !billsData.value
  if (activeTab.value === 'accounts') return (billsLoading.value && !billsData.value) || (secretsLoading.value && !secretsData.value)
  return (rulesLoading.value || catLoading.value) && (!rulesData.value || !catData.value)
})

const activeError = computed(() => {
  if (activeTab.value === 'import') return billsError.value
  if (activeTab.value === 'accounts') return billsError.value || secretsError.value
  return rulesError.value
})

function retryActive() {
  if (activeTab.value === 'import') return refetchBills()
  if (activeTab.value === 'accounts') return Promise.all([refetchBills(), refetchSecrets()])
  return refetchRules()
}
</script>

<template>
  <PageFrame
    eyebrow="收支账本 · 全渠道账单中心"
    title="账单中心与规则"
    subtitle="统一合并银行储蓄卡、招行/工行信用卡、微信与支付宝账单：支持加密 PDF/ZIP 手填密码、常用密码簿自动解锁与截图提密"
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
      <div class="flex flex-wrap items-center gap-1">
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
          <span>账单导入与同步</span>
          <span
            v-if="billsData && billsData.pendingUnlockCount > 0"
            class="ml-1 rounded-full px-1.5 py-0.5 text-[10px] font-semibold"
            :class="activeTab === 'import' ? 'bg-surface/20 text-surface' : 'bg-indigo/15 text-indigo'"
          >
            {{ billsData.pendingUnlockCount }} 待解锁
          </span>
        </button>
        <button
          type="button"
          class="inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-xs font-medium transition-colors cursor-pointer"
          :class="
            activeTab === 'accounts'
              ? 'bg-pine text-surface shadow-2xs'
              : 'text-ink-secondary hover:text-ink hover:bg-surface-muted/70'
          "
          @click="switchTab('accounts')"
        >
          <KeyRound class="h-3.5 w-3.5" />
          <span>账户与密码簿</span>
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

    <!-- ==================== Tab 1: 全渠道账单导入与同步 ==================== -->
    <template v-if="activeTab === 'import' && billsData">
      <!-- 隐藏的解锁截图上传控件 -->
      <input
        ref="unlockImgInputRef"
        type="file"
        accept="image/*"
        class="hidden"
        @change="onUnlockImageChange"
      />

      <!-- 顶部双栏：全渠道混合上传 + 邮箱自动同步 -->
      <div class="grid grid-cols-1 lg:grid-cols-12 gap-5">
        <SurfaceCard class="lg:col-span-7 flex flex-col justify-between gap-4">
          <div>
            <div class="flex flex-wrap items-center justify-between gap-2 mb-1">
              <h2 class="text-[15px] font-semibold text-ink">全渠道统一上传</h2>
              <div class="flex items-center gap-1.5">
                <StatusBadge :tone="billsData.visionConfigured ? 'pine' : 'slate'">
                  {{ billsData.visionConfigured ? '视觉提密已就绪' : '手填 / 密码簿模式' }}
                </StatusBadge>
              </div>
            </div>
            <p class="text-xs text-ink-muted mb-3.5">
              支持微信加密 ZIP、支付宝加密 ZIP、银行储蓄卡/工行加密 PDF、招行/工行 EML/HTML 及历史归档报表；可直接把<strong>密码截图一起拖入</strong>或页面内按 <kbd class="rounded border border-border px-1 py-0.5 text-[10px]">Ctrl+V</kbd> 粘贴截图。
            </p>

            <input
              ref="fileInputRef"
              type="file"
              multiple
              accept=".pdf,.zip,.xlsx,.csv,.eml,.html,.htm,image/*"
              class="hidden"
              @change="onFileChange"
            />
            <input
              ref="screenshotInputRef"
              type="file"
              multiple
              accept="image/*"
              class="hidden"
              @change="onScreenshotPick"
            />

            <div
              class="w-full rounded-xl border border-dashed px-4 py-6 text-center transition-colors"
              :class="
                isDragging
                  ? 'border-pine bg-pine-soft/40'
                  : 'border-border-strong bg-canvas/70 hover:border-pine hover:bg-pine-soft/20'
              "
              @dragover.prevent="isDragging = true"
              @dragleave.prevent="isDragging = false"
              @drop.prevent="onDropFiles"
            >
              <UploadCloud class="h-7 w-7 text-pine mx-auto mb-2" />
              <div class="text-sm font-medium text-ink">
                {{ uploadMutation.isPending.value ? '正在解密与解析核平…' : '拖拽账单文件（可含密码截图）到此处' }}
              </div>
              <div class="text-xs text-ink-muted mt-1">
                支持 .pdf / .zip / .xlsx / .csv / .eml / .html 与 .png / .jpg 混传
              </div>
              <div class="mt-3.5 flex flex-wrap items-center justify-center gap-2">
                <button
                  type="button"
                  class="inline-flex items-center gap-1.5 rounded-lg bg-pine px-3.5 py-2 text-xs font-medium text-surface hover:bg-pine-hover cursor-pointer disabled:opacity-50"
                  :disabled="uploadMutation.isPending.value"
                  @click="fileInputRef?.click()"
                >
                  <UploadCloud class="h-3.5 w-3.5" />
                  选择账单文件
                </button>
                <button
                  type="button"
                  class="inline-flex items-center gap-1.5 rounded-lg border border-border bg-surface px-3 py-2 text-xs font-medium text-ink hover:border-pine cursor-pointer disabled:opacity-50"
                  :disabled="uploadMutation.isPending.value"
                  @click="screenshotInputRef?.click()"
                >
                  <ImagePlus class="h-3.5 w-3.5 text-pine" />
                  上传密码截图
                </button>
              </div>
            </div>

            <!-- 可选：随单附加密码与截图预览 -->
            <div class="mt-3 rounded-lg border border-border bg-canvas/60 p-3 space-y-2.5 text-xs">
              <div class="flex flex-wrap items-center gap-2">
                <div class="relative flex-1 min-w-[180px]">
                  <input
                    v-model="stagedPassword"
                    :type="stagedShowPassword ? 'text' : 'password'"
                    autocomplete="off"
                    placeholder="可选：预填打开/解压密码（不填也可先传，加密件自动进入待解锁队列）"
                    class="w-full rounded-lg border border-border bg-surface pl-2.5 pr-8 py-1.5 text-xs text-ink focus:outline-none focus:border-pine"
                  />
                  <button
                    type="button"
                    class="absolute right-2 top-1/2 -translate-y-1/2 text-ink-muted hover:text-ink cursor-pointer"
                    @click="stagedShowPassword = !stagedShowPassword"
                  >
                    <EyeOff v-if="stagedShowPassword" class="h-3.5 w-3.5" />
                    <Eye v-else class="h-3.5 w-3.5" />
                  </button>
                </div>
                <label class="inline-flex items-center gap-1.5 text-ink-secondary cursor-pointer select-none">
                  <input v-model="stagedSaveSecret" type="checkbox" class="rounded border-border text-pine" />
                  <span>记住为常用密码</span>
                </label>
              </div>
              <div v-if="stagedSaveSecret" class="flex items-center gap-2">
                <input
                  v-model="stagedSecretLabel"
                  type="text"
                  placeholder="密码标签（如：工行PDF固定查询密码）"
                  class="flex-1 rounded-lg border border-border bg-surface px-2.5 py-1.5 text-xs text-ink focus:outline-none focus:border-pine"
                />
              </div>
              <div v-if="stagedPasswordImages.length > 0" class="flex flex-wrap items-center gap-2 pt-1">
                <span class="text-ink-secondary">已附带密码截图：</span>
                <span
                  v-for="(img, idx) in stagedPasswordImages"
                  :key="`${img.name}-${idx}`"
                  class="inline-flex items-center gap-1 rounded-md bg-indigo/10 px-2 py-0.5 text-[11px] text-indigo"
                >
                  {{ img.name }}
                  <button
                    type="button"
                    class="hover:text-rust cursor-pointer"
                    @click="stagedPasswordImages.splice(idx, 1)"
                  >
                    ×
                  </button>
                </span>
              </div>
            </div>
          </div>
        </SurfaceCard>

        <SurfaceCard class="lg:col-span-5 flex flex-col justify-between gap-4">
          <div class="space-y-3">
            <div class="flex flex-wrap items-center justify-between gap-2">
              <div class="flex items-center gap-2">
                <Mail class="h-4.5 w-4.5 text-pine" />
                <h2 class="text-[15px] font-semibold text-ink">银行邮箱自动同步</h2>
              </div>
              <StatusBadge :tone="billsData.mailConfigured ? 'pine' : 'slate'" dot>
                {{ billsData.mailConfigured ? 'IMAP 已连接' : '未配置 IMAP' }}
              </StatusBadge>
            </div>
            <p class="text-xs text-ink-muted">
              自动拉取招行/工行电子账单邮件（含加密 PDF 附件自动尝试密码簿，缺密码自动进待解锁队列）。
              <span v-if="billsData.schedulerEnabled" class="num"> 定时巡检：{{ billsData.syncHours }}</span>
            </p>

            <div class="flex flex-wrap items-center gap-2">
              <button
                type="button"
                class="inline-flex items-center gap-1.5 rounded-lg bg-pine px-3.5 py-2 text-xs font-medium text-surface hover:bg-pine-hover disabled:opacity-45 cursor-pointer"
                :disabled="syncMailMutation.isPending.value"
                @click="syncMailMutation.mutate()"
              >
                <RefreshCw class="h-3.5 w-3.5" :class="syncMailMutation.isPending.value ? 'animate-spin' : ''" />
                {{ syncMailMutation.isPending.value ? '同步拉取中…' : '立即拉取邮箱账单' }}
              </button>
              <button
                v-if="isRealMode"
                type="button"
                class="inline-flex items-center gap-1.5 rounded-lg border border-border bg-canvas px-3 py-2 text-xs font-medium text-ink hover:border-border-strong disabled:opacity-45 cursor-pointer"
                :disabled="archiveReloadMutation.isPending.value"
                @click="archiveReloadMutation.mutate()"
              >
                <FileSpreadsheet class="h-3.5 w-3.5 text-pine" />
                重读历史归档报表
              </button>
            </div>

            <div v-if="billsData.recentRuns.length > 0" class="rounded-lg border border-border bg-canvas/60 p-3 space-y-2">
              <div class="text-[11px] font-medium text-ink-secondary">最近同步记录</div>
              <ul class="space-y-1.5 text-xs">
                <li
                  v-for="rn in billsData.recentRuns.slice(0, 3)"
                  :key="rn.id"
                  class="flex items-start justify-between gap-2"
                >
                  <div class="min-w-0">
                    <div class="text-ink truncate">{{ rn.summary || '同步完成' }}</div>
                    <div class="num text-[11px] text-ink-muted">{{ rn.startedAt }} · {{ rn.trigger }}</div>
                  </div>
                  <StatusBadge :tone="rn.status === 'ok' ? 'pine' : rn.status === 'partial' ? 'amber' : 'rust'">
                    {{ rn.status }}
                  </StatusBadge>
                </li>
              </ul>
            </div>
            <div v-else class="rounded-lg bg-canvas py-5 text-center text-xs text-ink-muted">
              暂无邮箱同步记录，可配置 LIFEHUB_MAIL_IMAP_* 或直接使用左侧上传。
            </div>
          </div>
        </SurfaceCard>
      </div>

      <!-- 高亮区：🔒 待解锁加密账单队列 -->
      <SurfaceCard v-if="billsData.pendingUnlock.length > 0" class="border-indigo/35 bg-indigo/5">
        <div class="flex flex-wrap items-center justify-between gap-2 mb-3.5">
          <div class="flex items-center gap-2">
            <Lock class="h-4.5 w-4.5 text-indigo" />
            <h2 class="text-[15px] font-semibold text-ink">待解锁加密账单（{{ billsData.pendingUnlock.length }} 份）</h2>
          </div>
          <span class="text-xs text-ink-muted">输入密码回车即可解锁，或点击图标上传 / 直接 Ctrl+V 粘贴密码截图自动识别</span>
        </div>

        <ul class="space-y-3">
          <li
            v-for="doc in billsData.pendingUnlock"
            :key="doc.id"
            class="rounded-xl border border-border bg-surface p-3.5 flex flex-col lg:flex-row lg:items-center justify-between gap-3"
            @click="activeUnlockDocId = doc.id"
          >
            <div class="min-w-0 space-y-1">
              <div class="flex flex-wrap items-center gap-2">
                <StatusBadge tone="indigo">{{ doc.channelLabel }}</StatusBadge>
                <span class="text-sm font-medium text-ink truncate">{{ doc.origFilename }}</span>
                <code class="text-[11px] text-ink-muted uppercase">{{ doc.fileFormat }}</code>
              </div>
              <p class="text-xs text-ink-muted">{{ doc.errorMessage || '该文件受密码保护，原件已留档等待解锁' }}</p>
            </div>

            <div class="flex flex-wrap items-center gap-2 shrink-0">
              <div class="relative w-44">
                <input
                  v-model="getUnlockDraft(doc.id).password"
                  :type="getUnlockDraft(doc.id).show ? 'text' : 'password'"
                  autocomplete="off"
                  placeholder="输入打开/解压密码"
                  class="w-full rounded-lg border border-border bg-canvas pl-2.5 pr-8 py-1.5 text-xs text-ink focus:outline-none focus:border-pine"
                  @focus="activeUnlockDocId = doc.id"
                  @keydown.enter.prevent="submitUnlockPassword(doc.id)"
                />
                <button
                  type="button"
                  class="absolute right-2 top-1/2 -translate-y-1/2 text-ink-muted hover:text-ink cursor-pointer"
                  @click="getUnlockDraft(doc.id).show = !getUnlockDraft(doc.id).show"
                >
                  <EyeOff v-if="getUnlockDraft(doc.id).show" class="h-3.5 w-3.5" />
                  <Eye v-else class="h-3.5 w-3.5" />
                </button>
              </div>

              <label class="inline-flex items-center gap-1 text-xs text-ink-secondary cursor-pointer select-none">
                <input v-model="getUnlockDraft(doc.id).save" type="checkbox" class="rounded border-border text-pine" />
                <span>记住</span>
              </label>

              <button
                type="button"
                class="inline-flex items-center gap-1 rounded-lg bg-pine px-3 py-1.5 text-xs font-medium text-surface hover:bg-pine-hover disabled:opacity-45 cursor-pointer"
                :disabled="unlockMutation.isPending.value"
                @click="submitUnlockPassword(doc.id)"
              >
                <Unlock class="h-3.5 w-3.5" />
                解锁入账
              </button>

              <button
                type="button"
                class="inline-flex items-center gap-1 rounded-lg border border-indigo/40 bg-canvas px-2.5 py-1.5 text-xs font-medium text-indigo hover:bg-indigo/10 disabled:opacity-45 cursor-pointer"
                :disabled="unlockMutation.isPending.value"
                title="上传密码截图由视觉大模型自动识别密码并解锁"
                @click="triggerUnlockImagePick(doc.id)"
              >
                <ImagePlus class="h-3.5 w-3.5" />
                截图提密
              </button>
            </div>
          </li>
        </ul>
      </SurfaceCard>

      <!-- 全渠道勾稽与归档报表 -->
      <div class="grid grid-cols-1 lg:grid-cols-12 gap-5">
        <SurfaceCard class="lg:col-span-8">
          <div class="flex flex-wrap items-center justify-between gap-2 mb-3.5">
            <div>
              <div class="flex items-center gap-2">
                <h2 class="text-[15px] font-semibold text-ink">全渠道勾稽与消重报告</h2>
                <StatusBadge
                  v-if="billsData.lastRecon"
                  :tone="billsData.lastRecon.ok ? 'pine' : 'rust'"
                  dot
                >
                  {{ billsData.lastRecon.ok ? '核平通过' : '存在异常' }}
                </StatusBadge>
              </div>
              <p v-if="billsData.lastRecon" class="num text-xs text-ink-muted mt-0.5">
                上次核对 {{ billsData.lastRecon.ts }} · 方案 A（详情优先 · 双向跨源消重）
              </p>
            </div>
            <button
              type="button"
              class="inline-flex items-center gap-1.5 rounded-lg border border-border bg-canvas px-3 py-1.5 text-xs font-medium text-ink hover:border-pine cursor-pointer disabled:opacity-50"
              :disabled="reconMutation.isPending.value"
              @click="reconMutation.mutate()"
            >
              <RefreshCw class="h-3.5 w-3.5" :class="reconMutation.isPending.value ? 'animate-spin' : ''" />
              重新全渠道勾稽
            </button>
          </div>

          <div v-if="!billsData.lastRecon || billsData.lastRecon.findings.length === 0" class="py-6 text-center text-xs text-ink-muted">
            暂无勾稽记录，点击右上角即可运行全渠道余额与消重核对。
          </div>

          <ul v-else class="space-y-2">
            <li
              v-for="(iss, idx) in billsData.lastRecon.findings"
              :key="`${iss.code}-${idx}`"
              class="rounded-lg border border-border bg-canvas/60 p-3 flex items-start gap-2.5 text-xs"
            >
              <CheckCircle2 v-if="iss.level === 'ok'" class="h-4 w-4 text-pine shrink-0 mt-0.5" />
              <AlertCircle v-else-if="iss.level === 'error'" class="h-4 w-4 text-rust shrink-0 mt-0.5" />
              <AlertTriangle v-else class="h-4 w-4 text-amber shrink-0 mt-0.5" />
              <div class="min-w-0">
                <span class="font-medium text-ink">{{ iss.message }}</span>
                <code class="ml-2 text-[10.5px] text-ink-muted">{{ iss.code }}</code>
              </div>
            </li>
          </ul>
        </SurfaceCard>

        <SurfaceCard class="lg:col-span-4">
          <div class="flex flex-wrap items-center justify-between gap-2 mb-3.5">
            <div>
              <h2 class="text-[15px] font-semibold text-ink">归档报表</h2>
              <p class="text-xs text-ink-muted mt-0.5">历史归档 Excel 与复核包</p>
            </div>
            <div class="flex items-center gap-1.5">
              <button
                v-if="billsData.capabilities?.excel_report"
                type="button"
                class="rounded-lg bg-ink px-2.5 py-1.5 text-xs font-medium text-surface hover:opacity-90 cursor-pointer disabled:opacity-50"
                :disabled="generateMutation.isPending.value"
                @click="generateMutation.mutate('excel')"
              >
                生成 Excel
              </button>
              <button
                v-if="billsData.capabilities?.review_pack"
                type="button"
                class="rounded-lg border border-border bg-canvas px-2.5 py-1.5 text-xs font-medium text-ink hover:border-border-strong cursor-pointer disabled:opacity-50"
                :disabled="generateMutation.isPending.value"
                @click="generateMutation.mutate('review-pack')"
              >
                复核包
              </button>
            </div>
          </div>
          <div v-if="(billsData.files ?? []).length === 0" class="py-6 text-center text-xs text-ink-muted">
            暂无归档文件
          </div>
          <ul v-else class="space-y-2">
            <li
              v-for="file in billsData.files ?? []"
              :key="file.name"
              class="rounded-lg border border-border bg-canvas/70 p-2.5 flex items-center justify-between gap-2"
            >
              <div class="flex items-center gap-2 min-w-0">
                <component :is="file.kind === 'excel' ? FileSpreadsheet : Package" class="h-4 w-4 text-pine shrink-0" />
                <div class="min-w-0">
                  <div class="text-xs font-medium text-ink truncate">{{ file.name }}</div>
                  <div class="num text-[11px] text-ink-muted">{{ formatSize(file.sizeBytes) }}</div>
                </div>
              </div>
              <StatusBadge tone="slate">归档</StatusBadge>
            </li>
          </ul>
        </SurfaceCard>
      </div>

      <!-- 统一全渠道账单台账 -->
      <SurfaceCard :padded="false">
        <div class="p-4 sm:p-5 border-b border-border flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 class="text-[15px] font-semibold text-ink">全渠道账单台账</h2>
            <p class="text-xs text-ink-muted mt-0.5">
              共 {{ filteredDocs.length }} 份原件留档 · 支持一键无损重解析，人工分类修订永久保留
            </p>
          </div>
          <div class="flex flex-wrap items-center gap-1.5 text-xs">
            <button
              v-for="opt in [
                { k: 'all', label: '全部' },
                { k: 'bank_debit', label: '储蓄卡' },
                { k: 'cmb_credit', label: '招行信用卡' },
                { k: 'icbc_credit', label: '工行信用卡' },
                { k: 'wechat', label: '微信支付' },
                { k: 'alipay', label: '支付宝' },
              ]"
              :key="opt.k"
              type="button"
              class="rounded-lg px-2.5 py-1 transition-colors cursor-pointer"
              :class="
                channelFilter === opt.k
                  ? 'bg-pine text-surface font-medium'
                  : 'bg-surface-muted/80 text-ink-secondary hover:text-ink'
              "
              @click="channelFilter = opt.k"
            >
              {{ opt.label }}
            </button>
          </div>
        </div>

        <div class="overflow-x-auto">
          <table class="w-full min-w-[820px] border-collapse text-left text-[13px]">
            <thead>
              <tr class="bg-surface-muted/80 text-xs font-medium text-ink-secondary border-b border-border">
                <th class="py-2.5 pl-4 pr-3">导入时间</th>
                <th class="py-2.5 px-3">渠道 / 解锁</th>
                <th class="py-2.5 px-3">账单文件与账期</th>
                <th class="py-2.5 px-3 text-right">新增 / 消重</th>
                <th class="py-2.5 px-3 text-right">核平差额</th>
                <th class="py-2.5 px-3">状态</th>
                <th class="py-2.5 pl-3 pr-4 text-right">操作</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-border">
              <tr v-if="filteredDocs.length === 0">
                <td colspan="7" class="py-8 text-center text-xs text-ink-muted">暂无账单记录，请从上方上传或同步邮箱账单。</td>
              </tr>
              <tr v-for="doc in filteredDocs" :key="doc.id" class="hover:bg-surface-hover">
                <td class="py-2.5 pl-4 pr-3 num text-xs text-ink-secondary whitespace-nowrap">
                  {{ doc.importedAt.replace('T', ' ').slice(0, 16) }}
                </td>
                <td class="py-2.5 px-3 whitespace-nowrap">
                  <div class="flex items-center gap-1.5">
                    <StatusBadge tone="slate">{{ doc.channelLabel }}</StatusBadge>
                    <StatusBadge v-if="doc.isEncrypted" tone="indigo">
                      {{ unlockMethodLabel(doc.unlockMethod) }}
                    </StatusBadge>
                  </div>
                </td>
                <td class="py-2.5 px-3 text-xs">
                  <div class="font-medium text-ink">{{ doc.origFilename || doc.emailSubject || `账单 #${doc.id}` }}</div>
                  <div class="num text-[11px] text-ink-muted">
                    {{ doc.billPeriod || `${doc.dateFrom || ''}~${doc.dateTo || ''}` }}
                    <span v-if="doc.accountKey"> · {{ doc.accountKey }}</span>
                  </div>
                  <div v-if="doc.errorMessage" class="text-[11px] text-rust mt-0.5">{{ doc.errorMessage }}</div>
                </td>
                <td class="py-2.5 px-3 text-right num text-xs whitespace-nowrap">
                  <span class="font-medium text-ink">+{{ doc.rowsNew }}</span>
                  <span v-if="doc.rowsCrossDeduped > 0" class="text-pine ml-1">(-{{ doc.rowsCrossDeduped }}消重)</span>
                  <span v-if="doc.rowsDup > 0" class="text-ink-muted ml-1">({{ doc.rowsDup }}同源)</span>
                </td>
                <td class="py-2.5 px-3 text-right num text-xs whitespace-nowrap">
                  <span v-if="doc.reconcileDiffYuan !== null && doc.reconcileDiffYuan !== undefined">
                    ¥{{ doc.reconcileDiffYuan.toFixed(2) }}
                  </span>
                  <span v-else class="text-ink-muted">—</span>
                </td>
                <td class="py-2.5 px-3 whitespace-nowrap">
                  <StatusBadge :tone="docStatusTone(doc.status)" dot>{{ docStatusLabel(doc.status) }}</StatusBadge>
                </td>
                <td class="py-2.5 pl-3 pr-4 text-right whitespace-nowrap">
                  <div class="inline-flex items-center gap-1.5">
                    <button
                      v-if="doc.status === 'imported' && doc.rowsNew > 0"
                      type="button"
                      class="rounded-md border border-border bg-canvas px-2 py-1 text-xs text-ink-secondary hover:text-ink cursor-pointer"
                      @click="openDocumentTxs(doc.id)"
                    >
                      明细
                    </button>
                    <button
                      v-if="doc.status !== 'needs_password'"
                      type="button"
                      class="inline-flex items-center gap-1 rounded-md border border-border bg-canvas px-2 py-1 text-xs text-ink-secondary hover:text-ink cursor-pointer disabled:opacity-45"
                      :disabled="reparseMutation.isPending.value"
                      @click="reparseMutation.mutate(doc.id)"
                    >
                      <RotateCcw class="h-3 w-3" />
                      重解析
                    </button>
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </SurfaceCard>
    </template>

    <!-- ==================== Tab 2: 账户与加密密码簿 ==================== -->
    <template v-else-if="activeTab === 'accounts' && billsData && secretsData">
      <!-- 资金账户卡片 -->
      <SurfaceCard>
        <div class="flex flex-wrap items-center justify-between gap-2 mb-4">
          <div>
            <h2 class="text-[15px] font-semibold text-ink">资金账户管理（多卡余额独立核平）</h2>
            <p class="text-xs text-ink-muted mt-0.5">
              导入账单时自动识别并绑定卡尾号，也可提前登记以便跨源消重与绑定常用查询密码
            </p>
          </div>
          <button
            type="button"
            class="inline-flex items-center gap-1.5 rounded-lg bg-pine px-3 py-1.5 text-xs font-medium text-surface hover:bg-pine-hover cursor-pointer"
            @click="showAddAccount = !showAddAccount"
          >
            <Plus class="h-3.5 w-3.5" />
            {{ showAddAccount ? '收起' : '新增账户' }}
          </button>
        </div>

        <form
          v-if="showAddAccount"
          class="mb-4 rounded-xl border border-border bg-canvas/70 p-3.5 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3 text-xs"
          @submit.prevent="submitAccount"
        >
          <label class="space-y-1">
            <span class="text-ink-secondary">账户类型</span>
            <select v-model="newAccount.accountType" class="w-full rounded-lg border border-border bg-surface px-2.5 py-2 text-xs">
              <option value="debit">储蓄卡</option>
              <option value="credit">信用卡</option>
              <option value="wallet">支付钱包</option>
            </select>
          </label>
          <label class="space-y-1">
            <span class="text-ink-secondary">发卡行 / 机构</span>
            <input v-model="newAccount.institution" type="text" placeholder="如：招商银行" class="w-full rounded-lg border border-border bg-surface px-2.5 py-2 text-xs" />
          </label>
          <label class="space-y-1">
            <span class="text-ink-secondary">显示名称</span>
            <input v-model="newAccount.displayName" type="text" required placeholder="如：招行工资卡" class="w-full rounded-lg border border-border bg-surface px-2.5 py-2 text-xs" />
          </label>
          <label class="space-y-1">
            <span class="text-ink-secondary">卡号后 4 位（脱敏）</span>
            <input v-model="newAccount.cardLast4" type="text" maxlength="4" placeholder="1234" class="num w-full rounded-lg border border-border bg-surface px-2.5 py-2 text-xs" />
          </label>
          <div class="flex items-end gap-2">
            <button
              type="submit"
              class="rounded-lg bg-pine px-4 py-2 text-xs font-medium text-surface hover:bg-pine-hover cursor-pointer disabled:opacity-50"
              :disabled="createAccountMutation.isPending.value"
            >
              保存
            </button>
          </div>
        </form>

        <div v-if="billsData.accounts.length === 0" class="py-8 text-center text-xs text-ink-muted">
          尚未登记资金账户，导入首份账单后将自动生成。
        </div>
        <div v-else class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3.5">
          <div
            v-for="acc in billsData.accounts"
            :key="acc.id"
            class="rounded-xl border border-border bg-canvas/60 p-4 flex flex-col justify-between gap-2.5"
          >
            <div class="flex items-start justify-between gap-2">
              <div class="min-w-0">
                <div class="flex items-center gap-1.5">
                  <CreditCard v-if="acc.accountType === 'credit'" class="h-4 w-4 text-indigo shrink-0" />
                  <Wallet v-else class="h-4 w-4 text-pine shrink-0" />
                  <span class="font-semibold text-sm text-ink truncate">{{ acc.displayName }}</span>
                </div>
                <div class="text-[11px] text-ink-muted mt-0.5">
                  {{ acc.institution || accountTypeLabel(acc.accountType) }}
                  <span v-if="acc.cardLast4" class="num"> · 尾号 {{ acc.cardLast4 }}</span>
                </div>
              </div>
              <StatusBadge tone="slate">{{ accountTypeLabel(acc.accountType) }}</StatusBadge>
            </div>

            <div class="pt-2 border-t border-border/70 flex items-end justify-between text-xs">
              <div>
                <div v-if="acc.latestBalanceYuan !== null && acc.latestBalanceYuan !== undefined">
                  <span class="text-ink-muted">最新余额</span>
                  <div class="num text-base font-semibold text-ink">¥{{ acc.latestBalanceYuan.toLocaleString('zh-CN', { minimumFractionDigits: 2 }) }}</div>
                </div>
                <div v-else-if="acc.latestStatementTotalYuan !== null && acc.latestStatementTotalYuan !== undefined">
                  <span class="text-ink-muted">最近账单（{{ acc.latestBillPeriod }}）</span>
                  <div class="num text-base font-semibold text-ink">¥{{ acc.latestStatementTotalYuan.toLocaleString('zh-CN', { minimumFractionDigits: 2 }) }}</div>
                </div>
                <div v-else class="text-ink-muted">已关联 {{ acc.txCount }} 笔流水</div>
              </div>
              <div class="num text-[11px] text-ink-muted text-right">
                <div>{{ acc.lastTxDate || '暂无流水' }}</div>
              </div>
            </div>
          </div>
        </div>
      </SurfaceCard>

      <!-- AES-256-GCM 静态加密密码簿 -->
      <SurfaceCard>
        <div class="flex flex-wrap items-center justify-between gap-2 mb-4">
          <div class="flex items-start gap-2">
            <ShieldCheck class="h-5 w-5 text-pine shrink-0 mt-0.5" />
            <div>
              <h2 class="text-[15px] font-semibold text-ink">常用账单加密密码簿（AES-256-GCM）</h2>
              <p class="text-xs text-ink-muted mt-0.5">
                适合保存固定查询密码（如工行 PDF 密码、常用身份证后 6 位），拉取邮件或上传加密账单时自动静默试解；绝不回显明文、绝不进 Git。
              </p>
            </div>
          </div>
          <button
            type="button"
            class="inline-flex items-center gap-1.5 rounded-lg bg-pine px-3 py-1.5 text-xs font-medium text-surface hover:bg-pine-hover cursor-pointer"
            @click="showAddSecret = !showAddSecret"
          >
            <Plus class="h-3.5 w-3.5" />
            {{ showAddSecret ? '收起' : '添加常用密码' }}
          </button>
        </div>

        <form
          v-if="showAddSecret"
          class="mb-4 rounded-xl border border-border bg-canvas/70 p-3.5 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3 text-xs"
          @submit.prevent="submitSecret"
        >
          <label class="space-y-1">
            <span class="text-ink-secondary">作用域</span>
            <select v-model="newSecret.scope" class="w-full rounded-lg border border-border bg-surface px-2.5 py-2 text-xs">
              <option value="account">绑定具体账户</option>
              <option value="institution">按银行/机构通用</option>
              <option value="global">全局候选（所有加密单尝试）</option>
            </select>
          </label>
          <label v-if="newSecret.scope === 'account'" class="space-y-1">
            <span class="text-ink-secondary">关联账户</span>
            <select v-model="newSecret.accountId" class="w-full rounded-lg border border-border bg-surface px-2.5 py-2 text-xs">
              <option value="">不指定</option>
              <option v-for="acc in billsData.accounts" :key="acc.id" :value="String(acc.id)">
                {{ acc.displayName }}
              </option>
            </select>
          </label>
          <label v-else class="space-y-1">
            <span class="text-ink-secondary">机构关键词（可选）</span>
            <input v-model="newSecret.institution" type="text" placeholder="如：工商银行" class="w-full rounded-lg border border-border bg-surface px-2.5 py-2 text-xs" />
          </label>
          <label class="space-y-1">
            <span class="text-ink-secondary">显示标签（不含密码）</span>
            <input v-model="newSecret.label" type="text" required placeholder="如：工行PDF固定查询密码" class="w-full rounded-lg border border-border bg-surface px-2.5 py-2 text-xs" />
          </label>
          <label class="space-y-1">
            <span class="text-ink-secondary">账单密码（加密存库）</span>
            <input v-model="newSecret.password" type="password" required autocomplete="new-password" placeholder="输入后即加密保存" class="w-full rounded-lg border border-border bg-surface px-2.5 py-2 text-xs" />
          </label>
          <div class="flex items-end gap-2">
            <button
              type="submit"
              class="rounded-lg bg-pine px-4 py-2 text-xs font-medium text-surface hover:bg-pine-hover cursor-pointer disabled:opacity-50"
              :disabled="createSecretMutation.isPending.value"
            >
              加密保存
            </button>
          </div>
        </form>

        <div v-if="secretsData.items.length === 0" class="py-6 text-center text-xs text-ink-muted">
          尚未保存常用密码；你也可以在解锁加密账单时勾选「记住」自动存入此处。
        </div>
        <ul v-else class="divide-y divide-border">
          <li
            v-for="sec in secretsData.items"
            :key="sec.id"
            class="py-3 flex flex-wrap items-center justify-between gap-3 text-xs"
          >
            <div class="min-w-0 space-y-0.5">
              <div class="flex items-center gap-2">
                <Lock class="h-3.5 w-3.5 text-pine" />
                <span class="font-medium text-ink">{{ sec.label }}</span>
                <StatusBadge tone="slate">{{ sec.accountName || sec.institution || sec.scope }}</StatusBadge>
              </div>
              <div class="num text-[11px] text-ink-muted">
                已安全加密（••••••）
                <span v-if="sec.lastUsedAt"> · 最近命中 {{ sec.lastUsedAt.replace('T', ' ').slice(0, 16) }}</span>
                <span v-if="sec.hint"> · {{ sec.hint }}</span>
              </div>
            </div>
            <button
              type="button"
              class="inline-flex items-center gap-1 rounded-md border border-border bg-canvas px-2.5 py-1 text-xs text-rust hover:border-rust/40 hover:bg-rust-soft/40 cursor-pointer"
              @click="handleDeleteSecret(sec.id, sec.label)"
            >
              <Trash2 class="h-3 w-3" />
              删除
            </button>
          </li>
        </ul>
      </SurfaceCard>
    </template>

    <!-- ==================== Tab 3: 规则与类目 ==================== -->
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
              <option value="bank_debit">储蓄卡</option>
              <option value="cmb_credit">招行信用卡</option>
              <option value="icbc_credit">工行信用卡</option>
              <option value="bank">银行卡（历史）</option>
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

          <div class="space-y-1 lg:col-span-2">
            <span class="text-ink-secondary block">目标类目</span>
            <GroupedSelect
              :model-value="newRule.category"
              :groups="buildLedgerCategoryGroups(catData.items)"
              layout="dual"
              size="md"
              recent-key="ledger-category"
              show-group-in-trigger
              title="选择规则目标类目"
              placeholder="选择目标类目"
              trigger-class="w-full"
              @update:model-value="newRule.category = String($event ?? '')"
            />
          </div>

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
