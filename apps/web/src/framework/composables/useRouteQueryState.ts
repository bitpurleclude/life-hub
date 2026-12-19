import { ref, watch, type Ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

export interface RouteQueryStateOptions<T extends string> {
  /** URL 参数不存在或非法时的默认值 */
  defaultValue: T
  /** 将 URL query 原始值解析为合法状态 */
  parse?: (raw: unknown) => T
  /** 当值等于 defaultValue 时是否从 URL 中省略该参数，默认 false */
  omitDefault?: boolean
}

/**
 * 框架级 URL 查询参数双向同步组合函数。
 *
 * 配合 `resolveScrollBehavior` 的同路径保位策略，页内切换月份/Tab/筛选时
 * 同步更新地址栏但不产生历史栈噪音、不触发页面滚回顶部。
 */
export function useRouteQueryState<T extends string>(
  key: string,
  options: RouteQueryStateOptions<T>,
): {
  state: Ref<T>
  setState: (next: T) => void
  hasInitialQuery: boolean
} {
  const route = useRoute()
  const router = useRouter()
  const parse = options.parse ?? ((raw: unknown) => (typeof raw === 'string' && raw ? (raw as T) : options.defaultValue))

  const hasInitialQuery = typeof route.query[key] === 'string' && Boolean(route.query[key])
  const state = ref<T>(parse(route.query[key])) as Ref<T>

  watch(
    () => route.query[key],
    (raw) => {
      const parsed = parse(raw)
      if (state.value !== parsed) {
        state.value = parsed
      }
    },
  )

  function setState(next: T) {
    state.value = next
    const nextQuery = { ...route.query }
    if (options.omitDefault && next === options.defaultValue) {
      delete nextQuery[key]
    } else {
      nextQuery[key] = next
    }
    const currentRaw = typeof route.query[key] === 'string' ? route.query[key] : undefined
    const targetRaw = typeof nextQuery[key] === 'string' ? nextQuery[key] : undefined
    if (currentRaw === targetRaw) return
    void router.replace({ query: nextQuery })
  }

  return {
    state,
    setState,
    hasInitialQuery,
  }
}
