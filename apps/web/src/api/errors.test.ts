import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  ApiRequestError,
  fetchAuthStatus,
  fetchMeta,
  getErrorMessage,
  getErrorRequestId,
  login,
  setUnauthorizedHandler,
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
  it('maps raw browser network errors to Chinese messages', () => {
    expect(getErrorMessage(new TypeError('Failed to fetch'))).toContain('无法连接到后端服务')
    expect(getErrorMessage(new Error('NetworkError when attempting to fetch resource'))).toContain('无法连接到后端服务')
    const abortErr = new Error('The operation was aborted')
    abortErr.name = 'AbortError'
    expect(getErrorMessage(abortErr)).toContain('请求超时')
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
