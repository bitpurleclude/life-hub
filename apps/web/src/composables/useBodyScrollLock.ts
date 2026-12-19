import { onScopeDispose, watch, type WatchSource } from 'vue'

let lockCount = 0
let savedOverflow = ''

function acquireScrollLock() {
  if (typeof document === 'undefined') return
  if (lockCount === 0) {
    savedOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
  }
  lockCount += 1
}

function releaseScrollLock() {
  if (typeof document === 'undefined') return
  if (lockCount <= 0) return
  lockCount -= 1
  if (lockCount === 0) {
    document.body.style.overflow = savedOverflow
    savedOverflow = ''
  }
}

/**
 * 引用计数式 body 滚动锁，支持抽屉/弹窗嵌套开启时互不覆盖。
 */
export function useBodyScrollLock(active: WatchSource<boolean>) {
  let locked = false

  watch(
    active,
    (isActive) => {
      if (isActive && !locked) {
        locked = true
        acquireScrollLock()
      } else if (!isActive && locked) {
        locked = false
        releaseScrollLock()
      }
    },
    { immediate: true },
  )

  onScopeDispose(() => {
    if (locked) {
      locked = false
      releaseScrollLock()
    }
  })
}
