<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import {
  ArrowDown,
  ArrowUp,
  BookOpen,
  Compass,
  ExternalLink,
  Home,
  Pencil,
  Plus,
  RotateCcw,
  Ruler,
  Save,
  Search,
  Sparkles,
  Store,
  Trash2,
  X,
} from 'lucide-vue-next'
import SurfaceCard from '@/components/ui/SurfaceCard.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import type { RenovationNoteOut, RenovationProfileIn, RenovationProfileOut } from '@/types'

export interface RenovationNotePayload {
  noteKind: RenovationNoteOut['noteKind']
  title: string
  tag: string
  specValue: string
  content: string
  linkUrl: string
}

const props = withDefaults(
  defineProps<{
    profile: RenovationProfileOut
    notes: RenovationNoteOut[]
    busy?: boolean
  }>(),
  {
    busy: false,
  },
)

const emit = defineEmits<{
  saveProfile: [payload: RenovationProfileIn]
  createNote: [payload: RenovationNotePayload]
  updateNote: [id: string, payload: RenovationNotePayload]
  deleteNote: [id: string]
}>()

const PRESET_STYLE_TAGS = [
  '现代简约',
  '原木风',
  '原木奶油',
  '奶油中古',
  '实用极简',
  '日式原木',
  '轻法式',
  '好打理实用主义',
  '侘寂自然',
]

const NOTE_KIND_OPTIONS: {
  key: RenovationNoteOut['noteKind']
  label: string
  tone: 'indigo' | 'pine' | 'amber' | 'slate'
}[] = [
  { key: 'style', label: '风格灵感', tone: 'indigo' },
  { key: 'dimension', label: '尺寸规范', tone: 'pine' },
  { key: 'vendor', label: '商家与工艺', tone: 'amber' },
  { key: 'reference', label: '参考资料', tone: 'slate' },
]

// ==================== 画像与风格定位草稿 ====================
const draft = reactive<{
  mode: RenovationProfileIn['mode']
  grossAreaSqm: number
  usableAreaSqm: number
  layoutLabel: string
  styleTags: string[]
  styleNotes: string
  livingPriorities: string[]
  familySupportYuan: number
  reservePercent: number
}>({
  mode: 'planning',
  grossAreaSqm: 75,
  usableAreaSqm: 60,
  layoutLabel: '',
  styleTags: [],
  styleNotes: '',
  livingPriorities: [],
  familySupportYuan: 0,
  reservePercent: 10,
})

const customTagInput = ref('')
const newPriorityInput = ref('')

function syncDraftFromProfile(p: RenovationProfileOut) {
  draft.mode = p.mode
  draft.grossAreaSqm = Number(p.grossAreaSqm || 0)
  draft.usableAreaSqm = Number(p.usableAreaSqm || 0)
  draft.layoutLabel = p.layoutLabel || ''
  draft.styleTags = [...(p.styleTags ?? [])]
  draft.styleNotes = p.styleNotes || ''
  draft.livingPriorities = [...(p.livingPriorities ?? [])]
  draft.familySupportYuan = Number(p.familySupportYuan || 0)
  draft.reservePercent = Math.round((Number(p.reserveRatio ?? 0.1) || 0) * 1000) / 10
}

watch(
  () => props.profile,
  (p) => {
    syncDraftFromProfile(p)
  },
  { immediate: true, deep: true },
)

const isProfileDirty = computed(() => {
  const p = props.profile
  const origTags = p.styleTags ?? []
  const origPrio = p.livingPriorities ?? []
  const origReservePct = Math.round((Number(p.reserveRatio ?? 0.1) || 0) * 1000) / 10
  return (
    draft.mode !== p.mode ||
    Number(draft.grossAreaSqm || 0) !== Number(p.grossAreaSqm || 0) ||
    Number(draft.usableAreaSqm || 0) !== Number(p.usableAreaSqm || 0) ||
    draft.layoutLabel.trim() !== (p.layoutLabel || '').trim() ||
    draft.styleNotes.trim() !== (p.styleNotes || '').trim() ||
    Number(draft.familySupportYuan || 0) !== Number(p.familySupportYuan || 0) ||
    Number(draft.reservePercent || 0) !== origReservePct ||
    JSON.stringify(draft.styleTags) !== JSON.stringify(origTags) ||
    JSON.stringify(draft.livingPriorities) !== JSON.stringify(origPrio)
  )
})

