import { effectScope } from 'vue'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  getTargetAimCorners,
  isAimingAtTarget,
  isPointInTriangle,
  useHoverAim,
  useHoverDwell,
} from './useHoverIntent'

describe('useHoverIntent geometry', () => {
  const rightPanel = { left: 300, right: 600, top: 100, bottom: 400 }
  const bottomPopover = { left: 100, right: 620, top: 260, bottom: 600 }

  it('detects point inside triangle regardless of winding order', () => {
    const a = { x: 0, y: 0 }
    const b = { x: 100, y: 0 }
    const c = { x: 0, y: 100 }
    expect(isPointInTriangle({ x: 20, y: 20 }, a, b, c)).toBe(true)
    expect(isPointInTriangle({ x: 20, y: 20 }, a, c, b)).toBe(true)
    expect(isPointInTriangle({ x: 80, y: 80 }, a, b, c)).toBe(false)
  })

  it('computes widest aim corners for both right and bottom target panels', () => {
    const [c1, c2] = getTargetAimCorners({ x: 100, y: 250 }, rightPanel, 0)
    const ys = [c1.y, c2.y].sort((a, b) => a - b)
    expect(ys).toEqual([100, 400])
    expect(c1.x).toBe(300)
    expect(c2.x).toBe(300)

    const [b1, b2] = getTargetAimCorners({ x: 360, y: 180 }, bottomPopover, 0)
    const xs = [b1.x, b2.x].sort((a, b) => a - b)
    expect(xs).toEqual([100, 620])
    expect(b1.y).toBe(260)
    expect(b2.y).toBe(260)
  })

  it('recognizes diagonal movement toward right panel as aiming', () => {
    const origin = { x: 120, y: 200 }
    // Moving diagonally down-right across neighbor tile toward right panel
    expect(isAimingAtTarget(origin, { x: 200, y: 260 }, rightPanel)).toBe(true)
    // Moving straight left away from right panel
    expect(isAimingAtTarget(origin, { x: 60, y: 200 }, rightPanel)).toBe(false)
    // Moving straight down outside the triangle
    expect(isAimingAtTarget(origin, { x: 120, y: 380 }, rightPanel)).toBe(false)
  })

  it('recognizes diagonal movement toward bottom popover as aiming', () => {
    const origin = { x: 240, y: 160 }
    // Moving diagonally down-right across neighboring year block toward bottom popover
    expect(isAimingAtTarget(origin, { x: 320, y: 210 }, bottomPopover)).toBe(true)
    // Moving upward away from popover
    expect(isAimingAtTarget(origin, { x: 240, y: 100 }, bottomPopover)).toBe(false)
  })

  it('does not block when pointer has stopped moving', () => {
    const origin = { x: 120, y: 200 }
    expect(isAimingAtTarget(origin, { x: 121, y: 200 }, rightPanel)).toBe(false)
  })
})

describe('useHoverAim composable', () => {
  beforeEach(() => {
    vi.useFakeTimers()
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  it('delays initial enter and protects diagonal aim path to target rect', () => {
    const activated: number[] = []
    let targetRect: { left: number; right: number; top: number; bottom: number } | null = null

    const scope = effectScope()
    const aim = scope.run(() =>
      useHoverAim<number>({
        getTargetRect: () => targetRect,
        enterDelayMs: 80,
        aimDelayMs: 250,
        switchDelayMs: 40,
        onActivate: (k) => activated.push(k),
      }),
    )!

    // 1. Initial trigger enter (popover not open yet): requires dwell
    aim.onTriggerEnter(1, { clientX: 120, clientY: 200 } as MouseEvent)
    vi.advanceTimersByTime(50)
    expect(activated).toEqual([])
    vi.advanceTimersByTime(35)
    expect(activated).toEqual([1])

    // 2. Popover opens on the right
    targetRect = { left: 300, right: 600, top: 100, bottom: 400 }

    // 3. Pointer moves diagonally toward right panel, brushing across trigger 2
    aim.onTriggerEnter(2, { clientX: 200, clientY: 250 } as MouseEvent)
    expect(aim.isAiming.value).toBe(true)

    // Still protected after switchDelayMs (40ms) and even 150ms
    vi.advanceTimersByTime(150)
    expect(activated).toEqual([1])

    // Pointer reaches target panel -> cancels pending switch completely
    aim.onTargetEnter()
    vi.advanceTimersByTime(300)
    expect(activated).toEqual([1])
    expect(aim.isAiming.value).toBe(false)

    // 4. If pointer stays stationary on trigger 3, yields after aimDelayMs
    aim.onTriggerEnter(3, { clientX: 220, clientY: 260 } as MouseEvent)
    vi.advanceTimersByTime(260)
    expect(activated).toEqual([1, 3])

    scope.stop()
  })
})

describe('useHoverDwell composable', () => {
  beforeEach(() => {
    vi.useFakeTimers()
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  it('suppresses quick brush-by and bridges tiny leave gaps', () => {
    const log: Array<string | null> = []
    const scope = effectScope()
    const dwell = scope.run(() =>
      useHoverDwell<string>({
        enterDelayMs: 60,
        switchDelayMs: 15,
        leaveDelayMs: 90,
        onChange: (v) => log.push(v),
      }),
    )!

    // Quick pass-through (< 60ms) does not fire
    dwell.enter('a')
    vi.advanceTimersByTime(30)
    dwell.leave()
    vi.advanceTimersByTime(100)
    expect(log).toEqual([])

    // Proper hover fires after 60ms
    dwell.enter('a')
    vi.advanceTimersByTime(65)
    expect(log).toEqual(['a'])

    // Brief gap (< 90ms) moving to neighbor 'b' does not drop to null
    dwell.leave()
    vi.advanceTimersByTime(40)
    dwell.enter('b')
    vi.advanceTimersByTime(20)
    expect(log).toEqual(['a', 'b'])

    // Full leave clears after 90ms
    dwell.leave()
    vi.advanceTimersByTime(95)
    expect(log).toEqual(['a', 'b', null])

    scope.stop()
  })
})
