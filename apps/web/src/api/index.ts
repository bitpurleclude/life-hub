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
  EdgeNodeOut,
  EvolutionDistillOut,
  EvolutionOverviewOut,
  EvolutionProposalDecideIn,
  EvolutionProposalOut,
  EvolutionRollbackIn,
  EvolutionSkillOut,
  EvolutionTraceCreateIn,
  EvolutionTraceOut,
  ProactiveAlertOut,
  ProactiveAlertPatchIn,
  ProactiveConfigOut,
  ProactiveConfigUpdateIn,
  ProactiveOverviewOut,
  ProactiveRunOut,
  ProactiveRunRequestIn,
  VaultDeleteOut,
  VaultDocumentOut,
  VaultOverviewOut,
  VaultSearchOut,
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
} from '@/types'

import { parseSseBuffer } from '@/components/agent/agentHelpers'

/**
 * 全站唯一数据访问入口模块。
 * 所有请求统一走 `/api/v1`（开发期由 Vite 代理至 http://127.0.0.1:8787）。
 */

const API_BASE = '/api/v1'
const DEFAULT_TIMEOUT_MS = 15_000
const LONG_TIMEOUT_MS = 60_000

const NETWORK_ERROR_MESSAGE = '无法连接到后端服务，请检查网络或确认后端进程已启动'
const TIMEOUT_ERROR_MESSAGE = '请求超时，请稍后重试或检查后端服务状态'

export class ApiRequestError extends Error {
  readonly status: number
  readonly code: string
  readonly requestId?: string
  readonly details?: unknown

  constructor(status: number, code: string, message: string, requestId?: string, details?: unknown) {
    super(message)
    this.name = 'ApiRequestError'
    this.status = status
    this.code = code
    this.requestId = requestId
    this.details = details
  }
}

export function isLedgerNotConnectedError(err: unknown): boolean {
  return err instanceof ApiRequestError && err.code === 'ledger_not_connected'
}

export function getErrorRequestId(err: unknown): string | undefined {
  if (err instanceof ApiRequestError && err.requestId) return err.requestId
  return undefined
}

function isRawNetworkErrorMessage(msg: string): boolean {
  return /failed to fetch|networkerror|load failed|network request failed|fetch failed/i.test(msg)
}

export function getErrorMessage(
  err: unknown,
  fallback = '请求失败，请稍后重试',
  options: { includeRequestId?: boolean } = {},
): string {
  const includeRequestId = options.includeRequestId ?? true
  if (err instanceof ApiRequestError) {
    const base = err.message || fallback
    if (includeRequestId && err.requestId && err.status >= 500) {
      return `${base}（请求编号：${err.requestId}）`
    }
    return base
  }
  if (err instanceof Error) {
    if (err.name === 'AbortError') return TIMEOUT_ERROR_MESSAGE
    if (isRawNetworkErrorMessage(err.message)) return NETWORK_ERROR_MESSAGE
    return err.message || fallback
  }
  return fallback
}

export type UnauthorizedHandler = (error: ApiRequestError) => void

let unauthorizedHandler: UnauthorizedHandler | null = null

export function setUnauthorizedHandler(fn: UnauthorizedHandler | null): void {
  unauthorizedHandler = fn
}

function shouldNotifyUnauthorized(path: string): boolean {
  return !/^\/auth\/(login|status)(?:\/|$|\?)/.test(path)
}

type QueryValue = string | number | boolean | null | undefined
type QueryParams = Record<string, QueryValue>

function buildUrl(path: string, query?: QueryParams): string {
  const url = `${API_BASE}${path}`
  if (!query) return url
  const params = new URLSearchParams()
  for (const [k, v] of Object.entries(query)) {
    if (v === undefined || v === null || v === '') continue
    params.set(k, String(v))
  }
  const qs = params.toString()
  return qs ? `${url}?${qs}` : url
}

function isAbortError(err: unknown): boolean {
  if (err instanceof Error && err.name === 'AbortError') return true
  if (typeof DOMException !== 'undefined' && err instanceof DOMException && err.name === 'AbortError') {
    return true
  }
  return false
}

