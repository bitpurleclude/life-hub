import { computed, effectScope, reactive } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { LocationQuery, LocationQueryRaw, Router } from 'vue-router'

const mockState: {
  route: { path: string; query: LocationQuery }
  replace: ReturnType<typeof vi.fn>
  router: Router
} = (() => {
  const route = reactive<{ path: string; query: LocationQuery }>({
    path: '/ledger/transactions',
    query: {},
  })
  const replace = vi.fn(async (loc: { query?: LocationQueryRaw }) => {
    route.query = { ...(loc.query ?? {}) } as LocationQuery
  })
  const router = {
    currentRoute: computed(() => route),
    replace,
  } as unknown as Router
  return { route, replace, router }
})()

vi.mock('vue-router', () => ({
  useRoute: () => mockState.route,
  useRouter: () => mockState.router,
}))

import { useRouteQueryState } from './useRouteQueryState'

async function flushMicrotasks() {
  await Promise.resolve()
  await Promise.resolve()
}

describe('useRouteQueryState', () => {
  beforeEach(() => {
    mockState.route.path = '/ledger/transactions'
    mockState.route.query = {}
    mockState.replace.mockClear()
  })

  it('batches simultaneous multi-key setState calls in the same tick without overwriting earlier keys', async () => {
    const scope = effectScope()
    const { tab, month } = scope.run(() => ({
      tab: useRouteQueryState<string>('tab', { defaultValue: 'all', omitDefault: true }),
      month: useRouteQueryState<string>('month', { defaultValue: '' }),
    }))!

    // Synchronously update two different query keys in the same tick
    tab.setState('rules')
    month.setState('2026-11')

    expect(tab.state.value).toBe('rules')
    expect(month.state.value).toBe('2026-11')
    expect(mockState.replace).not.toHaveBeenCalled()

    await flushMicrotasks()

    expect(mockState.replace).toHaveBeenCalledTimes(1)
    expect(mockState.replace).toHaveBeenCalledWith({
      query: { tab: 'rules', month: '2026-11' },
    })
    expect(mockState.route.query).toEqual({ tab: 'rules', month: '2026-11' })

    scope.stop()
  })

  it('preserves unrelated existing query params and handles omitDefault alongside other updates', async () => {
    mockState.route.query = { tab: 'rules', search: 'coffee' }

    const scope = effectScope()
    const { tab, view } = scope.run(() => ({
      tab: useRouteQueryState<string>('tab', { defaultValue: 'all', omitDefault: true }),
      view: useRouteQueryState<string>('view', { defaultValue: 'list' }),
    }))!

    // Reset tab back to default (omitted) while setting view in the same tick
    tab.setState('all')
    view.setState('pending')

    await flushMicrotasks()

    expect(mockState.replace).toHaveBeenCalledTimes(1)
    expect(mockState.replace).toHaveBeenCalledWith({
      query: { search: 'coffee', view: 'pending' },
    })

    scope.stop()
  })

  it('skips router.replace when a key is changed and reverted back to current value in the same tick', async () => {
    mockState.route.query = { tab: 'rules' }

    const scope = effectScope()
    const tab = scope.run(() =>
      useRouteQueryState<string>('tab', { defaultValue: 'all', omitDefault: true }),
    )!

    tab.setState('bills')
    tab.setState('rules')

    await flushMicrotasks()

    expect(mockState.replace).not.toHaveBeenCalled()
    expect(tab.state.value).toBe('rules')

    scope.stop()
  })

  it('syncs state when route.query changes externally', async () => {
    const scope = effectScope()
    const view = scope.run(() =>
      useRouteQueryState<string>('view', { defaultValue: 'list', omitDefault: true }),
    )!

    expect(view.state.value).toBe('list')
    mockState.route.query = { view: 'transfers' }
    await flushMicrotasks()
    expect(view.state.value).toBe('transfers')

    scope.stop()
  })
})
