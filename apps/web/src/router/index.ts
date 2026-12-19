import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'
import { setUnauthorizedHandler } from '@/api'
import { useAuth } from '@/composables/useAuth'
import { buildRoutesFromRegistry } from '@/framework/modules'
import { resolveScrollBehavior } from '@/framework/router/scrollBehavior'
import { queryClient } from '@/queryClient'

declare module 'vue-router' {
  interface RouteMeta {
    title?: string
    public?: boolean
    hideShell?: boolean
  }
}

const routes: RouteRecordRaw[] = [
  {
    path: '/login',
    name: 'login',
    component: () => import('@/views/LoginView.vue'),
    meta: {
      title: '登录',
      public: true,
      hideShell: true,
    },
  },
  ...buildRoutesFromRegistry(),
]

const router = createRouter({
  history: createWebHistory(),
  routes,
  scrollBehavior: resolveScrollBehavior,
})

router.beforeEach(async (to) => {
  const auth = useAuth()
  await auth.ensureAuthChecked()

  if (!auth.checked.value) {
    return true
  }

  if (auth.authRequired.value && !auth.authenticated.value && !to.meta.public) {
    return {
      name: 'login',
      query: to.fullPath && to.fullPath !== '/' ? { redirect: to.fullPath } : undefined,
    }
  }

  if (to.name === 'login' && (auth.authenticated.value || !auth.authRequired.value)) {
    return { path: '/' }
  }

  return true
})

let redirectingToLogin = false

setUnauthorizedHandler(() => {
  const auth = useAuth()
  auth.markUnauthorized()
  queryClient.clear()

  const current = router.currentRoute.value
  if (current.name === 'login' || redirectingToLogin) return

  redirectingToLogin = true
  const redirect = current.fullPath && current.fullPath !== '/' ? current.fullPath : undefined
  void router
    .replace({
      name: 'login',
      query: redirect ? { redirect } : undefined,
    })
    .finally(() => {
      redirectingToLogin = false
    })
})

router.afterEach((to) => {
  const title = to.meta.title
  document.title = title ? `${title} · life-hub` : 'life-hub · 个人事务与财务手账'
})

export default router
