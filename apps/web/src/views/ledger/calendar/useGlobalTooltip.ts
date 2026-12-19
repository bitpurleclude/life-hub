import { nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { useHoverDwell } from '@/framework/composables/useHoverIntent'
import { computeTooltipPosition } from './popoverPosition'

/**
 * 全局跟随指针提示气泡组合函数（服务 `[data-tip]` 元素，内置悬停驻留防闪烁）。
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

  const tipDwell = useHoverDwell<string>({
    enterDelayMs: 70,
    switchDelayMs: 12,
    leaveDelayMs: 60,
    onChange: (text) => {
      if (!text) {
        tipVisible.value = false
        return
      }
      tipText.value = text
      tipVisible.value = true
      nextTick(() => placeTip())
    },
  })

  function hideTip() {
    tipDwell.setImmediate(null)
  }

  function onDocPointerOver(e: PointerEvent) {
    if (e.pointerType === 'touch') return
    const el = (e.target as HTMLElement | null)?.closest?.('[data-tip]') as HTMLElement | null
    if (!el) return
    pointer.x = e.clientX
    pointer.y = e.clientY
    const text = el.getAttribute('data-tip') || ''
    if (!text) return
    tipDwell.enter(text)
  }

  function onDocPointerOut(e: PointerEvent) {
    const el = (e.target as HTMLElement | null)?.closest?.('[data-tip]') as HTMLElement | null
    if (!el) return
    if (e.relatedTarget && el.contains(e.relatedTarget as Node)) return
    tipDwell.leave()
  }

  function onDocPointerMove(e: PointerEvent) {
    pointer.x = e.clientX
    pointer.y = e.clientY
    if (!tipVisible.value) return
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
