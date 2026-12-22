import { computed, nextTick, onScopeDispose, ref, watch, type Ref } from 'vue'
import { useBodyScrollLock } from '@/composables/useBodyScrollLock'

export const FOCUSABLE_SELECTOR = [
  'a[href]',
  'button:not([disabled])',
  'input:not([disabled]):not([type="hidden"])',
  'select:not([disabled])',
  'textarea:not([disabled])',
  '[tabindex]:not([tabindex="-1"])',
].join(', ')

export interface UseOverlayStackOptions {
  /** 控制浮层是否处于打开状态 */
  open: () => boolean
  /** 响应栈顶 Escape 关闭回调 */
  onClose: () => void
  /** 浮层内容面板引用，用于初始聚焦与 Tab 焦点循环 */
  containerRef?: Ref<HTMLElement | null>
  /** 是否允许按 Escape 关闭，默认 true */
  closeOnEsc?: boolean | (() => boolean)
  /** 是否锁定 body 滚动，默认 true */
  lockScroll?: boolean
  /** 是否启用初始聚焦与 Tab 焦点循环，默认 true */
  trapFocus?: boolean
  /** 关闭时是否恢复打开前的焦点元素，默认 true */
  restoreFocus?: boolean
}

interface OverlayEntry {
  id: number
  containerRef: () => HTMLElement | null
  closeOnEsc: () => boolean
  onClose: () => void
  trapFocus: () => boolean
  restoreFocus: () => boolean
  previousActiveElement: HTMLElement | null
}

let nextOverlayId = 1
const overlayStack: OverlayEntry[] = []
const topOverlayId = ref<number | null>(null)
let listening = false

function syncTopOverlayId() {
  topOverlayId.value = overlayStack.length > 0 ? overlayStack[overlayStack.length - 1]!.id : null
}

function focusElement(el: HTMLElement | null | undefined) {
  if (el && typeof el.focus === 'function') {
    el.focus({ preventScroll: true })
  }
}

function isFocusableVisible(el: HTMLElement): boolean {
  if (el.hidden) return false
  if (typeof window !== 'undefined' && typeof window.getComputedStyle === 'function') {
    const style = window.getComputedStyle(el)
    if (style.display === 'none' || style.visibility === 'hidden') return false
    if (style.position === 'fixed') return true
  }
  if (
    'offsetParent' in el &&
    el.offsetParent === null &&
    (typeof document === 'undefined' || el !== document.body)
  ) {
    return false
  }
  return true
}

export function getFocusableElements(container: HTMLElement): HTMLElement[] {
  if (typeof container.querySelectorAll !== 'function') return []
  return Array.from(container.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR)).filter(
    isFocusableVisible,
  )
}

function focusInitialElement(entry: OverlayEntry) {
  const top = overlayStack[overlayStack.length - 1]
  if (!top || top.id !== entry.id || !entry.trapFocus()) return
  const container = entry.containerRef()
  if (!container) return

  const active =
    typeof document !== 'undefined' ? (document.activeElement as HTMLElement | null) : null
  if (
    active &&
    active !== container &&
    typeof container.contains === 'function' &&
    container.contains(active)
  ) {
    return
  }

  const focusable = getFocusableElements(container)
  if (focusable.length > 0) {
    focusElement(focusable[0])
    return
  }
  if (typeof container.getAttribute === 'function' && container.getAttribute('tabindex') === null) {
    container.setAttribute?.('tabindex', '-1')
  }
  focusElement(container)
}