function createAbortError(reason?: unknown): Error {
  if (isAbortError(reason)) {
    return reason as Error
  }
  const message = typeof reason === 'string' && reason ? reason : 'The operation was aborted.'
  if (typeof DOMException !== 'undefined') {
    return new DOMException(message, 'AbortError')
  }
  const err = new Error(message)
  err.name = 'AbortError'
  return err
}

function mergeSignals(
  timeoutSignal: AbortSignal,
  externalSignal?: AbortSignal,
): { signal: AbortSignal; cleanup: () => void } {
  if (!externalSignal) {
    return { signal: timeoutSignal, cleanup: () => {} }
  }
  if (typeof AbortSignal !== 'undefined' && typeof AbortSignal.any === 'function') {
    return {
      signal: AbortSignal.any([timeoutSignal, externalSignal]),
      cleanup: () => {},
    }
  }
  const merged = new AbortController()
  const onTimeoutAbort = () => {
    if (!merged.signal.aborted) merged.abort(timeoutSignal.reason)
  }
  const onExternalAbort = () => {
    if (!merged.signal.aborted) merged.abort(externalSignal.reason)
  }

  if (timeoutSignal.aborted) {
    onTimeoutAbort()
  } else if (externalSignal.aborted) {
    onExternalAbort()
  } else {
    timeoutSignal.addEventListener('abort', onTimeoutAbort, { once: true })
    externalSignal.addEventListener('abort', onExternalAbort, { once: true })
  }

  return {
    signal: merged.signal,
    cleanup: () => {
      timeoutSignal.removeEventListener('abort', onTimeoutAbort)
      externalSignal.removeEventListener('abort', onExternalAbort)
    },
  }
}

async function request<T>(
  path: string,
  options: {
    method?: string
    query?: QueryParams
    body?: unknown
    formData?: FormData
    timeoutMs?: number
    signal?: AbortSignal
  } = {},
): Promise<T> {
  const { method = 'GET', query, body, formData, timeoutMs = DEFAULT_TIMEOUT_MS, signal: externalSignal } = options
  if (externalSignal?.aborted) {
    throw createAbortError(externalSignal.reason)
  }

  const headers: Record<string, string> = {
    Accept: 'application/json',
  }

  let fetchBody: BodyInit | undefined
  if (formData) {
    fetchBody = formData
  } else if (body !== undefined) {
    headers['Content-Type'] = 'application/json'
    fetchBody = JSON.stringify(body)
  }

  const controller = new AbortController()
  let didTimeout = false
  const timer = setTimeout(() => {
    didTimeout = true
    controller.abort()
  }, timeoutMs)

  const { signal, cleanup } = mergeSignals(controller.signal, externalSignal)

  let res: Response
  try {
    res = await fetch(buildUrl(path, query), {
      method,
      headers,
      body: fetchBody,
      credentials: 'same-origin',
      signal,
    })
  } catch (err) {
    if (externalSignal?.aborted && !didTimeout) {
      throw createAbortError(isAbortError(err) ? err : externalSignal.reason)
    }
    if (didTimeout || (isAbortError(err) && !externalSignal?.aborted)) {
      throw new ApiRequestError(0, 'request_timeout', TIMEOUT_ERROR_MESSAGE)
    }
    if (err instanceof TypeError || (err instanceof Error && isRawNetworkErrorMessage(err.message))) {
      throw new ApiRequestError(0, 'network_error', NETWORK_ERROR_MESSAGE)
    }
    throw err
  } finally {
    clearTimeout(timer)
    cleanup()
  }

  if (res.status === 204) {
    return undefined as T
  }

  const contentType = res.headers.get('content-type') || ''
  const isJson = contentType.includes('application/json')
  const payload = isJson ? await res.json().catch(() => null) : await res.text().catch(() => '')

  if (!res.ok) {
    const errObj =
      payload && typeof payload === 'object' && 'error' in payload
        ? (payload as { error?: { code?: string; message?: string; requestId?: string; details?: unknown } }).error
        : null
    const apiError = new ApiRequestError(
      res.status,
      errObj?.code || `http_${res.status}`,
      errObj?.message || (typeof payload === 'string' && payload ? payload : `HTTP ${res.status}`),
      errObj?.requestId,
      errObj?.details,
    )
    if (res.status === 401 && shouldNotifyUnauthorized(path)) {
      unauthorizedHandler?.(apiError)
    }
    throw apiError
  }

  return payload as T
}

