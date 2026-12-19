<script setup lang="ts" generic="T extends Record<string, any>">
import { computed, ref } from 'vue'
import { ArrowDown, ArrowUp, ArrowUpDown } from 'lucide-vue-next'
import SurfaceCard from '@/components/ui/SurfaceCard.vue'

export interface TableColumn<Row = any> {
  key: string
  label: string
  align?: 'left' | 'right' | 'center'
  sortable?: boolean
  sortValue?: (row: Row) => string | number
  format?: (row: Row) => string
  headerTitle?: string
  cellClass?: string
  nowrap?: boolean
}

const props = withDefaults(
  defineProps<{
    title?: string
    subtitle?: string
    columns: TableColumn<T>[]
    rows: T[]
    rowKey: (row: T) => string | number
    minWidth?: string
    emptyText?: string
    defaultSortKey?: string
    defaultSortDir?: 'asc' | 'desc'
    rowClass?: (row: T) => string
    clickable?: boolean
  }>(),
  {
    minWidth: '680px',
    emptyText: '暂无数据',
    defaultSortDir: 'desc',
    clickable: false,
  },
)

const emit = defineEmits<{
  rowClick: [row: T]
}>()

const sortKey = ref<string | null>(props.defaultSortKey ?? null)
const sortDir = ref<'asc' | 'desc'>(props.defaultSortDir)

function toggleSort(col: TableColumn<T>) {
  if (!col.sortable) return
  if (sortKey.value === col.key) {
    sortDir.value = sortDir.value === 'asc' ? 'desc' : 'asc'
  } else {
    sortKey.value = col.key
    sortDir.value = 'desc'
  }
}

const displayRows = computed(() => {
  if (!sortKey.value) return props.rows
  const col = props.columns.find((c) => c.key === sortKey.value)
  if (!col) return props.rows
  const getter = col.sortValue ?? ((r: T) => r[col.key])
  return [...props.rows].sort((a, b) => {
    const va = getter(a)
    const vb = getter(b)
    if (va === vb) return 0
    if (va === null || va === undefined) return 1
    if (vb === null || vb === undefined) return -1
    const cmp = typeof va === 'number' && typeof vb === 'number'
      ? va - vb
      : String(va).localeCompare(String(vb), 'zh-CN')
    return sortDir.value === 'asc' ? cmp : -cmp
  })
})
</script>

<template>
  <SurfaceCard :padded="false">
    <div
      v-if="title || $slots.toolbar"
      class="px-4 py-3.5 sm:px-5 sm:py-4 border-b border-border flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2.5"
    >
      <div v-if="title" class="min-w-0">
        <h2 class="text-[15px] font-semibold text-ink leading-snug">{{ title }}</h2>
        <p v-if="subtitle" class="text-xs text-ink-muted mt-0.5">{{ subtitle }}</p>
      </div>
      <div v-if="$slots.toolbar" class="flex flex-wrap items-center gap-2 shrink-0">
        <slot name="toolbar" />
      </div>
    </div>

    <div v-if="displayRows.length === 0" class="py-10 px-4 text-center text-sm text-ink-muted">
      {{ emptyText }}
    </div>

    <div v-else class="w-full overflow-x-auto">
      <table class="w-full border-collapse text-left text-[13px]" :style="{ minWidth }">
        <thead>
          <tr class="bg-surface-muted/85 text-xs font-medium text-ink-secondary border-b border-border">
            <th
              v-for="(col, idx) in columns"
              :key="col.key"
              :title="col.headerTitle"
              class="py-2.5 select-none whitespace-nowrap"
              :class="[
                idx === 0 ? 'pl-4 sm:pl-5 pr-3' : idx === columns.length - 1 ? 'pl-3 pr-4 sm:pr-5' : 'px-3',
                col.align === 'right' ? 'text-right' : col.align === 'center' ? 'text-center' : 'text-left',
                col.sortable ? 'cursor-pointer hover:text-ink' : '',
              ]"
              @click="toggleSort(col)"
            >
              <span class="inline-flex items-center gap-1" :class="col.align === 'right' ? 'flex-row-reverse' : ''">
                <span>{{ col.label }}</span>
                <template v-if="col.sortable">
                  <ArrowUp v-if="sortKey === col.key && sortDir === 'asc'" class="h-3 w-3 text-pine" />
                  <ArrowDown v-else-if="sortKey === col.key && sortDir === 'desc'" class="h-3 w-3 text-pine" />
                  <ArrowUpDown v-else class="h-3 w-3 opacity-45" />
                </template>
              </span>
            </th>
          </tr>
        </thead>
        <tbody class="divide-y divide-border">
          <tr
            v-for="row in displayRows"
            :key="rowKey(row)"
            class="transition-colors"
            :class="[
              clickable ? 'cursor-pointer hover:bg-surface-hover' : 'hover:bg-surface-hover/70',
              rowClass ? rowClass(row) : '',
            ]"
            @click="clickable && emit('rowClick', row)"
          >
            <td
              v-for="(col, idx) in columns"
              :key="col.key"
              class="py-2.5 align-middle"
              :class="[
                idx === 0 ? 'pl-4 sm:pl-5 pr-3' : idx === columns.length - 1 ? 'pl-3 pr-4 sm:pr-5' : 'px-3',
                col.align === 'right' ? 'text-right num' : col.align === 'center' ? 'text-center' : 'text-left',
                col.nowrap ? 'whitespace-nowrap' : '',
                col.cellClass ?? '',
              ]"
            >
              <slot :name="`cell-${col.key}`" :row="row" :value="row[col.key]">
                {{ col.format ? col.format(row) : (row[col.key] ?? '—') }}
              </slot>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <div v-if="$slots.footer" class="px-4 py-3 sm:px-5 border-t border-border bg-canvas/40">
      <slot name="footer" />
    </div>
  </SurfaceCard>
</template>
