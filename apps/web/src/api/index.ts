import type { operations } from './schema'
import type {
  AaCandidatesOut,
  AaOffsetCreate,
  AccountCreate,
  AccountListOut,
  AccountOut,
  AccountPatch,
  AgentMessageCreateIn,
  AgentMessageListOut,
  AgentObservabilityOut,
  AgentProposalDecideIn,
  AgentProposalListOut,
  AgentProposalOut,
  AgentSessionCreateIn,
  AgentSessionListOut,
  AgentSessionOut,
  AgentSseEvent,
  AgentStatusOut,
  AuthLoginIn,
  AuthLogoutOut,
  AuthStatusOut,
  BillCenterOut,
  BillSecretCreate,
  BillSecretListOut,
  BillSecretOut,
  BillUploadItemOut,
  BillUploadResultOut,
  CachePurgeOut,
  CarExpenseCandidatesOut,
  CarExpenseConfigIn,
  CarExpenseOverrideIn,
  CarExpenseWorkspaceOut,
  CarFinanceOut,
  CarGarageEntryUpsertIn,
  CarGarageProfileIn,
  CarGarageWorkspaceOut,
  CarHousePlanOut,
  CarPrefsOut,
  CarPrefsUpdate,
  CarRadarConfigOut,
  CarRadarConfigUpdate,
  CarRadarItemOut,
  CarRadarItemPatch,
  CarRadarOut,
  CarRadarRunRequest,
  CarRadarRunTriggerOut,
  CarRulesOut,
  CarsOut,
  CategoryListOut,
  ChecksOut,
  DayOut,
  EdgeNodeOut,
  EvolutionDistillOut,
  EvolutionOverviewOut,
  EvolutionProposalDecideIn,
  EvolutionProposalOut,
  EvolutionRollbackIn,
  EvolutionSkillOut,
  EvolutionTraceCreateIn,
  EvolutionTraceOut,
  HouseResultOut,
  HouseScenarioOut,
  HouseScenarioUpsertIn,
  HouseScenariosOut,
  ImportRunOut,
  ImportsOut,
  LedgerOverviewOut,
  MatterContentOut,
  MetaOut,
  MonthOut,
  OverviewOut,
  PanoramaOut,
  PendingOut,
  ProactiveAlertOut,
  ProactiveAlertPatchIn,
  ProactiveConfigOut,
  ProactiveConfigUpdateIn,
  ProactiveOverviewOut,
  ProactiveRunOut,
  ProactiveRunRequestIn,
  ReconOut,
  RenovationEntryUpsertIn,
  RenovationProfileIn,
  RenovationWorkspaceOut,
  ReportFileOut,
  RuleCreate,
  RuleListOut,
  RuleOut,
  StatementSyncResultOut,
  StoredFilesOut,
  TaskListOut,
  TaskOut,
  TaskPatch,
  TransactionListOut,
  TransactionOut,
  TransactionPatch,
  TransfersOut,
  VaultDeleteOut,
  VaultDocumentOut,
  VaultOverviewOut,
  VaultSearchOut,
  TripCandidatesOut,
  TripCreate,
  TripDetailOut,
  TripItemsAdd,
  TripItemsAddOut,
  TripListOut,
  TripPatch,
} from '@/types'

import { parseSseBuffer } from '@/components/agent/agentHelpers'
import {
  ABORT_ERROR_MESSAGE,
  API_BASE,
  ApiRequestError,
  DEFAULT_TIMEOUT_MS,
  LONG_TIMEOUT_MS,
  NETWORK_ERROR_MESSAGE,
  TIMEOUT_ERROR_MESSAGE,
  api,
  buildUrl,
  createAbortError,
  getErrorMessage,
  getErrorRequestId,
  isAbortError,
  isLedgerNotConnectedError,
  isRawNetworkErrorMessage,
  mergeSignals,
  notifyUnauthorized,
  resolveSignal,
  setUnauthorizedHandler,
  type OperationOptions,
  type PathsWithMethod,
  type QueryParams,
  type QueryValue,
  type SignalInput,
  type SuccessResponseOf,
  type UnauthorizedHandler,
} from './client'

/**
 * 全站唯一数据访问入口模块。
 * 所有请求统一经由基于 `schema.d.ts` 的强类型 `api` 客户端发往 `/api/v1`（开发期由 Vite 代理至 http://127.0.0.1:8787）。
 */

