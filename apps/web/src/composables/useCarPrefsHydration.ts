import { nextTick, onScopeDispose, ref, watch, type Ref } from 'vue'
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { fetchCarPrefs, saveCarPrefs } from '@/api'
import { QUERY_KEYS } from '@/api/queryKeys'
import type { CarOut, CarPrefsOut, CarsOut } from '@/types'

export const CAR_PREFS_STORAGE_KEY = 'lifehub.carDecision.prefs.v2'
const LEGACY_STORAGE_KEY = 'lifehub.carDecision.prefs.v1'
export const MAX_FINALIST_CARS = 6

export interface CarDecisionPrefs {
  downPayment?: number
  plan?: string
  cashflowBasis?: 'ledger' | 'plan'
  financeMode?: 'best' | 'standard'
  financeOverrides?: Record<string, string>
  selectedCarIds?: string[]
  activeGroupFilter?: string
  activeBodyFilter?: string
  activeBrandFilter?: string
  activeStageFilter?: string
}

export type CarIdentity = Pick<CarOut, 'id' | 'status' | 'weighted'>

export interface HydrateCarPrefsInput {
  serverPrefs: CarPrefsOut | null | undefined
  localPrefs: CarDecisionPrefs
  cars: ReadonlyArray<CarIdentity>
  defaultCompareIds?: ReadonlyArray<string>
  downPaymentOptions: number[]
  planOptions: Array<{ id: string }>
  fallbackDownPayment?: number
  fallbackPlan?: string
}

export interface HydratedCarPrefs {
  downPayment: number
  plan: string
  cashflowBasis: 'ledger' | 'plan'
  financeMode: 'best' | 'standard'
  financeOverrides: Record<string, string>
  selectedCarIds: string[]
  activeGroupFilter: string
  activeBodyFilter: string
  activeBrandFilter: string
  activeStageFilter: string
  shouldSeedToServer: boolean
}

/**
 * 尚未保存过对比偏好时的默认决赛圈清单：
 * 优先取状态为「主推（main）」或「备选（alt）」的车型（按主推优先、加权分降序），
 * 不足 2 台时回退至未出局的高分车型。
 */
export function selectDefaultCompareIds(cars: ReadonlyArray<CarIdentity>, maxCount = MAX_FINALIST_CARS): string[] {
  const mainAndAlt = cars
    .filter((c) => c.status === 'main' || c.status === 'alt')
    .sort((a, b) => {
      const rankA = a.status === 'main' ? 0 : 1
      const rankB = b.status === 'main' ? 0 : 1
      if (rankA !== rankB) return rankA - rankB
      return b.weighted - a.weighted
    })
    .slice(0, maxCount)
    .map((c) => c.id)

  if (mainAndAlt.length >= 2) return mainAndAlt

  const nonOut = cars
    .filter((c) => c.status !== 'out')
    .sort((a, b) => b.weighted - a.weighted)
    .slice(0, Math.min(3, maxCount))
    .map((c) => c.id)

  if (nonOut.length >= 2) return nonOut
  return cars.slice(0, Math.min(2, maxCount)).map((c) => c.id)
}

/**
 * 纯函数：合并服务端偏好、本地偏好与当前有效车型清单，输出水合后的完整筛选与选中状态。
 * 优先级：服务端有效偏好 > 本地有效偏好（同时标记回写服务端） > 默认推荐对比组。
 */