const usableRatioText = computed(() => {
  if (!draft.grossAreaSqm || draft.grossAreaSqm <= 0 || !draft.usableAreaSqm || draft.usableAreaSqm <= 0) {
    return ''
  }
  const pct = (draft.usableAreaSqm / draft.grossAreaSqm) * 100
  return `得房率约 ${pct.toFixed(1)}%`
})

const customOnlyTags = computed(() =>
  draft.styleTags.filter((t) => !PRESET_STYLE_TAGS.includes(t)),
)

function togglePresetTag(tag: string) {
  const idx = draft.styleTags.indexOf(tag)
  if (idx >= 0) {
    draft.styleTags.splice(idx, 1)
  } else {
    draft.styleTags.push(tag)
  }
}

function addCustomTag() {
  const val = customTagInput.value.trim()
  if (!val) return
  if (!draft.styleTags.includes(val)) {
    draft.styleTags.push(val)
  }
  customTagInput.value = ''
}

function removeTag(tag: string) {
  draft.styleTags = draft.styleTags.filter((t) => t !== tag)
}

function addPriority() {
  const val = newPriorityInput.value.trim()
  if (!val) return
  draft.livingPriorities.push(val)
  newPriorityInput.value = ''
}

function removePriority(index: number) {
  draft.livingPriorities.splice(index, 1)
}

function movePriority(index: number, delta: -1 | 1) {
  const target = index + delta
  if (target < 0 || target >= draft.livingPriorities.length) return
  const next = [...draft.livingPriorities]
  const [moved] = next.splice(index, 1)
  next.splice(target, 0, moved)
  draft.livingPriorities = next
}

function handleSaveProfile() {
  const clampedReservePct = Math.min(50, Math.max(0, Number(draft.reservePercent) || 0))
  const payload: RenovationProfileIn = {
    mode: draft.mode,
    activeTier: props.profile.activeTier,
    grossAreaSqm: Math.max(0, Math.min(2000, Number(draft.grossAreaSqm) || 0)),
    usableAreaSqm: Math.max(0, Math.min(2000, Number(draft.usableAreaSqm) || 0)),
    layoutLabel: draft.layoutLabel.trim(),
    styleTags: draft.styleTags.map((s) => s.trim()).filter(Boolean),
    styleNotes: draft.styleNotes.trim(),
    livingPriorities: draft.livingPriorities.map((s) => s.trim()).filter(Boolean),
    familySupportYuan: Math.max(0, Number(draft.familySupportYuan) || 0),
    reserveRatio: Math.round(clampedReservePct * 10) / 1000,
    refHouseScenarioId: props.profile.refHouseScenarioId || '',
  }
  emit('saveProfile', payload)
}

function handleRevertProfile() {
  syncDraftFromProfile(props.profile)
}

// ==================== 灵感与尺寸笔记库 ====================
const activeNoteKind = ref<'all' | RenovationNoteOut['noteKind']>('all')
const noteSearch = ref('')

const noteKindCounts = computed(() => {
  const map: Record<string, number> = { style: 0, dimension: 0, vendor: 0, reference: 0 }
  for (const n of props.notes) {
    map[n.noteKind] = (map[n.noteKind] ?? 0) + 1
  }
  return map
})

const filteredNotes = computed(() => {
  const q = noteSearch.value.trim().toLowerCase()
  return props.notes.filter((n) => {
    if (activeNoteKind.value !== 'all' && n.noteKind !== activeNoteKind.value) return false
    if (!q) return true
    const hay = [n.title, n.tag, n.specValue, n.content, n.linkUrl].join(' ').toLowerCase()
    return hay.includes(q)
  })
})

function noteKindMeta(kind: RenovationNoteOut['noteKind']) {
  return NOTE_KIND_OPTIONS.find((o) => o.key === kind) ?? NOTE_KIND_OPTIONS[0]
}

