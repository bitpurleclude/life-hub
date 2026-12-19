<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import {
  AlertOctagon,
  AlertTriangle,
  CheckCircle2,
  Circle,
  Lightbulb,
  Pencil,
  Plus,
  Search,
  Trash2,
  X,
} from 'lucide-vue-next'
import SurfaceCard from '@/components/ui/SurfaceCard.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'

export type PitfallSeverity = 'redline' | 'important' | 'tip'

export interface PitfallPayload {
  category: string
  title: string
  pitfall: string
  strategy: string
  severity: PitfallSeverity
  checked: boolean
  tags: string[]
  note: string
}

export interface PitfallRecord extends PitfallPayload {
  id: string
}

export interface PitfallCategoryOption {
  key: string
  label: string
}

const props = withDefaults(
  defineProps<{
    items: PitfallRecord[]
    categories: PitfallCategoryOption[]
    title?: string
    subtitle?: string
    addLabel?: string
    busy?: boolean
  }>(),
  {
    title: '避坑与注意点库',
    subtitle: '把容易踩坑的细节提前沉淀下来，随时检索、补充并标记已掌握。',
    addLabel: '新增注意点',
    busy: false,
  },
)

const emit = defineEmits<{
  create: [payload: PitfallPayload]
  update: [id: string, payload: PitfallPayload]
  delete: [id: string]
  toggleCheck: [item: PitfallRecord]
}>()

const searchQuery = ref('')
const activeCategory = ref<string>('all')
const activeSeverity = ref<'all' | PitfallSeverity>('all')
const activeStatus = ref<'all' | 'todo' | 'done'>('all')

const modalOpen = ref(false)
const editingId = ref<string | null>(null)
const formError = ref('')

const form = reactive<{
  category: string
  title: string
  pitfall: string
  strategy: string
  severity: PitfallSeverity
  checked: boolean
  tagsText: string
  note: string
}>({
  category: '',
  title: '',
  pitfall: '',
  strategy: '',
  severity: 'important',
  checked: false,
  tagsText: '',
  note: '',
})

const categoryLabelMap = computed(() => {
  const m: Record<string, string> = {}
  for (const c of props.categories) m[c.key] = c.label
  return m
})

function categoryLabel(key: string): string {
  return categoryLabelMap.value[key] || key
}

const categoryCounts = computed(() => {
  const counts: Record<string, number> = {}
  for (const it of props.items) {
    counts[it.category] = (counts[it.category] ?? 0) + 1
  }
  return counts
})

const filteredItems = computed(() => {
  const q = searchQuery.value.trim().toLowerCase()
  const severityRank: Record<PitfallSeverity, number> = { redline: 0, important: 1, tip: 2 }
  return props.items
    .filter((it) => {
      if (activeCategory.value !== 'all' && it.category !== activeCategory.value) return false
      if (activeSeverity.value !== 'all' && it.severity !== activeSeverity.value) return false
      if (activeStatus.value === 'todo' && it.checked) return false
      if (activeStatus.value === 'done' && !it.checked) return false
      if (!q) return true
      const hay = [it.title, it.pitfall, it.strategy, it.note, categoryLabel(it.category), ...it.tags]
        .join(' ')
        .toLowerCase()
      return hay.includes(q)
    })
    .sort((a, b) => {
      if (a.checked !== b.checked) return a.checked ? 1 : -1
      return severityRank[a.severity] - severityRank[b.severity]
    })
})

const stats = computed(() => {
  const total = props.items.length
  const redline = props.items.filter((i) => i.severity === 'redline').length
  const checked = props.items.filter((i) => i.checked).length
  return { total, redline, checked }
})

function severityMeta(s: PitfallSeverity) {
  if (s === 'redline') return { label: '红线必防', tone: 'rust' as const, icon: AlertOctagon }
  if (s === 'important') return { label: '重点注意', tone: 'amber' as const, icon: AlertTriangle }
  return { label: '优化经验', tone: 'indigo' as const, icon: Lightbulb }
}

function openCreate() {
  editingId.value = null
  formError.value = ''
  form.category = activeCategory.value !== 'all' ? activeCategory.value : (props.categories[0]?.key ?? '')
  form.title = ''
  form.pitfall = ''
  form.strategy = ''
  form.severity = 'important'
  form.checked = false
  form.tagsText = ''
  form.note = ''
  modalOpen.value = true
}

