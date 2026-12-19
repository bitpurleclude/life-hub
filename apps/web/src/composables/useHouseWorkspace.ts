import { computed, onScopeDispose, reactive, ref, watch } from 'vue'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import {
  createHouseScenario,
  deleteHouseScenario,
  fetchCarHousePlan,
  fetchCarPrefs,
  fetchHouseCalc,
  fetchHouseScenarios,
  getErrorMessage,
  updateHouseScenario,
  type CarHousePlanQuery,
  type HouseCalcParams,
} from '@/api'
import { QUERY_KEYS } from '@/api/queryKeys'
import { useNotice } from '@/composables/useNotice'
import type {
  HouseResultOut,
  HouseScenarioOut,
  HouseScenarioUpsertIn,
} from '@/types'
import {
  type CarFinanceMode,
  type CashflowBasis,
  type CostItemAutoRule,
  type HouseCostItem,
  type HouseDraftForm,
  type HouseScenarioSummary,
  type ScenarioModalMode,
  type ScenarioTemplateKind,
} from '@/components/house/types'
import {
  HOUSE_PREFS_STORAGE_KEY,
  IMMEDIATE_FIELDS,
  NUMERIC_DEBOUNCE_MS,
  applyDownRatio,
  applyDraftFieldUpdate,
  applyPriceSync,
  assignDraft,
  buildCalcQueryParams,
  buildDraftFromScenario,
  buildScenarioUpsertPayload,
  cloneCostItems,
  createEmptyDraft,
  defaultAutoRuleForKey,
  isCostItemsEqual,
  isDraftDirty,
  loadLocalHousePrefs,
  saveLocalHousePrefs,
  serializeCostItemsPayload,
  type HouseLocalPrefs,
} from './houseWorkspaceHelpers'

export {
  HOUSE_PREFS_STORAGE_KEY,
  NUMERIC_DEBOUNCE_MS,
  applyDownRatio,
  applyDraftFieldUpdate,
  applyPriceSync,
  buildCalcQueryParams,
  buildDraftFromScenario,
  buildScenarioUpsertPayload,
  cloneCostItems,
  createEmptyDraft,
  isCostItemsEqual,
  isDraftDirty,
  loadLocalHousePrefs,
  saveLocalHousePrefs,
  serializeCostItemsPayload,
  type HouseLocalPrefs,
}