function onGlobalKeydown(e: KeyboardEvent) {
  const top = overlayStack[overlayStack.length - 1]
  if (!top) return

  if (e.key === 'Escape') {
    if (top.closeOnEsc()) {
      e.preventDefault()
      top.onClose()
    }
    return
  }

  if (e.key === 'Tab' && top.trapFocus()) {
    const container = top.containerRef()
    if (!container) return
    const focusable = getFocusableElements(container)
    if (!focusable.length) {
      e.preventDefault()
      focusElement(container)
      return
    }
    const first = focusable[0]!
    const last = focusable[focusable.length - 1]!
    const active =
      typeof document !== 'undefined' ? (document.activeElement as HTMLElement | null) : null
    const inside = active
      ? active === container || (typeof container.contains === 'function' && container.contains(active))
      : false

    if (!inside) {
      e.preventDefault()
      focusElement(e.shiftKey ? last : first)
    } else if (e.shiftKey && (active === first || active === container)) {
      e.preventDefault()
      focusElement(last)
    } else if (!e.shiftKey && active === last) {
      e.preventDefault()
      focusElement(first)
    }
  }
}

function ensureListener() {
  if (listening || typeof window === 'undefined') return
  window.addEventListener('keydown', onGlobalKeydown)
  listening = true
}

function teardownListener() {
  if (!listening || typeof window === 'undefined') return
  window.removeEventListener('keydown', onGlobalKeydown)
  listening = false
}

function toBoolGetter(value: boolean | (() => boolean) | undefined, fallback: boolean): () => boolean {
  if (typeof value === 'function') return value
  if (typeof value === 'boolean') return () => value
  return () => fallback
}

export function getOverlayStackDepth(): number {
  return overlayStack.length
}

/**
 * 栈感知浮层组合函数（LIFO）：
 * - 单一全局 keydown 监听，Escape 仅派发给栈顶打开的浮层；
 * - 内置初始聚焦、Tab / Shift+Tab 焦点循环与关闭后焦点恢复；
 * - 内置引用计数式 body 滚动锁。
 */
export function useOverlayStack(options: UseOverlayStackOptions) {
  const closeOnEscGetter = toBoolGetter(options.closeOnEsc, true)
  const trapFocusGetter = () => options.trapFocus !== false
  const restoreFocusGetter = () => options.restoreFocus !== false
  const lockScroll = options.lockScroll !== false

  if (lockScroll) {
    useBodyScrollLock(() => options.open())
  }

  let activeEntry: OverlayEntry | null = null

  function push() {
    if (activeEntry) return
    const previousActiveElement =
      typeof document !== 'undefined' ? (document.activeElement as HTMLElement | null) : null
    const entry: OverlayEntry = {
      id: nextOverlayId++,
      containerRef: () => options.containerRef?.value ?? null,
      closeOnEsc: closeOnEscGetter,
      onClose: options.onClose,
      trapFocus: trapFocusGetter,
      restoreFocus: restoreFocusGetter,
      previousActiveElement,
    }
    activeEntry = entry
    overlayStack.push(entry)
    syncTopOverlayId()
    ensureListener()

    if (trapFocusGetter()) {
      void nextTick(() => focusInitialElement(entry))
    }
  }

  function pop(shouldRestoreFocus: boolean) {
    const entry = activeEntry
    if (!entry) return
    activeEntry = null

    const idx = overlayStack.findIndex((item) => item.id === entry.id)
    const wasTop = idx >= 0 && idx === overlayStack.length - 1
    if (idx >= 0) {
      overlayStack.splice(idx, 1)
    }
    syncTopOverlayId()
    if (overlayStack.length === 0) {
      teardownListener()
    }

    const prev = entry.previousActiveElement
    entry.previousActiveElement = null
    if (wasTop && shouldRestoreFocus && entry.restoreFocus() && prev && prev.isConnected !== false) {
      focusElement(prev)
    }
  }

  watch(
    () => options.open(),
    (isOpen) => {
      if (isOpen) {
        push()
      } else {
        pop(true)
      }
    },
    { immediate: true },
  )

  onScopeDispose(() => {
    pop(true)
  })

  const isTopMost = computed(() => activeEntry !== null && topOverlayId.value === activeEntry.id)

  return {
    isTopMost,
  }
}
