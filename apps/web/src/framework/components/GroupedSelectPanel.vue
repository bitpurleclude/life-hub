<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { Check, ChevronRight, Plus, Search, X } from 'lucide-vue-next'
import {
  countTotalOptions,
  findOptionMeta,
  flattenMatchingItems,
  splitHighlight,
} from '@/framework/composables/useGroupedSelect'
import type { GroupedSelectLayout, GroupedSelectTone, SelectGroup } from '@/framework/types/select'

const props = withDefaults(
  defineProps<{
    groups: SelectGroup[]
    selectedValues: string[]
    layout?: GroupedSelectLayout
    multiple?: boolean
    searchable?: boolean
    clearable?: boolean
    clearLabel?: string
    allowCreate?: boolean
    recentValues?: string[]
    autoFocus?: boolean
    searchPlaceholder?: string
  }>(),
  {
    layout: 'dual',
    multiple: false,
    searchable: true,
    clearable: false,
    clearLabel: '全部',
    allowCreate: false,
    recentValues: () => [],
    autoFocus: true,
    searchPlaceholder: '搜索名称、拼音首字母或大类…',
  },
)

const emit = defineEmits<{
  pick: [value: string]
  clear: []
  create: [label: string]
  close: []
}>()

const searchInputRef = ref<HTMLInputElement | null>(null)
const query = ref('')
const highlightIndex = ref(0)
const activeGroupId = ref('')
const expandedIds = ref<Set<string>>(new Set())

watch(
  () => props.groups,
  (groups) => {
    if (!groups.length) return
    if (!activeGroupId.value || !groups.some((g) => g.id === activeGroupId.value)) {
      // 优先定位到当前已选中项所在大类
      const firstSelected = props.selectedValues[0]
      const meta = firstSelected ? findOptionMeta(groups, firstSelected) : null
      activeGroupId.value = meta?.group.id ?? groups[0]!.id
    }
    if (expandedIds.value.size === 0) {
      const defaults = groups.filter((g) => g.defaultOpen !== false).map((g) => g.id)
      expandedIds.value = new Set(defaults.length ? defaults : [groups[0]!.id])
    }
  },
  { immediate: true },
)

onMounted(() => {
  if (props.searchable && props.autoFocus) {
    nextTick(() => searchInputRef.value?.focus())
  }
})

const trimmedQuery = computed(() => query.value.trim())

const selectedSet = computed(() => new Set(props.selectedValues))

const totalCount = computed(() => countTotalOptions(props.groups))

const searchHits = computed(() => {
  if (!trimmedQuery.value) return []
  return flattenMatchingItems(props.groups, trimmedQuery.value)
})

const canCreate = computed(() => {
  if (!props.allowCreate || !trimmedQuery.value) return false
  const low = trimmedQuery.value.toLowerCase()
  return !searchHits.value.some(
    (h) => h.item.label.toLowerCase() === low || h.item.value.toLowerCase() === low,
  )
})

const recentMetas = computed(() =>
  props.recentValues
    .map((val) => findOptionMeta(props.groups, val))
    .filter((m): m is NonNullable<typeof m> => m !== null && !m.item.disabled),
)

const activeGroup = computed(
  () => props.groups.find((g) => g.id === activeGroupId.value) ?? props.groups[0] ?? null,
)

function toneBadgeClass(tone: GroupedSelectTone | undefined): string {
  if (tone === 'pine') return 'border-pine/25 bg-pine-soft/70 text-pine'
  if (tone === 'indigo') return 'border-indigo/25 bg-indigo-soft/70 text-indigo'
  if (tone === 'amber') return 'border-amber/30 bg-amber-soft/70 text-amber'
  if (tone === 'rust') return 'border-rust/25 bg-rust-soft/70 text-rust'
  return 'border-border bg-surface-muted/80 text-ink-muted'
}

function toggleGroup(id: string) {
  const next = new Set(expandedIds.value)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  expandedIds.value = next
}

