<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import {
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Circle,
  Clock3,
  Plus,
  Trash2,
  X,
} from 'lucide-vue-next'
import SurfaceCard from '@/components/ui/SurfaceCard.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'

export type StageStatus = 'pending' | 'in_progress' | 'done'

export interface StageChecklistItem {
  id: string
  text: string
  critical: boolean
  checked: boolean
  note: string
}

export interface StagePayload {
  stageKey: string
  title: string
  estDays: number
  summary: string
  status: StageStatus
  checklist: StageChecklistItem[]
}

export interface StageRecord extends StagePayload {
  id: string
  sortOrder?: number
}

const props = withDefaults(
  defineProps<{
    stages: StageRecord[]
    title?: string
    subtitle?: string
    showEstDays?: boolean
    addStageLabel?: string
    busy?: boolean
  }>(),
  {
    title: '分阶段流程与检查清单',
    subtitle: '提前理顺关键步骤与验收节点，实际执行时可直接逐项勾选。',
    showEstDays: true,
    addStageLabel: '新增阶段',
    busy: false,
  },
)

const emit = defineEmits<{
  updateStage: [id: string, payload: StagePayload]
  createStage: [payload: StagePayload]
  deleteStage: [id: string]
}>()

const expandedIds = ref<Set<string>>(new Set())
const newItemDraft = reactive<Record<string, string>>({})
const newItemCritical = reactive<Record<string, boolean>>({})

const stageModalOpen = ref(false)
const stageFormError = ref('')
const stageForm = reactive({
  title: '',
  estDays: 5,
  summary: '',
})

const totals = computed(() => {
  let checksTotal = 0
  let checksDone = 0
  let estDays = 0
  let stagesDone = 0
  for (const s of props.stages) {
    estDays += Number(s.estDays || 0)
    if (s.status === 'done') stagesDone += 1
    for (const c of s.checklist) {
      checksTotal += 1
      if (c.checked) checksDone += 1
    }
  }
  const pct = checksTotal > 0 ? Math.round((checksDone / checksTotal) * 100) : 0
  return { checksTotal, checksDone, estDays, stagesDone, pct }
})

function isExpanded(id: string, index: number): boolean {
  if (expandedIds.value.size === 0) return index < 2
  return expandedIds.value.has(id)
}

function toggleExpand(id: string, index: number) {
  if (expandedIds.value.size === 0) {
    const init = new Set(props.stages.slice(0, 2).map((s) => s.id))
    if (init.has(id)) init.delete(id)
    else init.add(id)
    expandedIds.value = init
    return
  }
  const next = new Set(expandedIds.value)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  expandedIds.value = next
  void index
}

function expandAll() {
  expandedIds.value = new Set(props.stages.map((s) => s.id))
}

function collapseAll() {
  expandedIds.value = new Set(['__none__'])
}

function stageStatusMeta(st: StageStatus) {
  if (st === 'done') return { label: '已完成', tone: 'pine' as const }
  if (st === 'in_progress') return { label: '进行中', tone: 'amber' as const }
  return { label: '待开始', tone: 'slate' as const }
}

function clonePayload(stage: StageRecord): StagePayload {
  return {
    stageKey: stage.stageKey,
    title: stage.title,
    estDays: stage.estDays,
    summary: stage.summary,
    status: stage.status,
    checklist: stage.checklist.map((c) => ({ ...c })),
  }
}

function cycleStageStatus(stage: StageRecord) {
  const order: StageStatus[] = ['pending', 'in_progress', 'done']
  const nextStatus = order[(order.indexOf(stage.status) + 1) % order.length]
  const payload = clonePayload(stage)
  payload.status = nextStatus
  emit('updateStage', stage.id, payload)
}

function toggleCheckItem(stage: StageRecord, itemId: string) {
  const payload = clonePayload(stage)
  payload.checklist = payload.checklist.map((c) => (c.id === itemId ? { ...c, checked: !c.checked } : c))
  const doneCount = payload.checklist.filter((c) => c.checked).length
  if (payload.checklist.length > 0 && doneCount === payload.checklist.length) {
    payload.status = 'done'
  } else if (doneCount > 0 && payload.status === 'pending') {
    payload.status = 'in_progress'
  } else if (doneCount === 0 && payload.status === 'done') {
    payload.status = 'pending'
  }
  emit('updateStage', stage.id, payload)
}

