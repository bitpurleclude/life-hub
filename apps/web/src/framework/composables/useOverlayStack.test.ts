import { effectScope, nextTick, ref } from 'vue'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { FOCUSABLE_SELECTOR, getOverlayStackDepth, useOverlayStack } from './useOverlayStack'

interface MockEl {
  id: string
  hidden?: boolean
  isConnected?: boolean
  offsetParent?: object | null
  tabIndex?: number
  focus: ReturnType<typeof vi.fn>
  getAttribute: (name: string) => string | null
  setAttribute: (name: string, val: string) => void
  contains: (el: unknown) => boolean
  querySelectorAll: (selector: string) => MockEl[]
}

function createFakeDom() {
  const listeners = new Map<string, Set<(e: KeyboardEvent) => void>>()
  let activeElement: MockEl | null = null

  function createEl(id: string, children: MockEl[] = []): MockEl {
    const attrs = new Map<string, string>()
    const el: MockEl = {
      id,
      hidden: false,
      isConnected: true,
      offsetParent: {},
      focus: vi.fn(() => {
        activeElement = el
      }),
      getAttribute: (name: string) => attrs.get(name) ?? null,
      setAttribute: (name: string, val: string) => {
        attrs.set(name, val)
      },
      contains: (target: unknown) => target === el || children.includes(target as MockEl),
      querySelectorAll: () => children,
    }
    return el
  }

  const fakeBody = {
    style: { overflow: '' },
  }

  const fakeDocument = {
    body: fakeBody,
    get activeElement() {
      return activeElement
    },
    set activeElement(el: MockEl | null) {
      activeElement = el
    },
  }

  const fakeWindow = {
    addEventListener: vi.fn((type: string, fn: (e: KeyboardEvent) => void) => {
      let set = listeners.get(type)
      if (!set) {
        set = new Set()
        listeners.set(type, set)
      }
      set.add(fn)
    }),
    removeEventListener: vi.fn((type: string, fn: (e: KeyboardEvent) => void) => {
      listeners.get(type)?.delete(fn)
    }),
  }

  function dispatchKeydown(key: string, shiftKey = false) {
    const preventDefault = vi.fn()
    const event = { key, shiftKey, preventDefault } as unknown as KeyboardEvent
    for (const fn of Array.from(listeners.get('keydown') ?? [])) {
      fn(event)
    }
    return { preventDefault }
  }

  return { fakeWindow, fakeDocument, fakeBody, createEl, dispatchKeydown, listeners }
}

