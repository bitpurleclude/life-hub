import { describe, expect, it } from 'vitest'
import { computePopoverPosition, computeTooltipPosition } from './popoverPosition'

describe('computePopoverPosition', () => {
  it('returns null when anchor is outside viewport vertically', () => {
    expect(
      computePopoverPosition({
        anchor: { left: 100, right: 260, top: -200, bottom: -10, width: 160, height: 190 },
        popWidth: 520,
        popHeight: 340,
        viewportWidth: 1280,
        viewportHeight: 800,
      }),
    ).toBeNull()

    expect(
      computePopoverPosition({
        anchor: { left: 100, right: 260, top: 820, bottom: 1000, width: 160, height: 180 },
        popWidth: 520,
        popHeight: 340,
        viewportWidth: 1280,
        viewportHeight: 800,
      }),
    ).toBeNull()
  })

  it('places popover to the right of anchor when space allows', () => {
    const pos = computePopoverPosition({
      anchor: { left: 100, right: 280, top: 200, bottom: 386, width: 180, height: 186 },
      popWidth: 520,
      popHeight: 340,
      viewportWidth: 1280,
      viewportHeight: 800,
      stageTop: 150,
    })
    expect(pos).toEqual({ left: 294, top: 156 })
  })

  it('places popover to the left of anchor when right side overflows', () => {
    const pos = computePopoverPosition({
      anchor: { left: 900, right: 1100, top: 200, bottom: 386, width: 200, height: 186 },
      popWidth: 520,
      popHeight: 340,
      viewportWidth: 1280,
      viewportHeight: 800,
      stageTop: 150,
    })
    expect(pos).toEqual({ left: 366, top: 156 })
  })

  it('falls back above or below anchor on narrow viewports', () => {
    const posBelow = computePopoverPosition({
      anchor: { left: 200, right: 400, top: 100, bottom: 280, width: 200, height: 180 },
      popWidth: 520,
      popHeight: 340,
      viewportWidth: 680,
      viewportHeight: 800,
    })
    expect(posBelow).toEqual({ left: 40, top: 294 })

    const posAbove = computePopoverPosition({
      anchor: { left: 200, right: 400, top: 450, bottom: 630, width: 200, height: 180 },
      popWidth: 520,
      popHeight: 340,
      viewportWidth: 680,
      viewportHeight: 800,
    })
    expect(posAbove).toEqual({ left: 40, top: 96 })
  })
})

describe('computeTooltipPosition', () => {
  it('places tooltip above cursor when room exists and flips below near top edge', () => {
    const above = computeTooltipPosition({
      x: 500,
      y: 200,
      tipWidth: 160,
      tipHeight: 28,
      viewportWidth: 1280,
    })
    expect(above).toEqual({ left: 500, top: 188, below: false })

    const below = computeTooltipPosition({
      x: 500,
      y: 20,
      tipWidth: 160,
      tipHeight: 28,
      viewportWidth: 1280,
    })
    expect(below).toEqual({ left: 500, top: 38, below: true })
  })

  it('clamps tooltip horizontally within viewport margins', () => {
    const leftClamped = computeTooltipPosition({
      x: 10,
      y: 200,
      tipWidth: 160,
      tipHeight: 28,
      viewportWidth: 1280,
    })
    expect(leftClamped.left).toBe(88)

    const rightClamped = computeTooltipPosition({
      x: 1275,
      y: 200,
      tipWidth: 160,
      tipHeight: 28,
      viewportWidth: 1280,
    })
    expect(rightClamped.left).toBe(1192)
  })
})