function noteKindIcon(kind: RenovationNoteOut['noteKind']) {
  if (kind === 'dimension') return Ruler
  if (kind === 'vendor') return Store
  if (kind === 'reference') return BookOpen
  return Sparkles
}

function isSafeHttpUrl(url: string): boolean {
  if (!url) return false
  try {
    const parsed = new URL(url.trim())
    return parsed.protocol === 'http:' || parsed.protocol === 'https:'
  } catch {
    return false
  }
}

// 笔记新增/编辑弹窗
const noteModalOpen = ref(false)
const editingNoteId = ref<string | null>(null)
const noteFormError = ref('')

const noteForm = reactive<RenovationNotePayload>({
  noteKind: 'style',
  title: '',
  tag: '',
  specValue: '',
  content: '',
  linkUrl: '',
})

function openCreateNote() {
  editingNoteId.value = null
  noteFormError.value = ''
  noteForm.noteKind = activeNoteKind.value !== 'all' ? activeNoteKind.value : 'style'
  noteForm.title = ''
  noteForm.tag = ''
  noteForm.specValue = ''
  noteForm.content = ''
  noteForm.linkUrl = ''
  noteModalOpen.value = true
}

function openEditNote(note: RenovationNoteOut) {
  editingNoteId.value = note.id
  noteFormError.value = ''
  noteForm.noteKind = note.noteKind
  noteForm.title = note.title
  noteForm.tag = note.tag || ''
  noteForm.specValue = note.specValue || ''
  noteForm.content = note.content || ''
  noteForm.linkUrl = note.linkUrl || ''
  noteModalOpen.value = true
}

function closeNoteModal() {
  noteModalOpen.value = false
  noteFormError.value = ''
}

function submitNoteForm() {
  const title = noteForm.title.trim()
  if (!title) {
    noteFormError.value = '请填写笔记标题'
    return
  }
  const payload: RenovationNotePayload = {
    noteKind: noteForm.noteKind,
    title,
    tag: noteForm.tag.trim(),
    specValue: noteForm.specValue.trim(),
    content: noteForm.content.trim(),
    linkUrl: noteForm.linkUrl.trim(),
  }
  if (editingNoteId.value) {
    emit('updateNote', editingNoteId.value, payload)
  } else {
    emit('createNote', payload)
  }
  noteModalOpen.value = false
}

function handleDeleteNote(note: RenovationNoteOut) {
  if (!window.confirm(`确定删除笔记「${note.title}」吗？`)) return
  emit('deleteNote', note.id)
}
</script>

