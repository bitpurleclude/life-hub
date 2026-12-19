<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import {
  AlertTriangle,
  ClipboardCheck,
  Compass,
  Info,
  RotateCcw,
  ShoppingBag,
} from 'lucide-vue-next'
import PageFrame from '@/framework/components/PageFrame.vue'
import PitfallBoard, {
  type PitfallCategoryOption,
  type PitfallPayload,
  type PitfallRecord,
} from '@/framework/components/PitfallBoard.vue'
import StageChecklistBoard, {
  type StagePayload,
  type StageRecord,
} from '@/framework/components/StageChecklistBoard.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import RenovationStyleBlueprint, {
  type RenovationNotePayload,
} from '@/components/renovation/RenovationStyleBlueprint.vue'
import RenovationWishlistPanel, {
  type RenovationWishlistPayload,
} from '@/components/renovation/RenovationWishlistPanel.vue'
import {
  createHouseRenovationEntry,
  deleteHouseRenovationEntry,
  fetchHouseRenovation,
  getErrorMessage,
  resetHouseRenovation,
  saveHouseRenovationProfile,
  updateHouseRenovationEntry,
} from '@/api'
import { formatCurrency, formatWan } from '@/utils/format'
import type {
  RenovationEntryUpsertIn,
  RenovationProfileIn,
  RenovationProfileOut,
  RenovationWorkspaceOut,
} from '@/types'

type ActiveTab = 'pitfalls' | 'style' | 'wishlist' | 'stages'
type TierKey = RenovationProfileOut['activeTier']

const QUERY_KEY = ['house-renovation'] as const

const TIER_OPTIONS: { key: TierKey; label: string; desc: string }[] = [
  { key: 'minimal', label: '极简入住', desc: '仅含必做硬装与必备家电家具' },
  { key: 'standard', label: '正常简装', desc: '含简装完善与全屋实用收纳' },
  { key: 'full', label: '全量愿景', desc: '含入住后补与舒适升级项' },
]

const BASE_PITFALL_CATEGORIES: PitfallCategoryOption[] = [
  { key: '验房与收房', label: '验房与收房' },
  { key: '格局与设计', label: '格局与设计' },
  { key: '合同与报价', label: '合同与报价' },
  { key: '水电改造', label: '水电改造' },
  { key: '防水与泥瓦', label: '防水与泥瓦' },
  { key: '木工与油漆', label: '木工与油漆' },
  { key: '全屋定制与门窗', label: '全屋定制与门窗' },
  { key: '家具与家电', label: '家具与家电' },
]

const queryClient = useQueryClient()
const activeTab = ref<ActiveTab>('pitfalls')

const notice = ref<{ tone: 'pine' | 'rust' | 'amber'; text: string } | null>(null)
let noticeTimer: ReturnType<typeof setTimeout> | null = null

function showNotice(tone: 'pine' | 'rust' | 'amber', text: string) {
  notice.value = { tone, text }
  if (noticeTimer) clearTimeout(noticeTimer)
  noticeTimer = setTimeout(() => {
    notice.value = null
  }, 4500)
}

function dismissNotice() {
  notice.value = null
  if (noticeTimer) {
    clearTimeout(noticeTimer)
    noticeTimer = null
  }
}

onBeforeUnmount(() => {
  if (noticeTimer) clearTimeout(noticeTimer)
})

// ==================== Query ====================
const {
  data: workspace,
  isPending: isInitialLoading,
  error: queryError,
  refetch,
} = useQuery({
  queryKey: QUERY_KEY,
  queryFn: ({ signal }) => fetchHouseRenovation(signal),
})

// ==================== Mutations ====================
function applyWorkspaceUpdate(next: RenovationWorkspaceOut, successMsg?: string) {
  queryClient.setQueryData<RenovationWorkspaceOut>(QUERY_KEY, next)
  if (successMsg) showNotice('pine', successMsg)
}

const saveProfileMutation = useMutation({
  mutationFn: (vars: { body: RenovationProfileIn; successMsg: string }) =>
    saveHouseRenovationProfile(vars.body),
  onSuccess: (next, vars) => {
    applyWorkspaceUpdate(next, vars.successMsg)
  },
  onError: (err) => {
    showNotice('rust', getErrorMessage(err, '保存装修配置失败'))
  },
})

