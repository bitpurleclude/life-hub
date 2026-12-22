import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  ABORT_ERROR_MESSAGE,
  ApiRequestError,
  NETWORK_ERROR_MESSAGE,
  TIMEOUT_ERROR_MESSAGE,
  fetchAuthStatus,
  fetchCarFinanceCustom,
  fetchMeta,
  getErrorMessage,
  getErrorRequestId,
  login,
  setUnauthorizedHandler,
  streamAgentMessage,
  uploadAgentVaultDocument,
} from './index'

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  })
}

afterEach(() => {
  setUnauthorizedHandler(null)
  vi.restoreAllMocks()
})

describe('API error helpers', () => {
  it('maps raw browser network errors, timeouts, and AbortError to distinct Chinese messages', () => {
    expect(getErrorMessage(new TypeError('Failed to fetch'))).toBe(NETWORK_ERROR_MESSAGE)
    expect(getErrorMessage(new Error('NetworkError when attempting to fetch resource'))).toBe(NETWORK_ERROR_MESSAGE)

    const timeoutErr = new ApiRequestError(0, 'request_timeout', TIMEOUT_ERROR_MESSAGE)
    expect(getErrorMessage(timeoutErr)).toBe(TIMEOUT_ERROR_MESSAGE)

    const abortErr = new Error('The operation was aborted')
    abortErr.name = 'AbortError'
    expect(getErrorMessage(abortErr)).toBe(ABORT_ERROR_MESSAGE)

    const domAbortErr = new DOMException('The operation was aborted.', 'AbortError')
    expect(getErrorMessage(domAbortErr)).toBe(ABORT_ERROR_MESSAGE)
  })

  it('appends requestId for 5xx ApiRequestError unless disabled', () => {
    const err = new ApiRequestError(500, 'internal_error', '服务器内部错误', 'req-abc123')
    expect(getErrorRequestId(err)).toBe('req-abc123')
    expect(getErrorMessage(err)).toBe('服务器内部错误（请求编号：req-abc123）')
    expect(getErrorMessage(err, undefined, { includeRequestId: false })).toBe('服务器内部错误')
  })

  it('does not append requestId to 4xx messages by default', () => {
    const err = new ApiRequestError(400, 'bad_request', '参数无效', 'req-400')
    expect(getErrorRequestId(err)).toBe('req-400')
    expect(getErrorMessage(err)).toBe('参数无效')
  })
})

describe('API request auth interception', () => {
  it('passes credentials same-origin and triggers unauthorized handler on 401 for protected endpoints', async () => {
    const fetchSpy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValue(jsonResponse({ error: { code: 'unauthorized', message: '请先登录' } }, 401))
    const onUnauthorized = vi.fn()
    setUnauthorizedHandler(onUnauthorized)

    await expect(fetchMeta()).rejects.toMatchObject({
      status: 401,
      code: 'unauthorized',
      message: '请先登录',
    })

    expect(fetchSpy).toHaveBeenCalledWith(
      '/api/v1/meta',
      expect.objectContaining({
        credentials: 'same-origin',
      }),
    )
    expect(onUnauthorized).toHaveBeenCalledTimes(1)
    expect(onUnauthorized.mock.calls[0]?.[0]).toBeInstanceOf(ApiRequestError)
  })

  it('does not trigger unauthorized handler on 401 from /auth/login or /auth/status', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async () =>
      jsonResponse({ error: { code: 'invalid_credentials', message: '用户名或密码错误' } }, 401),
    )
    const onUnauthorized = vi.fn()
    setUnauthorizedHandler(onUnauthorized)

    await expect(login({ username: 'admin', password: 'wrong' })).rejects.toMatchObject({
      status: 401,
      code: 'invalid_credentials',
    })
    await expect(fetchAuthStatus()).rejects.toMatchObject({
      status: 401,
    })

    expect(onUnauthorized).not.toHaveBeenCalled()
  })

  it('preserves 429 retryAfterSeconds details without triggering unauthorized handler', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      jsonResponse(
        {
          error: {
            code: 'too_many_attempts',
            message: '密码错误次数过多，请 300 秒后再试',
            details: { retryAfterSeconds: 300 },
          },
        },
        429,
      ),
    )
    const onUnauthorized = vi.fn()
    setUnauthorizedHandler(onUnauthorized)

    await expect(login({ username: 'admin', password: 'wrong' })).rejects.toMatchObject({
      status: 429,
      code: 'too_many_attempts',
      details: { retryAfterSeconds: 300 },
    })
    expect(onUnauthorized).not.toHaveBeenCalled()
  })
})