<template>
  <div class="space-y-5">
    <!-- 上半部分：风格定位、户型尺寸与核心居住诉求 -->
    <SurfaceCard>
      <div class="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between pb-4 border-b border-border/70">
        <div>
          <div class="flex items-center gap-2">
            <Compass class="h-4 w-4 text-pine shrink-0" />
            <h2 class="text-base font-semibold text-ink">风格定位与户型需求蓝图</h2>
            <StatusBadge v-if="isProfileDirty" tone="amber" dot>有未保存修改</StatusBadge>
          </div>
          <p class="text-xs text-ink-secondary mt-1">
            先定清「喜欢什么风格、哪些居住体验不能妥协、目标户型大致多大」，后续挑家具与谈施工才不容易跑偏。
          </p>
        </div>

        <div class="flex flex-wrap items-center gap-2 shrink-0">
          <button
            v-if="isProfileDirty"
            type="button"
            :disabled="busy"
            class="inline-flex items-center gap-1.5 rounded-lg border border-border px-3 py-1.5 text-xs text-ink-secondary hover:bg-surface-muted disabled:opacity-50 cursor-pointer"
            @click="handleRevertProfile"
          >
            <RotateCcw class="h-3.5 w-3.5" />
            <span>撤销</span>
          </button>
          <button
            type="button"
            :disabled="busy || !isProfileDirty"
            class="inline-flex items-center gap-1.5 rounded-lg bg-pine text-surface px-3.5 py-1.5 text-xs font-medium hover:bg-pine/90 disabled:opacity-45 transition-colors cursor-pointer"
            @click="handleSaveProfile"
          >
            <Save class="h-3.5 w-3.5" />
            <span>保存定位配置</span>
          </button>
        </div>
      </div>

      <div class="mt-4 grid grid-cols-1 lg:grid-cols-12 gap-5">
        <!-- 左栏：户型与预算基线参数 -->
        <div class="lg:col-span-5 space-y-4">
          <div class="rounded-xl border border-border/80 bg-canvas/55 p-4 space-y-3.5">
            <div class="flex items-center justify-between gap-2">
              <div class="flex items-center gap-1.5 text-xs font-semibold text-ink">
                <Home class="h-3.5 w-3.5 text-pine" />
                <span>目标户型与测算口径</span>
              </div>
              <!-- 当前阶段切换 -->
              <div class="inline-flex rounded-lg border border-border bg-surface p-0.5 text-[11px]">
                <button
                  type="button"
                  class="rounded-md px-2 py-0.5 transition-colors cursor-pointer"
                  :class="
                    draft.mode === 'planning'
                      ? 'bg-pine-soft text-pine font-medium'
                      : 'text-ink-muted hover:text-ink'
                  "
                  @click="draft.mode = 'planning'"
                >
                  筹备规划
                </button>
                <button
                  type="button"
                  class="rounded-md px-2 py-0.5 transition-colors cursor-pointer"
                  :class="
                    draft.mode === 'active'
                      ? 'bg-amber-soft text-amber font-medium'
                      : 'text-ink-muted hover:text-ink'
                  "
                  @click="draft.mode = 'active'"
                >
                  施工执行
                </button>
              </div>
            </div>

            <label class="block text-xs">
              <span class="font-medium text-ink-secondary">目标户型说明</span>
              <input
                v-model="draft.layoutLabel"
                type="text"
                placeholder="例如：两房一厅一卫（毛坯参考）"
                class="mt-1 w-full rounded-lg border border-border bg-surface px-3 py-2 text-xs text-ink placeholder:text-ink-muted focus:outline-none focus:border-pine"
              />
            </label>

            <div class="grid grid-cols-2 gap-3">
              <label class="block text-xs">
                <span class="font-medium text-ink-secondary">建筑面积（㎡）</span>
                <input
                  v-model.number="draft.grossAreaSqm"
                  type="number"
                  min="0"
                  max="2000"
                  step="0.5"
                  class="mt-1 w-full rounded-lg border border-border bg-surface px-3 py-2 text-xs text-ink num focus:outline-none focus:border-pine"
                />
              </label>
              <label class="block text-xs">
                <div class="flex items-center justify-between gap-1">
                  <span class="font-medium text-ink-secondary">套内面积（㎡）</span>
                  <span v-if="usableRatioText" class="num text-[11px] text-pine">{{ usableRatioText }}</span>
                </div>
                <input
                  v-model.number="draft.usableAreaSqm"
                  type="number"
                  min="0"
                  max="2000"
                  step="0.5"
                  class="mt-1 w-full rounded-lg border border-border bg-surface px-3 py-2 text-xs text-ink num focus:outline-none focus:border-pine"
                />
              </label>
            </div>

            <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <label class="block text-xs">
                <span class="font-medium text-ink-secondary">家人支持预估（元）</span>
                <input
                  v-model.number="draft.familySupportYuan"
                  type="number"
                  min="0"
                  step="1000"
                  placeholder="0"
                  class="mt-1 w-full rounded-lg border border-border bg-surface px-3 py-2 text-xs text-ink num focus:outline-none focus:border-pine"
                />
              </label>
              <div class="text-xs">
                <div class="flex items-center justify-between gap-1">
                  <span class="font-medium text-ink-secondary">备用金比例（%）</span>
                  <div class="flex items-center gap-1">
                    <button
                      v-for="pct in [5, 10, 15]"
                      :key="pct"
                      type="button"
                      class="rounded px-1.5 py-0.5 text-[10.5px] num transition-colors cursor-pointer"
                      :class="
                        draft.reservePercent === pct
                          ? 'bg-pine-soft text-pine font-medium'
                          : 'bg-surface-muted text-ink-muted hover:text-ink'
                      "
                      @click="draft.reservePercent = pct"
                    >
                      {{ pct }}%
                    </button>
                  </div>
                </div>
                <input
                  v-model.number="draft.reservePercent"
                  type="number"
                  min="0"
                  max="50"
                  step="1"
                  class="mt-1 w-full rounded-lg border border-border bg-surface px-3 py-2 text-xs text-ink num focus:outline-none focus:border-pine"
                />
              </div>
            </div>
          </div>

          <!-- 核心居住诉求 -->
          <div class="rounded-xl border border-border/80 bg-canvas/55 p-4 space-y-3">
            <div class="flex items-center justify-between">
              <span class="text-xs font-semibold text-ink">核心居住诉求（不可妥协清单）</span>
              <span class="num text-[11px] text-ink-muted">{{ draft.livingPriorities.length }} 项</span>
            </div>

            <ul v-if="draft.livingPriorities.length > 0" class="space-y-1.5">
              <li
                v-for="(prio, idx) in draft.livingPriorities"
                :key="`${idx}-${prio}`"
                class="group flex items-center justify-between gap-2 rounded-lg border border-border/70 bg-surface px-3 py-2 text-xs"
              >
                <div class="flex items-center gap-2 min-w-0">
                  <span class="h-5 w-5 rounded-full bg-pine-soft text-pine text-[11px] font-semibold num flex items-center justify-center shrink-0">
                    {{ idx + 1 }}
                  </span>
                  <span class="text-ink break-words">{{ prio }}</span>
                </div>
                <div class="flex items-center gap-0.5 shrink-0">
                  <button
                    type="button"
                    :disabled="idx === 0"
                    class="h-6 w-6 rounded flex items-center justify-center text-ink-muted hover:text-ink hover:bg-surface-muted disabled:opacity-25 cursor-pointer"
                    title="上移"
                    @click="movePriority(idx, -1)"
                  >
                    <ArrowUp class="h-3 w-3" />
                  </button>
                  <button
                    type="button"
                    :disabled="idx === draft.livingPriorities.length - 1"
                    class="h-6 w-6 rounded flex items-center justify-center text-ink-muted hover:text-ink hover:bg-surface-muted disabled:opacity-25 cursor-pointer"
                    title="下移"
                    @click="movePriority(idx, 1)"
                  >
                    <ArrowDown class="h-3 w-3" />
                  </button>
                  <button
                    type="button"
                    class="h-6 w-6 rounded flex items-center justify-center text-ink-muted hover:text-rust hover:bg-rust-soft cursor-pointer"
                    title="移除"
                    @click="removePriority(idx)"
                  >
                    <X class="h-3.5 w-3.5" />
                  </button>
                </div>
              </li>
            </ul>
            <p v-else class="text-xs text-ink-muted py-2">暂未填写居住诉求，可在下方快速添加。</p>

            <form class="flex items-center gap-2" @submit.prevent="addPriority">
              <input
                v-model="newPriorityInput"
                type="text"
                placeholder="新增一条核心诉求，如：厨房台面高低分区…"
                class="flex-1 min-w-0 rounded-lg border border-border bg-surface px-3 py-1.5 text-xs text-ink placeholder:text-ink-muted focus:outline-none focus:border-pine"
              />
              <button
                type="submit"
                :disabled="!newPriorityInput.trim()"
                class="inline-flex items-center gap-1 rounded-lg border border-pine/30 bg-pine-soft px-2.5 py-1.5 text-xs font-medium text-pine hover:bg-pine hover:text-surface disabled:opacity-40 transition-colors cursor-pointer shrink-0"
              >
                <Plus class="h-3.5 w-3.5" />
                <span>添加</span>
              </button>
            </form>
          </div>
        </div>

        <!-- 右栏：偏好风格标签 + 整体基调笔记 -->
        <div class="lg:col-span-7 space-y-4">
          <div class="rounded-xl border border-border/80 bg-canvas/55 p-4 space-y-3">
            <div class="flex items-center justify-between gap-2">
              <span class="text-xs font-semibold text-ink">偏好风格关键词</span>
              <span class="num text-[11px] text-ink-muted">已选 {{ draft.styleTags.length }} 个</span>
            </div>

            <!-- 预设风格胶囊 -->
            <div class="flex flex-wrap gap-1.5">
              <button
                v-for="tag in PRESET_STYLE_TAGS"
                :key="tag"
                type="button"
                class="rounded-full px-3 py-1 text-xs border transition-colors cursor-pointer"
                :class="
                  draft.styleTags.includes(tag)
                    ? 'border-pine bg-pine-soft text-pine font-medium'
                    : 'border-border bg-surface text-ink-secondary hover:border-border-strong hover:text-ink'
                "
                @click="togglePresetTag(tag)"
              >
                {{ draft.styleTags.includes(tag) ? `✓ ${tag}` : tag }}
              </button>

              <!-- 自定义标签展示 -->
              <span
                v-for="tag in customOnlyTags"
                :key="tag"
                class="inline-flex items-center gap-1 rounded-full border border-pine bg-pine-soft px-3 py-1 text-xs font-medium text-pine"
              >
                <span>{{ tag }}</span>
                <button
                  type="button"
                  class="hover:text-rust cursor-pointer"
                  title="移除标签"
                  @click="removeTag(tag)"
                >
                  <X class="h-3 w-3" />
                </button>
              </span>
            </div>

            <form class="flex items-center gap-2 pt-1" @submit.prevent="addCustomTag">
              <input
                v-model="customTagInput"
                type="text"
                placeholder="输入自定义风格词，如：浅胡桃木、无主灯克制版…"
                class="flex-1 min-w-0 rounded-lg border border-border bg-surface px-3 py-1.5 text-xs text-ink placeholder:text-ink-muted focus:outline-none focus:border-pine"
              />
              <button
                type="submit"
                :disabled="!customTagInput.trim()"
                class="inline-flex items-center gap-1 rounded-lg border border-border bg-surface px-3 py-1.5 text-xs text-ink-secondary hover:text-ink hover:bg-surface-muted disabled:opacity-40 cursor-pointer shrink-0"
              >
                <Plus class="h-3.5 w-3.5" />
                <span>加标签</span>
              </button>
            </form>
          </div>

          <div class="rounded-xl border border-border/80 bg-canvas/55 p-4 space-y-2">
            <label class="block">
              <span class="text-xs font-semibold text-ink">整体风格与用材基调说明</span>
              <p class="text-[11px] text-ink-muted mt-0.5">
                写下地面/墙面/木门/柜体配色方向，以及明确「不做哪些花哨造型」。
              </p>
              <textarea
                v-model="draft.styleNotes"
                rows="7"
                placeholder="例如：全屋通铺浅暖色柔光砖、大白墙配原木色木门与定制柜体；不做复杂吊顶与背景墙，把预算集中在水电、防水和实用收纳…"
                class="mt-2 w-full rounded-lg border border-border bg-surface px-3.5 py-2.5 text-xs leading-relaxed text-ink placeholder:text-ink-muted focus:outline-none focus:border-pine"
              />
            </label>
          </div>
        </div>
      </div>
    </SurfaceCard>

    <!-- 下半部分：风格灵感 / 尺寸规范 / 商家工艺 / 参考资料卡片 -->
    <SurfaceCard>
      <div class="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 class="text-base font-semibold text-ink">尺寸规范、工艺与灵感资料库</h2>
          <p class="text-xs text-ink-secondary mt-0.5">
            把关键人体工学尺寸、配色比例、施工模式对比和参考帖子集中备忘，量房和选品随时翻看。
            <span class="num text-ink-muted ml-1">（共 {{ notes.length }} 条）</span>
          </p>
        </div>
        <button
          type="button"
          :disabled="busy"
          class="inline-flex items-center justify-center gap-1.5 rounded-lg bg-pine text-surface px-3.5 py-2 text-xs font-medium hover:bg-pine/90 disabled:opacity-50 transition-colors cursor-pointer shrink-0"
          @click="openCreateNote"
        >
          <Plus class="h-3.5 w-3.5" />
          <span>新增笔记</span>
        </button>
      </div>

      <!-- 筛选条 -->
      <div class="mt-4 flex flex-col gap-2.5 lg:flex-row lg:items-center lg:justify-between">
        <div class="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            class="rounded-full px-3 py-1 text-xs border transition-colors cursor-pointer"
            :class="
              activeNoteKind === 'all'
                ? 'border-pine bg-pine-soft text-pine font-medium'
                : 'border-border bg-surface text-ink-secondary hover:text-ink'
            "
            @click="activeNoteKind = 'all'"
          >
            全部 <span class="num opacity-75">({{ notes.length }})</span>
          </button>
          <button
            v-for="opt in NOTE_KIND_OPTIONS"
            :key="opt.key"
            type="button"
            class="rounded-full px-3 py-1 text-xs border transition-colors cursor-pointer"
            :class="
              activeNoteKind === opt.key
                ? 'border-pine bg-pine-soft text-pine font-medium'
                : 'border-border bg-surface text-ink-secondary hover:text-ink'
            "
            @click="activeNoteKind = opt.key"
          >
            {{ opt.label }} <span class="num opacity-75">({{ noteKindCounts[opt.key] ?? 0 }})</span>
          </button>
        </div>

        <div class="relative w-full lg:w-64">
          <Search class="h-3.5 w-3.5 text-ink-muted absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
          <input
            v-model="noteSearch"
            type="text"
            placeholder="搜索笔记标题、参数或正文…"
            class="w-full rounded-lg border border-border bg-canvas/60 pl-8 pr-3 py-1.5 text-xs text-ink placeholder:text-ink-muted focus:outline-none focus:border-pine"
          />
        </div>
      </div>

      <!-- 笔记网格 -->
      <div
        v-if="filteredNotes.length === 0"
        class="mt-4 rounded-xl border border-dashed border-border bg-canvas/40 p-8 text-center"
      >
        <p class="text-sm text-ink-secondary">当前筛选条件下没有匹配的笔记资料</p>
        <button
          type="button"
          class="mt-2 text-xs text-pine hover:underline cursor-pointer"
          @click="activeNoteKind = 'all'; noteSearch = ''"
        >
          查看全部笔记
        </button>
      </div>

      <div v-else class="mt-4 grid grid-cols-1 md:grid-cols-2 gap-4">
        <article
          v-for="note in filteredNotes"
          :key="note.id"
          class="rounded-xl border border-border bg-canvas/45 p-4 flex flex-col justify-between gap-3 hover:border-border-strong transition-colors"
        >
          <div class="space-y-2.5">
            <div class="flex items-start justify-between gap-2">
              <div class="flex flex-wrap items-center gap-1.5">
                <StatusBadge :tone="noteKindMeta(note.noteKind).tone">
                  <component :is="noteKindIcon(note.noteKind)" class="h-3 w-3" />
                  <span>{{ noteKindMeta(note.noteKind).label }}</span>
                </StatusBadge>
                <StatusBadge v-if="note.tag" tone="slate">{{ note.tag }}</StatusBadge>
              </div>
              <div class="flex items-center gap-1 shrink-0">
                <button
                  type="button"
                  class="h-7 w-7 rounded-md flex items-center justify-center text-ink-muted hover:text-ink hover:bg-surface-muted cursor-pointer"
                  title="编辑"
                  @click="openEditNote(note)"
                >
                  <Pencil class="h-3.5 w-3.5" />
                </button>
                <button
                  type="button"
                  class="h-7 w-7 rounded-md flex items-center justify-center text-ink-muted hover:text-rust hover:bg-rust-soft cursor-pointer"
                  title="删除"
                  @click="handleDeleteNote(note)"
                >
                  <Trash2 class="h-3.5 w-3.5" />
                </button>
              </div>
            </div>

            <h3 class="text-sm font-semibold text-ink leading-snug">{{ note.title }}</h3>

            <div
              v-if="note.specValue"
              class="inline-flex items-center gap-1.5 rounded-lg bg-surface border border-border/80 px-2.5 py-1 text-xs font-medium text-pine num"
            >
              <span>核心口径：{{ note.specValue }}</span>
            </div>

            <p v-if="note.content" class="text-xs text-ink-secondary leading-relaxed whitespace-pre-line">
              {{ note.content }}
            </p>
          </div>

          <div v-if="isSafeHttpUrl(note.linkUrl)" class="pt-2 border-t border-border/60">
            <a
              :href="note.linkUrl.trim()"
              target="_blank"
              rel="noopener noreferrer"
              class="inline-flex items-center gap-1 text-xs font-medium text-pine hover:underline"
            >
              <ExternalLink class="h-3.5 w-3.5" />
              <span>打开参考链接</span>
            </a>
          </div>
        </article>
      </div>
    </SurfaceCard>

    <!-- 笔记新增 / 编辑弹窗 -->
    <Teleport to="body">
      <div v-if="noteModalOpen" class="fixed inset-0 z-50 flex items-center justify-center p-4">
        <div class="fixed inset-0 bg-ink/35 backdrop-blur-[1px]" @click="closeNoteModal" />
        <div class="relative z-10 w-full max-w-lg rounded-2xl border border-border bg-surface shadow-xl overflow-hidden">
          <div class="px-5 py-4 border-b border-border flex items-center justify-between">
            <h3 class="text-base font-semibold text-ink">{{ editingNoteId ? '编辑规划笔记' : '新增规划笔记' }}</h3>
            <button
              type="button"
              class="h-8 w-8 rounded-lg flex items-center justify-center text-ink-muted hover:bg-surface-muted cursor-pointer"
              @click="closeNoteModal"
            >
              <X class="h-4 w-4" />
            </button>
          </div>

          <form class="p-5 space-y-3.5 max-h-[78vh] overflow-y-auto" @submit.prevent="submitNoteForm">
            <div v-if="noteFormError" class="rounded-lg bg-rust-soft px-3 py-2 text-xs text-rust">
              {{ noteFormError }}
            </div>

            <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <label class="block text-xs">
                <span class="font-medium text-ink-secondary">笔记分类</span>
                <select
                  v-model="noteForm.noteKind"
                  class="mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
                >
                  <option v-for="opt in NOTE_KIND_OPTIONS" :key="opt.key" :value="opt.key">
                    {{ opt.label }}
                  </option>
                </select>
              </label>

              <label class="block text-xs">
                <span class="font-medium text-ink-secondary">短标签（可选）</span>
                <input
                  v-model="noteForm.tag"
                  type="text"
                  placeholder="例如：厨房动线、配色比例、合同付款"
                  class="mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
                />
              </label>
            </div>

            <label class="block text-xs">
              <span class="font-medium text-ink-secondary">标题 *</span>
              <input
                v-model="noteForm.title"
                type="text"
                placeholder="例如：厨房台面高度与冰箱嵌入式预留规范"
                class="mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
              />
            </label>

            <label class="block text-xs">
              <span class="font-medium text-ink-secondary">关键尺寸 / 核心结论（高亮展示）</span>
              <input
                v-model="noteForm.specValue"
                type="text"
                placeholder="例如：洗菜区 88cm / 炒菜区 80cm / 进深 60cm"
                class="mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
              />
            </label>

            <label class="block text-xs">
              <span class="font-medium text-ink-secondary">详细内容</span>
              <textarea
                v-model="noteForm.content"
                rows="5"
                placeholder="可分点记录要点、尺寸细节、材质要求或对比结论…"
                class="mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs leading-relaxed text-ink focus:outline-none focus:border-pine"
              />
            </label>

            <label class="block text-xs">
              <span class="font-medium text-ink-secondary">参考链接（可选，需以 http:// 或 https:// 开头）</span>
              <input
                v-model="noteForm.linkUrl"
                type="url"
                placeholder="https://..."
                class="mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
              />
            </label>

            <div class="pt-2 flex items-center justify-end gap-2">
              <button
                type="button"
                class="rounded-lg border border-border px-3.5 py-2 text-xs text-ink-secondary hover:bg-surface-muted cursor-pointer"
                @click="closeNoteModal"
              >
                取消
              </button>
              <button
                type="submit"
                :disabled="busy"
                class="rounded-lg bg-pine text-surface px-4 py-2 text-xs font-medium hover:bg-pine/90 disabled:opacity-50 cursor-pointer"
              >
                保存笔记
              </button>
            </div>
          </form>
        </div>
      </div>
    </Teleport>
  </div>
</template>