export {
  ABORT_ERROR_MESSAGE,
  API_BASE,
  ApiRequestError,
  DEFAULT_TIMEOUT_MS,
  LONG_TIMEOUT_MS,
  NETWORK_ERROR_MESSAGE,
  TIMEOUT_ERROR_MESSAGE,
  api,
  buildUrl,
  getErrorMessage,
  getErrorRequestId,
  isLedgerNotConnectedError,
  mergeSignals,
  setUnauthorizedHandler,
  type OperationOptions,
  type PathsWithMethod,
  type QueryParams,
  type QueryValue,
  type SignalInput,
  type SuccessResponseOf,
  type UnauthorizedHandler,
}

// ============================================================
// 0. 认证与会话
// ============================================================

export function fetchAuthStatus(signal?: SignalInput): Promise<AuthStatusOut> {
  return api.GET('/api/v1/auth/status', { signal: resolveSignal(signal) })
}

export function login(body: AuthLoginIn): Promise<AuthStatusOut> {
  return api.POST('/api/v1/auth/login', { body })
}

export function logout(): Promise<AuthLogoutOut> {
  return api.POST('/api/v1/auth/logout')
}

// ============================================================
// 1. 系统与总控台
// ============================================================

export function fetchMeta(signal?: SignalInput): Promise<MetaOut> {
  return api.GET('/api/v1/meta', { signal: resolveSignal(signal) })
}

export function fetchOverview(signal?: SignalInput): Promise<OverviewOut> {
  return api.GET('/api/v1/overview', { signal: resolveSignal(signal) })
}

export function fetchChecks(signal?: SignalInput): Promise<ChecksOut> {
  return api.GET('/api/v1/checks', { signal: resolveSignal(signal) })
}

export function fetchTasks(
  matter?: string,
  status: 'open' | 'done' | 'all' = 'all',
  signal?: AbortSignal,
): Promise<TaskListOut> {
  return api.GET('/api/v1/tasks', { query: { matter, status }, signal })
}

export function patchTask(taskId: string, body: TaskPatch): Promise<TaskOut> {
  return api.PATCH('/api/v1/tasks/{task_id}', {
    params: { task_id: taskId },
    body,
  })
}

export function fetchMatterContent(matterKey: string, signal?: AbortSignal): Promise<MatterContentOut> {
  return api.GET('/api/v1/matters/{matter}/content', {
    params: { matter: matterKey },
    signal,
  })
}

// ============================================================
// 2. 买车决策台
// ============================================================

export type CarCarsQuery = NonNullable<operations['cars_api_v1_car_cars_get']['parameters']['query']>
export type CarFinanceCustomQuery = operations['finance_api_v1_car_finance_get']['parameters']['query']

export function fetchCarCars(params?: CarCarsQuery, signal?: AbortSignal): Promise<CarsOut> {
  return api.GET('/api/v1/car/cars', { query: params, signal })
}

export function fetchCarPrefs(signal?: SignalInput): Promise<CarPrefsOut> {
  return api.GET('/api/v1/car/prefs', { signal: resolveSignal(signal) })
}

export function saveCarPrefs(body: CarPrefsUpdate): Promise<CarPrefsOut> {
  return api.PUT('/api/v1/car/prefs', { body })
}

export function fetchCarRules(signal?: SignalInput): Promise<CarRulesOut> {
  return api.GET('/api/v1/car/rules', { signal: resolveSignal(signal) })
}

export async function fetchCarFinanceCustom(
  params: CarFinanceCustomQuery,
  signal?: AbortSignal,
): Promise<CarFinanceOut> {
  const res = await api.GET('/api/v1/car/finance', { query: params, signal })
  return res.finance
}

export type CarRadarQuery = NonNullable<operations['get_radar_api_v1_car_radar_get']['parameters']['query']>

export function fetchCarRadar(params?: CarRadarQuery, signal?: AbortSignal): Promise<CarRadarOut> {
  return api.GET('/api/v1/car/radar', { query: params, signal })
}

export function updateCarRadarConfig(body: CarRadarConfigUpdate): Promise<CarRadarConfigOut> {
  return api.PUT('/api/v1/car/radar/config', { body })
}

export function triggerCarRadarRun(body: CarRadarRunRequest): Promise<CarRadarRunTriggerOut> {
  return api.POST('/api/v1/car/radar/run', { body })
}

export function patchCarRadarItem(itemId: string, body: CarRadarItemPatch): Promise<CarRadarItemOut> {
  return api.PATCH('/api/v1/car/radar/items/{item_id}', {
    params: { item_id: itemId },
    body,
  })
}

// ============================================================
// 3. 房产决策台与车房联动
// ============================================================