// ============================================================
// 0. 认证与会话
// ============================================================

export function fetchAuthStatus(): Promise<AuthStatusOut> {
  return request<AuthStatusOut>('/auth/status')
}

export function login(body: AuthLoginIn): Promise<AuthStatusOut> {
  return request<AuthStatusOut>('/auth/login', {
    method: 'POST',
    body,
  })
}

export function logout(): Promise<AuthLogoutOut> {
  return request<AuthLogoutOut>('/auth/logout', {
    method: 'POST',
  })
}

// ============================================================
// 1. 系统与总控台
// ============================================================

export function fetchMeta(): Promise<MetaOut> {
  return request<MetaOut>('/meta')
}

export function fetchOverview(): Promise<OverviewOut> {
  return request<OverviewOut>('/overview')
}

export function fetchChecks(): Promise<ChecksOut> {
  return request<ChecksOut>('/checks')
}

export function fetchTasks(matter?: string, status: 'open' | 'done' | 'all' = 'all'): Promise<TaskListOut> {
  return request<TaskListOut>('/tasks', { query: { matter, status } })
}

export function patchTask(taskId: string, body: TaskPatch): Promise<TaskOut> {
  return request<TaskOut>(`/tasks/${encodeURIComponent(taskId)}`, {
    method: 'PATCH',
    body,
  })
}

export function fetchMatterContent(matterKey: string): Promise<MatterContentOut> {
  return request<MatterContentOut>(`/matters/${encodeURIComponent(matterKey)}/content`)
}

// ============================================================
// 2. 买车决策台
// ============================================================

export type CarCarsQuery = NonNullable<operations['cars_api_v1_car_cars_get']['parameters']['query']>
export type CarFinanceCustomQuery = operations['finance_api_v1_car_finance_get']['parameters']['query']

export function fetchCarCars(params?: CarCarsQuery, signal?: AbortSignal): Promise<CarsOut> {
  return request<CarsOut>('/car/cars', { query: params, signal })
}

export function fetchCarPrefs(): Promise<CarPrefsOut> {
  return request<CarPrefsOut>('/car/prefs')
}

export function saveCarPrefs(body: CarPrefsUpdate): Promise<CarPrefsOut> {
  return request<CarPrefsOut>('/car/prefs', {
    method: 'PUT',
    body,
  })
}

export function fetchCarRules(): Promise<CarRulesOut> {
  return request<CarRulesOut>('/car/rules')
}

export function fetchCarFinanceCustom(
  params: CarFinanceCustomQuery,
  signal?: AbortSignal,
): Promise<CarFinanceOut> {
  return request<CarFinanceOut>('/car/finance', { query: params, signal })
}

export type CarRadarQuery = NonNullable<operations['get_radar_api_v1_car_radar_get']['parameters']['query']>

export function fetchCarRadar(params?: CarRadarQuery, signal?: AbortSignal): Promise<CarRadarOut> {
  return request<CarRadarOut>('/car/radar', { query: params, signal })
}

export function updateCarRadarConfig(body: CarRadarConfigUpdate): Promise<CarRadarConfigOut> {
  return request<CarRadarConfigOut>('/car/radar/config', {
    method: 'PUT',
    body,
  })
}

export function triggerCarRadarRun(body: CarRadarRunRequest): Promise<CarRadarRunTriggerOut> {
  return request<CarRadarRunTriggerOut>('/car/radar/run', {
    method: 'POST',
    body,
  })
}

