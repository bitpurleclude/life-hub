<script setup lang="ts">
import { computed, ref } from 'vue'
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import {
  Calculator,
  CalendarClock,
  ClipboardCheck,
  ReceiptText,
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
import WorkspaceSectionTabs, {
  type WorkspaceSectionTab,
} from '@/framework/components/WorkspaceSectionTabs.vue'
import { useRouteQueryState } from '@/framework/composables/useRouteQueryState'
import { useWorkspaceCrud } from '@/framework/composables/useWorkspaceCrud'
import { useNotice } from '@/composables/useNotice'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import MetricCard from '@/components/ui/MetricCard.vue'
import { QUERY_KEYS } from '@/api/queryKeys'
import GarageCostSandbox, {
  toCarGarageProfileIn,
} from '@/components/garage/GarageCostSandbox.vue'
import GarageCurrentLedgerPanel, {
  type CarExpenseRange,
} from '@/components/garage/GarageCurrentLedgerPanel.vue'
import GarageAccessoriesPanel, {
  type GarageAccessoryPayload,
} from '@/components/garage/GarageAccessoriesPanel.vue'
import GarageSchedulePanel, {
  type GarageSchedulePayload,
} from '@/components/garage/GarageSchedulePanel.vue'
import {
  createCarGarageEntry,
  deleteCarExpenseOverride,
  deleteCarGarageEntry,
  fetchCarExpenses,
  fetchCarGarage,
  getErrorMessage,
  resetCarGarage,
  saveCarExpenseConfig,
  saveCarGarageProfile,
  updateCarGarageEntry,
  upsertCarExpenseOverride,
} from '@/api'
import type {
  CarExpenseConfigIn,
  CarExpenseOverrideIn,
  CarGarageEntryUpsertIn,
  CarGarageProfileIn,
  CarGarageProfileOut,
  CarGarageWorkspaceOut,
} from '@/types'
import { formatCurrency } from '@/utils/format'

type GarageTabKey = 'sandbox' | 'current' | 'pitfalls' | 'delivery' | 'schedules'

function parseGarageTab(raw: unknown): GarageTabKey {
  if (raw === 'current' || raw === 'pitfalls' || raw === 'delivery' || raw === 'schedules') return raw
  return 'sandbox'
}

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

const { state: activeTab, setState: setActiveTab } = useRouteQueryState<GarageTabKey>('tab', {
  defaultValue: 'sandbox',
  parse: parseGarageTab,
  omitDefault: true,
})

const {
  data,
  isLoading,
  error,
  refetch,
  notice,
  dismissNotice,
  isBusy,
  saveProfile,
  createEntry,
  updateEntry,
  deleteEntry,
  reset: handleResetTemplate,
} = useWorkspaceCrud<CarGarageWorkspaceOut, CarGarageProfileIn, CarGarageEntryUpsertIn>({
  queryKey: QUERY_KEYS.car.garage,
  fetchWorkspace: fetchCarGarage,
  saveProfile: saveCarGarageProfile,
  createEntry: createCarGarageEntry,
  updateEntry: updateCarGarageEntry,
  deleteEntry: deleteCarGarageEntry,
  resetWorkspace: resetCarGarage,
  resetConfirm: {
    title: '恢复默认用车手账模板',
    message: '确定恢复默认用车手账模板吗？当前自定义的档案参数与所有条目将被覆盖重置。',
    confirmText: '确认恢复',
    tone: 'rust',
  },
  messages: {
    saveProfileSuccess: '车辆档案与养车成本已保存并重算',
    createEntrySuccess: '条目已新增并保存',
    updateEntrySuccess: '条目更新已保存',
    deleteEntrySuccess: '条目已删除',
    resetSuccess: '已恢复默认用车筹备模板',
  },
})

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

function switchMode(nextMode: CarGarageProfileIn['mode']) {
  const profile = data.value?.profile
  if (!profile || profile.mode === nextMode || isBusy.value) return
  saveProfile({
    ...toCarGarageProfileIn(profile),
    mode: nextMode,
  })
}

function handleSaveProfile(payload: CarGarageProfileIn) {
  saveProfile(payload)
  invalidateExpenses()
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
  createEntry({
    kind: 'pitfall',
    payload: { ...payload },
  })
}

function handleUpdatePitfall(id: string, payload: PitfallPayload) {
  updateEntry(id, {
    kind: 'pitfall',
    sortOrder: findPitfallSortOrder(id),
    payload: { ...payload },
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
  createEntry({
    kind: 'checklist',
    payload: { ...payload },
  })
}

function handleUpdateStage(id: string, payload: StagePayload) {
  updateEntry(id, {
    kind: 'checklist',
    sortOrder: findStageSortOrder(id),
    payload: { ...payload },
  })
}

// ---- 随车配件 CRUD ----
function handleCreateAccessory(payload: GarageAccessoryPayload) {
  createEntry({
    kind: 'accessory',
    payload: { ...payload },
  })
}

function handleUpdateAccessory(id: string, payload: GarageAccessoryPayload, sortOrder?: number) {
  updateEntry(id, {
    kind: 'accessory',
    sortOrder,
    payload: { ...payload },
  })
}

// ---- 周期维保提醒 CRUD ----
function handleCreateSchedule(payload: GarageSchedulePayload) {
  createEntry({
    kind: 'schedule',
    payload: { ...payload },
  })
}

function handleUpdateSchedule(id: string, payload: GarageSchedulePayload, sortOrder?: number) {
  updateEntry(id, {
    kind: 'schedule',
    sortOrder,
    payload: { ...payload },
  })
}

function handleDeleteEntry(id: string) {
  deleteEntry(id)
}

// ---- 现用车手账（从收支账本自动汇总） ----
const queryClient = useQueryClient()
const { notice: expenseNotice, showNotice: showExpenseNotice, dismissNotice: dismissExpenseNotice } = useNotice()
const expenseRange = ref<CarExpenseRange>('all')
const expenseYear = ref<number | null>(null)

const expenseQuery = useQuery({
  queryKey: computed(() =>
    QUERY_KEYS.car.garageExpenses({ range: expenseRange.value, year: expenseYear.value }),
  ),
  queryFn: ({ signal }) =>
    fetchCarExpenses(
      {
        range: expenseRange.value,
        year: expenseRange.value === 'year' && expenseYear.value ? expenseYear.value : undefined,
      },
      signal,
    ),
})

const expenseError = computed(() =>
  expenseQuery.error.value ? getErrorMessage(expenseQuery.error.value) : '',
)

function invalidateExpenses() {
  return queryClient.invalidateQueries({ queryKey: QUERY_KEYS.car.garageExpensesPrefix })
}

const saveExpenseConfigMutation = useMutation({
  mutationFn: (payload: CarExpenseConfigIn) => saveCarExpenseConfig(payload),
  onSuccess: async () => {
    await invalidateExpenses()
    showExpenseNotice('pine', '现用车设置已保存并重新汇总')
  },
  onError: (err) => showExpenseNotice('rust', getErrorMessage(err)),
})

const upsertExpenseOverrideMutation = useMutation({
  mutationFn: (payload: CarExpenseOverrideIn) => upsertCarExpenseOverride(payload),
  onSuccess: async (_res, vars) => {
    await invalidateExpenses()
    showExpenseNotice(
      'pine',
      vars.action === 'exclude' ? '已将该笔流水从现用车手账排除' : '已更新该笔流水的用车分类',
    )
  },
  onError: (err) => showExpenseNotice('rust', getErrorMessage(err)),
})

const deleteExpenseOverrideMutation = useMutation({
  mutationFn: (overrideId: string) => deleteCarExpenseOverride(overrideId),
  onSuccess: async () => {
    await invalidateExpenses()
    showExpenseNotice('pine', '已恢复该笔流水的默认自动识别')
  },
  onError: (err) => showExpenseNotice('rust', getErrorMessage(err)),
})

const expenseBusy = computed(
  () =>
    saveExpenseConfigMutation.isPending.value ||
    upsertExpenseOverrideMutation.isPending.value ||
    deleteExpenseOverrideMutation.isPending.value,
)

const activeNotice = computed(() => expenseNotice.value || notice.value)
function dismissActiveNotice() {
  if (expenseNotice.value) dismissExpenseNotice()
  else dismissNotice()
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

const tabs = computed<WorkspaceSectionTab[]>(() => {
  const s = data.value?.summary
  const exp = expenseQuery.data.value
  return [
    {
      key: 'sandbox',
      label: '养车成本与档案',
      icon: Calculator,
      badge: s ? `${formatCurrency(s.monthlyAvgYuan, { decimals: 0 })}/月` : '',
      badgeTone: 'slate',
    },
    {
      key: 'current',
      label: '现用车手账',
      icon: ReceiptText,
      badge: exp
        ? exp.ledgerConnected
          ? `${formatCurrency(exp.monthlyAvgYuan, { decimals: 0 })}/月`
          : '待接入'
        : '',
      badgeTone: exp && exp.reviewCount > 0 ? 'amber' : 'pine',
    },
    {
      key: 'pitfalls',
      label: '用车避坑与攻略',
      icon: ShieldAlert,
      badge: s ? `${s.pitfallCheckedCount}/${s.pitfallTotal}` : '',
      badgeTone: s && s.pitfallRedlineCount > 0 ? 'rust' : 'slate',
    },
    {
      key: 'delivery',
      label: '提车验收与配件',
      icon: ClipboardCheck,
      badge: s ? `${s.checklistCheckedCount}/${s.checklistTotal}` : '',
      badgeTone: 'pine',
    },
    {
      key: 'schedules',
      label: '周期维保与提醒',
      icon: CalendarClock,
      badge: s
        ? s.upcomingScheduleCount > 0
          ? `${s.upcomingScheduleCount} 待关注`
          : `${s.scheduleTotal} 项`
        : '',
      badgeTone: s && s.upcomingScheduleCount > 0 ? 'amber' : 'slate',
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
    :notice="activeNotice"
    @retry="refetch()"
    @dismiss-notice="dismissActiveNotice"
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
        <MetricCard
          label="预估月均养车"
          :hint="baselineCompare.text"
          :hint-class="`num font-medium ${baselineCompare.colorClass}`"
        >
          <template #badge>
            <StatusBadge tone="pine">{{ POWER_KIND_LABEL[data.profile.powerKind] }}</StatusBadge>
          </template>
          <template #value>
            {{ formatCurrency(data.summary.monthlyAvgYuan, { decimals: 0 }) }}
            <span class="text-xs font-normal text-ink-muted">/月</span>
          </template>
        </MetricCard>

        <MetricCard
          label="年度养车总计"
          :value="formatCurrency(data.summary.annualTotalYuan, { decimals: 0 })"
          :hint="`约 ${data.summary.costPerKmYuan.toFixed(2)} 元/公里 · 纯能耗 ${data.summary.energyCostPerKmYuan.toFixed(2)} 元/公里`"
          hint-class="num"
        >
          <template #badge>
            <span class="num text-[11px] text-ink-muted shrink-0">
              {{ data.profile.annualKm.toLocaleString('zh-CN') }} km
            </span>
          </template>
        </MetricCard>

        <MetricCard
          label="提车配件预算"
          :value="formatCurrency(data.summary.accessoriesRecommendedYuan, { decimals: 0 })"
          :hint="`必备 ${formatCurrency(data.summary.accessoriesEssentialYuan, { decimals: 0 })} · 全量 ${formatCurrency(data.summary.accessoriesTotalYuan, { decimals: 0 })} · 已购 ${data.summary.accessoriesBoughtCount}/${data.summary.accessoriesCount}`"
          hint-class="num"
        >
          <template #badge>
            <StatusBadge tone="amber">必备+建议</StatusBadge>
          </template>
        </MetricCard>

        <MetricCard
          label="避坑与提车筹备"
          :hint="`提车检查项 ${data.summary.checklistCheckedCount}/${data.summary.checklistTotal} · 阶段 ${data.summary.stageDoneCount}/${data.summary.stageTotal}`"
          hint-class="num"
        >
          <template #badge>
            <StatusBadge tone="rust" dot>红线 {{ data.summary.pitfallRedlineCount }}</StatusBadge>
          </template>
          <template #value>
            已掌握 {{ data.summary.pitfallCheckedCount }}/{{ data.summary.pitfallTotal }}
            <span class="text-xs font-normal text-ink-muted">条</span>
          </template>
        </MetricCard>
      </section>

      <!-- 4 个子模块标签导航 -->
      <WorkspaceSectionTabs
        :tabs="tabs"
        :model-value="activeTab"
        aria-label="用车手账功能分区"
        @update:model-value="setActiveTab(parseGarageTab($event))"
      />

      <!-- 分区 1：养车成本与档案 -->
      <GarageCostSandbox
        v-if="activeTab === 'sandbox'"
        :profile="data.profile"
        :summary="data.summary"
        :busy="isBusy"
        @save="handleSaveProfile"
      />

      <!-- 分区 2：现用车手账（从收支账本汇总实际花销） -->
      <GarageCurrentLedgerPanel
        v-else-if="activeTab === 'current'"
        :data="expenseQuery.data.value ?? null"
        :loading="expenseQuery.isLoading.value"
        :busy="expenseBusy"
        :error="expenseError"
        :range="expenseRange"
        :year="expenseYear"
        @update:range="expenseRange = $event"
        @update:year="expenseYear = $event"
        @retry="expenseQuery.refetch()"
        @save-config="saveExpenseConfigMutation.mutate($event)"
        @upsert-override="upsertExpenseOverrideMutation.mutate($event)"
        @delete-override="deleteExpenseOverrideMutation.mutate($event)"
      />

      <!-- 分区 3：用车避坑与攻略 -->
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

      <!-- 分区 4：提车验收与配件 -->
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

      <!-- 分区 5：周期维保与提醒 -->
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
