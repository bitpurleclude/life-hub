import { onScopeDispose, ref } from 'vue'

export type NoticeTone = 'pine' | 'rust' | 'amber'

export interface NoticeState {
  tone: NoticeTone
  text: string
}

/**
 * 全站统一的顶部操作反馈横幅状态（支持自动淡出与作用域销毁自动清理定时器）。
 */
export function useNotice(defaultDurationMs = 4500) {
  const notice = ref<NoticeState | null>(null)
  let timer: ReturnType<typeof setTimeout> | null = null

  function clearTimer() {
    if (timer !== null) {
      clearTimeout(timer)
      timer = null
    }
  }

  function dismissNotice() {
    clearTimer()
    notice.value = null
  }

  function showNotice(tone: NoticeTone, text: string, durationMs: number = defaultDurationMs) {
    clearTimer()
    notice.value = { tone, text }
    if (durationMs > 0) {
      timer = setTimeout(() => {
        timer = null
        notice.value = null
      }, durationMs)
    }
  }

  onScopeDispose(clearTimer)

  return {
    notice,
    showNotice,
    dismissNotice,
  }
}
