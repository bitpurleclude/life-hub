import { describe, expect, it, vi } from 'vitest'
import { QueryClient } from '@tanstack/vue-query'
import { LEDGER_DEPENDENT_QUERY_PREFIXES, LEDGER_QUERY_KEYS } from './useLedgerMutations'

describe('useLedgerMutations cross-module invalidation', () => {
  it('includes ledger, overview, car, house, and car-house plan prefixes', async () => {
    const qc = new QueryClient()
    const spy = vi.spyOn(qc, 'invalidateQueries')

    await Promise.all(
      LEDGER_DEPENDENT_QUERY_PREFIXES.map((queryKey) => qc.invalidateQueries({ queryKey })),
    )

    const calledKeys = spy.mock.calls.map(([arg]) =>
      typeof arg === 'function' ? arg().queryKey : arg?.queryKey,
    )
    expect(calledKeys).toContainEqual(['ledger'])
    expect(calledKeys).toContainEqual(['overview'])
    expect(calledKeys).toContainEqual(['car-cars'])
    expect(calledKeys).toContainEqual(['car-radar'])
    expect(calledKeys).toContainEqual(['house-scenarios'])
    expect(calledKeys).toContainEqual(['house-calc'])
    expect(calledKeys).toContainEqual(['car-house-plan'])
    expect(LEDGER_QUERY_KEYS.overview).toEqual(['ledger', 'overview'])
    expect(LEDGER_QUERY_KEYS.panorama(false)).toEqual(['ledger', 'panorama', false])
  })
})
