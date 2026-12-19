import type { Ref } from 'vue'

const FOCUSABLE_SELECTOR =
  'button:not([disabled]), a[href], select:not([disabled]), [tabindex]:not([tabindex="-1"])'

/**
 * 模态弹窗键盘 Tab 焦点循环（Focus Trap）组合函数。
 */
export function useDialogFocusTrap(
  dialogRef: Ref<HTMLElement | null>,
  isOpen: () => boolean,
) {
  function onDialogKeydown(e: KeyboardEvent) {
    if (e.key !== 'Tab' || !isOpen() || !dialogRef.value) return
    const focusable = Array.from(
      dialogRef.value.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR),
    ).filter((el) => el.offsetParent !== null)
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
