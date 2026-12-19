<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import {
  Calculator,
  CalendarClock,
  ClipboardCheck,
  RotateCcw,
  ShieldAlert,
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
import GarageCostSandbox from '@/components/garage/GarageCostSandbox.vue'
import GarageAccessoriesPanel, {
  type GarageAccessoryPayload,
} from '@/components/garage/GarageAccessoriesPanel.vue'
import GarageSchedulePanel, {
  type GarageSchedulePayload,
} from '@/components/garage/GarageSchedulePanel.vue'
import {
  createCarGarageEntry,
  deleteCarGarageEntry,
  fetchCarGarage,
  resetCarGarage,
  saveCarGarageProfile,
  updateCarGarageEntry,
} from '@/api'
import type {
  CarGarageEntryUpsertIn,
  CarGarageProfileIn,
  CarGarageProfileOut,
  CarGarageWorkspaceOut,
} from '@/types'
import { formatCurrency } from '@/utils/format'

type GarageTabKey = 'sandbox' | 'pitfalls' | 'delivery' | 'schedules'

const QUERY_KEY = ['car-garage'] as const

const PITFALL_CATEGORIES: PitfallCategoryOption[] = [
  { key: 'delivery', label: '提车验车' },
  { key: 'insurance', label: '车险避坑' },
  { key: 'charging', label: '充电与家充桩' },
  { key: 'maintenance', label: '保养与质保' },
  { key: 'adas', label: '智驾与安全' },
  { key: 'daily', label: '日常用车' },
]

const POWER_KIND_LABEL: Record<CarGarageProfileOut['powerKind'], string> = {
  bev: '纯电',
  phev: '插混增程',
  ice: '燃油',
}

const MODE_LABEL: Record<CarGarageProfileOut['mode'], string> = {
  planning: '购车筹备中',
  owned: '已提车持有',
}

const queryClient = useQueryClient()
const activeTab = ref<GarageTabKey>('sandbox')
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
  if (noticeTimer) clearTimeout(noticeTimer)
  notice.value = null
}

onBeforeUnmount(() => {
  if (noticeTimer) clearTimeout(noticeTimer)
})

function extractErrorMessage(err: unknown): string {
  if (err instanceof Error && err.message) return err.message
  return '操作失败，请稍后重试'
}

const { data, isLoading, error, refetch } = useQuery({
  queryKey: QUERY_KEY,
  queryFn: ({ signal }) => fetchCarGarage(signal),
})

function applyWorkspace(next: CarGarageWorkspaceOut, msg: string) {
  queryClient.setQueryData<CarGarageWorkspaceOut>(QUERY_KEY, next)
  showNotice('pine', msg)
}

const saveProfileMutation = useMutation({
  mutationFn: (payload: CarGarageProfileIn) => saveCarGarageProfile(payload),
  onSuccess: (next) => applyWorkspace(next, '车辆档案与养车成本已保存并重算'),
  onError: (err) => showNotice('rust', extractErrorMessage(err)),
})

const createEntryMutation = useMutation({
  mutationFn: (body: CarGarageEntryUpsertIn) => createCarGarageEntry(body),
  onSuccess: (next) => applyWorkspace(next, '条目已新增并保存'),
  onError: (err) => showNotice('rust', extractErrorMessage(err)),
})

const updateEntryMutation = useMutation({
  mutationFn: ({ entryId, body }: { entryId: string; body: CarGarageEntryUpsertIn }) =>
    updateCarGarageEntry(entryId, body),
  onSuccess: (next) => applyWorkspace(next, '条目更新已保存'),
  onError: (err) => showNotice('rust', extractErrorMessage(err)),
})

const deleteEntryMutation = useMutation({
  mutationFn: (entryId: string) => deleteCarGarageEntry(entryId),
  onSuccess: (next) => applyWorkspace(next, '条目已删除'),
  onError: (err) => showNotice('rust', extractErrorMessage(err)),
})

const resetMutation = useMutation({
  mutationFn: () => resetCarGarage(),
  onSuccess: (next) => applyWorkspace(next, '已恢复默认用车筹备模板'),
  onError: (err) => showNotice('rust', extractErrorMessage(err)),
})

const isBusy = computed(
  () =>
    saveProfileMutation.isPending.value ||
    createEntryMutation.isPending.value ||
    updateEntryMutation.isPending.value ||
    deleteEntryMutation.isPending.value ||
    resetMutation.isPending.value,
)

