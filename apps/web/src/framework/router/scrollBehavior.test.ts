import { describe, expect, it } from 'vitest'
import { resolveScrollBehavior } from './scrollBehavior'

describe('resolveScrollBehavior', () => {
  it('preserves scroll position when only query changes on the same path', () => {
    expect(
      resolveScrollBehavior(
        { path: '/ledger/overview', hash: '' },
        { path: '/ledger/overview', hash: '' },
        null,
      ),
    ).toBe(false)
  })

  it('restores savedPosition on browser back/forward navigation', () => {
    const saved = { left: 0, top: 640 }
    expect(
      resolveScrollBehavior(
        { path: '/ledger/transactions', hash: '' },
        { path: '/ledger/overview', hash: '' },
        saved,
      ),
    ).toEqual(saved)
  })

  it('scrolls smoothly to hash anchor when present', () => {
    expect(
      resolveScrollBehavior(
        { path: '/', hash: '#freshness-panel' },
        { path: '/', hash: '' },
        null,
      ),
    ).toEqual({ el: '#freshness-panel', behavior: 'smooth' })
  })

  it('scrolls to top when navigating to a different route path', () => {
    expect(
      resolveScrollBehavior(
        { path: '/car/select', hash: '' },
        { path: '/house/plan', hash: '' },
        null,
      ),
    ).toEqual({ top: 0 })
  })
})
