import { ref, watch, type Ref } from 'vue'
import { useRoute, useRouter, type LocationQuery, type LocationQueryRaw, type Router } from 'vue-router'

export interface RouteQueryStateOptions<T extends string> {
  /** URL 参数不存在或非法时的默认值 */
  defaultValue: T
  /** 将 URL query 原始值解析为合法状态 */
  parse?: (raw: unknown) => T
  /** 当值等于 defaultValue 时是否从 URL 中省略该参数，默认 false */
  omitDefault?: boolean
}

interface PendingQueryBatch {
  patches: Map<string, string | undefined>
  scheduled: boolean
  basePath: string
  getQuery: () => LocationQuery
  getPath: () => string
}

const pendingBatches = new WeakMap<Router, PendingQueryBatch>()

function flushQueryBatch(router: Router) {
  const batch = pendingBatches.get(router)
  if (!batch) return
  pendingBatches.delete(router)

  if (batch.getPath() !== batch.basePath) return

  const currentQuery = batch.getQuery()
  const nextQuery: LocationQueryRaw = { ...currentQuery }
  let changed = false

  for (const [key, targetVal] of batch.patches) {
    const existingRaw = currentQuery[key]
    const existingStr = typeof existingRaw === 'string' ? existingRaw : undefined
    if (targetVal === undefined) {
      if (key in nextQuery) {
        delete nextQuery[key]
        changed = true
      }
    } else if (existingStr !== targetVal || Array.isArray(existingRaw)) {
      nextQuery[key] = targetVal
      changed = true
    }
  }

  if (changed) {
    void router.replace({ query: nextQuery })
  }
}

/**
 * 框架级 URL 查询参数双向同步组合函数。
 *
 * 配合 `resolveScrollBehavior` 的同路径保位策略，页内切换月份/Tab/筛选时
 * 同步更新地址栏但不产生历史栈噪音、不触发页面滚回顶部。
 * 同一微任务内的多键并发更新会自动合批为单次 `router.replace`，避免相互覆盖。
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
    const targetRaw = options.omitDefault && next === options.defaultValue ? undefined : next
    const currentRaw = typeof route.query[key] === 'string' ? route.query[key] : undefined

    let batch = pendingBatches.get(router)
    if (batch && batch.basePath !== route.path) {
      pendingBatches.delete(router)
      batch = undefined
    }

    if (!batch && currentRaw === targetRaw && !Array.isArray(route.query[key])) {
      return
    }

    if (!batch) {
      batch = {
        patches: new Map<string, string | undefined>(),
        scheduled: false,
        basePath: route.path,
        getQuery: () => router.currentRoute?.value?.query ?? route.query,
        getPath: () => router.currentRoute?.value?.path ?? route.path,
      }
      pendingBatches.set(router, batch)
    }

    batch.patches.set(key, targetRaw)

    if (!batch.scheduled) {
      batch.scheduled = true
      queueMicrotask(() => flushQueryBatch(router))
    }
  }

  return {
    state,
    setState,
    hasInitialQuery,
  }
}