export function resolveHydratedCarPrefs(input: HydrateCarPrefsInput): HydratedCarPrefs {
  const {
    serverPrefs,
    localPrefs,
    cars,
    defaultCompareIds,
    planOptions,
    fallbackDownPayment = 0.3,
    fallbackPlan = 'A',
  } = input

  const planIds = new Set(planOptions.map((p) => p.id))
  const isValidDownPayment = (v: unknown): v is number =>
    typeof v === 'number' && Number.isFinite(v) && v >= 0 && v <= 1
  const isValidPlan = (v: unknown): v is string =>
    typeof v === 'string' && (planIds.size === 0 || planIds.has(v))

  const downPayment = isValidDownPayment(serverPrefs?.downPayment)
    ? serverPrefs!.downPayment
    : isValidDownPayment(localPrefs.downPayment)
      ? localPrefs.downPayment
      : fallbackDownPayment

  const plan = isValidPlan(serverPrefs?.plan)
    ? serverPrefs!.plan
    : isValidPlan(localPrefs.plan)
      ? localPrefs.plan
      : fallbackPlan

  const cashflowBasis: 'ledger' | 'plan' =
    serverPrefs?.cashflowBasis === 'ledger' || serverPrefs?.cashflowBasis === 'plan'
      ? serverPrefs.cashflowBasis
      : localPrefs.cashflowBasis === 'plan'
        ? 'plan'
        : 'ledger'

  const financeMode: 'best' | 'standard' =
    serverPrefs?.financeMode === 'best' || serverPrefs?.financeMode === 'standard'
      ? serverPrefs.financeMode
      : localPrefs.financeMode === 'standard'
        ? 'standard'
        : 'best'

  const pickOverrides = (raw: unknown): Record<string, string> => {
    if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return {}
    const out: Record<string, string> = {}
    for (const [k, v] of Object.entries(raw as Record<string, unknown>)) {
      if (typeof k === 'string' && typeof v === 'string' && v) {
        out[k] = v
      }
    }
    return out
  }
  const serverOverrides = pickOverrides(serverPrefs?.financeOverrides)
  const localOverrides = pickOverrides(localPrefs.financeOverrides)
  const financeOverrides = Object.keys(serverOverrides).length > 0 ? serverOverrides : localOverrides

  const pickFilter = (srvVal: unknown, localVal: unknown) =>
    typeof srvVal === 'string' ? srvVal : typeof localVal === 'string' ? localVal : 'all'

  const validIds = new Set(cars.map((c) => c.id))
  const serverIds = (serverPrefs?.selectedCarIds ?? [])
    .filter((id) => validIds.has(id))
    .slice(0, MAX_FINALIST_CARS)
  const localIds = (localPrefs.selectedCarIds ?? [])
    .filter((id): id is string => typeof id === 'string' && validIds.has(id))
    .slice(0, MAX_FINALIST_CARS)

  let selectedCarIds: string[]
  let shouldSeedToServer = false

  const serverDefaultIds = (defaultCompareIds ?? [])
    .filter((id) => validIds.has(id))
    .slice(0, MAX_FINALIST_CARS)

  if (serverIds.length >= 1) {
    selectedCarIds = serverIds
  } else if (localIds.length >= 1) {
    selectedCarIds = localIds
    shouldSeedToServer = true
  } else if (serverDefaultIds.length >= 1) {
    selectedCarIds = serverDefaultIds
  } else {
    selectedCarIds = selectDefaultCompareIds(cars)
  }

  return {
    downPayment,
    plan,
    cashflowBasis,
    financeMode,
    financeOverrides,
    selectedCarIds,
    activeGroupFilter: pickFilter(serverPrefs?.activeGroupFilter, localPrefs.activeGroupFilter),
    activeBodyFilter: pickFilter(serverPrefs?.activeBodyFilter, localPrefs.activeBodyFilter),
    activeBrandFilter: pickFilter(serverPrefs?.activeBrandFilter, localPrefs.activeBrandFilter),
    activeStageFilter: pickFilter(serverPrefs?.activeStageFilter, localPrefs.activeStageFilter),
    shouldSeedToServer,
  }
}

export function loadLocalCarPrefs(): CarDecisionPrefs {
  try {
    const raw = localStorage.getItem(CAR_PREFS_STORAGE_KEY) || localStorage.getItem(LEGACY_STORAGE_KEY)
    if (!raw) return {}
    const parsed = JSON.parse(raw)
    return parsed && typeof parsed === 'object' ? (parsed as CarDecisionPrefs) : {}
  } catch {
    return {}
  }
}

export function saveLocalCarPrefs(prefs: CarDecisionPrefs): void {
  try {
    localStorage.setItem(CAR_PREFS_STORAGE_KEY, JSON.stringify(prefs))
  } catch {
    /* ignore storage quota / private mode errors */
  }
}