const createEntryMutation = useMutation({
  mutationFn: (vars: { body: RenovationEntryUpsertIn; successMsg: string }) =>
    createHouseRenovationEntry(vars.body),
  onSuccess: (next, vars) => {
    applyWorkspaceUpdate(next, vars.successMsg)
  },
  onError: (err) => {
    showNotice('rust', getErrorMessage(err, '新增装修条目失败'))
  },
})

const updateEntryMutation = useMutation({
  mutationFn: (vars: { id: string; body: RenovationEntryUpsertIn; successMsg?: string }) =>
    updateHouseRenovationEntry(vars.id, vars.body),
  onSuccess: (next, vars) => {
    applyWorkspaceUpdate(next, vars.successMsg)
  },
  onError: (err) => {
    showNotice('rust', getErrorMessage(err, '更新装修条目失败'))
  },
})

const deleteEntryMutation = useMutation({
  mutationFn: (vars: { id: string; successMsg: string }) => deleteHouseRenovationEntry(vars.id),
  onSuccess: (next, vars) => {
    applyWorkspaceUpdate(next, vars.successMsg)
  },
  onError: (err) => {
    showNotice('rust', getErrorMessage(err, '删除装修条目失败'))
  },
})

const resetMutation = useMutation({
  mutationFn: () => resetHouseRenovation(),
  onSuccess: (next) => {
    applyWorkspaceUpdate(next, '已恢复为默认毛坯装修规划模板')
  },
  onError: (err) => {
    showNotice('rust', getErrorMessage(err, '恢复默认模板失败'))
  },
})

const isBusy = computed(
  () =>
    saveProfileMutation.isPending.value ||
    createEntryMutation.isPending.value ||
    updateEntryMutation.isPending.value ||
    deleteEntryMutation.isPending.value ||
    resetMutation.isPending.value,
)

// ==================== Derived Display State ====================
function profileToInput(p: RenovationProfileOut): RenovationProfileIn {
  return {
    mode: p.mode,
    activeTier: p.activeTier,
    grossAreaSqm: p.grossAreaSqm,
    usableAreaSqm: p.usableAreaSqm,
    layoutLabel: p.layoutLabel,
    styleTags: [...(p.styleTags ?? [])],
    styleNotes: p.styleNotes,
    livingPriorities: [...(p.livingPriorities ?? [])],
    familySupportYuan: p.familySupportYuan,
    reserveRatio: p.reserveRatio,
    refHouseScenarioId: p.refHouseScenarioId,
  }
}

const activeTierLabel = computed(() => {
  const tier = workspace.value?.profile.activeTier ?? 'standard'
  return TIER_OPTIONS.find((t) => t.key === tier)?.label ?? '正常简装'
})

const pageSubtitle = computed(() => {
  const ws = workspace.value
  if (!ws) return '正在载入装修规划工作台…'
  const p = ws.profile
  const modeText =
    p.mode === 'planning' ? '筹备规划中 · 暂不涉及实际花钱' : '施工执行中 · 现场核验与花费跟踪'
  const areaText = p.grossAreaSqm > 0 ? `约 ${p.grossAreaSqm}㎡` : ''
  return [modeText, `档位：${activeTierLabel.value}`, areaText, p.layoutLabel]
    .filter(Boolean)
    .join(' · ')
})

const pitfallRecords = computed<PitfallRecord[]>(() =>
  (workspace.value?.pitfalls ?? []).map((p) => ({
    id: p.id,
    category: p.category,
    title: p.title,
    pitfall: p.pitfall,
    strategy: p.strategy,
    severity: p.severity,
    checked: p.checked,
    tags: [...(p.tags ?? [])],
    note: p.note,
  })),
)

const pitfallCategories = computed<PitfallCategoryOption[]>(() => {
  const known = new Set(BASE_PITFALL_CATEGORIES.map((c) => c.key))
  const extras: PitfallCategoryOption[] = []
  for (const item of pitfallRecords.value) {
    if (item.category && !known.has(item.category)) {
      known.add(item.category)
      extras.push({ key: item.category, label: item.category })
    }
  }
  return [...BASE_PITFALL_CATEGORIES, ...extras]
})