export type HouseCalcParams = NonNullable<operations['calc_api_v1_house_calc_get']['parameters']['query']>
export type CarHousePlanQuery = NonNullable<operations['car_house_api_v1_plan_car_house_get']['parameters']['query']>
export type HouseScenariosParams = NonNullable<operations['scenarios_api_v1_house_scenarios_get']['parameters']['query']>

export type HouseScenariosQuery = HouseScenariosParams & {
  signal?: AbortSignal
}

function isAbortSignalInstance(val: unknown): val is AbortSignal {
  return typeof AbortSignal !== 'undefined' && val instanceof AbortSignal
}

export function fetchHouseScenarios(
  params?: HouseScenariosQuery | AbortSignal,
  signal?: AbortSignal,
): Promise<HouseScenariosOut> {
  if (isAbortSignalInstance(params)) {
    return api.GET('/api/v1/house/scenarios', {
      signal: signal ?? params,
    })
  }
  const resolvedSignal = signal ?? params?.signal
  const cashflowBasis = params?.cashflowBasis
  return api.GET('/api/v1/house/scenarios', {
    query: cashflowBasis ? { cashflowBasis } : undefined,
    signal: resolvedSignal,
  })
}

export function fetchHouseCalc(params?: HouseCalcParams, signal?: AbortSignal): Promise<HouseResultOut> {
  return api.GET('/api/v1/house/calc', { query: params, signal })
}

export function createHouseScenario(body: HouseScenarioUpsertIn): Promise<HouseScenarioOut> {
  return api.POST('/api/v1/house/scenarios', { body })
}

export function updateHouseScenario(
  scenarioId: string,
  body: HouseScenarioUpsertIn,
): Promise<HouseScenarioOut> {
  return api.PUT('/api/v1/house/scenarios/{scenario_id}', {
    params: { scenario_id: scenarioId },
    body,
  })
}

export function deleteHouseScenario(scenarioId: string): Promise<void> {
  return api.DELETE('/api/v1/house/scenarios/{scenario_id}', {
    params: { scenario_id: scenarioId },
  })
}

export function fetchCarHousePlan(params?: CarHousePlanQuery, signal?: AbortSignal): Promise<CarHousePlanOut> {
  return api.GET('/api/v1/plan/car-house', { query: params, signal })
}

// ============================================================
// 4. 收支账本
// ============================================================

export type LedgerTransactionQuery = NonNullable<
  operations['transactions_api_v1_ledger_transactions_get']['parameters']['query']
>

export function fetchLedgerOverview(
  signalOrOpts?: SignalInput | { excludeTrips?: boolean; signal?: SignalInput },
): Promise<LedgerOverviewOut> {
  if (signalOrOpts && typeof signalOrOpts === 'object' && 'excludeTrips' in signalOrOpts) {
    return api.GET('/api/v1/ledger/overview', {
      query: signalOrOpts.excludeTrips ? { excludeTrips: true } : undefined,
      signal: resolveSignal(signalOrOpts.signal),
    })
  }
  return api.GET('/api/v1/ledger/overview', { signal: resolveSignal(signalOrOpts as SignalInput) })
}

export async function fetchLedgerPanorama(demo = false, signal?: AbortSignal): Promise<PanoramaOut> {
  try {
    return await api.GET('/api/v1/ledger/panorama', {
      query: demo ? { demo: true } : undefined,
      signal,
    })
  } catch (err) {
    if (err instanceof ApiRequestError && err.status === 404) {
      throw new ApiRequestError(
        404,
        'backend_restart_required',
        '当前运行中的后端尚未加载 /api/v1/ledger/panorama 接口，请重启后端服务（python -m lifehub serve）后再刷新页面。',
        err.requestId,
      )
    }
    throw err
  }
}

export function fetchLedgerDay(dateStr: string, demo = false, signal?: AbortSignal): Promise<DayOut> {
  return api.GET('/api/v1/ledger/days/{day}', {
    params: { day: dateStr },
    query: demo ? { demo: true } : undefined,
    signal,
  })
}

export function fetchLedgerMonth(
  month: string,
  signalOrOpts?: AbortSignal | { excludeTrips?: boolean; signal?: AbortSignal },
): Promise<MonthOut> {
  if (signalOrOpts && typeof signalOrOpts === 'object' && !('aborted' in signalOrOpts)) {
    return api.GET('/api/v1/ledger/months/{month}', {
      params: { month },
      query: signalOrOpts.excludeTrips ? { excludeTrips: true } : undefined,
      signal: signalOrOpts.signal,
    })
  }
  return api.GET('/api/v1/ledger/months/{month}', {
    params: { month },
    signal: signalOrOpts as AbortSignal | undefined,
  })
}