export function useCarPrefsHydration(options: {
  onSaveError?: (err: unknown) => void
}) {
  const queryClient = useQueryClient()
  const initialPrefs = loadLocalCarPrefs()

  const downPayment = ref<number>(
    typeof initialPrefs.downPayment === 'number' &&
      Number.isFinite(initialPrefs.downPayment) &&
      initialPrefs.downPayment >= 0 &&
      initialPrefs.downPayment <= 1
      ? initialPrefs.downPayment
      : 0.3,
  )
  const plan = ref<string>(typeof initialPrefs.plan === 'string' ? initialPrefs.plan : 'A')
  const cashflowBasis = ref<'ledger' | 'plan'>(initialPrefs.cashflowBasis === 'plan' ? 'plan' : 'ledger')
  const financeMode = ref<'best' | 'standard'>(initialPrefs.financeMode === 'standard' ? 'standard' : 'best')
  const financeOverrides = ref<Record<string, string>>(
    initialPrefs.financeOverrides && typeof initialPrefs.financeOverrides === 'object'
      ? { ...initialPrefs.financeOverrides }
      : {},
  )
  const selectedCarIds = ref<string[]>(
    Array.isArray(initialPrefs.selectedCarIds)
      ? initialPrefs.selectedCarIds.filter((x): x is string => typeof x === 'string').slice(0, MAX_FINALIST_CARS)
      : [],
  )
  const activeGroupFilter = ref<string>(
    typeof initialPrefs.activeGroupFilter === 'string' ? initialPrefs.activeGroupFilter : 'all',
  )
  const activeBodyFilter = ref<string>(
    typeof initialPrefs.activeBodyFilter === 'string' ? initialPrefs.activeBodyFilter : 'all',
  )
  const activeBrandFilter = ref<string>(
    typeof initialPrefs.activeBrandFilter === 'string' ? initialPrefs.activeBrandFilter : 'all',
  )
  const activeStageFilter = ref<string>(
    typeof initialPrefs.activeStageFilter === 'string' ? initialPrefs.activeStageFilter : 'all',
  )

  const hasHydrated = ref(false)
  let isHydrating = false

  const {
    data: serverPrefs,
    isSuccess: serverPrefsReady,
    isError: serverPrefsFailed,
  } = useQuery({
    queryKey: QUERY_KEYS.car.prefs,
    queryFn: fetchCarPrefs,
    retry: false,
  })

  const savePrefsMutation = useMutation({
    mutationFn: saveCarPrefs,
    onSuccess: (saved) => {
      queryClient.setQueryData(QUERY_KEYS.car.prefs, saved)
    },
    onError: (err) => {
      options.onSaveError?.(err)
    },
  })

  function buildPayload(): CarDecisionPrefs {
    return {
      downPayment: downPayment.value,
      plan: plan.value,
      cashflowBasis: cashflowBasis.value,
      financeMode: financeMode.value,
      financeOverrides: financeOverrides.value,
      selectedCarIds: selectedCarIds.value,
      activeGroupFilter: activeGroupFilter.value,
      activeBodyFilter: activeBodyFilter.value,
      activeBrandFilter: activeBrandFilter.value,
      activeStageFilter: activeStageFilter.value,
    }
  }

  let persistTimer: ReturnType<typeof setTimeout> | null = null

  function clearPersistTimer() {
    if (persistTimer !== null) {
      clearTimeout(persistTimer)
      persistTimer = null
    }
  }

  onScopeDispose(clearPersistTimer)

  function persistCurrentPrefs(immediate = false) {
    if (!hasHydrated.value || isHydrating) return
    const payload = buildPayload()
    saveLocalCarPrefs(payload)
    clearPersistTimer()
    if (immediate) {
      savePrefsMutation.mutate(payload)
      return
    }
    persistTimer = setTimeout(() => {
      persistTimer = null
      savePrefsMutation.mutate(buildPayload())
    }, 400)
  }

  function bindCarsData(carsData: Ref<CarsOut | undefined>) {
    watch(
      [carsData, serverPrefs, serverPrefsReady, serverPrefsFailed],
      ([val, srv, srvReady, srvFailed]) => {
        if (!val) return
        if (!srvReady && !srvFailed) return

        if (!hasHydrated.value) {
          isHydrating = true
          const resolved = resolveHydratedCarPrefs({
            serverPrefs: srv,
            localPrefs: {
              ...initialPrefs,
              downPayment: downPayment.value,
              plan: plan.value,
              cashflowBasis: cashflowBasis.value,
              financeMode: financeMode.value,
              financeOverrides: financeOverrides.value,
              selectedCarIds: selectedCarIds.value,
              activeGroupFilter: activeGroupFilter.value,
              activeBodyFilter: activeBodyFilter.value,
              activeBrandFilter: activeBrandFilter.value,
              activeStageFilter: activeStageFilter.value,
            },
            cars: val.cars,
            defaultCompareIds: val.defaultCompareIds,
            downPaymentOptions: val.downPaymentOptions,
            planOptions: val.planOptions,
            fallbackDownPayment: val.scenario.downPayment,
            fallbackPlan: val.scenario.plan,
          })

          downPayment.value = resolved.downPayment
          plan.value = resolved.plan
          cashflowBasis.value = resolved.cashflowBasis
          financeMode.value = resolved.financeMode
          financeOverrides.value = resolved.financeOverrides
          selectedCarIds.value = resolved.selectedCarIds
          activeGroupFilter.value = resolved.activeGroupFilter
          activeBodyFilter.value = resolved.activeBodyFilter
          activeBrandFilter.value = resolved.activeBrandFilter
          activeStageFilter.value = resolved.activeStageFilter

          hasHydrated.value = true
          saveLocalCarPrefs(buildPayload())
          nextTick(() => {
            isHydrating = false
            if (resolved.shouldSeedToServer) {
              persistCurrentPrefs(true)
            }
          })
          return
        }

        if (val.planOptions.length && !val.planOptions.some((p) => p.id === plan.value)) {
          plan.value = val.scenario.plan
        }
      },
      { immediate: true },
    )
  }

  watch(
    [
      downPayment,
      plan,
      cashflowBasis,
      financeMode,
      financeOverrides,
      selectedCarIds,
      activeGroupFilter,
      activeBodyFilter,
      activeBrandFilter,
      activeStageFilter,
    ],
    () => {
      persistCurrentPrefs()
    },
    { deep: true },
  )

  function setCarFinanceOverride(carId: string, optionId: string) {
    financeOverrides.value = { ...financeOverrides.value, [carId]: optionId }
  }

  function resetFinanceOverrides() {
    financeOverrides.value = {}
  }

  return {
    downPayment,
    plan,
    cashflowBasis,
    financeMode,
    financeOverrides,
    selectedCarIds,
    activeGroupFilter,
    activeBodyFilter,
    activeBrandFilter,
    activeStageFilter,
    setCarFinanceOverride,
    resetFinanceOverrides,
    bindCarsData,
  }
}
