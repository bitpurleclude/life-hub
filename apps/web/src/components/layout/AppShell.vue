<script setup lang="ts">
import { computed, defineAsyncComponent, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { Bot, Car, Compass, Home, LayoutDashboard, LogOut, Menu, User, Wallet, X } from 'lucide-vue-next'
import { fetchMeta, fetchOverview } from '@/api'
import { QUERY_KEYS } from '@/api/queryKeys'
import { useAuth } from '@/composables/useAuth'
import { useOverlayStack } from '@/framework/composables/useOverlayStack'
import {
  APP_MODULES,
  MODULE_PATHS,
  NAV_GROUPS,
  findModuleTitle,
  findParentWorkspace,
  getModulesByGroup,
} from '@/framework/modules'

const AgentDrawer = defineAsyncComponent(() => import('@/components/agent/AgentDrawer.vue'))

const route = useRoute()
const router = useRouter()
const queryClient = useQueryClient()
const mobileDrawerOpen = ref(false)
const mobileDrawerPanelRef = ref<HTMLElement | null>(null)
const agentDrawerOpen = ref(false)
const agentDrawerEverOpened = ref(false)
const signingOut = ref(false)
const { authRequired, authenticated, username, signOut } = useAuth()

useOverlayStack({
  open: () => mobileDrawerOpen.value,
  onClose: () => {
    mobileDrawerOpen.value = false
  },
  containerRef: mobileDrawerPanelRef,
})

function openAgentDrawer() {
  agentDrawerEverOpened.value = true
  agentDrawerOpen.value = true
}
const showLogout = computed(() => authRequired.value && authenticated.value)
const displayUsername = computed(() => username.value || 'admin')

const { data: meta } = useQuery({
  queryKey: QUERY_KEYS.meta,
  queryFn: fetchMeta,
})

const { data: overview } = useQuery({
  queryKey: QUERY_KEYS.overview,
  queryFn: fetchOverview,
})

const badges = computed<Record<string, number>>(() => ({
  pendingConfirmCount: overview.value?.pendingConfirmCount ?? 0,
}))

const pendingCount = computed(() => badges.value.pendingConfirmCount)
const freshnessAlertCount = computed(
  () => overview.value?.freshness.filter((f) => f.level !== 'fresh').length ?? 0,
)
const modeLabel = computed(() => {
  if (!meta.value) return '连接后端中…'
  const base = meta.value.dataMode === 'real' ? '真实模式' : '演示模式'
  return `${base} · ${meta.value.snapshotDate}`
})

const navGroups = computed(() =>
  NAV_GROUPS.map((g) => ({
    ...g,
    items: getModulesByGroup(g.key).map((m) => ({
      ...m,
      badge: m.badgeKey ? badges.value[m.badgeKey] ?? 0 : 0,
    })),
  })),
)

const activeWorkspace = computed(() => findParentWorkspace(route.path))

const mobileSubTabs = computed(() => {
  if (!activeWorkspace.value?.children?.length) return []
  return activeWorkspace.value.children.map((c) => {
    const badge = c.badgeKey ? badges.value[c.badgeKey] ?? 0 : 0
    const baseLabel = c.shortTitle ?? c.title
    return {
      to: c.path,
      label: badge > 0 ? `${baseLabel}(${badge})` : baseLabel,
    }
  })
})

const currentPageTitle = computed(() => {
  return findModuleTitle(route.path) ?? ((route.meta.title as string) || 'life-hub')
})

function isActive(path: string): boolean {
  if (path === '/') return route.path === '/'
  return route.path === path || route.path.startsWith(`${path}/`)
}

function moduleNavTarget(item: (typeof APP_MODULES)[number]): string {
  return item.redirect ?? item.path
}

function go(path: string) {
  mobileDrawerOpen.value = false
  router.push(path)
}

async function handleLogout() {
  if (signingOut.value) return
  signingOut.value = true
  mobileDrawerOpen.value = false
  try {
    await signOut()
  } catch {
    // 即使后端注销请求失败，本地会话状态已在 signOut 中清空，仍应跳转登录页
  } finally {
    queryClient.clear()
    signingOut.value = false
    await router.replace({ name: 'login' })
  }
}
</script>

<template>
  <div class="min-h-dvh flex flex-col lg:flex-row bg-canvas text-ink overflow-x-clip">
    <!-- 桌面端左侧栏（由模块注册表驱动） -->
    <aside class="hidden lg:flex lg:flex-col lg:w-[228px] lg:shrink-0 lg:sticky lg:top-0 lg:h-dvh bg-sidebar border-r border-border">
      <div class="px-5 pt-6 pb-4 flex items-center justify-between">
        <button
          type="button"
          class="flex items-center gap-2.5 text-left group cursor-pointer"
          @click="go('/')"
        >
          <span class="h-8 w-8 rounded-lg bg-pine text-surface flex items-center justify-center shadow-xs">
            <Compass class="h-4 w-4" :stroke-width="2" />
          </span>
          <div>
            <div class="font-editorial text-base font-semibold tracking-tight leading-none text-ink">
              life-hub
            </div>
            <div class="text-[11px] text-ink-muted mt-1 leading-none">私人事务与财务手账</div>
          </div>
        </button>
      </div>

      <nav class="flex-1 overflow-y-auto px-3 pb-4 space-y-5" aria-label="主导航">
        <div v-for="group in navGroups" :key="group.key">
          <div class="px-2.5 mb-1.5 text-[11px] font-medium tracking-wider text-ink-muted">
            {{ group.label }}
          </div>
          <ul class="space-y-0.5">
            <li v-for="item in group.items" :key="item.path">
              <button
                type="button"
                class="w-full flex items-center justify-between gap-2 px-2.5 py-2 rounded-lg text-[13.5px] transition-colors duration-150 cursor-pointer"
                :class="
                  isActive(item.path)
                    ? 'bg-pine-soft text-pine font-medium'
                    : 'text-ink-secondary hover:bg-surface-hover hover:text-ink'
                "
                @click="go(moduleNavTarget(item))"
              >
                <span class="flex items-center gap-2.5 min-w-0">
                  <component :is="item.icon" class="h-4 w-4 shrink-0" :stroke-width="1.75" />
                  <span class="truncate">{{ item.title }}</span>
                </span>
                <span
                  v-if="item.badge > 0"
                  class="num rounded-full px-1.5 py-0.5 text-[11px] font-semibold leading-none"
                  :class="isActive(item.path) ? 'bg-pine text-surface' : 'bg-amber-soft text-amber'"
                >
                  {{ item.badge }}
                </span>
              </button>
            </li>
          </ul>
        </div>
      </nav>

      <div class="p-3 border-t border-border space-y-2">
        <button
          type="button"
          class="w-full flex items-center justify-between gap-2 rounded-lg bg-pine text-surface px-3 py-2 text-xs font-medium hover:opacity-95 transition-opacity cursor-pointer"
          @click="openAgentDrawer"
        >
          <span class="inline-flex items-center gap-2">
            <Bot class="h-4 w-4" :stroke-width="1.9" />
            <span>打开智能助手</span>
          </span>
          <span class="rounded bg-surface/15 px-1.5 py-0.5 text-[10px]">MCP</span>
        </button>

        <button
          type="button"
          class="w-full rounded-lg bg-surface border border-border px-3 py-2.5 text-left hover:border-border-strong transition-colors cursor-pointer"
          @click="go('/')"
        >
          <div class="flex items-center justify-between text-xs">
            <span class="font-medium text-ink">数据状态</span>
            <span
              class="inline-flex items-center gap-1 font-medium"
              :class="freshnessAlertCount > 0 ? 'text-amber' : 'text-pine'"
            >
              <span
                class="h-1.5 w-1.5 rounded-full"
                :class="freshnessAlertCount > 0 ? 'bg-amber' : 'bg-pine'"
              />
              {{ freshnessAlertCount > 0 ? `${freshnessAlertCount} 项待更新` : '全部最新' }}
            </span>
          </div>
          <div class="num text-[11px] text-ink-muted mt-1 truncate">
            {{ modeLabel }}
          </div>
        </button>

        <div
          v-if="showLogout"
          class="flex items-center justify-between gap-2 rounded-lg bg-surface/80 border border-border px-2.5 py-2"
        >
          <div class="flex items-center gap-2 min-w-0">
            <span class="h-6 w-6 rounded-full bg-pine-soft text-pine flex items-center justify-center shrink-0">
              <User class="h-3.5 w-3.5" :stroke-width="1.75" />
            </span>
            <span class="text-xs font-medium text-ink truncate" :title="displayUsername">
              {{ displayUsername }}
            </span>
          </div>
          <button
            type="button"
            :disabled="signingOut"
            class="inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs font-medium text-ink-secondary hover:text-rust hover:bg-rust-soft disabled:opacity-50 transition-colors duration-150 shrink-0 cursor-pointer"
            @click="handleLogout"
          >
            <LogOut class="h-3.5 w-3.5" :stroke-width="1.75" />
            <span>{{ signingOut ? '退出中…' : '退出登录' }}</span>
          </button>
        </div>
      </div>
    </aside>

    <!-- 移动端顶部栏 -->
    <header class="lg:hidden sticky top-0 z-30 bg-canvas/95 backdrop-blur-sm border-b border-border">
      <div class="h-13 px-4 flex items-center justify-between gap-3">
        <div class="flex items-center gap-2.5 min-w-0">
          <button
            type="button"
            class="h-8 w-8 -ml-1 rounded-lg flex items-center justify-center text-ink-secondary hover:bg-surface-muted"
            aria-label="打开导航菜单"
            @click="mobileDrawerOpen = true"
          >
            <Menu class="h-5 w-5" :stroke-width="1.75" />
          </button>
          <span class="font-editorial text-base font-semibold truncate text-ink">
            {{ currentPageTitle }}
          </span>
        </div>
        <div class="flex items-center gap-1.5 shrink-0">
          <button
            type="button"
            class="inline-flex items-center gap-1 rounded-full bg-pine text-surface px-2.5 py-1 text-xs font-medium cursor-pointer"
            aria-label="打开智能助手"
            @click="openAgentDrawer"
          >
            <Bot class="h-3.5 w-3.5" :stroke-width="2" />
            <span>助手</span>
          </button>
          <button
            type="button"
            class="inline-flex items-center gap-1.5 rounded-full border border-border bg-surface px-2.5 py-1 text-xs shrink-0"
            :class="freshnessAlertCount > 0 ? 'text-amber' : 'text-pine'"
            @click="go('/')"
          >
            <span
              class="h-1.5 w-1.5 rounded-full"
              :class="freshnessAlertCount > 0 ? 'bg-amber' : 'bg-pine'"
            />
            <span class="num">{{ meta?.dataMode === 'real' ? '真实' : '演示' }}</span>
          </button>
        </div>
      </div>

      <div
        v-if="mobileSubTabs.length > 0"
        class="px-3 pb-2.5 flex items-center gap-1.5 overflow-x-auto no-scrollbar"
      >
        <button
          v-for="tab in mobileSubTabs"
          :key="tab.to"
          type="button"
          class="shrink-0 rounded-lg px-2.5 py-1.5 text-xs font-medium transition-colors"
          :class="
            isActive(tab.to)
              ? 'bg-pine text-surface'
              : 'bg-surface border border-border text-ink-secondary'
          "
          @click="go(tab.to)"
        >
          {{ tab.label }}
        </button>
      </div>
    </header>

    <!-- 移动端抽屉 -->
    <Teleport to="body">
      <div
        v-if="mobileDrawerOpen"
        class="fixed inset-0 z-50 lg:hidden flex"
        role="dialog"
        aria-modal="true"
        aria-label="主导航菜单"
      >
        <div class="fixed inset-0 bg-ink/30 backdrop-blur-[1px]" @click="mobileDrawerOpen = false" />
        <div
          ref="mobileDrawerPanelRef"
          tabindex="-1"
          class="relative z-10 w-[272px] max-w-[82vw] bg-sidebar h-full border-r border-border flex flex-col shadow-xl outline-none"
        >
          <div class="px-4 h-14 border-b border-border flex items-center justify-between">
            <div class="flex items-center gap-2">
              <span class="h-7 w-7 rounded-lg bg-pine text-surface flex items-center justify-center">
                <Compass class="h-4 w-4" />
              </span>
              <span class="font-editorial text-base font-semibold">life-hub</span>
            </div>
            <button
              type="button"
              class="h-8 w-8 rounded-lg flex items-center justify-center text-ink-secondary hover:bg-surface-muted"
              aria-label="关闭导航"
              @click="mobileDrawerOpen = false"
            >
              <X class="h-5 w-5" />
            </button>
          </div>
          <nav class="flex-1 overflow-y-auto p-3 space-y-5">
            <div v-for="group in navGroups" :key="group.key">
              <div class="px-2.5 mb-1.5 text-[11px] font-medium text-ink-muted">
                {{ group.label }}
              </div>
              <ul class="space-y-0.5">
                <li v-for="item in group.items" :key="item.path">
                  <button
                    type="button"
                    class="w-full flex items-center justify-between gap-2 px-2.5 py-2.5 rounded-lg text-sm"
                    :class="
                      isActive(item.path)
                        ? 'bg-pine-soft text-pine font-medium'
                        : 'text-ink-secondary hover:bg-surface-hover'
                    "
                    @click="go(moduleNavTarget(item))"
                  >
                    <span class="flex items-center gap-2.5">
                      <component :is="item.icon" class="h-4 w-4" :stroke-width="1.75" />
                      <span>{{ item.title }}</span>
                    </span>
                    <span
                      v-if="item.badge > 0"
                      class="num rounded-full bg-amber-soft text-amber px-1.5 py-0.5 text-[11px] font-semibold"
                    >
                      {{ item.badge }}
                    </span>
                  </button>
                  <ul v-if="item.children?.length" class="mt-0.5 ml-6 pl-2 border-l border-border/80 space-y-0.5">
                    <li v-for="sub in item.children" :key="sub.path">
                      <button
                        type="button"
                        class="w-full flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-md text-xs"
                        :class="
                          isActive(sub.path)
                            ? 'text-pine font-medium bg-pine-soft/50'
                            : 'text-ink-muted hover:text-ink hover:bg-surface-hover'
                        "
                        @click="go(sub.path)"
                      >
                        <span class="flex items-center gap-2">
                          <component :is="sub.icon" class="h-3.5 w-3.5" :stroke-width="1.75" />
                          <span>{{ sub.title }}</span>
                        </span>
                        <span
                          v-if="sub.badgeKey && (badges[sub.badgeKey] ?? 0) > 0"
                          class="num rounded-full bg-amber-soft text-amber px-1.5 py-0.2 text-[10px] font-semibold"
                        >
                          {{ badges[sub.badgeKey] }}
                        </span>
                      </button>
                    </li>
                  </ul>
                </li>
              </ul>
            </div>
          </nav>
          <div v-if="showLogout" class="p-3 border-t border-border">
            <div class="flex items-center justify-between gap-2 rounded-lg bg-surface border border-border px-3 py-2.5">
              <div class="flex items-center gap-2 min-w-0">
                <span class="h-7 w-7 rounded-full bg-pine-soft text-pine flex items-center justify-center shrink-0">
                  <User class="h-3.5 w-3.5" :stroke-width="1.75" />
                </span>
                <div class="min-w-0">
                  <div class="text-xs font-medium text-ink truncate">{{ displayUsername }}</div>
                  <div class="text-[11px] text-ink-muted leading-none mt-0.5">已登录</div>
                </div>
              </div>
              <button
                type="button"
                :disabled="signingOut"
                class="inline-flex items-center gap-1.5 rounded-lg border border-border px-2.5 py-1.5 text-xs font-medium text-ink-secondary hover:text-rust hover:border-rust/30 hover:bg-rust-soft disabled:opacity-50 transition-colors duration-150 shrink-0 cursor-pointer"
                @click="handleLogout"
              >
                <LogOut class="h-3.5 w-3.5" :stroke-width="1.75" />
                <span>{{ signingOut ? '退出中…' : '退出登录' }}</span>
              </button>
            </div>
          </div>
        </div>
      </div>
    </Teleport>

    <main class="flex-1 min-w-0 pb-20 lg:pb-10">
      <div class="mx-auto max-w-[1320px] px-4 py-5 sm:px-6 lg:px-8 lg:py-7 min-w-0">
        <slot />
      </div>
    </main>

    <!-- 移动端底部固定 4 项：总控 / 汽车 / 房产 / 账本 -->
    <nav
      class="lg:hidden fixed bottom-0 inset-x-0 z-30 bg-surface/95 backdrop-blur-md border-t border-border"
      aria-label="底部导航"
    >
      <div class="grid grid-cols-4 h-15 px-1">
        <button
          type="button"
          class="flex flex-col items-center justify-center gap-0.5 text-[11px]"
          :class="route.path === '/' ? 'text-pine font-medium' : 'text-ink-secondary'"
          @click="go(MODULE_PATHS.dashboard)"
        >
          <LayoutDashboard class="h-5 w-5" :stroke-width="1.75" />
          <span>总控</span>
        </button>
        <button
          type="button"
          class="flex flex-col items-center justify-center gap-0.5 text-[11px]"
          :class="isActive(MODULE_PATHS.car) ? 'text-pine font-medium' : 'text-ink-secondary'"
          @click="go(MODULE_PATHS.carSelect)"
        >
          <Car class="h-5 w-5" :stroke-width="1.75" />
          <span>汽车</span>
        </button>
        <button
          type="button"
          class="flex flex-col items-center justify-center gap-0.5 text-[11px]"
          :class="isActive(MODULE_PATHS.house) ? 'text-pine font-medium' : 'text-ink-secondary'"
          @click="go(MODULE_PATHS.housePlan)"
        >
          <Home class="h-5 w-5" :stroke-width="1.75" />
          <span>房产</span>
        </button>
        <button
          type="button"
          class="relative flex flex-col items-center justify-center gap-0.5 text-[11px]"
          :class="isActive(MODULE_PATHS.ledger) ? 'text-pine font-medium' : 'text-ink-secondary'"
          @click="go(MODULE_PATHS.ledgerOverview)"
        >
          <Wallet class="h-5 w-5" :stroke-width="1.75" />
          <span>账本</span>
          <span
            v-if="pendingCount > 0"
            class="num absolute top-1.5 right-[24%] min-w-4 h-4 px-1 rounded-full bg-amber text-surface text-[10px] font-semibold flex items-center justify-center"
          >
            {{ pendingCount }}
          </span>
        </button>
      </div>
    </nav>

    <AgentDrawer v-if="agentDrawerEverOpened" :open="agentDrawerOpen" @close="agentDrawerOpen = false" />
  </div>
</template>