export function fetchLedgerTrips(kind = 'trip', signal?: SignalInput): Promise<TripListOut> {
  return api.GET('/api/v1/ledger/trips', {
    query: kind === 'trip' ? undefined : { kind },
    signal: resolveSignal(signal),
  })
}

export function fetchLedgerTripDetail(tripId: number, signal?: AbortSignal): Promise<TripDetailOut> {
  return api.GET('/api/v1/ledger/trips/{trip_id}', {
    params: { trip_id: tripId },
    signal,
  })
}

export function createLedgerTrip(body: Partial<TripCreate> & Pick<TripCreate, 'name' | 'startDate' | 'endDate'>): Promise<TripDetailOut> {
  return api.POST('/api/v1/ledger/trips', {
    body: {
      destination: '',
      companions: 1,
      status: 'planning',
      note: '',
      kind: 'trip',
      ...body,
    },
  })
}

export function patchLedgerTrip(tripId: number, body: Partial<TripPatch>): Promise<TripDetailOut> {
  return api.PATCH('/api/v1/ledger/trips/{trip_id}', {
    params: { trip_id: tripId },
    body,
  })
}

export function deleteLedgerTrip(tripId: number): Promise<void> {
  return api.DELETE('/api/v1/ledger/trips/{trip_id}', {
    params: { trip_id: tripId },
  })
}

export function fetchLedgerTripCandidates(
  tripId: number,
  query?: { daysBefore?: number; daysAfter?: number; q?: string },
  signal?: AbortSignal,
): Promise<TripCandidatesOut> {
  return api.GET('/api/v1/ledger/trips/{trip_id}/candidates', {
    params: { trip_id: tripId },
    query: {
      daysBefore: query?.daysBefore,
      daysAfter: query?.daysAfter,
      q: query?.q?.trim() || undefined,
    },
    signal,
  })
}

export function addLedgerTripItems(
  tripId: number,
  body: Partial<TripItemsAdd> & Pick<TripItemsAdd, 'txIds'>,
): Promise<TripItemsAddOut> {
  return api.POST('/api/v1/ledger/trips/{trip_id}/items', {
    params: { trip_id: tripId },
    body: {
      role: 'expense',
      bucket: '',
      source: 'manual',
      note: '',
      reassign: true,
      ...body,
    },
  })
}

export function removeLedgerTripItem(tripId: number, txId: number): Promise<TripDetailOut> {
  return api.DELETE('/api/v1/ledger/trips/{trip_id}/items/{tx_id}', {
    params: { trip_id: tripId, tx_id: txId },
  })
}

export function fetchLedgerTransactions(
  query: LedgerTransactionQuery = {},
  signal?: AbortSignal,
): Promise<TransactionListOut> {
  return api.GET('/api/v1/ledger/transactions', { query, signal })
}

export function fetchLedgerTransactionDetail(txId: number, signal?: AbortSignal): Promise<TransactionOut> {
  return api.GET('/api/v1/ledger/transactions/{tx_id}', {
    params: { tx_id: txId },
    signal,
  })
}

export function patchLedgerTransaction(txId: number, body: Partial<TransactionPatch>): Promise<TransactionOut> {
  return api.PATCH('/api/v1/ledger/transactions/{tx_id}', {
    params: { tx_id: txId },
    body: { clearDup: false, ...body },
  })
}

export function confirmLedgerTransaction(txId: number): Promise<TransactionOut> {
  return api.POST('/api/v1/ledger/transactions/{tx_id}/confirm', {
    params: { tx_id: txId },
  })
}

export function fetchLedgerAaCandidates(
  txId: number,
  query?: { windowDays?: number; q?: string },
  signal?: AbortSignal,
): Promise<AaCandidatesOut> {
  return api.GET('/api/v1/ledger/transactions/{tx_id}/aa-candidates', {
    params: { tx_id: txId },
    query: {
      windowDays: query?.windowDays,
      q: query?.q?.trim() || undefined,
    },
    signal,
  })
}

export function addLedgerAaOffsets(txId: number, body: AaOffsetCreate): Promise<TransactionOut> {
  return api.POST('/api/v1/ledger/transactions/{tx_id}/aa-offsets', {
    params: { tx_id: txId },
    body,
  })
}