function openEdit(item: PitfallRecord) {
  editingId.value = item.id
  formError.value = ''
  form.category = item.category
  form.title = item.title
  form.pitfall = item.pitfall
  form.strategy = item.strategy
  form.severity = item.severity
  form.checked = item.checked
  form.tagsText = item.tags.join('、')
  form.note = item.note
  modalOpen.value = true
}

function closeModal() {
  modalOpen.value = false
  formError.value = ''
}

function submitForm() {
  const title = form.title.trim()
  const pitfall = form.pitfall.trim()
  const strategy = form.strategy.trim()
  if (!title) {
    formError.value = '请填写注意点标题'
    return
  }
  if (!pitfall && !strategy) {
    formError.value = '请至少填写「坑点说明」或「应对策略」中的一项'
    return
  }
  const tags = form.tagsText
    .split(/[,，、\s]+/)
    .map((s) => s.trim())
    .filter(Boolean)
  const payload: PitfallPayload = {
    category: form.category || props.categories[0]?.key || '其他',
    title,
    pitfall,
    strategy,
    severity: form.severity,
    checked: form.checked,
    tags,
    note: form.note.trim(),
  }
  if (editingId.value) {
    emit('update', editingId.value, payload)
  } else {
    emit('create', payload)
  }
  modalOpen.value = false
}

function handleDelete(item: PitfallRecord) {
  if (!window.confirm(`确定删除「${item.title}」吗？`)) return
  emit('delete', item.id)
}
</script>

