<script setup lang="ts">
import { Search, RotateCcw } from 'lucide-vue-next'
import SurfaceCard from '@/components/ui/SurfaceCard.vue'
import GroupedSelect from '@/framework/components/GroupedSelect.vue'
import type { GroupedSelectLayout, SelectGroup } from '@/framework/types/select'

export interface FilterFieldOption {
  value: string
  label: string
}

export interface FilterFieldDef {
  key: string
  type: 'search' | 'select' | 'grouped-select' | 'month'
  placeholder?: string
  options?: FilterFieldOption[]
  groups?: SelectGroup[]
  layout?: GroupedSelectLayout
  clearLabel?: string
  recentKey?: string
  span?: 1 | 2
}

defineProps<{
  fields: FilterFieldDef[]
  modelValue: Record<string, string>
  showReset?: boolean
}>()

const emit = defineEmits<{
  'update:modelValue': [val: Record<string, string>]
  reset: []
}>()

function updateField(current: Record<string, string>, key: string, value: string) {
  emit('update:modelValue', { ...current, [key]: value })
}
</script>

<template>
  <SurfaceCard>
    <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-2.5 text-xs items-center">
      <template v-for="field in fields" :key="field.key">
        <div
          v-if="field.type === 'search'"
          class="relative"
          :class="field.span === 2 ? 'sm:col-span-2' : ''"
        >
          <Search class="h-3.5 w-3.5 text-ink-muted absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            :value="modelValue[field.key] ?? ''"
            type="text"
            :placeholder="field.placeholder ?? '搜索…'"
            class="w-full rounded-lg border border-border bg-canvas pl-8 pr-3 py-2 text-xs text-ink placeholder:text-ink-muted focus:outline-none focus:border-pine"
            @input="updateField(modelValue, field.key, ($event.target as HTMLInputElement).value)"
          />
        </div>

        <select
          v-else-if="field.type === 'select'"
          :value="modelValue[field.key] ?? ''"
          class="w-full rounded-lg border border-border bg-canvas px-2.5 py-2 text-xs text-ink focus:outline-none focus:border-pine cursor-pointer"
          :class="field.span === 2 ? 'sm:col-span-2' : ''"
          @change="updateField(modelValue, field.key, ($event.target as HTMLSelectElement).value)"
        >
          <option v-for="opt in (field.options ?? [])" :key="opt.value" :value="opt.value">
            {{ opt.label }}
          </option>
        </select>

        <GroupedSelect
          v-else-if="field.type === 'grouped-select'"
          :model-value="modelValue[field.key] ?? ''"
          :groups="field.groups ?? []"
          :layout="field.layout ?? 'dual'"
          clearable
          :clear-label="field.clearLabel ?? field.placeholder ?? '全部'"
          :recent-key="field.recentKey"
          :title="field.placeholder ?? field.clearLabel ?? '筛选选项'"
          size="sm"
          trigger-class="w-full"
          :class="field.span === 2 ? 'sm:col-span-2' : ''"
          @update:model-value="updateField(modelValue, field.key, String($event ?? ''))"
        />

        <input
          v-else
          :value="modelValue[field.key] ?? ''"
          type="month"
          :placeholder="field.placeholder"
          class="num w-full rounded-lg border border-border bg-canvas px-2.5 py-2 text-xs text-ink focus:outline-none focus:border-pine"
          @input="updateField(modelValue, field.key, ($event.target as HTMLInputElement).value)"
        />
      </template>

      <div v-if="showReset || $slots.extra" class="flex items-center justify-end gap-2">
        <slot name="extra" />
        <button
          v-if="showReset"
          type="button"
          class="inline-flex items-center gap-1 rounded-lg border border-border bg-canvas px-2.5 py-2 text-xs text-ink-secondary hover:text-ink hover:border-border-strong cursor-pointer"
          @click="$emit('reset')"
        >
          <RotateCcw class="h-3.5 w-3.5" />
          重置
        </button>
      </div>
    </div>
  </SurfaceCard>
</template>