const subtitleText = computed(() => {
  const p = data.value?.profile
  if (!p) return '养车成本沙盘、提车验车与避坑筹备、随车配件及周期维保一站式手账。'
  const parts = [
    MODE_LABEL[p.mode],
    p.vehicleName || '未命名车型',
    POWER_KIND_LABEL[p.powerKind],
    `年行 ${p.annualKm.toLocaleString('zh-CN')} km`,
  ]
  return parts.join(' · ')
})

function extractProfileIn(p: CarGarageProfileOut): CarGarageProfileIn {
  return {
    mode: p.mode,
    vehicleName: p.vehicleName,
    powerKind: p.powerKind,
    purchasePriceYuan: p.purchasePriceYuan,
    purchaseDate: p.purchaseDate,
    plateRegion: p.plateRegion,
    odometerKm: p.odometerKm,
    annualKm: p.annualKm,
    energyPer100Km: p.energyPer100Km,
    homeChargeRatio: p.homeChargeRatio,
    homeElecPriceYuan: p.homeElecPriceYuan,
    publicElecPriceYuan: p.publicElecPriceYuan,
    fuelPriceYuan: p.fuelPriceYuan,
    phevEvRatio: p.phevEvRatio,
    phevFuelPer100Km: p.phevFuelPer100Km,
    annualInsuranceYuan: p.annualInsuranceYuan,
    monthlyParkingYuan: p.monthlyParkingYuan,
    annualMaintenanceYuan: p.annualMaintenanceYuan,
    annualTollWashYuan: p.annualTollWashYuan,
    decisionUpkeepBaselineYuan: p.decisionUpkeepBaselineYuan,
    warrantyNotes: p.warrantyNotes,
    usageNotes: p.usageNotes,
  }
}

function switchMode(nextMode: CarGarageProfileIn['mode']) {
  const profile = data.value?.profile
  if (!profile || profile.mode === nextMode || isBusy.value) return
  saveProfileMutation.mutate({
    ...extractProfileIn(profile),
    mode: nextMode,
  })
}

function handleSaveProfile(payload: CarGarageProfileIn) {
  saveProfileMutation.mutate(payload)
}

function handleResetTemplate() {
  if (!window.confirm('确定恢复默认用车手账模板吗？当前自定义的档案参数与所有条目将被覆盖重置。')) {
    return
  }
  resetMutation.mutate()
}

// 适配通用组件类型（补齐可选数组字段默认值）
const pitfallRecords = computed<PitfallRecord[]>(() =>
  (data.value?.pitfalls ?? []).map((item) => ({
    id: item.id,
    category: item.category,
    title: item.title,
    pitfall: item.pitfall,
    strategy: item.strategy,
    severity: item.severity,
    checked: item.checked,
    tags: item.tags ?? [],
    note: item.note,
  })),
)

const stageRecords = computed<StageRecord[]>(() =>
  (data.value?.checklists ?? []).map((stage) => ({
    id: stage.id,
    sortOrder: stage.sortOrder,
    stageKey: stage.stageKey,
    title: stage.title,
    estDays: stage.estDays,
    summary: stage.summary,
    status: stage.status,
    checklist: stage.checklist ?? [],
  })),
)

function findPitfallSortOrder(id: string): number | undefined {
  return data.value?.pitfalls.find((p) => p.id === id)?.sortOrder
}

function findStageSortOrder(id: string): number | undefined {
  return data.value?.checklists.find((s) => s.id === id)?.sortOrder
}

// ---- 避坑条目 CRUD ----
function handleCreatePitfall(payload: PitfallPayload) {
  createEntryMutation.mutate({
    kind: 'pitfall',
    payload: { ...payload },
  })
}

function handleUpdatePitfall(id: string, payload: PitfallPayload) {
  updateEntryMutation.mutate({
    entryId: id,
    body: {
      kind: 'pitfall',
      sortOrder: findPitfallSortOrder(id),
      payload: { ...payload },
    },
  })
}

function handleTogglePitfall(item: PitfallRecord) {
  const payload: PitfallPayload = {
    category: item.category,
    title: item.title,
    pitfall: item.pitfall,
    strategy: item.strategy,
    severity: item.severity,
    checked: !item.checked,
    tags: [...item.tags],
    note: item.note,
  }
  handleUpdatePitfall(item.id, payload)
}

// ---- 提车阶段检查清单 CRUD ----
function handleCreateStage(payload: StagePayload) {
  createEntryMutation.mutate({
    kind: 'checklist',
    payload: { ...payload },
  })
}