<template>
  <div class="space-y-4">
    <!-- 顶部栏与筛选 -->
    <SurfaceCard>
      <div class="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 class="text-base font-semibold text-ink">{{ title }}</h2>
          <p class="text-xs text-ink-secondary mt-0.5">
            {{ subtitle }}
            <span class="num text-ink-muted ml-1">
              （共 {{ stats.total }} 条 · 红线 {{ stats.redline }} 条 · 已掌握 {{ stats.checked }}/{{ stats.total }}）
            </span>
          </p>
        </div>
        <button
          type="button"
          :disabled="busy"
          class="inline-flex items-center justify-center gap-1.5 rounded-lg bg-pine text-surface px-3.5 py-2 text-xs font-medium hover:bg-pine/90 disabled:opacity-50 transition-colors cursor-pointer shrink-0"
          @click="openCreate"
        >
          <Plus class="h-3.5 w-3.5" />
          <span>{{ addLabel }}</span>
        </button>
      </div>

      <!-- 搜索 + 级别 + 状态 -->
      <div class="mt-4 flex flex-col gap-2.5 lg:flex-row lg:items-center lg:justify-between">
        <div class="relative flex-1 max-w-md">
          <Search class="h-4 w-4 text-ink-muted absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
          <input
            v-model="searchQuery"
            type="text"
            placeholder="搜索标题、坑点、策略或标签…"
            class="w-full rounded-lg border border-border bg-canvas/60 pl-9 pr-3 py-1.5 text-xs text-ink placeholder:text-ink-muted focus:outline-none focus:border-pine"
          />
        </div>

        <div class="flex flex-wrap items-center gap-2">
          <div class="inline-flex rounded-lg border border-border bg-canvas/60 p-0.5 text-xs">
            <button
              v-for="opt in [
                { key: 'all', label: '全部级别' },
                { key: 'redline', label: '红线必防' },
                { key: 'important', label: '重点注意' },
                { key: 'tip', label: '优化经验' },
              ] as const"
              :key="opt.key"
              type="button"
              class="rounded-md px-2.5 py-1 transition-colors cursor-pointer"
              :class="
                activeSeverity === opt.key
                  ? 'bg-surface text-ink font-medium shadow-2xs'
                  : 'text-ink-secondary hover:text-ink'
              "
              @click="activeSeverity = opt.key"
            >
              {{ opt.label }}
            </button>
          </div>

          <div class="inline-flex rounded-lg border border-border bg-canvas/60 p-0.5 text-xs">
            <button
              v-for="opt in [
                { key: 'all', label: '全部' },
                { key: 'todo', label: '待消化' },
                { key: 'done', label: '已掌握' },
              ] as const"
              :key="opt.key"
              type="button"
              class="rounded-md px-2.5 py-1 transition-colors cursor-pointer"
              :class="
                activeStatus === opt.key
                  ? 'bg-surface text-ink font-medium shadow-2xs'
                  : 'text-ink-secondary hover:text-ink'
              "
              @click="activeStatus = opt.key"
            >
              {{ opt.label }}
            </button>
          </div>
        </div>
      </div>

      <!-- 分类胶囊 -->
      <div class="mt-3 flex flex-wrap items-center gap-1.5">
        <button
          type="button"
          class="rounded-full px-3 py-1 text-xs transition-colors cursor-pointer border"
          :class="
            activeCategory === 'all'
              ? 'border-pine bg-pine-soft text-pine font-medium'
              : 'border-border bg-surface text-ink-secondary hover:text-ink'
          "
          @click="activeCategory = 'all'"
        >
          全部分类 <span class="num opacity-75">({{ items.length }})</span>
        </button>
        <button
          v-for="cat in categories"
          :key="cat.key"
          type="button"
          class="rounded-full px-3 py-1 text-xs transition-colors cursor-pointer border"
          :class="
            activeCategory === cat.key
              ? 'border-pine bg-pine-soft text-pine font-medium'
              : 'border-border bg-surface text-ink-secondary hover:text-ink'
          "
          @click="activeCategory = cat.key"
        >
          {{ cat.label }}
          <span class="num opacity-75">({{ categoryCounts[cat.key] ?? 0 }})</span>
        </button>
      </div>
    </SurfaceCard>

    <!-- 卡片列表 -->
    <div v-if="filteredItems.length === 0" class="rounded-xl border border-dashed border-border bg-surface/60 p-8 text-center">
      <p class="text-sm text-ink-secondary">当前筛选条件下没有匹配的避坑条目</p>
      <button
        type="button"
        class="mt-2 text-xs text-pine hover:underline cursor-pointer"
        @click="activeCategory = 'all'; activeSeverity = 'all'; activeStatus = 'all'; searchQuery = ''"
      >
        重置筛选条件
      </button>
    </div>

    <div v-else class="grid grid-cols-1 md:grid-cols-2 gap-4">
      <article
        v-for="item in filteredItems"
        :key="item.id"
        class="rounded-xl border bg-surface p-4 shadow-[var(--shadow-card)] transition-all flex flex-col justify-between gap-3"
        :class="
          item.checked
            ? 'border-border/70 opacity-80'
            : item.severity === 'redline'
              ? 'border-rust/35'
              : 'border-border'
        "
      >
        <div class="space-y-2.5">
          <div class="flex items-start justify-between gap-2">
            <div class="flex flex-wrap items-center gap-1.5">
              <StatusBadge :tone="severityMeta(item.severity).tone" dot>
                {{ severityMeta(item.severity).label }}
              </StatusBadge>
              <StatusBadge tone="slate">{{ categoryLabel(item.category) }}</StatusBadge>
            </div>
            <div class="flex items-center gap-1 shrink-0">
              <button
                type="button"
                class="h-7 w-7 rounded-md flex items-center justify-center text-ink-muted hover:text-ink hover:bg-surface-muted transition-colors cursor-pointer"
                title="编辑"
                @click="openEdit(item)"
              >
                <Pencil class="h-3.5 w-3.5" />
              </button>
              <button
                type="button"
                class="h-7 w-7 rounded-md flex items-center justify-center text-ink-muted hover:text-rust hover:bg-rust-soft transition-colors cursor-pointer"
                title="删除"
                @click="handleDelete(item)"
              >
                <Trash2 class="h-3.5 w-3.5" />
              </button>
            </div>
          </div>

          <h3
            class="text-sm font-semibold leading-snug"
            :class="item.checked ? 'text-ink-secondary line-through' : 'text-ink'"
          >
            {{ item.title }}
          </h3>

          <div v-if="item.pitfall" class="rounded-lg bg-rust-soft/50 border border-rust/15 px-3 py-2 text-xs leading-relaxed">
            <span class="font-semibold text-rust">坑点：</span>
            <span class="text-ink-secondary">{{ item.pitfall }}</span>
          </div>

          <div v-if="item.strategy" class="rounded-lg bg-pine-soft/55 border border-pine/15 px-3 py-2 text-xs leading-relaxed">
            <span class="font-semibold text-pine">应对：</span>
            <span class="text-ink">{{ item.strategy }}</span>
          </div>

          <p v-if="item.note" class="text-[11.5px] text-ink-muted leading-relaxed">
            备注：{{ item.note }}
          </p>
        </div>

        <div class="pt-2 border-t border-border/60 flex items-center justify-between gap-2">
          <div class="flex flex-wrap gap-1 min-w-0">
            <span
              v-for="tag in item.tags"
              :key="tag"
              class="rounded bg-surface-muted px-1.5 py-0.5 text-[11px] text-ink-muted"
            >
              #{{ tag }}
            </span>
          </div>
          <button
            type="button"
            :disabled="busy"
            class="inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1 text-xs font-medium transition-colors shrink-0 cursor-pointer"
            :class="
              item.checked
                ? 'bg-pine-soft text-pine'
                : 'border border-border bg-canvas/70 text-ink-secondary hover:border-pine/40 hover:text-pine'
            "
            @click="emit('toggleCheck', item)"
          >
            <CheckCircle2 v-if="item.checked" class="h-3.5 w-3.5" />
            <Circle v-else class="h-3.5 w-3.5" />
            <span>{{ item.checked ? '已掌握' : '标记已掌握' }}</span>
          </button>
        </div>
      </article>
    </div>

    <!-- 新增 / 编辑弹窗 -->
    <Teleport to="body">
      <div v-if="modalOpen" class="fixed inset-0 z-50 flex items-center justify-center p-4">
        <div class="fixed inset-0 bg-ink/35 backdrop-blur-[1px]" @click="closeModal" />
        <div class="relative z-10 w-full max-w-lg rounded-2xl border border-border bg-surface shadow-xl overflow-hidden">
          <div class="px-5 py-4 border-b border-border flex items-center justify-between">
            <h3 class="text-base font-semibold text-ink">{{ editingId ? '编辑注意点' : addLabel }}</h3>
            <button
              type="button"
              class="h-8 w-8 rounded-lg flex items-center justify-center text-ink-muted hover:bg-surface-muted cursor-pointer"
              @click="closeModal"
            >
              <X class="h-4 w-4" />
            </button>
          </div>
          <form class="p-5 space-y-3.5 max-h-[75vh] overflow-y-auto" @submit.prevent="submitForm">
            <div v-if="formError" class="rounded-lg bg-rust-soft px-3 py-2 text-xs text-rust">
              {{ formError }}
            </div>
            <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <label class="block text-xs">
                <span class="font-medium text-ink-secondary">所属分类</span>
                <select
                  v-model="form.category"
                  class="mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
                >
                  <option v-for="c in categories" :key="c.key" :value="c.key">{{ c.label }}</option>
                </select>
              </label>
              <label class="block text-xs">
                <span class="font-medium text-ink-secondary">重要级别</span>
                <select
                  v-model="form.severity"
                  class="mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
                >
                  <option value="redline">红线必防</option>
                  <option value="important">重点注意</option>
                  <option value="tip">优化经验</option>
                </select>
              </label>
            </div>
            <label class="block text-xs">
              <span class="font-medium text-ink-secondary">标题 *</span>
              <input
                v-model="form.title"
                type="text"
                placeholder="例如：全屋定制按展开还是投影面积计价"
                class="mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
              />
            </label>
            <label class="block text-xs">
              <span class="font-medium text-ink-secondary">坑点在哪</span>
              <textarea
                v-model="form.pitfall"
                rows="3"
                placeholder="容易踩的坑、常见套路或容易遗漏的细节"
                class="mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
              />
            </label>
            <label class="block text-xs">
              <span class="font-medium text-ink-secondary">应对策略</span>
              <textarea
                v-model="form.strategy"
                rows="3"
                placeholder="具体怎么防、合同怎么写、现场怎么盯"
                class="mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
              />
            </label>
            <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <label class="block text-xs">
                <span class="font-medium text-ink-secondary">标签（顿号或逗号分隔）</span>
                <input
                  v-model="form.tagsText"
                  type="text"
                  placeholder="增项、水电、合同"
                  class="mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
                />
              </label>
              <label class="block text-xs">
                <span class="font-medium text-ink-secondary">个人备注</span>
                <input
                  v-model="form.note"
                  type="text"
                  placeholder="可选：补充自己的想法或链接出处"
                  class="mt-1 w-full rounded-lg border border-border bg-canvas/60 px-3 py-2 text-xs text-ink focus:outline-none focus:border-pine"
                />
              </label>
            </div>
            <div class="pt-2 flex items-center justify-end gap-2">
              <button
                type="button"
                class="rounded-lg border border-border px-3.5 py-2 text-xs text-ink-secondary hover:bg-surface-muted cursor-pointer"
                @click="closeModal"
              >
                取消
              </button>
              <button
                type="submit"
                :disabled="busy"
                class="rounded-lg bg-pine text-surface px-4 py-2 text-xs font-medium hover:bg-pine/90 disabled:opacity-50 cursor-pointer"
              >
                保存
              </button>
            </div>
          </form>
        </div>
      </div>
    </Teleport>
  </div>
</template>