export function removeLedgerAaOffset(txId: number, childId: number): Promise<TransactionOut> {
  return api.DELETE('/api/v1/ledger/transactions/{tx_id}/aa-offsets/{child_id}', {
    params: { tx_id: txId, child_id: childId },
  })
}

export function fetchLedgerPending(signal?: SignalInput): Promise<PendingOut> {
  return api.GET('/api/v1/ledger/pending', { signal: resolveSignal(signal) })
}

export function fetchLedgerTransfers(signal?: SignalInput): Promise<TransfersOut> {
  return api.GET('/api/v1/ledger/transfers', { signal: resolveSignal(signal) })
}

export function fetchLedgerImports(signal?: SignalInput): Promise<ImportsOut> {
  return api.GET('/api/v1/ledger/imports', { signal: resolveSignal(signal) })
}

export function uploadLedgerFiles(files: File[]): Promise<StoredFilesOut> {
  const formData = new FormData()
  for (const f of files) {
    formData.append('files', f, f.name)
  }
  return api.POST('/api/v1/ledger/imports', {
    formData,
    timeoutMs: LONG_TIMEOUT_MS,
  })
}

export function runLedgerImport(): Promise<ImportRunOut> {
  return api.POST('/api/v1/ledger/imports/run', { timeoutMs: LONG_TIMEOUT_MS })
}

export function runLedgerRecon(): Promise<ReconOut> {
  return api.POST('/api/v1/ledger/recon', { timeoutMs: LONG_TIMEOUT_MS })
}

export function generateLedgerReport(kind: 'excel' | 'review-pack'): Promise<ReportFileOut> {
  return api.POST('/api/v1/ledger/reports/{kind}', {
    params: { kind },
    timeoutMs: LONG_TIMEOUT_MS,
  })
}

export function fetchLedgerRules(signal?: SignalInput): Promise<RuleListOut> {
  return api.GET('/api/v1/ledger/rules', { signal: resolveSignal(signal) })
}

export function createLedgerRule(body: RuleCreate): Promise<RuleOut> {
  return api.POST('/api/v1/ledger/rules', { body })
}

export function toggleLedgerRule(ruleId: number, enabled: boolean): Promise<RuleOut> {
  return api.PATCH('/api/v1/ledger/rules/{rule_id}', {
    params: { rule_id: ruleId },
    body: { enabled },
  })
}

export function deleteLedgerRule(ruleId: number): Promise<void> {
  return api.DELETE('/api/v1/ledger/rules/{rule_id}', {
    params: { rule_id: ruleId },
  })
}

export function fetchLedgerCategories(signal?: SignalInput): Promise<CategoryListOut> {
  return api.GET('/api/v1/ledger/categories', { signal: resolveSignal(signal) })
}

export function fetchLedgerBills(signal?: SignalInput): Promise<BillCenterOut> {
  return api.GET('/api/v1/ledger/bills', { signal: resolveSignal(signal) })
}

export function uploadLedgerBills(params: {
  files: File[]
  passwords?: Record<string, string>
  passwordImages?: File[]
  saveSecret?: boolean
  secretLabel?: string
}): Promise<BillUploadResultOut> {
  const formData = new FormData()
  for (const f of params.files) {
    formData.append('files', f, f.name)
  }
  formData.append('passwords_json', JSON.stringify(params.passwords ?? {}))
  if (params.passwordImages) {
    for (const img of params.passwordImages) {
      formData.append('password_images', img, img.name)
    }
  }
  if (params.saveSecret) {
    formData.append('save_secret', 'true')
  }
  if (params.secretLabel) {
    formData.append('secret_label', params.secretLabel)
  }
  return api.POST('/api/v1/ledger/bills/upload', {
    formData,
    timeoutMs: LONG_TIMEOUT_MS,
  })
}

export function unlockLedgerBill(
  docId: number,
  params: {
    password?: string
    passwordImage?: File | null
    saveToVault?: boolean
    secretLabel?: string
    secretScope?: 'account' | 'institution' | 'global'
  },
): Promise<BillUploadItemOut> {
  const formData = new FormData()
  if (params.password) {
    formData.append('password', params.password)
  }
  if (params.passwordImage) {
    formData.append('password_image', params.passwordImage, params.passwordImage.name)
  }
  if (params.saveToVault) {
    formData.append('save_to_vault', 'true')
  }
  if (params.secretLabel) {
    formData.append('secret_label', params.secretLabel)
  }
  if (params.secretScope) {
    formData.append('secret_scope', params.secretScope)
  }
  return api.POST('/api/v1/ledger/bills/{doc_id}/unlock', {
    params: { doc_id: docId },
    formData,
    timeoutMs: LONG_TIMEOUT_MS,
  })
}

