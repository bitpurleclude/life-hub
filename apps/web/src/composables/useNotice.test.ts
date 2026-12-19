import { effectScope } from 'vue'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { useNotice } from './useNotice'

describe('useNotice', () => {
  beforeEach(() => {
    vi.useFakeTimers()
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  it('auto dismisses after default duration', () => {
    const scope = effectScope()
    const api = scope.run(() => useNotice(2000))!
    api.showNotice('pine', '保存成功')
    expect(api.notice.value).toEqual({ tone: 'pine', text: '保存成功' })

    vi.advanceTimersByTime(1999)
    expect(api.notice.value).not.toBeNull()

    vi.advanceTimersByTime(1)
    expect(api.notice.value).toBeNull()
    scope.stop()
  })

  it('supports manual dismiss and non-expiring notice', () => {
    const scope = effectScope()
    const api = scope.run(() => useNotice(1000))!
    api.showNotice('rust', '出错了', 0)
    vi.advanceTimersByTime(10000)
    expect(api.notice.value?.text).toBe('出错了')

    api.dismissNotice()
    expect(api.notice.value).toBeNull()
    scope.stop()
  })
})
