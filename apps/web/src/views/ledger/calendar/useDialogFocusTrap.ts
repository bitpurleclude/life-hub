import type { Ref } from 'vue'
import { FOCUSABLE_SELECTOR, getFocusableElements } from '@/framework/composables/useOverlayStack'

export { FOCUSABLE_SELECTOR }

/**
 * 模态弹窗键盘 Tab 焦点循环（Focus Trap）组合函数。
 */
export function useDialogFocusTrap(
  dialogRef: Ref<HTMLElement | null>,
  isOpen: () => boolean,
) {
  function onDialogKeydown(e: KeyboardEvent) {
    if (e.key !== 'Tab' || !isOpen() || !dialogRef.value) return
    const focusable = getFocusableElements(dialogRef.value)
    if (!focusable.length) return
    const first = focusable[0]!
    const last = focusable[focusable.length - 1]!
    if (e.shiftKey && document.activeElement === first) {
      e.preventDefault()
      last.focus()
    } else if (!e.shiftKey && document.activeElement === last) {
      e.preventDefault()
      first.focus()
    }
  }

  return {
    onDialogKeydown,
  }
}
