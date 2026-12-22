import type { paths } from './schema'

/**
 * 零依赖、基于 `src/api/schema.d.ts` (`paths`) 编译期强类型约束的 OpenAPI Fetch 客户端。
 * 所有路径、路径参数、查询参数、请求体（JSON / FormData）与响应类型均由 OpenAPI 契约自动推导。
 */

export const API_BASE = '/api/v1'
export const DEFAULT_TIMEOUT_MS = 15_000
export const LONG_TIMEOUT_MS = 60_000

export const NETWORK_ERROR_MESSAGE = '无法连接到后端服务，请检查网络或确认后端进程已启动'
export const TIMEOUT_ERROR_MESSAGE = '请求超时，请稍后重试或检查后端服务状态'
export const ABORT_ERROR_MESSAGE = '请求已取消'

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

export function isRawNetworkErrorMessage(msg: string): boolean {
  return /failed to fetch|networkerror|load failed|network request failed|fetch failed/i.test(msg)
}

export function isAbortError(err: unknown): boolean {
  if (err instanceof Error && err.name === 'AbortError') return true
  if (typeof DOMException !== 'undefined' && err instanceof DOMException && err.name === 'AbortError') {
    return true
  }
  return false
}

export function createAbortError(reason?: unknown): Error {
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
  if (isAbortError(err)) {
    return ABORT_ERROR_MESSAGE
  }
  if (err instanceof Error) {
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
  return !/^(?:\/api\/v1)?\/auth\/(login|status)(?:\/|$|\?)/.test(path)
}

export function notifyUnauthorized(path: string, error: ApiRequestError): void {
  if (shouldNotifyUnauthorized(path)) {
    unauthorizedHandler?.(error)
  }
}

export type QueryValue = string | number | boolean | null | undefined | readonly (string | number | boolean)[]
export type QueryParams = Record<string, QueryValue>

export function interpolatePath(
  template: string,
  params?: Record<string, string | number | boolean>,
): string {
  if (!params) return template
  return template.replace(/\{([^}]+)\}/g, (_match, key: string) => {
    const val = params[key]
    if (val === undefined || val === null) {
      throw new Error(`Missing required path parameter: ${key} for ${template}`)
    }
    return encodeURIComponent(String(val))
  })
}

export function buildUrl(path: string, query?: QueryParams): string {
  const url =
    path === API_BASE || path.startsWith(`${API_BASE}/`)
      ? path
      : `${API_BASE}${path.startsWith('/') ? path : `/${path}`}`
  if (!query) return url
  const params = new URLSearchParams()
  for (const [k, v] of Object.entries(query)) {
    if (v === undefined || v === null || v === '') continue
    if (Array.isArray(v)) {
      for (const item of v) {
        params.append(k, String(item))
      }
      continue
    }
    params.set(k, String(v))
  }
  const qs = params.toString()
  return qs ? `${url}?${qs}` : url
}

export type SignalInput = AbortSignal | { signal?: AbortSignal }

export function resolveSignal(input?: SignalInput): AbortSignal | undefined {
  if (!input) return undefined
  if (typeof AbortSignal !== 'undefined' && input instanceof AbortSignal) {
    return input
  }
  return 'signal' in input ? input.signal : undefined
}