const stageRecords = computed<StageRecord[]>(() =>
  (workspace.value?.stages ?? []).map((s) => ({
    id: s.id,
    sortOrder: s.sortOrder,
    stageKey: s.stageKey,
    title: s.title,
    estDays: s.estDays,
    summary: s.summary,
    status: s.status,
    checklist: (s.checklist ?? []).map((c) => ({
      id: c.id,
      text: c.text,
      critical: c.critical,
      checked: c.checked,
      note: c.note,
    })),
  })),
)

const selectedHouseScenarioId = computed(() => {
  const ws = workspace.value
  if (!ws) return ''
  return ws.profile.refHouseScenarioId || ws.summary.houseRef?.scenarioId || ''
})

const houseDiffDisplay = computed(() => {
  const refObj = workspace.value?.summary.houseRef
  if (!refObj) {
    return {
      value: '暂无购房方案',
      cls: 'text-ink-muted',
      badgeText: '未关联',
      badgeTone: 'slate' as const,
      hint: '可先在「购房测算」建立方案以对标预留预算',
    }
  }
  const diff = refObj.diffTotalYuan
  const absFormatted = formatCurrency(Math.abs(diff), { decimals: 0 })
  if (diff > 0) {
    return {
      value: `+${absFormatted} 超出`,
      cls: 'text-rust',
      badgeText: '超预留',
      badgeTone: 'rust' as const,
      hint: `预留 ${formatWan(refObj.reservedTotalYuan)}（硬 ${formatWan(refObj.reservedRenovationYuan, 1)} + 家 ${formatWan(refObj.reservedFurnitureYuan, 1)}）`,
    }
  }
  if (diff < 0) {
    return {
      value: `-${absFormatted} 结余`,
      cls: 'text-pine',
      badgeText: '在预算内',
      badgeTone: 'pine' as const,
      hint: `预留 ${formatWan(refObj.reservedTotalYuan)}（硬 ${formatWan(refObj.reservedRenovationYuan, 1)} + 家 ${formatWan(refObj.reservedFurnitureYuan, 1)}）`,
    }
  }
  return {
    value: '恰好持平',
    cls: 'text-pine',
    badgeText: '持平',
    badgeTone: 'pine' as const,
    hint: `预留 ${formatWan(refObj.reservedTotalYuan)}（硬 ${formatWan(refObj.reservedRenovationYuan, 1)} + 家 ${formatWan(refObj.reservedFurnitureYuan, 1)}）`,
  }
})

const tabItems = computed(() => {
  const ws = workspace.value
  return [
    {
      key: 'pitfalls' as const,
      label: '避坑与注意点',
      icon: AlertTriangle,
      count: ws?.pitfalls.length ?? 0,
    },
    {
      key: 'style' as const,
      label: '风格与需求定位',
      icon: Compass,
      count: ws?.notes.length ?? 0,
    },
    {
      key: 'wishlist' as const,
      label: '意向家具与清单',
      icon: ShoppingBag,
      count: ws?.wishlist.length ?? 0,
    },
    {
      key: 'stages' as const,
      label: '施工工序预习',
      icon: ClipboardCheck,
      count: ws?.stages.length ?? 0,
    },
  ]
})

// ==================== Action Handlers ====================
function handleSelectTier(tier: TierKey) {
  const ws = workspace.value
  if (!ws || ws.profile.activeTier === tier) return
  const label = TIER_OPTIONS.find((t) => t.key === tier)?.label ?? tier
  saveProfileMutation.mutate({
    body: {
      ...profileToInput(ws.profile),
      activeTier: tier,
    },
    successMsg: `已切换装修档位为「${label}」`,
  })
}

function handleSelectHouseScenario(event: Event) {
  const ws = workspace.value
  if (!ws) return
  const scenarioId = (event.target as HTMLSelectElement).value
  const matched = ws.houseScenariosRef.find((s) => s.id === scenarioId)
  saveProfileMutation.mutate({
    body: {
      ...profileToInput(ws.profile),
      refHouseScenarioId: scenarioId,
    },
    successMsg: matched ? `已对标购房方案「${matched.name}」` : '已恢复自动匹配购房方案',
  })
}

function handleSaveProfile(payload: RenovationProfileIn) {
  saveProfileMutation.mutate({
    body: payload,
    successMsg: '已保存风格定位与户型需求配置',
  })
}

function handleResetTemplate() {
  if (
    !window.confirm(
      '确定恢复为默认毛坯装修规划模板吗？这会重置你当前的自定义画像、避坑条目、意向清单与工序记录。',
    )
  ) {
    return
  }
  resetMutation.mutate()
}