describe('uploadAgentVaultDocument', () => {
  it('sends a real FormData body without Content-Type application/json', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      jsonResponse(
        {
          id: 'doc-1',
          domain: 'health',
          filename: 'report.pdf',
          docDate: '2026-01-15',
          tags: ['checkup'],
        },
        201,
      ),
    )

    const file = new File(['dummy pdf'], 'report.pdf', { type: 'application/pdf' })
    await uploadAgentVaultDocument(file, {
      domain: 'health',
      docDate: '2026-01-15',
      tags: 'checkup',
    })

    expect(fetchSpy).toHaveBeenCalledTimes(1)
    const [url, init] = fetchSpy.mock.calls[0]!
    expect(url).toBe('/api/v1/agent/vault/upload')
    expect(init?.method).toBe('POST')
    expect(init?.credentials).toBe('same-origin')
    expect(init?.body).toBeInstanceOf(FormData)

    const headers = (init?.headers ?? {}) as Record<string, string>
    expect(headers['Content-Type']).toBeUndefined()
    expect(headers['content-type']).toBeUndefined()

    const form = init?.body as FormData
    expect(form.get('domain')).toBe('health')
    expect(form.get('doc_date')).toBe('2026-01-15')
    expect(form.get('tags')).toBe('checkup')
    expect(form.get('file')).toBeInstanceOf(File)
  })
})

describe('fetchCarFinanceCustom', () => {
  it('unwraps nested finance object from CarFinanceCalcOut response', async () => {
    const financePayload = {
      months: 60,
      feeRate: 0.025,
      downPaymentYuan: 40000,
      loanPrincipalYuan: 160000,
      upfrontCashYuan: 45000,
      monthlyPaymentYuan: 3000,
      monthlyTotalYuan: 3800,
      incomeRatio: 0.25,
      paymentOverLimit: false,
      totalOverLimit: false,
    }
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      jsonResponse({
        priceYuan: 200000,
        downPayment: 0.2,
        plan: 'base',
        interestFree: false,
        upkeepMonthlyYuan: 800,
        finance: financePayload,
      }),
    )

    const result = await fetchCarFinanceCustom({ priceYuan: 200000 })
    expect(result).toEqual(financePayload)
  })
})

describe('streamAgentMessage', () => {
  it('uses credentials same-origin and preserves requestId & details on 5xx error', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      jsonResponse(
        {
          error: {
            code: 'llm_upstream_error',
            message: '上游模型暂时不可用',
            requestId: 'req-sse-503',
            details: { provider: 'mock' },
          },
        },
        503,
      ),
    )

    let caught: unknown
    try {
      await streamAgentMessage('sess-1', { content: 'hi', pageContextKey: '' }, () => {})
    } catch (err) {
      caught = err
    }

    expect(fetchSpy).toHaveBeenCalledWith(
      '/api/v1/agent/sessions/sess-1/messages',
      expect.objectContaining({
        method: 'POST',
        credentials: 'same-origin',
      }),
    )
    expect(caught).toBeInstanceOf(ApiRequestError)
    expect(caught).toMatchObject({
      status: 503,
      code: 'llm_upstream_error',
      message: '上游模型暂时不可用',
      requestId: 'req-sse-503',
      details: { provider: 'mock' },
    })
    expect(getErrorMessage(caught)).toBe('上游模型暂时不可用（请求编号：req-sse-503）')
  })

  it('wraps fetch network TypeError into ApiRequestError(network_error)', async () => {
    vi.spyOn(globalThis, 'fetch').mockRejectedValue(new TypeError('Failed to fetch'))

    await expect(streamAgentMessage('sess-1', { content: 'hi', pageContextKey: '' }, () => {})).rejects.toMatchObject({
      status: 0,
      code: 'network_error',
      message: NETWORK_ERROR_MESSAGE,
    })
  })

  it('cancels and releases reader cleanly when aborted mid-stream', async () => {
    const controller = new AbortController()
    const cancelSpy = vi.fn().mockResolvedValue(undefined)
    const releaseLockSpy = vi.fn()
    let readCall = 0
    const fakeReader = {
      read: vi.fn().mockImplementation(async () => {
        readCall += 1
        if (readCall === 1) {
          return {
            done: false,
            value: new TextEncoder().encode('event: text_delta\ndata: {"type":"text_delta","delta":"hello"}\n\n'),
          }
        }
        controller.abort()
        throw new DOMException('The operation was aborted.', 'AbortError')
      }),
      cancel: cancelSpy,
      releaseLock: releaseLockSpy,
    }

    vi.spyOn(globalThis, 'fetch').mockResolvedValue({
      ok: true,
      status: 200,
      body: {
        getReader: () => fakeReader,
      },
    } as unknown as Response)

    const received: unknown[] = []
    let caught: unknown
    try {
      await streamAgentMessage(
        'sess-1',
        { content: 'hi', pageContextKey: '' },
        (ev) => {
          received.push(ev)
        },
        controller.signal,
      )
    } catch (err) {
      caught = err
    }

    expect(received).toHaveLength(1)
    expect(caught).not.toBeInstanceOf(ApiRequestError)
    expect((caught as Error).name).toBe('AbortError')
    expect(cancelSpy).toHaveBeenCalledTimes(1)
    expect(releaseLockSpy).toHaveBeenCalledTimes(1)
  })
})
