<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { findParentWorkspace } from '@/framework/modules'

const route = useRoute()
const router = useRouter()

const workspace = computed(() => findParentWorkspace(route.path))
const tabs = computed(() => workspace.value?.children ?? [])

function isTabActive(path: string): boolean {
  return route.path === path || route.path.startsWith(`${path}/`)
}

function go(path: string) {
  if (route.path === path) return
  router.push(path)
}
</script>

<template>
  <div class="min-w-0">
    <!-- 桌面端专题内页切换条（移动端由 AppShell 顶栏二级标签统一呈现，避免重复） -->
    <div
      v-if="workspace && tabs.length > 0"
      class="hidden lg:flex items-center justify-between gap-4 mb-5 pb-3.5 border-b border-border"
    >
      <div class="flex items-center gap-3 min-w-0">
        <div class="flex items-center gap-2 text-ink shrink-0">
          <span class="h-7 w-7 rounded-lg bg-pine-soft text-pine flex items-center justify-center">
            <component :is="workspace.icon" class="h-4 w-4" :stroke-width="1.85" />
          </span>
          <span class="font-editorial text-sm font-semibold tracking-tight">{{ workspace.title }}</span>
        </div>

        <span class="h-4 w-px bg-border shrink-0" />

        <nav class="flex items-center gap-1" :aria-label="`${workspace.title}内页导航`">
          <button
            v-for="tab in tabs"
            :key="tab.path"
            type="button"
            class="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition-colors cursor-pointer"
            :class="
              isTabActive(tab.path)
                ? 'bg-pine text-surface shadow-2xs'
                : 'text-ink-secondary hover:bg-surface-hover hover:text-ink'
            "
            @click="go(tab.path)"
          >
            <component :is="tab.icon" class="h-3.5 w-3.5 shrink-0" :stroke-width="1.8" />
            <span>{{ tab.title }}</span>
          </button>
        </nav>
      </div>

      <p v-if="workspace.workspaceSubtitle" class="text-xs text-ink-muted truncate">
        {{ workspace.workspaceSubtitle }}
      </p>
    </div>

    <RouterView />
  </div>
</template>
