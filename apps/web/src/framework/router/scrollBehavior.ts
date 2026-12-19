import type { RouteLocationNormalized, RouterScrollBehavior } from 'vue-router'

export type ScrollSavedPosition = { left: number; top: number } | null

/**
 * 全站统一的路由滚动策略：
 * 1. 浏览器前进/后退：恢复历史滚动位置（savedPosition）；
 * 2. 带锚点 hash：平滑滚动到对应元素；
 * 3. 同页面仅变更 query 参数（如切换月份、分页、筛选、页内 Tab）：保持当前滚动位置，绝不弹回顶部；
 * 4. 跨页面路由跳转：回到页面顶部。
 */
export function resolveScrollBehavior(
  to: Pick<RouteLocationNormalized, 'path' | 'hash'>,
  from: Pick<RouteLocationNormalized, 'path' | 'hash'>,
  savedPosition: ScrollSavedPosition,
): ReturnType<RouterScrollBehavior> {
  if (savedPosition) {
    return savedPosition
  }
  if (to.hash) {
    return { el: to.hash, behavior: 'smooth' }
  }
  if (to.path === from.path) {
    return false
  }
  return { top: 0 }
}
