<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref } from 'vue'
import { ChevronDown, X } from 'lucide-vue-next'
import GroupedSelectPanel from '@/framework/components/GroupedSelectPanel.vue'
import {
  findOptionMeta,
  pushRecentValue,
  readRecentValues,
} from '@/framework/composables/useGroupedSelect'
import type { GroupedSelectLayout, SelectGroup } from '@/framework/types/select'

const props = withDefaults(
  defineProps<{
    modelValue: string | string[]
    groups: SelectGroup[]
    layout?: GroupedSelectLayout
    multiple?: boolean
    searchable?: boolean
    clearable?: boolean
    clearLabel?: string
    allowCreate?: boolean
    recentKey?: string
    showGroupInTrigger?: boolean
    size?: 'xs' | 'sm' | 'md'
    placeholder?: string
    title?: string
    disabled?: boolean
    ariaLabel?: string
    searchPlaceholder?: string
    triggerClass?: string
  }>(),
  {
    layout: 'dual',
    multiple: false,
    searchable: true,
    clearable: false,
    clearLabel: '全部',
    allowCreate: false,
    recentKey: undefined,
    showGroupInTrigger: false,
    size: 'sm',
    placeholder: '请选择…',
    title: undefined,
    disabled: false,
    ariaLabel: undefined,
    searchPlaceholder: '搜索名称、拼音首字母或大类…',
    triggerClass: '',
  },
)

const emit = defineEmits<{
  'update:modelValue': [value: string | string[]]
  change: [value: string | string[]]
  create: [label: string]
}>()

const triggerRef = ref<HTMLButtonElement | null>(null)
const open = ref(false)
const isMobile = ref(false)
const popoverStyle = ref<Record<string, string>>({})
const recentValues = ref<string[]>([])

const selectedValues = computed<string[]>(() => {
  if (Array.isArray(props.modelValue)) return props.modelValue.filter(Boolean)
  return props.modelValue ? [props.modelValue] : []
})

const triggerMeta = computed(() => {
  if (props.multiple || selectedValues.value.length === 0) return null
  return findOptionMeta(props.groups, selectedValues.value[0]!)
})

const displayText = computed(() => {
  if (selectedValues.value.length === 0) return props.clearable ? props.clearLabel : props.placeholder
  if (props.multiple) {
    if (selectedValues.value.length === 1) return selectedValues.value[0]!
    return `已选 ${selectedValues.value.length} 项`
  }
  return triggerMeta.value?.item.label ?? selectedValues.value[0]!
})

const sizeClasses = computed(() => {
  if (props.size === 'xs') return 'px-2 py-1 text-[11.5px] rounded-md gap-1.5'
  if (props.size === 'md') return 'px-3 py-2 text-xs rounded-lg gap-2'
  return 'px-2.5 py-2 text-xs rounded-lg gap-2'
})

function updatePosition() {
  if (typeof window === 'undefined') return
  isMobile.value = window.innerWidth < 640
  if (isMobile.value) {
    popoverStyle.value = {
      left: '0px',
      right: '0px',
      bottom: '0px',
      top: 'auto',
      width: '100%',
    }
    return
  }
  const rect = triggerRef.value?.getBoundingClientRect()
  if (!rect) return
  const width = props.layout === 'dual' ? 520 : props.layout === 'tabs' ? 440 : 400
  const maxWidth = Math.min(width, window.innerWidth - 24)
  let left = rect.left
  if (left + maxWidth > window.innerWidth - 12) {
    left = Math.max(12, rect.right - maxWidth)
  }
  const estHeight = 390
  const spaceBelow = window.innerHeight - rect.bottom
  const top =
    spaceBelow >= estHeight || spaceBelow >= rect.top
      ? Math.min(rect.bottom + 6, Math.max(12, window.innerHeight - 160))
      : Math.max(12, rect.top - estHeight - 6)
  popoverStyle.value = {
    width: `${maxWidth}px`,
    left: `${Math.max(12, left)}px`,
    top: `${top}px`,
    right: 'auto',
    bottom: 'auto',
  }
}

function handleResizeOrScroll() {
  if (open.value) updatePosition()
}

function handleKeydownGlobal(event: KeyboardEvent) {
  if (open.value && event.key === 'Escape') {
    closePopover(true)
  }
}

function openPopover() {
  if (props.disabled) return
  recentValues.value = readRecentValues(props.recentKey)
  open.value = true
  nextTick(() => {
    updatePosition()
  })
  window.addEventListener('resize', handleResizeOrScroll)
  window.addEventListener('keydown', handleKeydownGlobal)
}