// Pitfalls CRUD
function handleCreatePitfall(payload: PitfallPayload) {
  createEntryMutation.mutate({
    body: {
      kind: 'pitfall',
      payload: {
        category: payload.category,
        title: payload.title,
        pitfall: payload.pitfall,
        strategy: payload.strategy,
        severity: payload.severity,
        checked: payload.checked,
        tags: payload.tags,
        note: payload.note,
      },
    },
    successMsg: `已新增避坑条目「${payload.title}」`,
  })
}

function handleUpdatePitfall(id: string, payload: PitfallPayload) {
  updateEntryMutation.mutate({
    id,
    body: {
      kind: 'pitfall',
      payload: {
        category: payload.category,
        title: payload.title,
        pitfall: payload.pitfall,
        strategy: payload.strategy,
        severity: payload.severity,
        checked: payload.checked,
        tags: payload.tags,
        note: payload.note,
      },
    },
    successMsg: `已更新「${payload.title}」`,
  })
}

function handleTogglePitfallCheck(item: PitfallRecord) {
  const nextChecked = !item.checked
  updateEntryMutation.mutate({
    id: item.id,
    body: {
      kind: 'pitfall',
      payload: {
        category: item.category,
        title: item.title,
        pitfall: item.pitfall,
        strategy: item.strategy,
        severity: item.severity,
        checked: nextChecked,
        tags: item.tags,
        note: item.note,
      },
    },
    successMsg: nextChecked ? `已标记掌握「${item.title}」` : `已取消掌握标记「${item.title}」`,
  })
}

function handleDeletePitfall(id: string) {
  deleteEntryMutation.mutate({
    id,
    successMsg: '已删除避坑条目',
  })
}

// Notes CRUD
function handleCreateNote(payload: RenovationNotePayload) {
  createEntryMutation.mutate({
    body: {
      kind: 'note',
      payload: {
        noteKind: payload.noteKind,
        title: payload.title,
        tag: payload.tag,
        specValue: payload.specValue,
        content: payload.content,
        linkUrl: payload.linkUrl,
      },
    },
    successMsg: `已新增规划笔记「${payload.title}」`,
  })
}

function handleUpdateNote(id: string, payload: RenovationNotePayload) {
  updateEntryMutation.mutate({
    id,
    body: {
      kind: 'note',
      payload: {
        noteKind: payload.noteKind,
        title: payload.title,
        tag: payload.tag,
        specValue: payload.specValue,
        content: payload.content,
        linkUrl: payload.linkUrl,
      },
    },
    successMsg: `已更新笔记「${payload.title}」`,
  })
}

function handleDeleteNote(id: string) {
  deleteEntryMutation.mutate({
    id,
    successMsg: '已删除规划笔记',
  })
}

// Wishlist CRUD
function handleCreateWishlist(payload: RenovationWishlistPayload) {
  createEntryMutation.mutate({
    body: {
      kind: 'wishlist',
      payload: {
        name: payload.name,
        category: payload.category,
        room: payload.room,
        priority: payload.priority,
        brandModel: payload.brandModel,
        specSize: payload.specSize,
        budgetYuan: payload.budgetYuan,
        actualYuan: payload.actualYuan,
        status: payload.status,
        fundingSource: payload.fundingSource,
        buyingTips: payload.buyingTips,
        referenceUrl: payload.referenceUrl,
      },
    },
    successMsg: `已添加意向项「${payload.name}」`,
  })
}

function handleUpdateWishlist(id: string, payload: RenovationWishlistPayload) {
  updateEntryMutation.mutate({
    id,
    body: {
      kind: 'wishlist',
      payload: {
        name: payload.name,
        category: payload.category,
        room: payload.room,
        priority: payload.priority,
        brandModel: payload.brandModel,
        specSize: payload.specSize,
        budgetYuan: payload.budgetYuan,
        actualYuan: payload.actualYuan,
        status: payload.status,
        fundingSource: payload.fundingSource,
        buyingTips: payload.buyingTips,
        referenceUrl: payload.referenceUrl,
      },
    },
    successMsg: `已更新「${payload.name}」`,
  })
}

function handleDeleteWishlist(id: string) {
  deleteEntryMutation.mutate({
    id,
    successMsg: '已从意向清单中删除',
  })
}