export function patchCarRadarItem(itemId: string, body: CarRadarItemPatch): Promise<CarRadarItemOut> {
  return request<CarRadarItemOut>(`/car/radar/items/${encodeURIComponent(itemId)}`, {
    method: 'PATCH',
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
    return request<HouseScenariosOut>('/house/scenarios', {
      signal: signal ?? params,
    })
  }
  const resolvedSignal = signal ?? params?.signal
  const cashflowBasis = params?.cashflowBasis
  return request<HouseScenariosOut>('/house/scenarios', {
    query: cashflowBasis ? { cashflowBasis } : undefined,
    signal: resolvedSignal,
  })
}

export function fetchHouseCalc(params?: HouseCalcParams, signal?: AbortSignal): Promise<HouseResultOut> {
  return request<HouseResultOut>('/house/calc', { query: params, signal })
}

export function createHouseScenario(body: HouseScenarioUpsertIn): Promise<HouseScenarioOut> {
  return request<HouseScenarioOut>('/house/scenarios', {
    method: 'POST',
    body,
  })
}

export function updateHouseScenario(
  scenarioId: string,
  body: HouseScenarioUpsertIn,
): Promise<HouseScenarioOut> {
  return request<HouseScenarioOut>(`/house/scenarios/${encodeURIComponent(scenarioId)}`, {
    method: 'PUT',
    body,
  })
}

export function deleteHouseScenario(scenarioId: string): Promise<void> {
  return request<void>(`/house/scenarios/${encodeURIComponent(scenarioId)}`, {
    method: 'DELETE',
  })
}

export function fetchCarHousePlan(params?: CarHousePlanQuery, signal?: AbortSignal): Promise<CarHousePlanOut> {
  return request<CarHousePlanOut>('/plan/car-house', { query: params, signal })
}

// ============================================================
// 4. 收支账本
// ============================================================

export type LedgerTransactionQuery = NonNullable<
  operations['transactions_api_v1_ledger_transactions_get']['parameters']['query']
>

export function fetchLedgerOverview(): Promise<LedgerOverviewOut> {
  return request<LedgerOverviewOut>('/ledger/overview')
}

export async function fetchLedgerPanorama(demo = false): Promise<PanoramaOut> {
  try {
    return await request<PanoramaOut>('/ledger/panorama', {
      query: demo ? { demo: true } : undefined,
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

export function fetchLedgerDay(dateStr: string, demo = false): Promise<DayOut> {
  return request<DayOut>(`/ledger/days/${encodeURIComponent(dateStr)}`, {
    query: demo ? { demo: true } : undefined,
  })
}

export function fetchLedgerMonth(month: string): Promise<MonthOut> {
  return request<MonthOut>(`/ledger/months/${encodeURIComponent(month)}`)
}

export function fetchLedgerTransactions(query: LedgerTransactionQuery = {}): Promise<TransactionListOut> {
  return request<TransactionListOut>('/ledger/transactions', { query })
}

export function fetchLedgerTransactionDetail(txId: number): Promise<TransactionOut> {
  return request<TransactionOut>(`/ledger/transactions/${txId}`)
}

export function patchLedgerTransaction(txId: number, body: Partial<TransactionPatch>): Promise<TransactionOut> {
  return request<TransactionOut>(`/ledger/transactions/${txId}`, {
    method: 'PATCH',
    body,
  })
}

export function confirmLedgerTransaction(txId: number): Promise<TransactionOut> {
  return request<TransactionOut>(`/ledger/transactions/${txId}/confirm`, {
    method: 'POST',
  })
}

export function fetchLedgerAaCandidates(
  txId: number,
  query?: { windowDays?: number; q?: string },
): Promise<AaCandidatesOut> {
  return request<AaCandidatesOut>(`/ledger/transactions/${txId}/aa-candidates`, {
    query: {
      windowDays: query?.windowDays,
      q: query?.q?.trim() || undefined,
    },
  })
}

export function addLedgerAaOffsets(txId: number, body: AaOffsetCreate): Promise<TransactionOut> {
  return request<TransactionOut>(`/ledger/transactions/${txId}/aa-offsets`, {
    method: 'POST',
    body,
  })
}

export function removeLedgerAaOffset(txId: number, childId: number): Promise<TransactionOut> {
  return request<TransactionOut>(`/ledger/transactions/${txId}/aa-offsets/${childId}`, {
    method: 'DELETE',
  })
}

export function fetchLedgerPending(): Promise<PendingOut> {
  return request<PendingOut>('/ledger/pending')
}

export function fetchLedgerTransfers(): Promise<TransfersOut> {
  return request<TransfersOut>('/ledger/transfers')
}

export function fetchLedgerImports(): Promise<ImportsOut> {
  return request<ImportsOut>('/ledger/imports')
}

export function uploadLedgerFiles(files: File[]): Promise<StoredFilesOut> {
  const formData = new FormData()
  for (const f of files) {
    formData.append('files', f, f.name)
  }
  return request<StoredFilesOut>('/ledger/imports', {
    method: 'POST',
    formData,
    timeoutMs: LONG_TIMEOUT_MS,
  })
}

export function runLedgerImport(): Promise<ImportRunOut> {
  return request<ImportRunOut>('/ledger/imports/run', { method: 'POST', timeoutMs: LONG_TIMEOUT_MS })
}

export function runLedgerRecon(): Promise<ReconOut> {
  return request<ReconOut>('/ledger/recon', { method: 'POST', timeoutMs: LONG_TIMEOUT_MS })
}

export function generateLedgerReport(kind: 'excel' | 'review-pack'): Promise<ReportFileOut> {
  return request<ReportFileOut>(`/ledger/reports/${kind}`, { method: 'POST', timeoutMs: LONG_TIMEOUT_MS })
}

export function fetchLedgerRules(): Promise<RuleListOut> {
  return request<RuleListOut>('/ledger/rules')
}

export function createLedgerRule(body: RuleCreate): Promise<RuleOut> {
  return request<RuleOut>('/ledger/rules', {
    method: 'POST',
    body,
  })
}

export function toggleLedgerRule(ruleId: number, enabled: boolean): Promise<RuleOut> {
  return request<RuleOut>(`/ledger/rules/${ruleId}`, {
    method: 'PATCH',
    body: { enabled },
  })
}

export function deleteLedgerRule(ruleId: number): Promise<void> {
  return request<void>(`/ledger/rules/${ruleId}`, {
    method: 'DELETE',
  })
}

export function fetchLedgerCategories(): Promise<CategoryListOut> {
  return request<CategoryListOut>('/ledger/categories')
}

export function fetchLedgerBills(): Promise<BillCenterOut> {
  return request<BillCenterOut>('/ledger/bills')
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
  return request<BillUploadResultOut>('/ledger/bills/upload', {
    method: 'POST',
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
  return request<BillUploadItemOut>(`/ledger/bills/${docId}/unlock`, {
    method: 'POST',
    formData,
    timeoutMs: LONG_TIMEOUT_MS,
  })
}

export function reparseLedgerBill(docId: number): Promise<BillUploadItemOut> {
  return request<BillUploadItemOut>(`/ledger/bills/${docId}/reparse`, {
    method: 'POST',
    timeoutMs: LONG_TIMEOUT_MS,
  })
}

export function syncLedgerBillsMail(): Promise<StatementSyncResultOut> {
  return request<StatementSyncResultOut>('/ledger/bills/sync-mail', {
    method: 'POST',
    timeoutMs: LONG_TIMEOUT_MS,
  })
}

export function fetchLedgerAccounts(): Promise<AccountListOut> {
  return request<AccountListOut>('/ledger/accounts')
}

export function createLedgerAccount(body: AccountCreate): Promise<AccountOut> {
  return request<AccountOut>('/ledger/accounts', {
    method: 'POST',
    body,
  })
}

export function patchLedgerAccount(accountId: number, body: AccountPatch): Promise<AccountOut> {
  return request<AccountOut>(`/ledger/accounts/${accountId}`, {
    method: 'PATCH',
    body,
  })
}

export function fetchLedgerSecrets(): Promise<BillSecretListOut> {
  return request<BillSecretListOut>('/ledger/secrets')
}

export function createLedgerSecret(body: BillSecretCreate): Promise<BillSecretOut> {
  return request<BillSecretOut>('/ledger/secrets', {
    method: 'POST',
    body,
  })
}

export function deleteLedgerSecret(secretId: number): Promise<void> {
  return request<void>(`/ledger/secrets/${secretId}`, {
    method: 'DELETE',
  })
}

// ================================================================ 房产台 · 装修全案
export function fetchHouseRenovation(signal?: AbortSignal): Promise<RenovationWorkspaceOut> {
  return request<RenovationWorkspaceOut>('/house/renovation', { signal })
}

export function saveHouseRenovationProfile(body: RenovationProfileIn): Promise<RenovationWorkspaceOut> {
  return request<RenovationWorkspaceOut>('/house/renovation/profile', {
    method: 'PUT',
    body,
  })
}

export function createHouseRenovationEntry(body: RenovationEntryUpsertIn): Promise<RenovationWorkspaceOut> {
  return request<RenovationWorkspaceOut>('/house/renovation/entries', {
    method: 'POST',
    body,
  })
}

export function updateHouseRenovationEntry(
  entryId: string,
  body: RenovationEntryUpsertIn,
): Promise<RenovationWorkspaceOut> {
  return request<RenovationWorkspaceOut>(`/house/renovation/entries/${encodeURIComponent(entryId)}`, {
    method: 'PUT',
    body,
  })
}

export function deleteHouseRenovationEntry(entryId: string): Promise<RenovationWorkspaceOut> {
  return request<RenovationWorkspaceOut>(`/house/renovation/entries/${encodeURIComponent(entryId)}`, {
    method: 'DELETE',
  })
}

export function resetHouseRenovation(): Promise<RenovationWorkspaceOut> {
  return request<RenovationWorkspaceOut>('/house/renovation/reset', {
    method: 'POST',
  })
}

// ================================================================ 汽车台 · 用车手账
export function fetchCarGarage(signal?: AbortSignal): Promise<CarGarageWorkspaceOut> {
  return request<CarGarageWorkspaceOut>('/car/garage', { signal })
}

export function saveCarGarageProfile(body: CarGarageProfileIn): Promise<CarGarageWorkspaceOut> {
  return request<CarGarageWorkspaceOut>('/car/garage/profile', {
    method: 'PUT',
    body,
  })
}

export function createCarGarageEntry(body: CarGarageEntryUpsertIn): Promise<CarGarageWorkspaceOut> {
  return request<CarGarageWorkspaceOut>('/car/garage/entries', {
    method: 'POST',
    body,
  })
}

export function updateCarGarageEntry(
  entryId: string,
  body: CarGarageEntryUpsertIn,
): Promise<CarGarageWorkspaceOut> {
  return request<CarGarageWorkspaceOut>(`/car/garage/entries/${encodeURIComponent(entryId)}`, {
    method: 'PUT',
    body,
  })
}

export function deleteCarGarageEntry(entryId: string): Promise<CarGarageWorkspaceOut> {
  return request<CarGarageWorkspaceOut>(`/car/garage/entries/${encodeURIComponent(entryId)}`, {
    method: 'DELETE',
  })
}

export function resetCarGarage(): Promise<CarGarageWorkspaceOut> {
  return request<CarGarageWorkspaceOut>('/car/garage/reset', {
    method: 'POST',
  })
}

// ================================================================ Agent 与缓存观测
export function fetchAgentStatus(signal?: AbortSignal): Promise<AgentStatusOut> {
  return request<AgentStatusOut>('/agent/status', { signal })
}

export function fetchAgentSessions(limit = 30, signal?: AbortSignal): Promise<AgentSessionListOut> {
  return request<AgentSessionListOut>('/agent/sessions', { query: { limit }, signal })
}

export function createAgentSession(body: Partial<AgentSessionCreateIn> = {}): Promise<AgentSessionOut> {
  return request<AgentSessionOut>('/agent/sessions', { method: 'POST', body })
}

export function fetchAgentSessionMessages(sessionId: string, signal?: AbortSignal): Promise<AgentMessageListOut> {
  return request<AgentMessageListOut>(`/agent/sessions/${encodeURIComponent(sessionId)}/messages`, { signal })
}

export function fetchAgentProposals(status = 'pending', signal?: AbortSignal): Promise<AgentProposalListOut> {
  return request<AgentProposalListOut>('/agent/proposals', { query: { status }, signal })
}

export function decideAgentProposal(proposalId: string, body: AgentProposalDecideIn): Promise<AgentProposalOut> {
  return request<AgentProposalOut>(`/agent/proposals/${encodeURIComponent(proposalId)}/decide`, {
    method: 'POST',
    body,
  })
}

export function fetchAgentObservability(days = 7, signal?: AbortSignal): Promise<AgentObservabilityOut> {
  return request<AgentObservabilityOut>('/agent/observability', { query: { days }, signal })
}

export function purgeAgentCache(): Promise<CachePurgeOut> {
  return request<CachePurgeOut>('/agent/cache/purge', { method: 'POST' })
}

export function fetchAgentProactive(status = 'active', signal?: AbortSignal): Promise<ProactiveOverviewOut> {
  return request<ProactiveOverviewOut>('/agent/proactive', { query: { status }, signal })
}

export function updateAgentProactiveConfig(body: ProactiveConfigUpdateIn): Promise<ProactiveConfigOut> {
  return request<ProactiveConfigOut>('/agent/proactive/config', { method: 'PUT', body })
}

export function triggerAgentProactiveRun(body: Partial<ProactiveRunRequestIn> = {}): Promise<ProactiveRunOut> {
  return request<ProactiveRunOut>('/agent/proactive/run', { method: 'POST', body })
}

export function patchAgentProactiveAlert(alertId: string, body: ProactiveAlertPatchIn): Promise<ProactiveAlertOut> {
  return request<ProactiveAlertOut>(`/agent/proactive/alerts/${encodeURIComponent(alertId)}`, {
    method: 'PATCH',
    body,
  })
}

// ================================================================ Phase 3 & 4: Vault / Evolution / Edge
export function fetchAgentVault(domain?: string, signal?: AbortSignal): Promise<VaultOverviewOut> {
  return request<VaultOverviewOut>('/agent/vault', { query: { domain }, signal })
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
  return request<VaultDocumentOut>('/agent/vault/upload', {
    method: 'POST',
    body: form,
    timeoutMs: LONG_TIMEOUT_MS,
  })
}

export function searchAgentVault(q: string, domain?: string, signal?: AbortSignal): Promise<VaultSearchOut> {
  return request<VaultSearchOut>('/agent/vault/search', { query: { q, domain }, signal })
}

export function deleteAgentVaultDocument(docId: string): Promise<VaultDeleteOut> {
  return request<VaultDeleteOut>(`/agent/vault/${encodeURIComponent(docId)}`, { method: 'DELETE' })
}

export function fetchAgentEvolution(signal?: AbortSignal): Promise<EvolutionOverviewOut> {
  return request<EvolutionOverviewOut>('/agent/evolution', { signal })
}

export function createAgentEvolutionTrace(body: EvolutionTraceCreateIn): Promise<EvolutionTraceOut> {
  return request<EvolutionTraceOut>('/agent/evolution/traces', { method: 'POST', body })
}

export function distillAgentEvolution(): Promise<EvolutionDistillOut> {
  return request<EvolutionDistillOut>('/agent/evolution/distill', { method: 'POST' })
}

export function decideAgentEvolutionProposal(
  proposalId: string,
  body: EvolutionProposalDecideIn,
): Promise<EvolutionProposalOut> {
  return request<EvolutionProposalOut>(`/agent/evolution/proposals/${encodeURIComponent(proposalId)}/decide`, {
    method: 'POST',
    body,
  })
}

export function rollbackAgentSkill(
  skillKey: string,
  body: EvolutionRollbackIn = {},
): Promise<EvolutionSkillOut> {
  return request<EvolutionSkillOut>(`/agent/evolution/skills/${encodeURIComponent(skillKey)}/rollback`, {
    method: 'POST',
    body,
  })
}

export function probeAgentEdgeNode(nodeId: string): Promise<EdgeNodeOut> {
  return request<EdgeNodeOut>(`/agent/edge/nodes/${encodeURIComponent(nodeId)}/probe`, { method: 'POST' })
}

export async function streamAgentMessage(
  sessionId: string,
  body: AgentMessageCreateIn,
  onEvent: (event: AgentSseEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const url = buildUrl(`/agent/sessions/${encodeURIComponent(sessionId)}/messages`)
  const res = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
    credentials: 'include',
    body: JSON.stringify(body),
    signal,
  })
  if (!res.ok) {
    let code = `http_${res.status}`
    let message = `请求失败 (${res.status})`
    try {
      const parsed = (await res.json()) as { error?: { code?: string; message?: string; requestId?: string } }
      if (parsed?.error) {
        code = parsed.error.code || code
        message = parsed.error.message || message
      }
    } catch {
      // ignore
    }
    const err = new ApiRequestError(res.status, code, message)
    if (res.status === 401 && unauthorizedHandler) {
      unauthorizedHandler(err)
    }
    throw err
  }
  const reader = res.body?.getReader()
  if (!reader) return
  const decoder = new TextDecoder('utf-8')
  let buffer = ''
  while (true) {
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
}