function closePopover(restoreFocus = false) {
  open.value = false
  window.removeEventListener('resize', handleResizeOrScroll)
  window.removeEventListener('keydown', handleKeydownGlobal)
  if (restoreFocus) {
    nextTick(() => triggerRef.value?.focus())
  }
}

function togglePopover() {
  if (open.value) closePopover(true)
  else openPopover()
}

function handlePick(val: string) {
  recentValues.value = pushRecentValue(props.recentKey, val)
  if (props.multiple) {
    const cur = new Set(selectedValues.value)
    if (cur.has(val)) cur.delete(val)
    else cur.add(val)
    const next = Array.from(cur)
    emit('update:modelValue', next)
    emit('change', next)
  } else {
    emit('update:modelValue', val)
    emit('change', val)
    closePopover(true)
  }
}

function handleClear() {
  const next = props.multiple ? [] : ''
  emit('update:modelValue', next)
  emit('change', next)
  if (!props.multiple) closePopover(true)
}

function handleCreate(label: string) {
  recentValues.value = pushRecentValue(props.recentKey, label)
  emit('create', label)
  emit('update:modelValue', props.multiple ? [...selectedValues.value, label] : label)
  emit('change', props.multiple ? [...selectedValues.value, label] : label)
  if (!props.multiple) closePopover(true)
}

onBeforeUnmount(() => {
  window.removeEventListener('resize', handleResizeOrScroll)
  window.removeEventListener('keydown', handleKeydownGlobal)
})
</script>

<template>
  <button
    ref="triggerRef"
    type="button"
    :disabled="disabled"
    :aria-label="ariaLabel || title || placeholder"
    :aria-expanded="open"
    aria-haspopup="listbox"
    class="inline-flex items-center justify-between border border-border bg-canvas text-ink transition-colors hover:border-pine/70 focus:outline-none focus:border-pine cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed max-w-full"
    :class="[sizeClasses, triggerClass]"
    @click="togglePopover"
  >
    <span class="truncate min-w-0 flex items-center gap-1">
      <span
        v-if="showGroupInTrigger && triggerMeta"
        class="text-ink-muted shrink-0"
      >
        {{ triggerMeta.group.label }} /
      </span>
      <span
        class="truncate"
        :class="selectedValues.length === 0 && !clearable ? 'text-ink-muted' : 'font-medium text-ink'"
      >
        {{ displayText }}
      </span>
    </span>
    <ChevronDown
      class="h-3.5 w-3.5 text-ink-muted shrink-0 transition-transform"
      :class="open ? 'rotate-180' : ''"
    />
  </button>

  <Teleport to="body">
    <div v-if="open" class="fixed inset-0 z-50" @click="closePopover(false)">
      <div
        class="fixed inset-0 transition-opacity"
        :class="isMobile ? 'bg-ink/35 backdrop-blur-[1px]' : 'bg-transparent'"
      />
      <div
        role="dialog"
        :aria-label="title || ariaLabel || placeholder"
        class="fixed z-50 overflow-hidden border border-border bg-surface"
        :class="isMobile ? 'rounded-t-2xl max-h-[82dvh]' : 'rounded-xl'"
        :style="[popoverStyle, { boxShadow: 'var(--shadow-popover)' }]"
        @click.stop
      >
        <div
          v-if="title || isMobile"
          class="px-3 py-2 border-b border-border bg-surface-muted/55 flex items-center justify-between gap-2"
        >
          <span class="text-xs font-semibold text-ink truncate">{{ title || placeholder }}</span>
          <button
            type="button"
            aria-label="关闭选择器"
            class="p-0.5 rounded text-ink-muted hover:text-ink cursor-pointer"
            @click="closePopover(true)"
          >
            <X class="h-4 w-4" />
          </button>
        </div>

        <GroupedSelectPanel
          :groups="groups"
          :selected-values="selectedValues"
          :layout="layout"
          :multiple="multiple"
          :searchable="searchable"
          :clearable="clearable"
          :clear-label="clearLabel"
          :allow-create="allowCreate"
          :recent-values="recentValues"
          :search-placeholder="searchPlaceholder"
          @pick="handlePick"
          @clear="handleClear"
          @create="handleCreate"
          @close="closePopover(true)"
        />
      </div>
    </div>
  </Teleport>
</template>
