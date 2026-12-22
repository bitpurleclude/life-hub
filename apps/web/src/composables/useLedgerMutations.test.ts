import { describe, expect, it, vi } from 'vitest'
import { QueryClient } from '@tanstack/vue-query'
import { invalidateAgentDomains, queryKeysForAgentDomains } from '@/components/agent/agentHelpers'
import { LEDGER_DEPENDENT_QUERY_PREFIXES, LEDGER_QUERY_KEYS } from './useLedgerMutations'

describe('useLedgerMutations cross-module invalidation', () => {
  it('delegates to queryKeysForAgentDomains(["ledger"]) with zero drift', async () => {
    expect(LEDGER_DEPENDENT_QUERY_PREFIXES).toEqual(queryKeysForAgentDomains(['ledger']))

    const qc = new QueryClient()
    const spy = vi.spyOn(qc, 'invalidateQueries')

    await invalidateAgentDomains(qc, ['ledger'])

    const calledKeys = spy.mock.calls.map(([arg]) =>
      typeof arg === 'function' ? arg().queryKey : arg?.queryKey,
    )
    expect(calledKeys).toContainEqual(['ledger'])
    expect(calledKeys).toContainEqual(['overview'])
    expect(calledKeys).toContainEqual(['checks'])
    expect(calledKeys).toContainEqual(['car-cars'])
    expect(calledKeys).toContainEqual(['car-radar'])
    expect(calledKeys).toContainEqual(['house-scenarios'])
    expect(calledKeys).toContainEqual(['house-calc'])
    expect(calledKeys).toContainEqual(['car-house-plan'])
    expect(LEDGER_QUERY_KEYS.overview).toEqual(['ledger', 'overview'])
    expect(LEDGER_QUERY_KEYS.panorama(false)).toEqual(['ledger', 'panorama', false])
  })
})