export function reparseLedgerBill(docId: number): Promise<BillUploadItemOut> {
  return api.POST('/api/v1/ledger/bills/{doc_id}/reparse', {
    params: { doc_id: docId },
    timeoutMs: LONG_TIMEOUT_MS,
  })
}

export function syncLedgerBillsMail(): Promise<StatementSyncResultOut> {
  return api.POST('/api/v1/ledger/bills/sync-mail', {
    timeoutMs: LONG_TIMEOUT_MS,
  })
}

export function fetchLedgerAccounts(signal?: SignalInput): Promise<AccountListOut> {
  return api.GET('/api/v1/ledger/accounts', { signal: resolveSignal(signal) })
}

export function createLedgerAccount(body: AccountCreate): Promise<AccountOut> {
  return api.POST('/api/v1/ledger/accounts', { body })
}

export function patchLedgerAccount(accountId: number, body: AccountPatch): Promise<AccountOut> {
  return api.PATCH('/api/v1/ledger/accounts/{account_id}', {
    params: { account_id: accountId },
    body,
  })
}

export function fetchLedgerSecrets(signal?: SignalInput): Promise<BillSecretListOut> {
  return api.GET('/api/v1/ledger/secrets', { signal: resolveSignal(signal) })
}

export function createLedgerSecret(body: BillSecretCreate): Promise<BillSecretOut> {
  return api.POST('/api/v1/ledger/secrets', { body })
}

export function deleteLedgerSecret(secretId: number): Promise<void> {
  return api.DELETE('/api/v1/ledger/secrets/{secret_id}', {
    params: { secret_id: secretId },
  })
}

// ================================================================ 房产台 · 装修全案
export function fetchHouseRenovation(signal?: SignalInput): Promise<RenovationWorkspaceOut> {
  return api.GET('/api/v1/house/renovation', { signal: resolveSignal(signal) })
}

export function saveHouseRenovationProfile(body: RenovationProfileIn): Promise<RenovationWorkspaceOut> {
  return api.PUT('/api/v1/house/renovation/profile', { body })
}

export function createHouseRenovationEntry(body: RenovationEntryUpsertIn): Promise<RenovationWorkspaceOut> {
  return api.POST('/api/v1/house/renovation/entries', { body })
}

export function updateHouseRenovationEntry(
  entryId: string,
  body: RenovationEntryUpsertIn,
): Promise<RenovationWorkspaceOut> {
  return api.PUT('/api/v1/house/renovation/entries/{entry_id}', {
    params: { entry_id: entryId },
    body,
  })
}

export function deleteHouseRenovationEntry(entryId: string): Promise<RenovationWorkspaceOut> {
  return api.DELETE('/api/v1/house/renovation/entries/{entry_id}', {
    params: { entry_id: entryId },
  })
}

export function resetHouseRenovation(): Promise<RenovationWorkspaceOut> {
  return api.POST('/api/v1/house/renovation/reset')
}

// ================================================================ 汽车台 · 用车手账
export function fetchCarGarage(signal?: SignalInput): Promise<CarGarageWorkspaceOut> {
  return api.GET('/api/v1/car/garage', { signal: resolveSignal(signal) })
}

export function saveCarGarageProfile(body: CarGarageProfileIn): Promise<CarGarageWorkspaceOut> {
  return api.PUT('/api/v1/car/garage/profile', { body })
}

export function createCarGarageEntry(body: CarGarageEntryUpsertIn): Promise<CarGarageWorkspaceOut> {
  return api.POST('/api/v1/car/garage/entries', { body })
}

export function updateCarGarageEntry(
  entryId: string,
  body: CarGarageEntryUpsertIn,
): Promise<CarGarageWorkspaceOut> {
  return api.PUT('/api/v1/car/garage/entries/{entry_id}', {
    params: { entry_id: entryId },
    body,
  })
}

export function deleteCarGarageEntry(entryId: string): Promise<CarGarageWorkspaceOut> {
  return api.DELETE('/api/v1/car/garage/entries/{entry_id}', {
    params: { entry_id: entryId },
  })
}

export function resetCarGarage(): Promise<CarGarageWorkspaceOut> {
  return api.POST('/api/v1/car/garage/reset')
}

export type CarExpensesQuery = NonNullable<operations['get_car_expenses_api_v1_car_garage_expenses_get']['parameters']['query']>
export type CarExpenseCandidatesQuery = NonNullable<operations['get_car_expense_candidates_api_v1_car_garage_expenses_candidates_get']['parameters']['query']>

