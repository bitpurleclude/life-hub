import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  ApiRequestError,
  fetchCarHousePlan,
  fetchHouseCalc,
  fetchHouseScenarios,
  fetchLedgerOverview,
  fetchLedgerTransactions,
  fetchMeta,
} from './index'

function mockAbortableFetch() {
  let capturedSignal: AbortSignal | undefined
  const spy = vi.spyOn(globalThis, 'fetch').mockImplementation((_input, init) => {
    capturedSignal = init?.signal ?? undefined
    return new Promise<Response>((_resolve, reject) => {
      if (capturedSignal?.aborted) {
        reject(new DOMException('The operation was aborted.', 'AbortError'))
        return
      }
      capturedSignal?.addEventListener(
        'abort',
        () => {
          reject(new DOMException('The operation was aborted.', 'AbortError'))
        },
        { once: true },
      )
    })
  })
  return {
    spy,
    getSignal: () => capturedSignal,
  }
}

afterEach(() => {
  vi.useRealTimers()
  vi.restoreAllMocks()
})

describe('API AbortSignal support', () => {
  it('aborts in-flight fetch on external AbortController.abort() and rejects with AbortError (not request_timeout)', async () => {
    const { spy, getSignal } = mockAbortableFetch()
    const controller = new AbortController()

    const pending = fetchHouseCalc({ scenarioId: 'baseline' }, controller.signal)
    expect(spy).toHaveBeenCalledTimes(1)
    expect(getSignal()?.aborted).toBe(false)

    controller.abort()
    expect(getSignal()?.aborted).toBe(true)

    let caught: unknown
    try {
      await pending
    } catch (err) {
      caught = err
    }

    expect(caught).toBeDefined()
    expect(caught).not.toBeInstanceOf(ApiRequestError)
    expect((caught as Error).name).toBe('AbortError')
  })

  it('rejects immediately with AbortError when external signal is already aborted', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch')
    const controller = new AbortController()
    controller.abort('already cancelled')

    let caught: unknown
    try {
      await fetchHouseScenarios(undefined, controller.signal)
    } catch (err) {
      caught = err
    }

    expect(fetchSpy).not.toHaveBeenCalled()
    expect(caught).not.toBeInstanceOf(ApiRequestError)
    expect((caught as Error).name).toBe('AbortError')
  })

  it('rejects with ApiRequestError(request_timeout) when internal timeout expires', async () => {
    vi.useFakeTimers()
    const { getSignal } = mockAbortableFetch()

    const pending = fetchCarHousePlan({ scenarioId: 'baseline' })
    const assertion = expect(pending).rejects.toMatchObject({
      status: 0,
      code: 'request_timeout',
    })

    await vi.advanceTimersByTimeAsync(15_000)
    await assertion
    expect(getSignal()?.aborted).toBe(true)
  })

  it('falls back cleanly when AbortSignal.any is unavailable', async () => {
    const originalAny = AbortSignal.any
    Object.defineProperty(AbortSignal, 'any', {
      value: undefined,
      configurable: true,
      writable: true,
    })

    try {
      const { getSignal } = mockAbortableFetch()
      const controller = new AbortController()
      const pending = fetchCarHousePlan({ scenarioId: 'baseline' }, controller.signal)

      controller.abort()
      expect(getSignal()?.aborted).toBe(true)

      let caught: unknown
      try {
        await pending
      } catch (err) {
        caught = err
      }
      expect(caught).not.toBeInstanceOf(ApiRequestError)
      expect((caught as Error).name).toBe('AbortError')
    } finally {
      Object.defineProperty(AbortSignal, 'any', {
        value: originalAny,
        configurable: true,
        writable: true,
      })
    }
  })

  it('forwards external AbortSignal on newly updated GET helpers (fetchLedgerTransactions, fetchLedgerOverview, fetchMeta)', async () => {
    const cases: Array<{ name: string; invoke: (signal: AbortSignal) => Promise<unknown> }> = [
      {
        name: 'fetchLedgerTransactions',
        invoke: (signal) => fetchLedgerTransactions({ page: 1, pageSize: 20 }, signal),
      },
      {
        name: 'fetchLedgerOverview(AbortSignal)',
        invoke: (signal) => fetchLedgerOverview(signal),
      },
      {
        name: 'fetchLedgerOverview(QueryContext)',
        invoke: (signal) => fetchLedgerOverview({ signal }),
      },
      {
        name: 'fetchMeta(AbortSignal)',
        invoke: (signal) => fetchMeta(signal),
      },
      {
        name: 'fetchMeta(QueryContext)',
        invoke: (signal) => fetchMeta({ signal }),
      },
    ]

    for (const c of cases) {
      const { spy, getSignal } = mockAbortableFetch()
      const controller = new AbortController()

      const pending = c.invoke(controller.signal)
      expect(spy, c.name).toHaveBeenCalledTimes(1)
      expect(getSignal()?.aborted, c.name).toBe(false)

      controller.abort()
      expect(getSignal()?.aborted, c.name).toBe(true)

      let caught: unknown
      try {
        await pending
      } catch (err) {
        caught = err
      }
      expect(caught, c.name).not.toBeInstanceOf(ApiRequestError)
      expect((caught as Error).name, c.name).toBe('AbortError')

      vi.restoreAllMocks()
    }
  })
})