export function useHouseWorkspace() {
  const queryClient = useQueryClient()
  const initialLocal = loadLocalHousePrefs()

  const cashflowBasis = ref<CashflowBasis>(
    initialLocal.cashflowBasis === 'plan' ? 'plan' : 'ledger',
  )
  const selectedScenarioId = ref<string | undefined>(initialLocal.scenarioId)
  const tableDensity = ref<'quarterly' | 'monthly'>(
    initialLocal.tableDensity === 'monthly' ? 'monthly' : 'quarterly',
  )

  const carDownPayment = ref<number>(0.3)
  const committedCarDownPayment = ref<number>(0.3)
  const carPlan = ref<string>('A')
  const carFinanceMode = ref<CarFinanceMode>('best')
  const carFinanceOverrides = ref<Record<string, string>>({})
  let carControlsTouched = false
  let carDownTimer: ReturnType<typeof setTimeout> | null = null

  const draft = reactive<HouseDraftForm>(createEmptyDraft())
  const baselineDraft = reactive<HouseDraftForm>(createEmptyDraft())
  const initialized = ref(false)
  const pendingBasisSync = ref(false)
  const committedParams = ref<HouseCalcParams>({ cashflowBasis: cashflowBasis.value })

  const { notice, showNotice, dismissNotice } = useNotice()
  const modalOpen = ref(false)
  const modalMode = ref<ScenarioModalMode>('create')
  const modalTarget = ref<HouseScenarioSummary | null>(null)
  const modalError = ref<string | null>(null)

  let debounceTimer: ReturnType<typeof setTimeout> | null = null

  function clearDebounce() {
    if (debounceTimer !== null) {
      clearTimeout(debounceTimer)
      debounceTimer = null
    }
    if (carDownTimer !== null) {
      clearTimeout(carDownTimer)
      carDownTimer = null
    }
  }

  onScopeDispose(clearDebounce)

  function persistPrefs() {
    saveLocalHousePrefs({
      scenarioId: selectedScenarioId.value,
      cashflowBasis: cashflowBasis.value,
      tableDensity: tableDensity.value,
    })
  }

  function commitNow() {
    clearDebounce()
    committedParams.value = buildCalcQueryParams(
      selectedScenarioId.value,
      cashflowBasis.value,
      draft,
      baselineDraft,
    )
  }

  function scheduleCommit(delayMs = NUMERIC_DEBOUNCE_MS) {
    clearDebounce()
    if (delayMs <= 0) {
      commitNow()
      return
    }
    debounceTimer = setTimeout(() => {
      debounceTimer = null
      commitNow()
    }, delayMs)
  }

  // 1. 买车偏好（一次性水合车房联动默认首付/补贴方案）
  const carPrefsQuery = useQuery({
    queryKey: QUERY_KEYS.car.prefs,
    queryFn: fetchCarPrefs,
    retry: false,
    staleTime: 5 * 60_000,
  })

  watch(
    carPrefsQuery.data,
    (prefs) => {
      if (!prefs || carControlsTouched) return
      if (
        typeof prefs.downPayment === 'number' &&
        Number.isFinite(prefs.downPayment) &&
        prefs.downPayment >= 0 &&
        prefs.downPayment <= 1
      ) {
        carDownPayment.value = prefs.downPayment
        committedCarDownPayment.value = prefs.downPayment
      }
      if (typeof prefs.plan === 'string' && prefs.plan) {
        carPlan.value = prefs.plan
      }
      if (prefs.financeMode === 'best' || prefs.financeMode === 'standard') {
        carFinanceMode.value = prefs.financeMode
      }
      if (prefs.financeOverrides && typeof prefs.financeOverrides === 'object') {
        carFinanceOverrides.value = { ...prefs.financeOverrides }
      }
    },
    { immediate: true },
  )

  // 2. 预设 + 自建购房方案列表
  const scenariosQuery = useQuery({
    queryKey: computed(() => [...QUERY_KEYS.house.scenariosPrefix, cashflowBasis.value]),
    queryFn: ({ signal }) =>
      fetchHouseScenarios({ cashflowBasis: cashflowBasis.value }, signal),
    placeholderData: keepPreviousData,
  })

  watch(
    scenariosQuery.data,
    (scData) => {
      if (!scData || scData.scenarios.length === 0) return

      const pickScenario = (id?: string) =>
        (id ? scData.scenarios.find((s) => s.id === id) : undefined) ??
        scData.scenarios.find((s) => s.recommended) ??
        scData.scenarios[0]

      if (!initialized.value) {
        const chosen = pickScenario(selectedScenarioId.value)
        selectedScenarioId.value = chosen.id
        const fresh = buildDraftFromScenario(chosen, scData.baseline, scData.policy)
        assignDraft(baselineDraft, fresh)
        assignDraft(draft, fresh)
        initialized.value = true
        persistPrefs()
        commitNow()
        return
      }

      if (pendingBasisSync.value) {
        const matchesRequested =
          scData.baseline.basis === cashflowBasis.value || !scData.baseline.ledgerConnected
        if (!matchesRequested) return

        const chosen = pickScenario(selectedScenarioId.value)
        const wasDirty = isDraftDirty(draft, baselineDraft)
        const nextBaseline = buildDraftFromScenario(chosen, scData.baseline, scData.policy)
        assignDraft(baselineDraft, nextBaseline)
        if (!wasDirty) {
          assignDraft(draft, nextBaseline)
        } else {
          draft.cashYuan = nextBaseline.cashYuan
          draft.monthlySaveYuan = nextBaseline.monthlySaveYuan
        }
        pendingBasisSync.value = false
        commitNow()
      }
    },
    { immediate: true },
  )

  // 3. 主测算结果（保帧刷新 + AbortSignal 取消旧请求）
  const calcQuery = useQuery({
    queryKey: computed(() => [...QUERY_KEYS.house.calcPrefix, committedParams.value]),
    queryFn: ({ signal }) => fetchHouseCalc(committedParams.value, signal),
    placeholderData: keepPreviousData,
    enabled: computed(() => initialized.value),
  })

  // 4. 车房联动测算（全参数透传 + 原地切换购车首付/补贴/金融方案 + 保帧刷新）
  const carHouseParams = computed<CarHousePlanQuery>(() => {
    const hasOverrides = Object.keys(carFinanceOverrides.value).length > 0
    return {
      ...committedParams.value,
      downPayment: committedCarDownPayment.value,
      plan: carPlan.value,
      financeMode: carFinanceMode.value,
      ...(hasOverrides ? { financeOverridesJson: JSON.stringify(carFinanceOverrides.value) } : {}),
    }
  })

  const carHouseQuery = useQuery({
    queryKey: computed(() => [...QUERY_KEYS.house.carHousePlanPrefix, carHouseParams.value]),
    queryFn: ({ signal }) => fetchCarHousePlan(carHouseParams.value, signal),
    placeholderData: keepPreviousData,
    enabled: computed(() => initialized.value),
  })

  const selectedScenario = computed<HouseScenarioOut | null>(() => {
    const list = scenariosQuery.data.value?.scenarios ?? []
    if (list.length === 0) return null
    return list.find((s) => s.id === selectedScenarioId.value) ?? list[0]
  })

  const activeResult = computed<HouseResultOut | null>(
    () => calcQuery.data.value ?? selectedScenario.value?.result ?? null,
  )

  // 将 draft.costItems 与后端最新派生金额融合：既保留用户编辑态防竞态，又实时展示契税/应急金联动值
  const editableCostItems = computed<HouseCostItem[]>(() => {
    const derivedMap = new Map(
      (activeResult.value?.inputs.costItems ?? []).map((item) => [item.key, item]),
    )
    return (draft.costItems ?? []).map((item) => {
      const rule = item.autoRule ?? defaultAutoRuleForKey(item.key)
      const serverItem = derivedMap.get(item.key)
      if (draft.autoCostItems && rule !== 'none' && serverItem) {
        return {
          ...item,
          amountYuan: serverItem.amountYuan,
          derived: Boolean(serverItem.derived),
        }
      }
      return {
        ...item,
        derived: false,
      }
    })
  })

  const isCustomScenario = computed(() => Boolean(selectedScenario.value?.custom))
  const dirty = computed(() => initialized.value && isDraftDirty(draft, baselineDraft))

  const isInitialLoading = computed(
    () => !activeResult.value && (scenariosQuery.isLoading.value || calcQuery.isLoading.value),
  )

  const initialError = computed(
    () => (!activeResult.value ? scenariosQuery.error.value ?? calcQuery.error.value : null),
  )

  const isHouseUpdating = computed(
    () =>
      calcQuery.isFetching.value ||
      calcQuery.isPlaceholderData.value ||
      scenariosQuery.isFetching.value,
  )

  const isCarHouseUpdating = computed(
    () => carHouseQuery.isFetching.value || carHouseQuery.isPlaceholderData.value,
  )

  // 5. 自建方案 CRUD mutations
  function applySavedScenario(saved: HouseScenarioOut) {
    const scData = scenariosQuery.data.value
    const baseline = saved.result?.baseline ?? scData?.baseline
    const policy = saved.result?.policy ?? scData?.policy
    selectedScenarioId.value = saved.id
    if (baseline && policy) {
      const fresh = buildDraftFromScenario(saved, baseline, policy)
      assignDraft(baselineDraft, fresh)
      assignDraft(draft, fresh)
    }
    persistPrefs()
    commitNow()
  }

  const createScenarioMutation = useMutation({
    mutationFn: createHouseScenario,
    onSuccess: (created) => {
      modalOpen.value = false
      modalError.value = null
      applySavedScenario(created)
      queryClient.invalidateQueries({ queryKey: QUERY_KEYS.house.scenariosPrefix })
      showNotice('pine', `已新建并切换到自建方案「${created.name}」`)
    },
    onError: (err) => {
      modalError.value = getErrorMessage(err)
    },
  })

  const updateScenarioMutation = useMutation({
    mutationFn: ({ id, body }: { id: string; body: HouseScenarioUpsertIn }) =>
      updateHouseScenario(id, body),
    onSuccess: (updated) => {
      modalOpen.value = false
      modalError.value = null
      if (updated.id === selectedScenarioId.value) {
        applySavedScenario(updated)
      }
      queryClient.invalidateQueries({ queryKey: QUERY_KEYS.house.scenariosPrefix })
      showNotice('pine', `已保存自建方案「${updated.name}」`)
    },
    onError: (err) => {
      const msg = getErrorMessage(err)
      modalError.value = msg
      if (!modalOpen.value) {
        showNotice('rust', msg)
      }
    },
  })

  const deleteScenarioMutation = useMutation({
    mutationFn: deleteHouseScenario,
    onSuccess: (_void, deletedId) => {
      if (selectedScenarioId.value === deletedId) {
        const scData = scenariosQuery.data.value
        const fallback =
          scData?.scenarios.find((s) => s.id !== deletedId && s.recommended) ??
          scData?.scenarios.find((s) => s.id !== deletedId)
        if (scData && fallback) {
          selectedScenarioId.value = fallback.id
          const fresh = buildDraftFromScenario(fallback, scData.baseline, scData.policy)
          assignDraft(baselineDraft, fresh)
          assignDraft(draft, fresh)
          persistPrefs()
          commitNow()
        }
      }
      queryClient.invalidateQueries({ queryKey: QUERY_KEYS.house.scenariosPrefix })
      showNotice('pine', '已删除自建购房方案')
    },
    onError: (err) => {
      showNotice('rust', getErrorMessage(err))
    },
  })

  const isSavingScenario = computed(
    () =>
      createScenarioMutation.isPending.value ||
      updateScenarioMutation.isPending.value ||
      deleteScenarioMutation.isPending.value,
  )

  function selectScenario(id: string) {
    if (id === selectedScenarioId.value && !dirty.value) return
    selectedScenarioId.value = id
    const scData = scenariosQuery.data.value
    const chosen = scData?.scenarios.find((s) => s.id === id)
    if (scData && chosen) {
      const fresh = buildDraftFromScenario(chosen, scData.baseline, scData.policy)
      assignDraft(baselineDraft, fresh)
      assignDraft(draft, fresh)
    }
    persistPrefs()
    commitNow()
  }

  function setBasis(next: CashflowBasis) {
    if (next === cashflowBasis.value) return
    clearDebounce()
    cashflowBasis.value = next
    pendingBasisSync.value = true
    persistPrefs()
  }

  function setTableDensity(next: 'quarterly' | 'monthly') {
    tableDensity.value = next
    persistPrefs()
  }

  function updateField(field: keyof HouseDraftForm, value: number | boolean | string) {
    const updated = applyDraftFieldUpdate(
      draft,
      field,
      value,
      activeResult.value?.otherCostsYuan,
    )
    assignDraft(draft, updated)
    scheduleCommit(IMMEDIATE_FIELDS.has(field) ? 0 : NUMERIC_DEBOUNCE_MS)
  }

  function setPriceAndSync(priceYuan: number) {
    const fallbackRatio = activeResult.value?.policy?.minDownRatio ?? 0.2
    const updated = applyPriceSync(draft, priceYuan, fallbackRatio)
    assignDraft(draft, updated)
    scheduleCommit(NUMERIC_DEBOUNCE_MS)
  }

  function setDownRatio(ratio: number) {
    const updated = applyDownRatio(draft, ratio)
    assignDraft(draft, updated)
    scheduleCommit(120)
  }

  function toggleCostItem(key: string, enabled: boolean) {
    draft.costItems = (draft.costItems ?? []).map((item) =>
      item.key === key ? { ...item, enabled } : item,
    )
    commitNow()
  }

  function updateCostItemAmount(key: string, amountYuan: number) {
    const safe = Math.max(0, Math.round(amountYuan))
    draft.costItems = (draft.costItems ?? []).map((item) =>
      item.key === key ? { ...item, amountYuan: safe } : item,
    )
    scheduleCommit(NUMERIC_DEBOUNCE_MS)
  }

  function toggleCostItemAuto(key: string, autoRule: CostItemAutoRule) {
    const liveMap = new Map(
      (activeResult.value?.inputs.costItems ?? []).map((item) => [item.key, item]),
    )
    draft.costItems = (draft.costItems ?? []).map((item) => {
      if (item.key !== key) return item
      const liveAmt = liveMap.get(key)?.amountYuan
      return {
        ...item,
        autoRule,
        amountYuan:
          autoRule === 'none' && liveAmt !== undefined ? Math.round(liveAmt) : item.amountYuan,
      }
    })
    commitNow()
  }

  function addCostItem(newItem: {
    key: string
    label: string
    amountYuan: number
    autoRule?: CostItemAutoRule
  }) {
    const list = cloneCostItems(draft.costItems)
    const exists = list.find((i) => i.key === newItem.key)
    if (exists) {
      exists.enabled = true
      exists.amountYuan = Math.max(0, Math.round(newItem.amountYuan))
      draft.costItems = list
    } else {
      list.push({
        key: newItem.key,
        label: newItem.label.trim(),
        amountYuan: Math.max(0, Math.round(newItem.amountYuan)),
        enabled: true,
        autoRule: newItem.autoRule ?? 'none',
        derived: false,
      })
      draft.costItems = list
    }
    commitNow()
  }

  function removeCostItem(key: string) {
    draft.costItems = (draft.costItems ?? []).filter((item) => item.key !== key)
    commitNow()
  }

  function resetToDefaults() {
    assignDraft(draft, baselineDraft)
    commitNow()
  }

  function setCarDownPayment(val: number) {
    carControlsTouched = true
    const clamped = Math.round(Math.min(1, Math.max(0, val)) * 10000) / 10000
    carDownPayment.value = clamped
    if (carDownTimer !== null) clearTimeout(carDownTimer)
    carDownTimer = setTimeout(() => {
      carDownTimer = null
      committedCarDownPayment.value = clamped
    }, 120)
  }

  function setCarPlan(val: string) {
    carControlsTouched = true
    carPlan.value = val
  }

  function setCarFinanceMode(mode: CarFinanceMode) {
    carControlsTouched = true
    carFinanceMode.value = mode
  }

  function setCarFinanceOverride(carId: string, optionId: string) {
    carControlsTouched = true
    carFinanceOverrides.value = { ...carFinanceOverrides.value, [carId]: optionId }
  }

  function resetCarFinanceOverrides() {
    carControlsTouched = true
    carFinanceOverrides.value = {}
  }

  // 弹窗操作
  function openCreateScenarioModal() {
    modalMode.value = 'create'
    modalTarget.value = null
    modalError.value = null
    modalOpen.value = true
  }

  function openSaveAsScenarioModal() {
    modalMode.value = 'saveAs'
    modalTarget.value = selectedScenario.value
    modalError.value = null
    modalOpen.value = true
  }

  function openEditScenarioModal(sc: HouseScenarioSummary) {
    if (sc.id !== selectedScenarioId.value) {
      selectScenario(sc.id)
    }
    modalMode.value = 'edit'
    modalTarget.value = sc
    modalError.value = null
    modalOpen.value = true
  }

  function closeScenarioModal() {
    modalOpen.value = false
    modalError.value = null
  }

  function submitScenarioModal(payload: {
    name: string
    note: string
    templateKind: ScenarioTemplateKind
  }) {
    const policy = activeResult.value?.policy ?? scenariosQuery.data.value?.policy
    if (modalMode.value === 'edit' && modalTarget.value) {
      const body = buildScenarioUpsertPayload({
        name: payload.name,
        note: payload.note,
        templateKind: 'current',
        draft,
        policy,
      })
      updateScenarioMutation.mutate({ id: modalTarget.value.id, body })
      return
    }
    const body = buildScenarioUpsertPayload({
      name: payload.name,
      note: payload.note,
      templateKind: modalMode.value === 'create' ? payload.templateKind : 'current',
      draft,
      policy,
    })
    createScenarioMutation.mutate(body)
  }

  function saveCurrentCustomScenario() {
    const cur = selectedScenario.value
    if (!cur || !cur.custom) return
    const policy = activeResult.value?.policy ?? scenariosQuery.data.value?.policy
    const body = buildScenarioUpsertPayload({
      name: cur.name,
      note: cur.note,
      templateKind: 'current',
      draft,
      policy,
    })
    updateScenarioMutation.mutate({ id: cur.id, body })
  }

  function removeCustomScenario(id: string) {
    deleteScenarioMutation.mutate(id)
  }

  function refetchAll() {
    scenariosQuery.refetch()
    calcQuery.refetch()
    carHouseQuery.refetch()
  }

  return {
    // state
    cashflowBasis,
    selectedScenarioId,
    tableDensity,
    carDownPayment,
    carPlan,
    carFinanceMode,
    carFinanceOverrides,
    draft,
    dirty,
    isCustomScenario,
    editableCostItems,
    notice,
    modalOpen,
    modalMode,
    modalTarget,
    modalError,
    // query data
    scenariosData: scenariosQuery.data,
    activeResult,
    carHouseData: carHouseQuery.data,
    // loading / error
    isInitialLoading,
    initialError,
    isHouseUpdating,
    isCarHouseUpdating,
    isCarHouseLoading: carHouseQuery.isLoading,
    isSavingScenario,
    // actions
    selectScenario,
    setBasis,
    setTableDensity,
    updateField,
    setPriceAndSync,
    setDownRatio,
    toggleCostItem,
    updateCostItemAmount,
    toggleCostItemAuto,
    addCostItem,
    removeCostItem,
    resetToDefaults,
    setCarDownPayment,
    setCarPlan,
    setCarFinanceMode,
    setCarFinanceOverride,
    resetCarFinanceOverrides,
    openCreateScenarioModal,
    openSaveAsScenarioModal,
    openEditScenarioModal,
    closeScenarioModal,
    submitScenarioModal,
    saveCurrentCustomScenario,
    removeCustomScenario,
    dismissNotice,
    refetchAll,
  }
}