function addCheckItem(stage: StageRecord) {
  const text = (newItemDraft[stage.id] || '').trim()
  if (!text) return
  const payload = clonePayload(stage)
  payload.checklist.push({
    id: `chk-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`,
    text,
    critical: Boolean(newItemCritical[stage.id]),
    checked: false,
    note: '',
  })
  newItemDraft[stage.id] = ''
  newItemCritical[stage.id] = false
  emit('updateStage', stage.id, payload)
}

function removeCheckItem(stage: StageRecord, itemId: string) {
  const payload = clonePayload(stage)
  payload.checklist = payload.checklist.filter((c) => c.id !== itemId)
  emit('updateStage', stage.id, payload)
}

function openCreateStage() {
  stageFormError.value = ''
  stageForm.title = ''
  stageForm.estDays = 5
  stageForm.summary = ''
  stageModalOpen.value = true
}

function submitStage() {
  const title = stageForm.title.trim()
  if (!title) {
    stageFormError.value = '请填写阶段名称'
    return
  }
  emit('createStage', {
    stageKey: `custom-${Date.now().toString(36)}`,
    title,
    estDays: Math.max(0, Number(stageForm.estDays) || 0),
    summary: stageForm.summary.trim(),
    status: 'pending',
    checklist: [],
  })
  stageModalOpen.value = false
}

function handleDeleteStage(stage: StageRecord) {
  if (!window.confirm(`确定删除阶段「${stage.title}」及其全部检查项吗？`)) return
  emit('deleteStage', stage.id)
}
</script>