export function fetchCarExpenses(params?: CarExpensesQuery, signal?: AbortSignal): Promise<CarExpenseWorkspaceOut> {
  return api.GET('/api/v1/car/garage/expenses', { query: params, signal })
}

export function fetchCarExpenseCandidates(
  params?: CarExpenseCandidatesQuery,
  signal?: AbortSignal,
): Promise<CarExpenseCandidatesOut> {
  return api.GET('/api/v1/car/garage/expenses/candidates', { query: params, signal })
}

export function saveCarExpenseConfig(body: CarExpenseConfigIn): Promise<CarExpenseWorkspaceOut> {
  return api.PUT('/api/v1/car/garage/expenses/config', { body })
}

export function upsertCarExpenseOverride(body: CarExpenseOverrideIn): Promise<CarExpenseWorkspaceOut> {
  return api.PUT('/api/v1/car/garage/expenses/overrides', { body })
}

export function deleteCarExpenseOverride(overrideId: string): Promise<CarExpenseWorkspaceOut> {
  return api.DELETE('/api/v1/car/garage/expenses/overrides/{override_id}', {
    params: { override_id: overrideId },
  })
}

// ================================================================ Agent 与缓存观测
export function fetchAgentStatus(signal?: SignalInput): Promise<AgentStatusOut> {
  return api.GET('/api/v1/agent/status', { signal: resolveSignal(signal) })
}

export function fetchAgentSessions(limit = 30, signal?: AbortSignal): Promise<AgentSessionListOut> {
  return api.GET('/api/v1/agent/sessions', { query: { limit }, signal })
}

export function createAgentSession(body: Partial<AgentSessionCreateIn> = {}): Promise<AgentSessionOut> {
  return api.POST('/api/v1/agent/sessions', {
    body: {
      title: '新对话',
      pageContextKey: '',
      ...body,
    },
  })
}

export function fetchAgentSessionMessages(sessionId: string, signal?: AbortSignal): Promise<AgentMessageListOut> {
  return api.GET('/api/v1/agent/sessions/{session_id}/messages', {
    params: { session_id: sessionId },
    signal,
  })
}

export function fetchAgentProposals(status = 'pending', signal?: AbortSignal): Promise<AgentProposalListOut> {
  return api.GET('/api/v1/agent/proposals', { query: { status }, signal })
}

export function decideAgentProposal(proposalId: string, body: AgentProposalDecideIn): Promise<AgentProposalOut> {
  return api.POST('/api/v1/agent/proposals/{proposal_id}/decide', {
    params: { proposal_id: proposalId },
    body,
  })
}

export function fetchAgentObservability(days = 7, signal?: AbortSignal): Promise<AgentObservabilityOut> {
  return api.GET('/api/v1/agent/observability', { query: { days }, signal })
}

export function purgeAgentCache(): Promise<CachePurgeOut> {
  return api.POST('/api/v1/agent/cache/purge')
}

export function fetchAgentProactive(status = 'active', signal?: AbortSignal): Promise<ProactiveOverviewOut> {
  return api.GET('/api/v1/agent/proactive', { query: { status }, signal })
}

export function updateAgentProactiveConfig(body: ProactiveConfigUpdateIn): Promise<ProactiveConfigOut> {
  return api.PUT('/api/v1/agent/proactive/config', { body })
}

export function triggerAgentProactiveRun(body: Partial<ProactiveRunRequestIn> = {}): Promise<ProactiveRunOut> {
  return api.POST('/api/v1/agent/proactive/run', {
    body: {
      mode: 'anomaly_scan',
      notify: true,
      ...body,
    },
  })
}

export function patchAgentProactiveAlert(alertId: string, body: ProactiveAlertPatchIn): Promise<ProactiveAlertOut> {
  return api.PATCH('/api/v1/agent/proactive/alerts/{alert_id}', {
    params: { alert_id: alertId },
    body,
  })
}

// ================================================================ Phase 3 & 4: Vault / Evolution / Edge
export function fetchAgentVault(domain?: string, signal?: AbortSignal): Promise<VaultOverviewOut> {
  return api.GET('/api/v1/agent/vault', { query: { domain }, signal })
}