export function mergeSignals(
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

interface RawRequestOptions {
  method?: string
  params?: Record<string, string | number | boolean>
  query?: QueryParams
  body?: unknown
  formData?: FormData
  timeoutMs?: number
  signal?: AbortSignal
}

async function executeRequest<T>(pathTemplate: string, options: RawRequestOptions = {}): Promise<T> {
  const {
    method = 'GET',
    params,
    query,
    body,
    formData,
    timeoutMs = DEFAULT_TIMEOUT_MS,
    signal: externalSignal,
  } = options

  if (externalSignal?.aborted) {
    throw createAbortError(externalSignal.reason)
  }

  const resolvedPath = interpolatePath(pathTemplate, params)
  const headers: Record<string, string> = {
    Accept: 'application/json',
  }

  let fetchBody: BodyInit | undefined
  if (formData instanceof FormData) {
    fetchBody = formData
  } else if (typeof FormData !== 'undefined' && body instanceof FormData) {
    // 防御性兜底：即便绕过类型系统将 FormData 误传入 body，也绝不按 JSON 序列化。
    fetchBody = body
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
    res = await fetch(buildUrl(resolvedPath, query), {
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
    if (res.status === 401) {
      notifyUnauthorized(resolvedPath, apiError)
    }
    throw apiError
  }

  return payload as T
}

// ============================================================
// OpenAPI 强类型推导
// ============================================================

type HttpMethod = 'get' | 'post' | 'put' | 'patch' | 'delete'

export type PathsWithMethod<M extends HttpMethod> = {
  [P in keyof paths]: paths[P][M] extends { responses: unknown } ? P : never
}[keyof paths]

type OperationOf<P extends keyof paths, M extends HttpMethod> = paths[P][M]

type PathParamsOf<Op> = Op extends { parameters: { path: infer Path } }
  ? [Path] extends [never]
    ? never
    : Path
  : never

type QueryParamsOf<Op> = Op extends { parameters: { query?: infer Q } }
  ? [NonNullable<Q>] extends [never]
    ? never
    : NonNullable<Q>
  : never

type HasRequiredQuery<Op> = Op extends { parameters: { query: infer Q } }
  ? [Q] extends [never]
    ? false
    : true
  : false

type JsonBodyOf<Op> = Op extends { requestBody?: { content: { 'application/json': infer B } } }
  ? B
  : never

type HasRequiredJsonBody<Op> = Op extends { requestBody: { content: { 'application/json': unknown } } }
  ? true
  : false

type IsMultipartOp<Op> = Op extends { requestBody?: { content: { 'multipart/form-data': unknown } } }
  ? true
  : false

type HasRequiredMultipartBody<Op> = Op extends { requestBody: { content: { 'multipart/form-data': unknown } } }
  ? true
  : false

type BaseRequestOptions = {
  timeoutMs?: number
  signal?: AbortSignal
}

type PathOption<Op> = [PathParamsOf<Op>] extends [never] ? { params?: never } : { params: PathParamsOf<Op> }

type QueryOption<Op> = [QueryParamsOf<Op>] extends [never]
  ? { query?: never }
  : HasRequiredQuery<Op> extends true
    ? { query: QueryParamsOf<Op> }
    : { query?: QueryParamsOf<Op> }

type BodyOption<Op> = IsMultipartOp<Op> extends true
  ? HasRequiredMultipartBody<Op> extends true
    ? { formData: FormData; body?: never }
    : { formData?: FormData; body?: never }
  : [JsonBodyOf<Op>] extends [never]
    ? { body?: never; formData?: never }
    : HasRequiredJsonBody<Op> extends true
      ? { body: JsonBodyOf<Op>; formData?: never }
      : { body?: JsonBodyOf<Op>; formData?: never }

export type OperationOptions<Op> = BaseRequestOptions & PathOption<Op> & QueryOption<Op> & BodyOption<Op>

type HasRequiredOptions<Op> = [PathParamsOf<Op>] extends [never]
  ? HasRequiredQuery<Op> extends true
    ? true
    : HasRequiredJsonBody<Op> extends true
      ? true
      : HasRequiredMultipartBody<Op> extends true
        ? true
        : false
  : true

type MethodArgs<Op> = HasRequiredOptions<Op> extends true
  ? [options: OperationOptions<Op>]
  : [options?: OperationOptions<Op>]

export type SuccessResponseOf<Op> = Op extends { responses: infer R }
  ? 200 extends keyof R
    ? R[200] extends { content: { 'application/json': infer Data } }
      ? Data
      : void
    : 201 extends keyof R
      ? R[201] extends { content: { 'application/json': infer Data } }
        ? Data
        : void
      : 204 extends keyof R
        ? void
        : unknown
  : unknown

function callMethod<P extends keyof paths, M extends HttpMethod>(
  method: Uppercase<M>,
  path: P,
  options?: OperationOptions<OperationOf<P, M>>,
): Promise<SuccessResponseOf<OperationOf<P, M>>> {
  const opts = options as RawRequestOptions | undefined
  return executeRequest<SuccessResponseOf<OperationOf<P, M>>>(path, {
    method,
    params: opts?.params,
    query: opts?.query,
    body: opts?.body,
    formData: opts?.formData,
    timeoutMs: opts?.timeoutMs,
    signal: opts?.signal,
  })
}

export const api = {
  GET<P extends PathsWithMethod<'get'>>(
    path: P,
    ...args: MethodArgs<OperationOf<P, 'get'>>
  ): Promise<SuccessResponseOf<OperationOf<P, 'get'>>> {
    return callMethod('GET', path, args[0])
  },
  POST<P extends PathsWithMethod<'post'>>(
    path: P,
    ...args: MethodArgs<OperationOf<P, 'post'>>
  ): Promise<SuccessResponseOf<OperationOf<P, 'post'>>> {
    return callMethod('POST', path, args[0])
  },
  PUT<P extends PathsWithMethod<'put'>>(
    path: P,
    ...args: MethodArgs<OperationOf<P, 'put'>>
  ): Promise<SuccessResponseOf<OperationOf<P, 'put'>>> {
    return callMethod('PUT', path, args[0])
  },
  PATCH<P extends PathsWithMethod<'patch'>>(
    path: P,
    ...args: MethodArgs<OperationOf<P, 'patch'>>
  ): Promise<SuccessResponseOf<OperationOf<P, 'patch'>>> {
    return callMethod('PATCH', path, args[0])
  },
  DELETE<P extends PathsWithMethod<'delete'>>(
    path: P,
    ...args: MethodArgs<OperationOf<P, 'delete'>>
  ): Promise<SuccessResponseOf<OperationOf<P, 'delete'>>> {
    return callMethod('DELETE', path, args[0])
  },
}
