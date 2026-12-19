import { readonly, ref } from 'vue'
import { fetchAuthStatus, login, logout } from '@/api'
import type { AuthStatusOut } from '@/types'

const authRequired = ref(false)
const authenticated = ref(false)
const username = ref<string | null>(null)
const checked = ref(false)
const checkError = ref<unknown>(null)

let inFlightCheck: Promise<AuthStatusOut | null> | null = null

function applyStatus(status: AuthStatusOut): void {
  authRequired.value = status.authRequired
  authenticated.value = status.authenticated
  username.value = status.username ?? null
  checked.value = true
  checkError.value = null
}

/**
 * 校验登录成功后的站内回跳路径：仅允许以 `/` 开头且非 `//` 的相对路径，防止开放重定向与登录页死循环。
 */
export function sanitizeRedirectPath(raw: unknown): string {
  const value = Array.isArray(raw) ? raw[0] : raw
  if (typeof value !== 'string') return '/'
  const trimmed = value.trim()
  if (!trimmed.startsWith('/') || trimmed.startsWith('//')) return '/'
  if (trimmed === '/login' || trimmed.startsWith('/login?') || trimmed.startsWith('/login/')) {
    return '/'
  }
  return trimmed
}

export async function ensureAuthChecked(force = false): Promise<AuthStatusOut | null> {
  if (checked.value && !force) {
    return {
      authRequired: authRequired.value,
      authenticated: authenticated.value,
      username: username.value,
    }
  }
  if (inFlightCheck) {
    return inFlightCheck
  }

  inFlightCheck = (async () => {
    try {
      const status = await fetchAuthStatus()
      applyStatus(status)
      return status
    } catch (err) {
      checkError.value = err
      return null
    } finally {
      inFlightCheck = null
    }
  })()

  return inFlightCheck
}

export async function signIn(user: string, password: string): Promise<AuthStatusOut> {
  const status = await login({
    username: user.trim(),
    password,
  })
  applyStatus(status)
  return status
}

export async function signOut(): Promise<void> {
  try {
    await logout()
  } finally {
    authenticated.value = false
    username.value = null
    checked.value = true
  }
}

export function markUnauthorized(): void {
  authRequired.value = true
  authenticated.value = false
  username.value = null
  checked.value = true
}

export function resetAuthState(): void {
  authRequired.value = false
  authenticated.value = false
  username.value = null
  checked.value = false
  checkError.value = null
  inFlightCheck = null
}

export function useAuth() {
  return {
    authRequired: readonly(authRequired),
    authenticated: readonly(authenticated),
    username: readonly(username),
    checked: readonly(checked),
    checkError: readonly(checkError),
    ensureAuthChecked,
    signIn,
    signOut,
    markUnauthorized,
  }
}
