/**
 * 校验外部链接是否为安全的 http/https URL，防止 `javascript:` 等协议注入。
 */
export function isSafeHttpUrl(url: string | null | undefined): boolean {
  const trimmed = typeof url === 'string' ? url.trim() : ''
  if (!trimmed) return false
  try {
    const parsed = new URL(trimmed)
    return parsed.protocol === 'http:' || parsed.protocol === 'https:'
  } catch {
    return false
  }
}