function expandAll() {
  expandedIds.value = new Set(props.groups.map((g) => g.id))
}

function collapseAll() {
  expandedIds.value = new Set()
}

function groupSelectedCount(group: SelectGroup): number {
  return group.items.reduce((acc, it) => acc + (selectedSet.value.has(it.value) ? 1 : 0), 0)
}

function onSearchInput() {
  highlightIndex.value = 0
}

function onSearchKeydown(event: KeyboardEvent) {
  if (event.key === 'Escape') {
    event.preventDefault()
    if (query.value) {
      query.value = ''
      highlightIndex.value = 0
    } else {
      emit('close')
    }
    return
  }
  if (!trimmedQuery.value) return

  if (event.key === 'ArrowDown' && searchHits.value.length > 0) {
    event.preventDefault()
    highlightIndex.value = (highlightIndex.value + 1) % searchHits.value.length
  } else if (event.key === 'ArrowUp' && searchHits.value.length > 0) {
    event.preventDefault()
    highlightIndex.value = (highlightIndex.value - 1 + searchHits.value.length) % searchHits.value.length
  } else if (event.key === 'Enter') {
    event.preventDefault()
    if (searchHits.value.length > 0) {
      const target = searchHits.value[highlightIndex.value] ?? searchHits.value[0]
      if (target) emit('pick', target.item.value)
    } else if (canCreate.value) {
      emit('create', trimmedQuery.value)
    }
  }
}

function handleCreate() {
  if (!canCreate.value) return
  emit('create', trimmedQuery.value)
  query.value = ''
}
</script>