// Stages CRUD
function sanitizeStagePayload(payload: StagePayload) {
  return {
    stageKey: payload.stageKey,
    title: payload.title,
    estDays: payload.estDays,
    summary: payload.summary,
    status: payload.status,
    checklist: payload.checklist.map((c) => ({
      id: c.id,
      text: c.text,
      critical: c.critical,
      checked: c.checked,
      note: c.note,
    })),
  }
}

function handleCreateStage(payload: StagePayload) {
  createEntryMutation.mutate({
    body: {
      kind: 'stage',
      payload: sanitizeStagePayload(payload),
    },
    successMsg: `已新增施工阶段「${payload.title}」`,
  })
}

function handleUpdateStage(id: string, payload: StagePayload) {
  updateEntryMutation.mutate({
    id,
    body: {
      kind: 'stage',
      payload: sanitizeStagePayload(payload),
    },
  })
}

function handleDeleteStage(id: string) {
  deleteEntryMutation.mutate({
    id,
    successMsg: '已删除施工阶段',
  })
}
</script>

<template>
  <PageFrame
    eyebrow="房产台 · 装修全案"
    title="装修全案"
    :subtitle="pageSubtitle"
    :loading="isInitialLoading && !workspace"
    :error="queryError && !workspace ? queryError : null"
    :notice="notice"
    @retry="refetch()"
    @dismiss-notice="dismissNotice"
  >
    <template v-if="workspace" #actions>
      <div class="flex flex-wrap items-center gap-2">
        <!-- 快捷档位切换胶囊 -->
        <div
          class="inline-flex rounded-xl border border-border bg-surface p-0.5 shadow-[var(--shadow-card)] text-xs"
          role="group"
          aria-label="装修预算档位"
        >
          <button
            v-for="tier in TIER_OPTIONS"
            :key="tier.key"
            type="button"
            :disabled="isBusy"
            :title="tier.desc"
            class="rounded-lg px-2.5 sm:px-3 py-1.5 transition-colors cursor-pointer whitespace-nowrap"
            :class="
              workspace.profile.activeTier === tier.key
                ? 'bg-pine text-surface font-medium shadow-2xs'
                : 'text-ink-secondary hover:text-ink'
            "
            @click="handleSelectTier(tier.key)"
          >
            {{ tier.label }}
          </button>
        </div>

        <button
          type="button"
          :disabled="isBusy"
          class="inline-flex items-center gap-1.5 rounded-xl border border-border bg-surface px-3 py-1.5 text-xs text-ink-secondary hover:text-rust hover:border-rust/35 hover:bg-rust-soft/40 disabled:opacity-50 transition-colors cursor-pointer"
          title="恢复默认 75㎡ 毛坯刚需装修规划模板"
          @click="handleResetTemplate"
        >
          <RotateCcw class="h-3.5 w-3.5" />
          <span class="hidden sm:inline">恢复默认模板</span>
          <span class="sm:hidden">重置</span>
        </button>
      </div>
    </template>

    <template v-if="workspace">
      <!-- 1. 顶部 4 格核心 KPI -->
      <section class="grid grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4">
        <!-- KPI 1: 当前档位预估总计 -->
        <div
          class="min-w-0 rounded-xl border border-border bg-surface p-4 sm:p-5 shadow-[var(--shadow-card)] flex flex-col justify-between gap-2"
        >
          <div class="flex items-center justify-between gap-2 min-w-0">
            <span class="text-xs font-medium text-ink-secondary truncate">当前档位预估总计</span>
            <StatusBadge tone="pine">{{ activeTierLabel }}</StatusBadge>
          </div>
          <div
            class="num text-xl sm:text-[26px] font-semibold tracking-tight leading-tight text-ink truncate"
            :title="formatCurrency(workspace.summary.activeTotalYuan, { decimals: 0 })"
          >
            {{ formatWan(workspace.summary.activeTotalYuan) }}
          </div>
          <div class="text-[11.5px] text-ink-muted leading-snug num">
            小计 {{ formatWan(workspace.summary.activeSubtotalYuan) }} + 备用金
            {{ formatWan(workspace.summary.reserveYuan) }}
            <span v-if="workspace.summary.unitPriceYuanPerSqm > 0">
              · 约 {{ formatCurrency(workspace.summary.unitPriceYuanPerSqm, { decimals: 0 }) }}/㎡
            </span>
          </div>
        </div>

        <!-- KPI 2: 硬装 vs 家具家电 -->
        <div
          class="min-w-0 rounded-xl border border-border bg-surface p-4 sm:p-5 shadow-[var(--shadow-card)] flex flex-col justify-between gap-2"
        >
          <div class="flex items-center justify-between gap-2 min-w-0">
            <span class="text-xs font-medium text-ink-secondary truncate">硬装 vs 家具家电</span>
            <StatusBadge tone="slate">结构拆分</StatusBadge>
          </div>
          <div class="num text-lg sm:text-[22px] font-semibold tracking-tight leading-tight text-ink flex flex-wrap items-baseline gap-x-1.5">
            <span>硬 {{ formatWan(workspace.summary.activeHardYuan, 1) }}</span>
            <span class="text-ink-muted font-normal text-sm">/</span>
            <span class="text-pine">软 {{ formatWan(workspace.summary.activeFurnitureYuan, 1) }}</span>
          </div>
          <div class="text-[11.5px] text-ink-muted leading-snug num">
            <template v-if="workspace.summary.familySupportYuan > 0">
              家人支持 {{ formatWan(workspace.summary.familySupportYuan) }} · 自筹
              {{ formatWan(workspace.summary.selfPayYuan) }}
            </template>
            <template v-else>
              极简 {{ formatWan(workspace.summary.minimalTotalYuan, 1) }} / 简装
              {{ formatWan(workspace.summary.standardTotalYuan, 1) }} / 全量
              {{ formatWan(workspace.summary.fullTotalYuan, 1) }}
            </template>
          </div>
        </div>

        <!-- KPI 3: 对标购房测算预留 -->
        <div
          class="min-w-0 rounded-xl border border-border bg-surface p-4 sm:p-5 shadow-[var(--shadow-card)] flex flex-col justify-between gap-2"
        >
          <div class="flex items-center justify-between gap-2 min-w-0">
            <span class="text-xs font-medium text-ink-secondary truncate">对标购房测算预留</span>
            <StatusBadge :tone="houseDiffDisplay.badgeTone" dot>
              {{ houseDiffDisplay.badgeText }}
            </StatusBadge>
          </div>
          <div
            class="num text-lg sm:text-[22px] font-semibold tracking-tight leading-tight truncate"
            :class="houseDiffDisplay.cls"
          >
            {{ houseDiffDisplay.value }}
          </div>
          <div class="space-y-1.5">
            <p class="text-[11.5px] text-ink-muted leading-snug truncate num" :title="houseDiffDisplay.hint">
              {{ houseDiffDisplay.hint }}
            </p>
            <select
              v-if="workspace.houseScenariosRef.length > 0"
              :value="selectedHouseScenarioId"
              :disabled="isBusy"
              aria-label="选择对标的购房测算方案"
              class="w-full rounded-md border border-border bg-canvas/70 px-2 py-1 text-[11px] text-ink focus:outline-none focus:border-pine cursor-pointer"
              @change="handleSelectHouseScenario"
            >
              <option value="">自动匹配推荐购房方案</option>
              <option v-for="sc in workspace.houseScenariosRef" :key="sc.id" :value="sc.id">
                {{ sc.name }}（预留 {{ formatWan(sc.reservedTotalYuan, 1) }}）
              </option>
            </select>
          </div>
        </div>

        <!-- KPI 4: 避坑与工序筹备度 -->
        <div
          class="min-w-0 rounded-xl border border-border bg-surface p-4 sm:p-5 shadow-[var(--shadow-card)] flex flex-col justify-between gap-2"
        >
          <div class="flex items-center justify-between gap-2 min-w-0">
            <span class="text-xs font-medium text-ink-secondary truncate">避坑与工序筹备度</span>
            <StatusBadge tone="rust" dot>红线 {{ workspace.summary.pitfallRedlineCount }}</StatusBadge>
          </div>
          <div class="num text-xl sm:text-[26px] font-semibold tracking-tight leading-tight text-ink">
            {{ workspace.summary.pitfallCheckedCount }}
            <span class="text-base font-normal text-ink-muted">/ {{ workspace.summary.pitfallTotal }} 条</span>
          </div>
          <div class="text-[11.5px] text-ink-muted leading-snug num">
            工序预习 {{ workspace.summary.checklistCheckedCount }}/{{ workspace.summary.checklistTotal }}
            <span v-if="workspace.summary.totalEstDays > 0">
              · 参考工期约 {{ workspace.summary.totalEstDays }} 天
            </span>
          </div>
        </div>
      </section>

      <!-- 2. 页内 4 分栏导航（吸顶胶囊栏） -->
      <nav
        class="sticky top-2 z-20 rounded-xl border border-border bg-surface/95 backdrop-blur-xs p-1.5 shadow-[var(--shadow-card)] overflow-x-auto no-scrollbar"
        aria-label="装修全案分栏"
      >
        <div class="flex items-center gap-1 min-w-max">
          <button
            v-for="tab in tabItems"
            :key="tab.key"
            type="button"
            class="inline-flex items-center gap-2 rounded-lg px-3.5 py-2 text-xs sm:text-[13px] transition-colors cursor-pointer whitespace-nowrap"
            :class="
              activeTab === tab.key
                ? 'bg-pine text-surface font-medium shadow-2xs'
                : 'text-ink-secondary hover:text-ink hover:bg-surface-muted/70'
            "
            @click="activeTab = tab.key"
          >
            <component :is="tab.icon" class="h-3.5 w-3.5 shrink-0" />
            <span>{{ tab.label }}</span>
            <span
              class="num rounded-full px-1.5 py-0.2 text-[11px] leading-4"
              :class="
                activeTab === tab.key
                  ? 'bg-surface/20 text-surface'
                  : 'bg-surface-muted text-ink-muted'
              "
            >
              {{ tab.count }}
            </span>
          </button>
        </div>
      </nav>

      <!-- 3. 分栏内容区 -->
      <section v-if="activeTab === 'pitfalls'">
        <PitfallBoard
          :items="pitfallRecords"
          :categories="pitfallCategories"
          title="装修避坑与注意点库"
          subtitle="买房前先把验房、合同报价、水电防水、全屋定制与家电预留的坑吃透，随时新增自己的功课。"
          add-label="新增注意点"
          :busy="isBusy"
          @create="handleCreatePitfall"
          @update="handleUpdatePitfall"
          @delete="handleDeletePitfall"
          @toggle-check="handleTogglePitfallCheck"
        />
      </section>

      <section v-else-if="activeTab === 'style'">
        <RenovationStyleBlueprint
          :profile="workspace.profile"
          :notes="workspace.notes"
          :busy="isBusy"
          @save-profile="handleSaveProfile"
          @create-note="handleCreateNote"
          @update-note="handleUpdateNote"
          @delete-note="handleDeleteNote"
        />
      </section>

      <section v-else-if="activeTab === 'wishlist'">
        <RenovationWishlistPanel
          :items="workspace.wishlist"
          :summary="workspace.summary"
          :active-tier="workspace.profile.activeTier"
          :busy="isBusy"
          @create="handleCreateWishlist"
          @update="handleUpdateWishlist"
          @delete="handleDeleteWishlist"
        />
      </section>

      <section v-else-if="activeTab === 'stages'" class="space-y-4">
        <div
          class="rounded-xl border border-pine/25 bg-pine-soft/55 px-4 py-3 text-xs text-ink-secondary flex items-start gap-2.5 leading-relaxed"
        >
          <Info class="h-4 w-4 text-pine shrink-0 mt-0.5" />
          <div>
            <span class="font-semibold text-pine">规划期怎么用这份清单？</span>
            现在可以先逐阶段通读 8 大工序的前后衔接、提前备货周期与「必盯」红线；等未来真正收房动工后，直接把这里当作现场监理与节点验收打卡表使用，所有勾选状态会自动持久化保存。
          </div>
        </div>

        <StageChecklistBoard
          :stages="stageRecords"
          title="8 阶段施工工序预习与验收清单"
          subtitle="从收房验房到保洁散味入住，理清每个节点的验收动作与参考工期，支持自由增补阶段与检查项。"
          add-stage-label="新增施工阶段"
          :show-est-days="true"
          :busy="isBusy"
          @create-stage="handleCreateStage"
          @update-stage="handleUpdateStage"
          @delete-stage="handleDeleteStage"
        />
      </section>
    </template>
  </PageFrame>
</template>