function handleUpdateStage(id: string, payload: StagePayload) {
  updateEntryMutation.mutate({
    entryId: id,
    body: {
      kind: 'checklist',
      sortOrder: findStageSortOrder(id),
      payload: { ...payload },
    },
  })
}

// ---- 随车配件 CRUD ----
function handleCreateAccessory(payload: GarageAccessoryPayload) {
  createEntryMutation.mutate({
    kind: 'accessory',
    payload: { ...payload },
  })
}

function handleUpdateAccessory(id: string, payload: GarageAccessoryPayload, sortOrder?: number) {
  updateEntryMutation.mutate({
    entryId: id,
    body: {
      kind: 'accessory',
      sortOrder,
      payload: { ...payload },
    },
  })
}

// ---- 周期维保提醒 CRUD ----
function handleCreateSchedule(payload: GarageSchedulePayload) {
  createEntryMutation.mutate({
    kind: 'schedule',
    payload: { ...payload },
  })
}

function handleUpdateSchedule(id: string, payload: GarageSchedulePayload, sortOrder?: number) {
  updateEntryMutation.mutate({
    entryId: id,
    body: {
      kind: 'schedule',
      sortOrder,
      payload: { ...payload },
    },
  })
}

function handleDeleteEntry(id: string) {
  deleteEntryMutation.mutate(id)
}

// KPI 卡片：与选车基准对比文案及语义色
const baselineCompare = computed(() => {
  const summary = data.value?.summary
  if (!summary) return { text: '—', colorClass: 'text-ink-muted' }
  const diff = summary.vsDecisionDiffYuan
  if (diff > 0.5) {
    return {
      text: `比选车基准高 ${formatCurrency(diff, { decimals: 0 })}/月`,
      colorClass: 'text-rust',
    }
  }
  if (diff < -0.5) {
    return {
      text: `比选车基准低 ${formatCurrency(Math.abs(diff), { decimals: 0 })}/月`,
      colorClass: 'text-pine',
    }
  }
  return {
    text: `与选车基准 ${formatCurrency(summary.decisionUpkeepBaselineYuan, { decimals: 0 })}/月 持平`,
    colorClass: 'text-ink-muted',
  }
})

const tabs = computed(() => {
  const s = data.value?.summary
  return [
    {
      key: 'sandbox' as const,
      label: '养车成本与档案',
      icon: Calculator,
      badge: s ? `${formatCurrency(s.monthlyAvgYuan, { decimals: 0 })}/月` : '',
      badgeTone: 'slate' as const,
    },
    {
      key: 'pitfalls' as const,
      label: '用车避坑与攻略',
      icon: ShieldAlert,
      badge: s ? `${s.pitfallCheckedCount}/${s.pitfallTotal}` : '',
      badgeTone: s && s.pitfallRedlineCount > 0 ? ('rust' as const) : ('slate' as const),
    },
    {
      key: 'delivery' as const,
      label: '提车验收与配件',
      icon: ClipboardCheck,
      badge: s ? `${s.checklistCheckedCount}/${s.checklistTotal}` : '',
      badgeTone: 'pine' as const,
    },
    {
      key: 'schedules' as const,
      label: '周期维保与提醒',
      icon: CalendarClock,
      badge: s
        ? s.upcomingScheduleCount > 0
          ? `${s.upcomingScheduleCount} 待关注`
          : `${s.scheduleTotal} 项`
        : '',
      badgeTone: s && s.upcomingScheduleCount > 0 ? ('amber' as const) : ('slate' as const),
    },
  ]
})
</script>