<template>
  <div class="space-y-4">
    <!-- 顶部总览 -->
    <SurfaceCard>
      <div class="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 class="text-base font-semibold text-ink">{{ title }}</h2>
          <p class="text-xs text-ink-secondary mt-0.5">{{ subtitle }}</p>
        </div>
        <div class="flex flex-wrap items-center gap-2">
          <button
            type="button"
            class="rounded-lg border border-border px-2.5 py-1.5 text-xs text-ink-secondary hover:bg-surface-muted cursor-pointer"
            @click="expandAll"
          >
            全部展开
          </button>
          <button
            type="button"
            class="rounded-lg border border-border px-2.5 py-1.5 text-xs text-ink-secondary hover:bg-surface-muted cursor-pointer"
            @click="collapseAll"
          >
            全部收起
          </button>
          <button
            type="button"
            :disabled="busy"
            class="inline-flex items-center gap-1.5 rounded-lg bg-pine text-surface px-3 py-1.5 text-xs font-medium hover:bg-pine/90 disabled:opacity-50 cursor-pointer"
            @click="openCreateStage"
          >
            <Plus class="h-3.5 w-3.5" />
            <span>{{ addStageLabel }}</span>
          </button>
        </div>
      </div>

      <div class="mt-4 flex flex-wrap items-center gap-4 text-xs text-ink-secondary">
        <span>
          阶段数：<strong class="num text-ink">{{ stages.length }}</strong>
          （已完成 <span class="num text-pine font-medium">{{ totals.stagesDone }}</span>）
        </span>
        <span>
          检查项进度：<strong class="num text-ink">{{ totals.checksDone }} / {{ totals.checksTotal }}</strong>
          （<span class="num">{{ totals.pct }}%</span>）
        </span>
        <span v-if="showEstDays && totals.estDays > 0" class="inline-flex items-center gap-1">
          <Clock3 class="h-3.5 w-3.5 text-ink-muted" />
          参考总工期：<strong class="num text-ink">约 {{ totals.estDays }} 天</strong>
        </span>
      </div>

      <div class="mt-2.5 h-2 w-full rounded-full bg-surface-muted overflow-hidden">
        <div
          class="h-full rounded-full bg-pine transition-all duration-300"
          :style="{ width: `${totals.pct}%` }"
        />
      </div>
    </SurfaceCard>

    <!-- 阶段列表 -->
    <div class="space-y-3">
      <div
        v-for="(stage, idx) in stages"
        :key="stage.id"
        class="rounded-xl border border-border bg-surface shadow-[var(--shadow-card)] overflow-hidden"
      >
        <div class="px-4 py-3.5 flex flex-wrap items-center justify-between gap-3">
          <button
            type="button"
            class="flex items-center gap-3 min-w-0 flex-1 text-left cursor-pointer"
            @click="toggleExpand(stage.id, idx)"
          >
            <span
              class="h-6 w-6 rounded-full text-xs font-semibold num flex items-center justify-center shrink-0"
              :class="
                stage.status === 'done'
                  ? 'bg-pine text-surface'
                  : stage.status === 'in_progress'
                    ? 'bg-amber-soft text-amber'
                    : 'bg-surface-muted text-ink-secondary'
              "
            >
              {{ idx + 1 }}
            </span>
            <div class="min-w-0">
              <div class="flex flex-wrap items-center gap-2">
                <span class="text-sm font-semibold text-ink">{{ stage.title }}</span>
                <span v-if="showEstDays && stage.estDays > 0" class="num text-[11px] text-ink-muted">
                  约 {{ stage.estDays }} 天
                </span>
              </div>
              <p v-if="stage.summary" class="text-xs text-ink-secondary mt-0.5 line-clamp-1">
                {{ stage.summary }}
              </p>
            </div>
          </button>

          <div class="flex items-center gap-2 shrink-0">
            <span class="num text-xs text-ink-muted">
              {{ stage.checklist.filter((c) => c.checked).length }}/{{ stage.checklist.length }}
            </span>
            <button
              type="button"
              class="cursor-pointer"
              title="点击切换阶段状态"
              @click="cycleStageStatus(stage)"
            >
              <StatusBadge :tone="stageStatusMeta(stage.status).tone" dot>
                {{ stageStatusMeta(stage.status).label }}
              </StatusBadge>
            </button>
            <button
              type="button"
              class="h-7 w-7 rounded-md flex items-center justify-center text-ink-muted hover:text-rust hover:bg-rust-soft cursor-pointer"
              title="删除阶段"
              @click="handleDeleteStage(stage)"
            >
              <Trash2 class="h-3.5 w-3.5" />
            </button>
            <button
              type="button"
              class="h-7 w-7 rounded-md flex items-center justify-center text-ink-muted hover:bg-surface-muted cursor-pointer"
              @click="toggleExpand(stage.id, idx)"
            >
              <ChevronDown v-if="isExpanded(stage.id, idx)" class="h-4 w-4" />
              <ChevronRight v-else class="h-4 w-4" />
            </button>
          </div>
        </div>

        <div v-if="isExpanded(stage.id, idx)" class="px-4 pb-4 pt-2 border-t border-border/60 bg-canvas/35 space-y-2.5">
          <p v-if="stage.summary" class="text-xs text-ink-secondary leading-relaxed">
            {{ stage.summary }}
          </p>

          <ul class="space-y-1.5">
            <li
              v-for="item in stage.checklist"
              :key="item.id"
              class="group flex items-start justify-between gap-2 rounded-lg border border-border/70 bg-surface px-3 py-2 text-xs"
            >
              <button
                type="button"
                class="flex items-start gap-2.5 text-left min-w-0 flex-1 cursor-pointer"
                @click="toggleCheckItem(stage, item.id)"
              >
                <CheckCircle2 v-if="item.checked" class="h-4 w-4 text-pine shrink-0 mt-0.5" />
                <Circle v-else class="h-4 w-4 text-ink-muted shrink-0 mt-0.5" />
                <div class="min-w-0">
                  <div class="flex flex-wrap items-center gap-1.5">
                    <span :class="item.checked ? 'line-through text-ink-muted' : 'text-ink'">
                      {{ item.text }}
                    </span>
                    <StatusBadge v-if="item.critical" tone="rust">必盯</StatusBadge>
                  </div>
                  <p v-if="item.note" class="text-[11px] text-ink-muted mt-0.5">{{ item.note }}</p>
                </div>
              </button>
              <button
                type="button"
                class="opacity-0 group-hover:opacity-100 h-6 w-6 rounded flex items-center justify-center text-ink-muted hover:text-rust hover:bg-rust-soft transition-opacity cursor-pointer shrink-0"
                title="删除此项"
                @click="removeCheckItem(stage, item.id)"
              >
                <Trash2 class="h-3 w-3" />
              </button>
            </li>
          </ul>

          <!-- 行内追加检查项 -->
          <form class="flex flex-wrap items-center gap-2 pt-1" @submit.prevent="addCheckItem(stage)">
            <input
              v-model="newItemDraft[stage.id]"
              type="text"
              placeholder="补充一条本阶段要盯的检查项…"
              class="flex-1 min-w-[200px] rounded-lg border border-border bg-surface px-3 py-1.5 text-xs text-ink placeholder:text-ink-muted focus:outline-none focus:border-pine"
            />
            <label class="inline-flex items-center gap-1.5 text-xs text-ink-secondary cursor-pointer select-none">
              <input v-model="newItemCritical[stage.id]" type="checkbox" class="accent-rust" />
              <span>必盯项</span>
            </label>
            <button
              type="submit"
              :disabled="busy || !(newItemDraft[stage.id] || '').trim()"
              class="inline-flex items-center gap-1 rounded-lg border border-pine/30 bg-pine-soft px-3 py-1.5 text-xs font-medium text-pine hover:bg-pine hover:text-surface disabled:opacity-40 transition-colors cursor-pointer"
            >
              <Plus class="h-3.5 w-3.5" />
              <span>添加</span>
            </button>
          </form>
        </div>
      </div>
    </div>

    <!-- 新增阶段弹窗 -->
    <Teleport to="body">
      <div v-if="stageModalOpen" class="fixed inset-0 z-50 flex items-center justify-center p-4">
        <div class="fixed inset-0 bg-ink/35 backdrop-blur-[1px]" @click="stageModalOpen = false" />
        <div class="relative z-10 w-full max-w-md rounded-2xl border border-border bg-surface shadow-xl overflow-hidden">
          <div class="px-5 py-4 border-b border-border flex items-center justify-between">
            <h3 class="text-base font-semibold text-ink">{{ addStageLabel }}</h3>
            <button
              type="button"
              class="h-8 w-8 rounded-lg flex items-center justify-center text-ink-muted hover:bg-surface-muted cursor-pointer"
              @click="stageModalOpen = false"
            >
              <X class="h-4 w-4" />
            </button>
          </div>
          <form class="p-5 space-y-3.5" @submit.prevent="submitStage">
            <div v-if="stageFormError" class="rounded-lg bg-rust-soft px-3 py-2 text-xs text-rust">
              {{ stageFormError }}
            </div>
            <label class="block text-xs">
              <span class="font-medium text-ink-secondary">阶段名称 *</span>
              <input
                v-model="stageForm.title"
                type="text"
                placeholder="例如：封阳台与门窗安装"
                class="mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
              />
            </label>
            <label v-if="showEstDays" class="block text-xs">
              <span class="font-medium text-ink-secondary">预计耗时（天）</span>
              <input
                v-model.number="stageForm.estDays"
                type="number"
                min="0"
                class="mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink num focus:outline-none focus:border-pine"
              />
            </label>
            <label class="block text-xs">
              <span class="font-medium text-ink-secondary">阶段重点说明</span>
              <textarea
                v-model="stageForm.summary"
                rows="3"
                placeholder="这一步主要做什么、衔接前后哪些节点"
                class="mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
              />
            </label>
            <div class="pt-2 flex items-center justify-end gap-2">
              <button
                type="button"
                class="rounded-lg border border-border px-3.5 py-2 text-xs text-ink-secondary hover:bg-surface-muted cursor-pointer"
                @click="stageModalOpen = false"
              >
                取消
              </button>
              <button
                type="submit"
                :disabled="busy"
                class="rounded-lg bg-pine text-surface px-4 py-2 text-xs font-medium hover:bg-pine/90 disabled:opacity-50 cursor-pointer"
              >
                创建阶段
              </button>
            </div>
          </form>
        </div>
      </div>
    </Teleport>
  </div>
</template>