describe('useOverlayStack', () => {
  let dom: ReturnType<typeof createFakeDom>

  beforeEach(() => {
    dom = createFakeDom()
    vi.stubGlobal('window', dom.fakeWindow)
    vi.stubGlobal('document', dom.fakeDocument)
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('includes input, textarea, select, button, anchor, and tabindex in FOCUSABLE_SELECTOR', () => {
    expect(FOCUSABLE_SELECTOR).toContain('input:not([disabled]):not([type="hidden"])')
    expect(FOCUSABLE_SELECTOR).toContain('textarea:not([disabled])')
    expect(FOCUSABLE_SELECTOR).toContain('select:not([disabled])')
    expect(FOCUSABLE_SELECTOR).toContain('button:not([disabled])')
    expect(FOCUSABLE_SELECTOR).toContain('a[href]')
    expect(FOCUSABLE_SELECTOR).toContain('[tabindex]:not([tabindex="-1"])')
  })

  it('dispatches Escape only to the top-most overlay when two overlays are stacked', async () => {
    const open1 = ref(false)
    const open2 = ref(false)
    const onClose1 = vi.fn(() => {
      open1.value = false
    })
    const onClose2 = vi.fn(() => {
      open2.value = false
    })

    const scope = effectScope()
    const [overlay1, overlay2] = scope.run(() => [
      useOverlayStack({ open: () => open1.value, onClose: onClose1 }),
      useOverlayStack({ open: () => open2.value, onClose: onClose2 }),
    ])!

    // Open base modal
    open1.value = true
    await nextTick()
    expect(getOverlayStackDepth()).toBe(1)
    expect(overlay1.isTopMost.value).toBe(true)
    expect(dom.fakeBody.style.overflow).toBe('hidden')

    // Open confirm dialog on top
    open2.value = true
    await nextTick()
    expect(getOverlayStackDepth()).toBe(2)
    expect(overlay1.isTopMost.value).toBe(false)
    expect(overlay2.isTopMost.value).toBe(true)
    // Single shared window listener regardless of stack depth
    expect(dom.listeners.get('keydown')?.size).toBe(1)

    // First Escape closes ONLY top-most overlay2
    const ev1 = dom.dispatchKeydown('Escape')
    expect(ev1.preventDefault).toHaveBeenCalledTimes(1)
    expect(onClose2).toHaveBeenCalledTimes(1)
    expect(onClose1).toHaveBeenCalledTimes(0)
    await nextTick()

    expect(open2.value).toBe(false)
    expect(open1.value).toBe(true)
    expect(getOverlayStackDepth()).toBe(1)
    expect(overlay1.isTopMost.value).toBe(true)
    // Scroll remains locked while base modal is still open
    expect(dom.fakeBody.style.overflow).toBe('hidden')

    // Second Escape closes overlay1
    const ev2 = dom.dispatchKeydown('Escape')
    expect(ev2.preventDefault).toHaveBeenCalledTimes(1)
    expect(onClose1).toHaveBeenCalledTimes(1)
    await nextTick()

    expect(open1.value).toBe(false)
    expect(getOverlayStackDepth()).toBe(0)
    expect(dom.listeners.get('keydown')?.size ?? 0).toBe(0)
    expect(dom.fakeBody.style.overflow).toBe('')

    scope.stop()
  })

  it('respects closeOnEsc=false on top overlay without leaking Escape to lower overlays', async () => {
    const open1 = ref(true)
    const open2 = ref(true)
    const onClose1 = vi.fn()
    const onClose2 = vi.fn()

    const scope = effectScope()
    scope.run(() => {
      useOverlayStack({ open: () => open1.value, onClose: onClose1, closeOnEsc: true })
      useOverlayStack({ open: () => open2.value, onClose: onClose2, closeOnEsc: false })
    })

    await nextTick()
    const ev = dom.dispatchKeydown('Escape')
    expect(ev.preventDefault).not.toHaveBeenCalled()
    expect(onClose2).not.toHaveBeenCalled()
    expect(onClose1).not.toHaveBeenCalled()

    scope.stop()
    expect(getOverlayStackDepth()).toBe(0)
  })

  it('traps Tab/Shift+Tab inside the top-most container and restores focus on close', async () => {
    const triggerBtn = dom.createEl('trigger')
    dom.fakeDocument.activeElement = triggerBtn

    const firstInput = dom.createEl('first-input')
    const lastBtn = dom.createEl('last-btn')
    const container = dom.createEl('panel', [firstInput, lastBtn])

    const open = ref(false)
    const containerRef = ref<HTMLElement | null>(container as unknown as HTMLElement)

    const scope = effectScope()
    scope.run(() => {
      useOverlayStack({
        open: () => open.value,
        onClose: () => {
          open.value = false
        },
        containerRef,
      })
    })

    open.value = true
    await nextTick()
    await nextTick()
    // Focuses first focusable element inside overlay on open
    expect(firstInput.focus).toHaveBeenCalledTimes(1)
    expect(dom.fakeDocument.activeElement).toBe(firstInput)

    // Shift+Tab on first element wraps to last element
    const shiftTab = dom.dispatchKeydown('Tab', true)
    expect(shiftTab.preventDefault).toHaveBeenCalledTimes(1)
    expect(dom.fakeDocument.activeElement).toBe(lastBtn)

    // Tab on last element wraps to first element
    const forwardTab = dom.dispatchKeydown('Tab', false)
    expect(forwardTab.preventDefault).toHaveBeenCalledTimes(1)
    expect(dom.fakeDocument.activeElement).toBe(firstInput)

    // Closing overlay restores previous focus back to triggerBtn
    open.value = false
    await nextTick()
    expect(triggerBtn.focus).toHaveBeenCalledTimes(1)
    expect(dom.fakeDocument.activeElement).toBe(triggerBtn)

    scope.stop()
  })
})