<template>
  <PageFrame
    eyebrow="汽车台 · 用车手账"
    title="用车手账"
    :subtitle="subtitleText"
    :loading="isLoading"
    :error="error"
    :notice="notice"
    @retry="refetch()"
    @dismiss-notice="dismissNotice"
  >
    <template #actions>
      <!-- 模式切换胶囊 -->
      <div
        v-if="data"
        class="inline-flex rounded-lg border border-border bg-surface p-0.5 text-xs shadow-2xs"
        role="group"
        aria-label="用车阶段模式"
      >
        <button
          v-for="opt in [
            { key: 'planning', label: '购车筹备中' },
            { key: 'owned', label: '已提车持有' },
          ] as const"
          :key="opt.key"
          type="button"
          :disabled="isBusy"
          class="rounded-md px-3 py-1.5 font-medium transition-colors cursor-pointer disabled:opacity-60"
          :class="
            data.profile.mode === opt.key
              ? 'bg-pine text-surface shadow-2xs'
              : 'text-ink-secondary hover:text-ink'
          "
          @click="switchMode(opt.key)"
        >
          {{ opt.label }}
        </button>
      </div>

      <!-- 恢复默认模板 -->
      <button
        v-if="data"
        type="button"
        :disabled="isBusy"
        class="inline-flex items-center gap-1.5 rounded-lg border border-border bg-surface px-3 py-1.5 text-xs font-medium text-ink-secondary hover:border-border-strong hover:text-ink hover:bg-surface-hover disabled:opacity-50 transition-colors cursor-pointer"
        @click="handleResetTemplate"
      >
        <RotateCcw class="h-3.5 w-3.5" />
        <span>恢复默认模板</span>
      </button>
    </template>

    <template v-if="data">
      <!-- 顶部 4 枚核心 KPI 卡片 -->
      <section class="grid grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4">
        <!-- 1. 预估月均养车 -->
        <div
          class="min-w-0 rounded-xl border border-border bg-surface p-4 sm:p-5 shadow-[var(--shadow-card)] flex flex-col justify-between gap-2"
        >
          <div class="flex items-center justify-between gap-2 min-w-0">
            <span class="text-xs font-medium text-ink-secondary truncate">预估月均养车</span>
            <StatusBadge tone="pine">{{ POWER_KIND_LABEL[data.profile.powerKind] }}</StatusBadge>
          </div>
          <div class="num text-2xl sm:text-[26px] font-semibold tracking-tight leading-tight text-ink truncate">
            {{ formatCurrency(data.summary.monthlyAvgYuan, { decimals: 0 }) }}
            <span class="text-xs font-normal text-ink-muted">/月</span>
          </div>
          <div class="num text-xs font-medium truncate" :class="baselineCompare.colorClass">
            {{ baselineCompare.text }}
          </div>
        </div>

        <!-- 2. 年度养车总计 -->
        <div
          class="min-w-0 rounded-xl border border-border bg-surface p-4 sm:p-5 shadow-[var(--shadow-card)] flex flex-col justify-between gap-2"
        >
          <div class="flex items-center justify-between gap-2 min-w-0">
            <span class="text-xs font-medium text-ink-secondary truncate">年度养车总计</span>
            <span class="num text-[11px] text-ink-muted shrink-0">
              {{ data.profile.annualKm.toLocaleString('zh-CN') }} km
            </span>
          </div>
          <div class="num text-2xl sm:text-[26px] font-semibold tracking-tight leading-tight text-ink truncate">
            {{ formatCurrency(data.summary.annualTotalYuan, { decimals: 0 }) }}
          </div>
          <div class="num text-xs text-ink-muted truncate">
            约 {{ data.summary.costPerKmYuan.toFixed(2) }} 元/公里 · 纯能耗 {{ data.summary.energyCostPerKmYuan.toFixed(2) }} 元/公里
          </div>
        </div>

        <!-- 3. 提车配件预算 -->
        <div
          class="min-w-0 rounded-xl border border-border bg-surface p-4 sm:p-5 shadow-[var(--shadow-card)] flex flex-col justify-between gap-2"
        >
          <div class="flex items-center justify-between gap-2 min-w-0">
            <span class="text-xs font-medium text-ink-secondary truncate">提车配件预算</span>
            <StatusBadge tone="amber">必备+建议</StatusBadge>
          </div>
          <div class="num text-2xl sm:text-[26px] font-semibold tracking-tight leading-tight text-ink truncate">
            {{ formatCurrency(data.summary.accessoriesRecommendedYuan, { decimals: 0 }) }}
          </div>
          <div class="num text-xs text-ink-muted truncate">
            必备 {{ formatCurrency(data.summary.accessoriesEssentialYuan, { decimals: 0 }) }} · 全量 {{ formatCurrency(data.summary.accessoriesTotalYuan, { decimals: 0 }) }} · 已购 {{ data.summary.accessoriesBoughtCount }}/{{ data.summary.accessoriesCount }}
          </div>
        </div>

        <!-- 4. 避坑与提车筹备 -->
        <div
          class="min-w-0 rounded-xl border border-border bg-surface p-4 sm:p-5 shadow-[var(--shadow-card)] flex flex-col justify-between gap-2"
        >
          <div class="flex items-center justify-between gap-2 min-w-0">
            <span class="text-xs font-medium text-ink-secondary truncate">避坑与提车筹备</span>
            <StatusBadge tone="rust" dot>红线 {{ data.summary.pitfallRedlineCount }}</StatusBadge>
          </div>
          <div class="num text-2xl sm:text-[26px] font-semibold tracking-tight leading-tight text-ink truncate">
            已掌握 {{ data.summary.pitfallCheckedCount }}/{{ data.summary.pitfallTotal }}
            <span class="text-xs font-normal text-ink-muted">条</span>
          </div>
          <div class="num text-xs text-ink-muted truncate">
            提车检查项 {{ data.summary.checklistCheckedCount }}/{{ data.summary.checklistTotal }} · 阶段 {{ data.summary.stageDoneCount }}/{{ data.summary.stageTotal }}
          </div>
        </div>
      </section>

      <!-- 4 个子模块标签导航 -->
      <nav
        class="flex items-center gap-1.5 overflow-x-auto no-scrollbar rounded-xl border border-border bg-surface p-1.5 shadow-[var(--shadow-card)]"
        aria-label="用车手账功能分区"
      >
        <button
          v-for="tab in tabs"
          :key="tab.key"
          type="button"
          class="inline-flex items-center gap-2 rounded-lg px-3.5 py-2 text-xs font-medium whitespace-nowrap transition-colors cursor-pointer shrink-0"
          :class="
            activeTab === tab.key
              ? 'bg-pine text-surface shadow-2xs'
              : 'text-ink-secondary hover:text-ink hover:bg-surface-muted/70'
          "
          @click="activeTab = tab.key"
        >
          <component :is="tab.icon" class="h-3.5 w-3.5 shrink-0" />
          <span>{{ tab.label }}</span>
          <span
            v-if="tab.badge"
            class="num rounded-md px-1.5 py-0.5 text-[11px] leading-none"
            :class="
              activeTab === tab.key
                ? 'bg-surface/20 text-surface'
                : tab.badgeTone === 'rust'
                  ? 'bg-rust-soft text-rust'
                  : tab.badgeTone === 'amber'
                    ? 'bg-amber-soft text-amber'
                    : tab.badgeTone === 'pine'
                      ? 'bg-pine-soft text-pine'
                      : 'bg-surface-muted text-ink-muted'
            "
          >
            {{ tab.badge }}
          </span>
        </button>
      </nav>

      <!-- 分区 1：养车成本与档案 -->
      <GarageCostSandbox
        v-if="activeTab === 'sandbox'"
        :profile="data.profile"
        :summary="data.summary"
        :busy="isBusy"
        @save="handleSaveProfile"
      />

      <!-- 分区 2：用车避坑与攻略 -->
      <PitfallBoard
        v-else-if="activeTab === 'pitfalls'"
        :items="pitfallRecords"
        :categories="PITFALL_CATEGORIES"
        title="用车避坑与实操攻略"
        subtitle="覆盖提车验车、车险避坑、充电与家充桩、保养与质保、智驾与安全及日常用车。"
        add-label="新增用车避坑"
        :busy="isBusy"
        @create="handleCreatePitfall"
        @update="handleUpdatePitfall"
        @delete="handleDeleteEntry"
        @toggle-check="handleTogglePitfall"
      />

      <!-- 分区 3：提车验收与配件 -->
      <div v-else-if="activeTab === 'delivery'" class="space-y-6">
        <StageChecklistBoard
          :stages="stageRecords"
          title="提车验收与落地筹备清单"
          subtitle="涵盖提车现场验车、单据票证、上牌家充与磨合期上手四个阶段，提车当天可逐项勾选。"
          add-stage-label="新增提车阶段"
          :show-est-days="true"
          :busy="isBusy"
          @create-stage="handleCreateStage"
          @update-stage="handleUpdateStage"
          @delete-stage="handleDeleteEntry"
        />

        <GarageAccessoriesPanel
          :items="data.accessories"
          :summary="data.summary"
          :busy="isBusy"
          @create="handleCreateAccessory"
          @update="handleUpdateAccessory"
          @delete="handleDeleteEntry"
        />
      </div>

      <!-- 分区 4：周期维保与提醒 -->
      <GarageSchedulePanel
        v-else-if="activeTab === 'schedules'"
        :items="data.schedules"
        :busy="isBusy"
        @create="handleCreateSchedule"
        @update="handleUpdateSchedule"
        @delete="handleDeleteEntry"
      />
    </template>
  </PageFrame>
</template>
