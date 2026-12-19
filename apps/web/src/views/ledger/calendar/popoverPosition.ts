import { clamp } from '../panoramaUtils'

export interface RectBox {
  left: number
  right: number
  top: number
  bottom: number
  width: number
  height: number
}

export interface PopoverPlacementInput {
  anchor: RectBox
  popWidth: number
  popHeight: number
  viewportWidth: number
  viewportHeight: number
  stageTop?: number
  margin?: number
  gap?: number
}

export interface PopoverPlacementResult {
  left: number
  top: number
}

/**
 * 纯函数：计算年份悬停双栏预览浮层的屏幕坐标。
 * 优先放在锚点右侧或左侧，放不下时回退到上方/下方；若锚点已滚出视口则返回 null。
 */
export function computePopoverPosition(input: PopoverPlacementInput): PopoverPlacementResult | null {
  const {
    anchor: r,
    popWidth: w,
    popHeight: h,
    viewportWidth: vw,
    viewportHeight: vh,
    stageTop = 0,
    margin = 12,
    gap = 14,
  } = input

  if (r.bottom < 0 || r.top > vh) {
    return null
  }

  let left = 0
  let sidePlaced = false

  if (r.right + gap + w <= vw - margin) {
    left = r.right + gap
    sidePlaced = true
  } else if (r.left - gap - w >= margin) {
    left = r.left - gap - w
    sidePlaced = true
  } else {
    const roomRight = vw - margin - (r.right + gap)
    const roomLeft = r.left - gap - margin
    if (roomRight >= w && roomRight >= roomLeft) {
      left = r.right + gap
      sidePlaced = true
    } else if (roomLeft >= w) {
      left = r.left - gap - w
      sidePlaced = true
    } else {
      left = clamp(r.left + r.width / 2 - w / 2, margin, Math.max(margin, vw - w - margin))
    }
  }

  let top = margin
  if (sidePlaced) {
    const minStageTop = stageTop + 6
    top = clamp(Math.max(r.bottom - h, minStageTop), margin, Math.max(margin, vh - h - margin))
  } else if (r.top - gap - h >= margin) {
    top = r.top - gap - h
  } else if (r.bottom + gap + h <= vh - margin) {
    top = r.bottom + gap
  } else {
    top = clamp(r.bottom - h, margin, Math.max(margin, vh - h - margin))
  }

  return {
    left: Math.round(left),
    top: Math.round(top),
  }
}

export interface TooltipPlacementInput {
  x: number
  y: number
  tipWidth: number
  tipHeight: number
  viewportWidth: number
  margin?: number
}

export interface TooltipPlacementResult {
  left: number
  top: number
  below: boolean
}

/**
 * 纯函数：计算全局跟随指针提示气泡的坐标与上下翻转方向。
 */
export function computeTooltipPosition(input: TooltipPlacementInput): TooltipPlacementResult {
  const { x, y, tipWidth: w, tipHeight: h, viewportWidth: vw, margin = 8 } = input
  const minLeft = w / 2 + margin
  const maxLeft = Math.max(minLeft, vw - w / 2 - margin)
  const left = clamp(x, minLeft, maxLeft)
  const above = y - 12 - h >= margin
  const top = above ? y - 12 : y + 18
  return { left, top, below: !above }
}
