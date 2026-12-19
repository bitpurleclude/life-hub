import { readonly, ref } from 'vue'

export interface ConfirmOptions {
  title: string
  message: string
  confirmText?: string
  cancelText?: string
  tone?: 'pine' | 'rust' | 'amber'
}

interface PendingConfirm extends ConfirmOptions {
  resolve: (value: boolean) => void
}

const currentConfirm = ref<PendingConfirm | null>(null)

export function useConfirm() {
  function confirm(options: ConfirmOptions): Promise<boolean> {
    if (currentConfirm.value) {
      currentConfirm.value.resolve(false)
    }
    return new Promise<boolean>((resolve) => {
      currentConfirm.value = {
        ...options,
        resolve,
      }
    })
  }

  function settle(result: boolean) {
    const pending = currentConfirm.value
    if (!pending) return
    currentConfirm.value = null
    pending.resolve(result)
  }

  return {
    state: readonly(currentConfirm),
    confirm,
    settle,
  }
}
