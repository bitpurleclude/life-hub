import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import * as api from '@/api'
import { resetAuthState, sanitizeRedirectPath, useAuth } from './useAuth'

describe('useAuth composable', () => {
  beforeEach(() => {
    resetAuthState()
  })

  afterEach(() => {
    vi.restoreAllMocks()
    resetAuthState()
  })

  it('deduplicates concurrent ensureAuthChecked calls and caches checked status', async () => {
    let resolveStatus!: (value: { authRequired: boolean; authenticated: boolean; username: string | null }) => void
    const pending = new Promise<{ authRequired: boolean; authenticated: boolean; username: string | null }>((resolve) => {
      resolveStatus = resolve
    })
    const statusSpy = vi.spyOn(api, 'fetchAuthStatus').mockReturnValue(pending)

    const auth = useAuth()
    const p1 = auth.ensureAuthChecked()
    const p2 = auth.ensureAuthChecked()

    expect(statusSpy).toHaveBeenCalledTimes(1)

    resolveStatus({ authRequired: true, authenticated: true, username: 'admin' })
    const [r1, r2] = await Promise.all([p1, p2])

    expect(r1).toEqual({ authRequired: true, authenticated: true, username: 'admin' })
    expect(r2).toEqual({ authRequired: true, authenticated: true, username: 'admin' })
    expect(auth.checked.value).toBe(true)
    expect(auth.authRequired.value).toBe(true)
    expect(auth.authenticated.value).toBe(true)
    expect(auth.username.value).toBe('admin')

    // Subsequent calls reuse cached state without hitting network again
    await auth.ensureAuthChecked()
    expect(statusSpy).toHaveBeenCalledTimes(1)
  })

  it('degrades gracefully on network failure without locking routing and retries later', async () => {
    const statusSpy = vi
      .spyOn(api, 'fetchAuthStatus')
      .mockRejectedValueOnce(new api.ApiRequestError(0, 'network_error', '无法连接到后端服务'))
      .mockResolvedValueOnce({ authRequired: false, authenticated: true, username: null })

    const auth = useAuth()
    const failed = await auth.ensureAuthChecked()

    expect(failed).toBeNull()
    expect(auth.checked.value).toBe(false)
    expect(auth.checkError.value).toBeInstanceOf(api.ApiRequestError)

    const recovered = await auth.ensureAuthChecked()
    expect(recovered).toEqual({ authRequired: false, authenticated: true, username: null })
    expect(auth.checked.value).toBe(true)
    expect(auth.authRequired.value).toBe(false)
    expect(auth.authenticated.value).toBe(true)
    expect(statusSpy).toHaveBeenCalledTimes(2)
  })

  it('transitions state across signIn, markUnauthorized, and signOut', async () => {
    const loginSpy = vi
      .spyOn(api, 'login')
      .mockResolvedValue({ authRequired: true, authenticated: true, username: 'admin' })
    const logoutSpy = vi.spyOn(api, 'logout').mockResolvedValue({ ok: true })

    const auth = useAuth()
    await auth.signIn('  admin  ', 'secret123')

    expect(loginSpy).toHaveBeenCalledWith({ username: 'admin', password: 'secret123' })
    expect(auth.authRequired.value).toBe(true)
    expect(auth.authenticated.value).toBe(true)
    expect(auth.username.value).toBe('admin')
    expect(auth.checked.value).toBe(true)

    auth.markUnauthorized()
    expect(auth.authRequired.value).toBe(true)
    expect(auth.authenticated.value).toBe(false)
    expect(auth.username.value).toBeNull()
    expect(auth.checked.value).toBe(true)

    await auth.signIn('admin', 'secret123')
    expect(auth.authenticated.value).toBe(true)

    await auth.signOut()
    expect(logoutSpy).toHaveBeenCalledTimes(1)
    expect(auth.authenticated.value).toBe(false)
    expect(auth.username.value).toBeNull()
    expect(auth.authRequired.value).toBe(true)
  })

  it('clears local auth state on signOut even if backend logout fails', async () => {
    vi.spyOn(api, 'login').mockResolvedValue({ authRequired: true, authenticated: true, username: 'admin' })
    vi.spyOn(api, 'logout').mockRejectedValue(new Error('network error'))

    const auth = useAuth()
    await auth.signIn('admin', 'secret123')

    await expect(auth.signOut()).rejects.toThrow('network error')
    expect(auth.authenticated.value).toBe(false)
    expect(auth.username.value).toBeNull()
  })
})

describe('sanitizeRedirectPath', () => {
  it('allows safe same-origin paths', () => {
    expect(sanitizeRedirectPath('/')).toBe('/')
    expect(sanitizeRedirectPath('/decisions/car')).toBe('/decisions/car')
    expect(sanitizeRedirectPath('/ledger/transactions?month=2026-12#top')).toBe('/ledger/transactions?month=2026-12#top')
    expect(sanitizeRedirectPath(['/ledger/pending', '/ignored'])).toBe('/ledger/pending')
  })

  it('rejects external URLs, protocol-relative URLs, and login loops', () => {
    expect(sanitizeRedirectPath(undefined)).toBe('/')
    expect(sanitizeRedirectPath('')).toBe('/')
    expect(sanitizeRedirectPath('https://evil.example/phish')).toBe('/')
    expect(sanitizeRedirectPath('//evil.example/phish')).toBe('/')
    expect(sanitizeRedirectPath('javascript:alert(1)')).toBe('/')
    expect(sanitizeRedirectPath('decisions/car')).toBe('/')
    expect(sanitizeRedirectPath('/login')).toBe('/')
    expect(sanitizeRedirectPath('/login?redirect=/decisions/car')).toBe('/')
  })
})
