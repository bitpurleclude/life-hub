<script setup lang="ts">
import { computed } from 'vue'
import { Loader2 } from 'lucide-vue-next'
import SurfaceCard from '@/components/ui/SurfaceCard.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import { formatWan } from '@/utils/format'
import type { HouseTimelinePoint } from './types'

const props = defineProps<{
  timeline: HouseTimelinePoint[]
  density: 'quarterly' | 'monthly'
  isUpdating?: boolean
}>()

const emit = defineEmits<{
  'update:density': [val: 'quarterly' | 'monthly']
}>()

const visibleTimeline = computed(() => {
  const list = props.timeline
  if (props.density === 'monthly') return list
  return list.filter(
    (p, idx) => idx === 0 || p.isMilestone || p.monthOffset % 3 === 0 || idx === list.length - 1,
  )
})
</script>

<template>
  <SurfaceCard :padded="false">
    <div class="p-4 sm:p-5 border-b border-border flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
      <div>
        <h2 class="text-[15px] font-semibold text-ink">购房资金现金流时间表</h2>
        <p class="text-xs text-ink-muted mt-0.5">逐月跟踪现金存款、公积金余额与当月所需现金缺口</p>
      </div>

      <div class="flex items-center gap-2">
        <span
          v-if="isUpdating"
          class="inline-flex items-center gap-1 rounded-md bg-surface-muted px-2 py-0.5 text-[11px] text-ink-muted"
        >
          <Loader2 class="h-3 w-3 animate-spin" />
          更新中
        </span>

        <div class="inline-flex rounded-lg border border-border bg-canvas p-0.5 text-xs">
          <button
            type="button"
            class="rounded-md px-2.5 py-1 font-medium transition-colors cursor-pointer"
            :class="density === 'quarterly' ? 'bg-surface text-ink shadow-xs' : 'text-ink-secondary hover:text-ink'"
            @click="emit('update:density', 'quarterly')"
          >
            按季精简
          </button>
          <button
            type="button"
            class="rounded-md px-2.5 py-1 font-medium transition-colors cursor-pointer"
            :class="density === 'monthly' ? 'bg-surface text-ink shadow-xs' : 'text-ink-secondary hover:text-ink'"
            @click="emit('update:density', 'monthly')"
          >
            逐月全量
          </button>
        </div>
      </div>
    </div>

    <div
      class="overflow-x-auto transition-opacity duration-200"
      :class="isUpdating ? 'opacity-70' : 'opacity-100'"
    >
      <table class="w-full min-w-[680px] border-collapse text-left text-[13px]">
        <thead>
          <tr class="bg-surface-muted/80 text-xs font-medium text-ink-secondary border-b border-border">
            <th class="py-2.5 pl-4 pr-3">月份</th>
            <th class="py-2.5 px-3 text-right">第 N 月</th>
            <th class="py-2.5 px-3 text-right">现金存款</th>
            <th class="py-2.5 px-3 text-right">公积金余额</th>
            <th class="py-2.5 px-3 text-right">当月需现金</th>
            <th class="py-2.5 px-3 text-right">现金缺口</th>
            <th class="py-2.5 pl-3 pr-4">节点状态</th>
          </tr>
        </thead>
        <tbody class="divide-y divide-border">
          <tr v-if="visibleTimeline.length === 0">
            <td colspan="7" class="py-8 text-center text-xs text-ink-muted">
              暂无现金流时间线数据
            </td>
          </tr>
          <tr
            v-for="row in visibleTimeline"
            :key="row.month"
            class="transition-colors"
            :class="row.isMilestone ? 'bg-pine-soft/45 font-medium' : 'hover:bg-surface-hover'"
          >
            <td class="py-2.5 pl-4 pr-3 num text-ink">{{ row.month }}</td>
            <td class="py-2.5 px-3 text-right num text-ink-muted">M+{{ row.monthOffset }}</td>
            <td class="py-2.5 px-3 text-right num font-semibold text-ink">{{ formatWan(row.cashYuan) }}</td>
            <td class="py-2.5 px-3 text-right num text-ink-secondary">{{ formatWan(row.fundBalanceYuan) }}</td>
            <td class="py-2.5 px-3 text-right num text-ink-secondary">{{ formatWan(row.needYuan) }}</td>
            <td
              class="py-2.5 px-3 text-right num"
              :class="row.gapYuan <= 0 ? 'text-pine font-medium' : 'text-rust'"
            >
              {{ row.gapYuan <= 0 ? '已覆盖' : formatWan(row.gapYuan) }}
            </td>
            <td class="py-2.5 pl-3 pr-4">
              <StatusBadge v-if="row.isMilestone" tone="pine" dot>达到买房节点</StatusBadge>
              <StatusBadge v-else-if="row.gapYuan <= 0" tone="indigo">缓冲盈余</StatusBadge>
              <span v-else class="text-xs text-ink-muted">蓄水中</span>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </SurfaceCard>
</template>