export function uploadAgentVaultDocument(
  file: File,
  options: { domain: string; docDate?: string; tags?: string },
): Promise<VaultDocumentOut> {
  const form = new FormData()
  form.append('file', file)
  form.append('domain', options.domain)
  if (options.docDate) form.append('doc_date', options.docDate)
  if (options.tags) form.append('tags', options.tags)
  return api.POST('/api/v1/agent/vault/upload', {
    formData: form,
    timeoutMs: LONG_TIMEOUT_MS,
  })
}

export function searchAgentVault(q: string, domain?: string, signal?: AbortSignal): Promise<VaultSearchOut> {
  return api.GET('/api/v1/agent/vault/search', { query: { q, domain }, signal })
}

export function deleteAgentVaultDocument(docId: string): Promise<VaultDeleteOut> {
  return api.DELETE('/api/v1/agent/vault/{doc_id}', {
    params: { doc_id: docId },
  })
}

export function fetchAgentEvolution(signal?: SignalInput): Promise<EvolutionOverviewOut> {
  return api.GET('/api/v1/agent/evolution', { signal: resolveSignal(signal) })
}

export function createAgentEvolutionTrace(body: EvolutionTraceCreateIn): Promise<EvolutionTraceOut> {
  return api.POST('/api/v1/agent/evolution/traces', { body })
}

export function distillAgentEvolution(): Promise<EvolutionDistillOut> {
  return api.POST('/api/v1/agent/evolution/distill')
}

export function decideAgentEvolutionProposal(
  proposalId: string,
  body: EvolutionProposalDecideIn,
): Promise<EvolutionProposalOut> {
  return api.POST('/api/v1/agent/evolution/proposals/{proposal_id}/decide', {
    params: { proposal_id: proposalId },
    body,
  })
}

export function rollbackAgentSkill(
  skillKey: string,
  body: EvolutionRollbackIn = {},
): Promise<EvolutionSkillOut> {
  return api.POST('/api/v1/agent/evolution/skills/{skill_key}/rollback', {
    params: { skill_key: skillKey },
    body,
  })
}

export function probeAgentEdgeNode(nodeId: string): Promise<EdgeNodeOut> {
  return api.POST('/api/v1/agent/edge/nodes/{node_id}/probe', {
    params: { node_id: nodeId },
  })
}

export async function streamAgentMessage(
  sessionId: string,
  body: AgentMessageCreateIn,
  onEvent: (event: AgentSseEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  if (signal?.aborted) {
    throw createAbortError(signal.reason)
  }

  const path = `/api/v1/agent/sessions/${encodeURIComponent(sessionId)}/messages`
  const url = buildUrl(path)
  let res: Response
  try {
    res = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
      credentials: 'same-origin',
      body: JSON.stringify(body),
      signal,
    })
  } catch (err) {
    if (signal?.aborted) {
      throw createAbortError(isAbortError(err) ? err : signal.reason)
    }
    if (isAbortError(err)) {
      throw createAbortError(err)
    }
    if (err instanceof TypeError || (err instanceof Error && isRawNetworkErrorMessage(err.message))) {
      throw new ApiRequestError(0, 'network_error', NETWORK_ERROR_MESSAGE)
    }
    throw err
  }

  if (!res.ok) {
    let code = `http_${res.status}`
    let message = `请求失败 (${res.status})`
    let requestId: string | undefined
    let details: unknown
    try {
      const parsed = (await res.json()) as {
        error?: { code?: string; message?: string; requestId?: string; details?: unknown }
      }
      if (parsed?.error) {
        code = parsed.error.code || code
        message = parsed.error.message || message
        requestId = parsed.error.requestId
        details = parsed.error.details
      }
    } catch {
      // ignore non-JSON error body
    }
    const err = new ApiRequestError(res.status, code, message, requestId, details)
    if (res.status === 401) {
      notifyUnauthorized(path, err)
    }
    throw err
  }

  const reader = res.body?.getReader()
  if (!reader) return
  const decoder = new TextDecoder('utf-8')
  let buffer = ''
  try {
    while (true) {
      if (signal?.aborted) {
        throw createAbortError(signal.reason)
      }
      const { done, value } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      const { events, remainder } = parseSseBuffer(buffer)
      buffer = remainder
      for (const ev of events) {
        onEvent(ev)
      }
    }
    if (buffer.trim()) {
      const { events } = parseSseBuffer(`${buffer}\n\n`)
      for (const ev of events) {
        onEvent(ev)
      }
    }
  } catch (err) {
    try {
      await reader.cancel()
    } catch {
      // ignore cancel errors
    }
    if (signal?.aborted) {
      throw createAbortError(isAbortError(err) ? err : signal.reason)
    }
    throw err
  } finally {
    reader.releaseLock()
  }
}