<template>
  <div class="flex flex-col min-w-0 text-xs">
    <!-- 搜索框 -->
    <div v-if="searchable" class="p-2.5 border-b border-border flex items-center gap-2">
      <div class="relative flex-1 min-w-0">
        <Search class="h-3.5 w-3.5 text-ink-muted absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
        <input
          ref="searchInputRef"
          v-model="query"
          type="text"
          :placeholder="searchPlaceholder"
          class="w-full rounded-lg border border-border bg-canvas pl-8 pr-8 py-1.5 text-xs text-ink placeholder:text-ink-muted focus:outline-none focus:border-pine"
          @input="onSearchInput"
          @keydown="onSearchKeydown"
        />
        <button
          v-if="query"
          type="button"
          aria-label="清空搜索"
          class="absolute right-2 top-1/2 -translate-y-1/2 text-ink-muted hover:text-ink cursor-pointer"
          @click="query = ''; highlightIndex = 0; searchInputRef?.focus()"
        >
          <X class="h-3.5 w-3.5" />
        </button>
      </div>
      <button
        v-if="clearable && selectedValues.length > 0"
        type="button"
        class="shrink-0 rounded-lg border border-border bg-canvas px-2.5 py-1.5 text-xs text-ink-secondary hover:text-ink hover:border-border-strong cursor-pointer"
        @click="emit('clear')"
      >
        {{ clearLabel }}
      </button>
    </div>

    <!-- 搜索结果态 -->
    <template v-if="trimmedQuery">
      <div class="px-3 py-1.5 border-b border-border bg-surface-muted/50 text-[11px] text-ink-muted flex items-center justify-between gap-2">
        <span>匹配结果 <strong class="num text-ink">{{ searchHits.length }}</strong> 项</span>
        <span>↑↓ 选择 · Enter 确认 · Esc 清空</span>
      </div>

      <div class="max-h-72 overflow-y-auto">
        <div v-if="searchHits.length === 0" class="py-6 text-center text-xs text-ink-muted">
          未找到与「{{ trimmedQuery }}」匹配的选项
        </div>
        <ul v-else class="p-2 space-y-1">
          <li v-for="(hit, idx) in searchHits" :key="`${hit.group.id}-${hit.item.value}`">
            <button
              type="button"
              class="w-full flex items-center justify-between gap-2 rounded-lg px-2.5 py-2 text-left text-xs transition-colors cursor-pointer"
              :class="
                idx === highlightIndex
                  ? 'bg-indigo-soft/80 text-ink'
                  : selectedSet.has(hit.item.value)
                    ? 'bg-pine-soft/75 text-pine font-medium'
                    : 'text-ink hover:bg-surface-hover'
              "
              @mouseenter="highlightIndex = idx"
              @click="emit('pick', hit.item.value)"
            >
              <div class="flex items-center gap-2 min-w-0">
                <Check
                  v-if="selectedSet.has(hit.item.value)"
                  class="h-3.5 w-3.5 text-pine shrink-0"
                />
                <span v-else class="w-3.5 shrink-0" />
                <span class="truncate font-medium">
                  <template v-for="(seg, si) in splitHighlight(hit.item.label, trimmedQuery)" :key="si">
                    <mark v-if="seg.match" class="rounded bg-amber-soft text-ink px-0.5">{{ seg.text }}</mark>
                    <template v-else>{{ seg.text }}</template>
                  </template>
                </span>
                <span class="text-[11px] text-ink-muted shrink-0">· {{ hit.group.label }}</span>
              </div>
              <div class="flex items-center gap-1.5 shrink-0">
                <span
                  v-if="hit.item.badge || hit.group.badge"
                  class="rounded border px-1.5 py-0.5 text-[10.5px]"
                  :class="toneBadgeClass(hit.group.tone)"
                >
                  {{ hit.item.badge || hit.group.badge }}
                </span>
                <span v-if="hit.item.count !== undefined" class="num text-[11px] text-ink-muted">
                  {{ hit.item.count }}
                </span>
              </div>
            </button>
          </li>
        </ul>
      </div>

      <div v-if="canCreate" class="p-2 border-t border-border">
        <button
          type="button"
          class="w-full inline-flex items-center justify-center gap-1.5 rounded-lg border border-dashed border-pine/50 bg-pine-soft/40 px-3 py-2 text-xs font-medium text-pine hover:bg-pine-soft/75 cursor-pointer"
          @click="handleCreate"
        >
          <Plus class="h-3.5 w-3.5" />
          新建自定义项「{{ trimmedQuery }}」
        </button>
      </div>
    </template>

    <!-- 浏览态 -->
    <template v-else>
      <!-- 清空为「全部」快捷项（筛选场景） -->
      <div
        v-if="clearable && !multiple"
        class="px-3 py-1.5 border-b border-border flex items-center justify-between bg-canvas/50"
      >
        <button
          type="button"
          class="inline-flex items-center gap-1.5 rounded-md px-2 py-1 text-xs cursor-pointer transition-colors"
          :class="
            selectedValues.length === 0
              ? 'bg-pine-soft text-pine font-medium'
              : 'text-ink-secondary hover:text-ink hover:bg-surface-hover'
          "
          @click="emit('clear')"
        >
          <Check v-if="selectedValues.length === 0" class="h-3 w-3" />
          {{ clearLabel }}
        </button>
        <span class="text-[11px] text-ink-muted num">共 {{ groups.length }} 组 · {{ totalCount }} 项</span>
      </div>

      <!-- 最近 / 常用快捷条 -->
      <div v-if="recentMetas.length > 0" class="px-3 py-2 border-b border-border bg-surface-muted/40">
        <div class="flex items-center justify-between mb-1.5">
          <span class="text-[11px] font-medium text-ink-muted">最近使用</span>
          <span class="text-[11px] text-ink-muted">点击直选</span>
        </div>
        <div class="flex flex-wrap gap-1.5">
          <button
            v-for="meta in recentMetas"
            :key="`recent-${meta.item.value}`"
            type="button"
            class="rounded-md border px-2 py-1 text-xs transition-colors cursor-pointer"
            :class="
              selectedSet.has(meta.item.value)
                ? 'border-pine bg-pine text-surface font-medium'
                : 'border-border bg-surface text-ink hover:border-pine/60'
            "
            @click="emit('pick', meta.item.value)"
          >
            {{ meta.item.label }}
          </button>
        </div>
      </div>

      <!-- 布局 B：双栏联动（桌面左大类右网格，窄屏自动切顶部横向滑动条） -->
      <div v-if="layout === 'dual' && activeGroup" class="flex flex-col sm:flex-row min-h-[248px]">
        <div class="sm:w-40 shrink-0 border-b sm:border-b-0 sm:border-r border-border bg-surface-muted/45 p-1.5 flex sm:flex-col gap-1 overflow-x-auto sm:overflow-y-auto no-scrollbar sm:max-h-72">
          <button
            v-for="group in groups"
            :key="group.id"
            type="button"
            class="whitespace-nowrap sm:whitespace-normal shrink-0 flex items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-xs transition-colors cursor-pointer border"
            :class="
              group.id === activeGroup.id
                ? 'bg-surface text-pine font-semibold border-border shadow-xs'
                : 'text-ink-secondary hover:text-ink hover:bg-surface/60 border-transparent'
            "
            @click="activeGroupId = group.id"
          >
            <span class="truncate">{{ group.label }}</span>
            <span
              class="num text-[11px] shrink-0"
              :class="group.id === activeGroup.id ? 'text-pine' : 'text-ink-muted'"
            >
              <span v-if="groupSelectedCount(group) > 0" class="mr-0.5">●</span>{{ group.items.length }}
            </span>
          </button>
        </div>

        <div class="flex-1 min-w-0 p-3 max-h-72 overflow-y-auto space-y-2.5">
          <div class="flex items-center justify-between gap-2">
            <div class="flex items-center gap-2 min-w-0">
              <span class="text-xs font-semibold text-ink truncate">{{ activeGroup.label }}</span>
              <span
                v-if="activeGroup.badge"
                class="rounded border px-1.5 py-0.5 text-[10.5px] shrink-0"
                :class="toneBadgeClass(activeGroup.tone)"
              >
                {{ activeGroup.badge }}
              </span>
            </div>
            <span class="num text-[11px] text-ink-muted shrink-0">{{ activeGroup.items.length }} 项</span>
          </div>

          <div class="grid grid-cols-1 sm:grid-cols-2 gap-1.5">
            <button
              v-for="item in activeGroup.items"
              :key="item.value"
              type="button"
              :disabled="item.disabled"
              class="flex items-center justify-between gap-2 rounded-lg border px-2.5 py-2 text-xs text-left transition-colors cursor-pointer disabled:opacity-45 disabled:cursor-not-allowed"
              :class="
                selectedSet.has(item.value)
                  ? 'border-pine bg-pine-soft/75 text-pine font-medium'
                  : 'border-border bg-surface text-ink hover:border-pine/55 hover:bg-surface-hover'
              "
              @click="emit('pick', item.value)"
            >
              <span class="flex items-center gap-1.5 min-w-0">
                <Check v-if="selectedSet.has(item.value)" class="h-3.5 w-3.5 text-pine shrink-0" />
                <span class="truncate">{{ item.label }}</span>
              </span>
              <span v-if="item.count !== undefined" class="num text-[11px] text-ink-muted shrink-0">
                {{ item.count }}
              </span>
            </button>
          </div>
        </div>
      </div>

      <!-- 布局 A：手风琴折叠分组 -->
      <template v-else-if="layout === 'accordion'">
        <div
          v-if="!clearable || multiple"
          class="px-3 py-1.5 border-b border-border flex items-center justify-between text-[11px] text-ink-muted"
        >
          <span class="num">共 {{ groups.length }} 组 · {{ totalCount }} 项</span>
          <div class="flex items-center gap-3">
            <button type="button" class="text-pine hover:underline cursor-pointer" @click="expandAll">全部展开</button>
            <button type="button" class="text-pine hover:underline cursor-pointer" @click="collapseAll">全部收起</button>
          </div>
        </div>
        <div class="max-h-72 overflow-y-auto divide-y divide-border">
          <div v-for="group in groups" :key="group.id">
            <button
              type="button"
              class="w-full flex items-center justify-between gap-2 px-3 py-2 text-xs hover:bg-surface-hover transition-colors cursor-pointer"
              @click="toggleGroup(group.id)"
            >
              <div class="flex items-center gap-1.5 min-w-0">
                <ChevronRight
                  class="h-3.5 w-3.5 text-ink-muted shrink-0 transition-transform"
                  :class="expandedIds.has(group.id) ? 'rotate-90' : ''"
                />
                <span class="font-semibold text-ink truncate">{{ group.label }}</span>
                <span
                  v-if="group.badge"
                  class="rounded border px-1.5 py-0.5 text-[10.5px] shrink-0"
                  :class="toneBadgeClass(group.tone)"
                >
                  {{ group.badge }}
                </span>
              </div>
              <div class="flex items-center gap-2 shrink-0 text-[11px] text-ink-muted num">
                <span v-if="groupSelectedCount(group) > 0" class="text-pine font-medium">
                  已选 {{ groupSelectedCount(group) }}
                </span>
                <span>{{ group.items.length }}</span>
              </div>
            </button>
            <div v-if="expandedIds.has(group.id)" class="px-3 pb-2.5 pt-0.5 grid grid-cols-2 gap-1.5">
              <button
                v-for="item in group.items"
                :key="item.value"
                type="button"
                :disabled="item.disabled"
                class="flex items-center justify-between gap-1 rounded-lg border px-2.5 py-1.5 text-xs text-left transition-colors cursor-pointer disabled:opacity-45"
                :class="
                  selectedSet.has(item.value)
                    ? 'border-pine bg-pine-soft/75 text-pine font-medium'
                    : 'border-border bg-surface text-ink hover:border-pine/55 hover:bg-surface-hover'
                "
                @click="emit('pick', item.value)"
              >
                <span class="truncate">{{ item.label }}</span>
                <Check v-if="selectedSet.has(item.value)" class="h-3 w-3 text-pine shrink-0" />
              </button>
            </div>
          </div>
        </div>
      </template>

      <!-- 布局 C：顶部胶囊页签 -->
      <template v-else-if="layout === 'tabs' && activeGroup">
        <div class="px-2.5 py-2 border-b border-border flex items-center gap-1.5 overflow-x-auto no-scrollbar">
          <button
            v-for="group in groups"
            :key="group.id"
            type="button"
            class="whitespace-nowrap shrink-0 rounded-full px-2.5 py-1 text-xs transition-colors cursor-pointer"
            :class="
              group.id === activeGroup.id
                ? 'bg-pine text-surface font-medium'
                : 'bg-surface-muted text-ink-secondary hover:text-ink'
            "
            @click="activeGroupId = group.id"
          >
            {{ group.label }}
          </button>
        </div>
        <div class="p-3 max-h-60 overflow-y-auto flex flex-wrap gap-2">
          <button
            v-for="item in activeGroup.items"
            :key="item.value"
            type="button"
            :disabled="item.disabled"
            class="inline-flex items-center gap-1 rounded-lg border px-3 py-1.5 text-xs transition-colors cursor-pointer disabled:opacity-45"
            :class="
              selectedSet.has(item.value)
                ? 'border-pine bg-pine-soft/75 text-pine font-medium'
                : 'border-border bg-surface text-ink hover:border-pine/60'
            "
            @click="emit('pick', item.value)"
          >
            <Check v-if="selectedSet.has(item.value)" class="h-3 w-3 text-pine shrink-0" />
            <span>{{ item.label }}</span>
          </button>
        </div>
      </template>
    </template>
  </div>
</template>
