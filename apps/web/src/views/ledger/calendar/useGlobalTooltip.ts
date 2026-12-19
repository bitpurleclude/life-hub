import { nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { computeTooltipPosition } from './popoverPosition'

/**
 * 全局跟随指针提示气泡组合函数（服务 `[data-tip]` 元素）。
 */
export function useGlobalTooltip() {
  const tipRef = ref<HTMLElement | null>(null)
  const tipVisible = ref(false)
  const tipText = ref('')
  const tipPos = ref({ left: 0, top: 0, below: false })
  const pointer = { x: 0, y: 0 }

  function placeTip() {
    if (!tipVisible.value) return
    const el = tipRef.value
    tipPos.value = computeTooltipPosition({
      x: pointer.x,
      y: pointer.y,
      tipWidth: el?.offsetWidth || 160,
      tipHeight: el?.offsetHeight || 28,
      viewportWidth: window.innerWidth,
    })
  }

  function showTip(text: string, x: number, y: number) {
    pointer.x = x
    pointer.y = y
    tipText.value = text
    tipVisible.value = true
    nextTick(() => placeTip())
  }

  function hideTip() {
    tipVisible.value = false
  }

  function onDocPointerOver(e: PointerEvent) {
    const el = (e.target as HTMLElement | null)?.closest?.('[data-tip]') as HTMLElement | null
    if (!el) return
    showTip(el.getAttribute('data-tip') || '', e.clientX, e.clientY)
  }

  function onDocPointerOut(e: PointerEvent) {
    const el = (e.target as HTMLElement | null)?.closest?.('[data-tip]') as HTMLElement | null
    if (!el) return
    if (e.relatedTarget && el.contains(e.relatedTarget as Node)) return
    hideTip()
  }

  function onDocPointerMove(e: PointerEvent) {
    if (!tipVisible.value) return
    pointer.x = e.clientX
    pointer.y = e.clientY
    placeTip()
  }

  onMounted(() => {
    document.addEventListener('pointerover', onDocPointerOver)
    document.addEventListener('pointerout', onDocPointerOut)
    document.addEventListener('pointermove', onDocPointerMove)
  })

  onBeforeUnmount(() => {
    document.removeEventListener('pointerover', onDocPointerOver)
    document.removeEventListener('pointerout', onDocPointerOut)
    document.removeEventListener('pointermove', onDocPointerMove)
  })

  return {
    tipRef,
    tipVisible,
    tipText,
    tipPos,
    hideTip,
  }
}
