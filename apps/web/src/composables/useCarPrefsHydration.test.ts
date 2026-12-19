import { describe, expect, it } from 'vitest'
import { resolveHydratedCarPrefs, selectDefaultCompareIds, type CarIdentity } from './useCarPrefsHydration'

function makeCar(id: string, status: string, weighted: number): CarIdentity {
  return { id, status, weighted }
}

const SAMPLE_CARS: CarIdentity[] = [
  makeCar('out-high', 'out', 9.5),
  makeCar('alt-1', 'alt', 8.4),
  makeCar('main-2', 'main', 8.2),
  makeCar('main-1', 'main', 8.9),
  makeCar('watch-1', 'watch', 8.7),
  makeCar('alt-2', 'alt', 7.9),
]

describe('selectDefaultCompareIds', () => {
  it('prefers main then alt cars sorted by weighted score descending', () => {
    expect(selectDefaultCompareIds(SAMPLE_CARS)).toEqual(['main-1', 'main-2', 'alt-1', 'alt-2'])
  })

  it('caps selection at maxCount', () => {
    const many = Array.from({ length: 8 }, (_, i) => makeCar(`m-${i}`, 'main', 9 - i * 0.1))
    expect(selectDefaultCompareIds(many, 6)).toHaveLength(6)
  })

  it('falls back to non-out cars when fewer than 2 main/alt cars exist', () => {
    const cars = [
      makeCar('out-1', 'out', 9.9),
      makeCar('watch-1', 'watch', 8.1),
      makeCar('budget-1', 'budget', 8.5),
      makeCar('main-1', 'main', 8.8),
    ]
    expect(selectDefaultCompareIds(cars)).toEqual(['main-1', 'budget-1', 'watch-1'])
  })
})

describe('resolveHydratedCarPrefs', () => {
  const baseOptions = {
    cars: SAMPLE_CARS,
    downPaymentOptions: [0.3, 0.4, 0.5],
    planOptions: [{ id: 'A' }, { id: 'B' }],
  }

  it('prioritizes valid server prefs and filters out removed car IDs', () => {
    const res = resolveHydratedCarPrefs({
      ...baseOptions,
      serverPrefs: {
        downPayment: 0.4,
        plan: 'B',
        cashflowBasis: 'plan',
        selectedCarIds: ['deleted-car', 'main-2', 'alt-1'],
        activeGroupFilter: 'main',
        activeBodyFilter: 'suv',
        activeBrandFilter: 'brand-a',
        activeStageFilter: 'on_sale',
      },
      localPrefs: {
        downPayment: 0.5,
        plan: 'A',
        selectedCarIds: ['main-1'],
      },
    })

    expect(res).toEqual({
      downPayment: 0.4,
      plan: 'B',
      cashflowBasis: 'plan',
      financeMode: 'best',
      financeOverrides: {},
      selectedCarIds: ['main-2', 'alt-1'],
      activeGroupFilter: 'main',
      activeBodyFilter: 'suv',
      activeBrandFilter: 'brand-a',
      activeStageFilter: 'on_sale',
      shouldSeedToServer: false,
    })
  })

  it('uses local prefs and marks shouldSeedToServer when server has no valid selected cars', () => {
    const res = resolveHydratedCarPrefs({
      ...baseOptions,
      serverPrefs: {
        selectedCarIds: ['stale-only'],
      },
      localPrefs: {
        downPayment: 0.5,
        plan: 'B',
        cashflowBasis: 'plan',
        selectedCarIds: ['watch-1', 'main-1', 'stale-local'],
      },
    })

    expect(res.selectedCarIds).toEqual(['watch-1', 'main-1'])
    expect(res.downPayment).toBe(0.5)
    expect(res.plan).toBe('B')
    expect(res.cashflowBasis).toBe('plan')
    expect(res.shouldSeedToServer).toBe(true)
  })

  it('accepts arbitrary down payment ratio within [0, 1] such as 15% or 100% full cash', () => {
    const res = resolveHydratedCarPrefs({
      ...baseOptions,
      serverPrefs: {
        downPayment: 0.15,
        plan: 'A',
        selectedCarIds: ['main-1'],
      },
      localPrefs: {},
    })
    expect(res.downPayment).toBe(0.15)

    const fullCash = resolveHydratedCarPrefs({
      ...baseOptions,
      serverPrefs: {
        downPayment: 1,
        plan: 'B',
        selectedCarIds: ['main-1'],
      },
      localPrefs: {},
    })
    expect(fullCash.downPayment).toBe(1)
  })

  it('falls back to main/alt default cars when both server and local have no valid IDs', () => {
    const res = resolveHydratedCarPrefs({
      ...baseOptions,
      serverPrefs: null,
      localPrefs: {
        downPayment: 1.5, // out of [0, 1] range
        plan: 'Z', // invalid option
        selectedCarIds: ['non-existent'],
      },
      fallbackDownPayment: 0.3,
      fallbackPlan: 'A',
    })

    expect(res.downPayment).toBe(0.3)
    expect(res.plan).toBe('A')
    expect(res.cashflowBasis).toBe('ledger')
    expect(res.selectedCarIds).toEqual(['main-1', 'main-2', 'alt-1', 'alt-2'])
    expect(res.shouldSeedToServer).toBe(false)
  })
})
