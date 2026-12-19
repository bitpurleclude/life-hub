<script setup lang="ts">
import { computed } from 'vue'
import { CheckSquare, History, Square } from 'lucide-vue-next'
import SurfaceCard from '@/components/ui/SurfaceCard.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import type { MatterContentOut, TaskOut } from '@/types'
import { formatDate } from '@/utils/format'

const props = defineProps<{
  tasks: TaskOut[]
  changelog: MatterContentOut['changelog']
}>()

const emit = defineEmits<{
  toggleTask: [id: string, nextStatus: 'open' | 'done']
}>()

const progress = computed(() => ({
  done: props.tasks.filter((i) => i.status === 'done').length,
  total: props.tasks.length,
}))
</script>

<template>
  <div class="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start min-w-0">
    <SurfaceCard class="lg:col-span-7 min-w-0">
      <div class="flex items-center justify-between mb-3.5">
        <div>
          <h2 class="text-[15px] font-semibold text-ink">待核实与拍板清单</h2>
          <p class="text-xs text-ink-muted mt-0.5">勾选状态实时写入状态库，刷新页面不丢失</p>
        </div>
        <StatusBadge tone="pine">已完成 {{ progress.done }} / {{ progress.total }}</StatusBadge>
      </div>

      <div v-if="tasks.length === 0" class="py-6 text-center text-xs text-ink-muted">暂无买车待办项</div>

      <ul v-else class="divide-y divide-border">
        <li v-for="item in tasks" :key="item.id" class="py-3 first:pt-1 last:pb-1 flex items-start gap-3">
          <button
            type="button"
            class="mt-0.5 text-ink-muted hover:text-pine transition-colors shrink-0 cursor-pointer"
            @click="emit('toggleTask', item.id, item.status === 'done' ? 'open' : 'done')"
          >
            <CheckSquare v-if="item.status === 'done'" class="h-4.5 w-4.5 text-pine" />
            <Square v-else class="h-4.5 w-4.5" />
          </button>
          <div class="min-w-0 flex-1">
            <div class="flex flex-wrap items-center gap-1.5 mb-1">
              <StatusBadge :tone="item.kind === 'decision' ? 'amber' : 'slate'">
                {{ item.kind === 'decision' ? '待拍板' : '待核实' }}
              </StatusBadge>
              <span v-if="item.deadline" class="num text-xs text-ink-muted">截止 {{ formatDate(item.deadline) }}</span>
            </div>
            <div
              class="text-sm leading-snug break-words"
              :class="item.status === 'done' ? 'line-through text-ink-muted' : 'text-ink font-medium'"
            >
              {{ item.title }}
            </div>
            <p v-if="item.detail" class="text-xs text-ink-secondary mt-1 leading-relaxed break-words">{{ item.detail }}</p>
            <p v-if="item.proposal" class="text-xs text-pine mt-1 break-words">建议：{{ item.proposal }}</p>
          </div>
        </li>
      </ul>
    </SurfaceCard>

    <SurfaceCard class="lg:col-span-5 min-w-0">
      <div class="flex items-center gap-2 mb-3.5">
        <History class="h-4 w-4 text-ink-secondary" />
        <h2 class="text-[15px] font-semibold text-ink">决策更新日志</h2>
      </div>

      <div v-if="changelog.length === 0" class="py-6 text-center text-xs text-ink-muted">
        暂无更新日志
      </div>

      <ol v-else class="relative border-l border-border ml-2 space-y-4">
        <li v-for="(log, idx) in changelog" :key="`${log.date}-${idx}`" class="pl-4 relative">
          <span class="absolute -left-[5px] top-1.5 h-2.5 w-2.5 rounded-full bg-surface border-2 border-pine" />
          <div class="flex items-center gap-2 mb-1">
            <span class="num text-xs text-ink-muted">{{ formatDate(log.date) }}</span>
            <StatusBadge v-if="log.version" tone="slate">{{ log.version }}</StatusBadge>
          </div>
          <div class="text-sm font-medium text-ink leading-snug break-words">{{ log.title }}</div>
          <p class="text-xs text-ink-secondary mt-1 leading-relaxed break-words">{{ log.text }}</p>
        </li>
      </ol>
    </SurfaceCard>
  </div>
</template>
