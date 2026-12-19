import { onScopeDispose, ref } from 'vue'

export interface Point2D {
  x: number
  y: number
}

export interface RectLike {
  left: number
  right: number
  top: number
  bottom: number
}

interface PointerSample extends Point2D {
  t: number
}

/**
 * 判断点 p 是否落在（含容差扩展的）矩形内。
 */
export function isPointInRect(p: Point2D, rect: RectLike, padding = 0): boolean {
  return (
    p.x >= rect.left - padding &&
    p.x <= rect.right + padding &&
    p.y >= rect.top - padding &&
    p.y <= rect.bottom + padding
  )
}

/**
 * 计算点到矩形边界的欧氏距离（点在矩形内时为 0）。
 */
export function distanceToRect(p: Point2D, rect: RectLike): number {
  const dx = p.x < rect.left ? rect.left - p.x : p.x > rect.right ? p.x - rect.right : 0
  const dy = p.y < rect.top ? rect.top - p.y : p.y > rect.bottom ? p.y - rect.bottom : 0
  return Math.hypot(dx, dy)
}

/**
 * 计算从起点 origin 望向目标矩形 rect（含 padding 容差）时，张角最大的两个切线顶点。
 * 支持目标位于起点的任意方向（上、下、左、右及四角对角象限）。
 */
export function getTargetAimCorners(
  origin: Point2D,
  rect: RectLike,
  padding = 12,
): [Point2D, Point2D] {
  const corners: Point2D[] = [
    { x: rect.left - padding, y: rect.top - padding },
    { x: rect.right + padding, y: rect.top - padding },
    { x: rect.right + padding, y: rect.bottom + padding },
    { x: rect.left - padding, y: rect.bottom + padding },
  ]

  let bestA = corners[0]!
  let bestB = corners[2]!
  let maxSpan = -1

  for (let i = 0; i < corners.length; i++) {
    const a = corners[i]!
    const angA = Math.atan2(a.y - origin.y, a.x - origin.x)
    for (let j = i + 1; j < corners.length; j++) {
      const b = corners[j]!
      const angB = Math.atan2(b.y - origin.y, b.x - origin.x)
      let diff = Math.abs(angA - angB)
      if (diff > Math.PI) diff = 2 * Math.PI - diff
      if (diff > maxSpan) {
        maxSpan = diff
        bestA = a
        bestB = b
      }
    }
  }

  return [bestA, bestB]
}

function cross(o: Point2D, a: Point2D, b: Point2D): number {
  return (a.x - o.x) * (b.y - o.y) - (a.y - o.y) * (b.x - o.x)
}

/**
 * 判断点 p 是否位于三角形 (a, b, c) 内（含边界，兼容顺/逆时针顶点顺序）。
 */
export function isPointInTriangle(p: Point2D, a: Point2D, b: Point2D, c: Point2D): boolean {
  const d1 = cross(p, a, b)
  const d2 = cross(p, b, c)
  const d3 = cross(p, c, a)
  const hasNeg = d1 < 0 || d2 < 0 || d3 < 0
  const hasPos = d1 > 0 || d2 > 0 || d3 > 0
  return !(hasNeg && hasPos)
}

/**
 * 悬停意图几何预判：根据最近一段指针起点 origin 到当前点 current 的轨迹，
 * 判断用户是否正朝着目标区域 targetRect 移动（安全三角形走廊）。
 */
export function isAimingAtTarget(
  origin: Point2D | null,
  current: Point2D,
  targetRect: RectLike,
  padding = 14,
): boolean {
  if (isPointInRect(current, targetRect, padding)) return true
  if (!origin) return false

  // 指针几乎静止说明用户已停留在当前触发点，不应再阻塞切换
  const moveDist = Math.hypot(current.x - origin.x, current.y - origin.y)
  if (moveDist < 3) return false

  // 正在远离目标区域，立即放行
  const distBefore = distanceToRect(origin, targetRect)
  const distNow = distanceToRect(current, targetRect)
  if (distNow > distBefore + 3) return false

  const [c1, c2] = getTargetAimCorners(origin, targetRect, padding)
  return isPointInTriangle(current, origin, c1, c2)
}

export interface HoverAimOptions<T, M = undefined> {
  /** 返回需要保护的目标区域（如浮层、右侧详情面板）的 Rect；未打开时返回 null */
  getTargetRect: () => RectLike | null
  /** 首次触发前的悬停停留延时（防路过误触），默认 90ms */
  enterDelayMs?: number
  /** 在安全三角形内路过其他选项时的保护等待延时，默认 260ms */
  aimDelayMs?: number
  /** 目标已打开但指针未朝目标移动时的轻量切换防抖，默认 45ms */
  switchDelayMs?: number
  /** 离开触发器与目标后的宽限延时，默认 180ms */
  leaveDelayMs?: number
  /** 目标区域外扩容差像素，默认 14px */
  padding?: number
  /** 用于计算指针趋势的轨迹时间窗口（毫秒），默认 180ms */
  maxHistoryMs?: number
  /** 确认为有效意图后的激活回调 */
  onActivate: (key: T, meta: M) => void
  /** 离开宽限期结束后（未进入目标或新触发器）回调 */
  onLeave?: () => void
  /** 可选：检查离开时是否仍悬停在目标/触发器内，返回 true 则取消关闭 */
  shouldStayOpen?: () => boolean
}

/**
 * 通用悬停意图与安全三角形预判能力框架（Hover Intent + Safe-Triangle Aim）。
 *
 * 解决两类高频误触场景：
 * 1. 从触发项斜向移动到浮层/右侧详情面板时，路过相邻触发项导致意外切换；
 * 2. 鼠标快速划过一排可悬停元素去点击页面其他位置时，浮层/面板不停闪烁跳动。
 */
export function useHoverAim<T, M = undefined>(options: HoverAimOptions<T, M>) {
  const enterDelayMs = options.enterDelayMs ?? 90
  const aimDelayMs = options.aimDelayMs ?? 260
  const switchDelayMs = options.switchDelayMs ?? 45
  const leaveDelayMs = options.leaveDelayMs ?? 180
  const padding = options.padding ?? 14
  const maxHistoryMs = options.maxHistoryMs ?? 180

  const isAiming = ref(false)
  const history: PointerSample[] = []
  let pendingTimer: ReturnType<typeof setTimeout> | null = null
  let leaveTimer: ReturnType<typeof setTimeout> | null = null
  let pendingCandidate: { key: T; meta: M } | null = null
  let trackingGlobal = false

  function recordPoint(x: number, y: number, now = Date.now()) {
    history.push({ x, y, t: now })
    const cutoff = now - maxHistoryMs
    while (history.length > 6 || (history.length > 2 && history[0]!.t < cutoff)) {
      history.shift()
    }
  }

  function getOriginSample(now = Date.now()): Point2D | null {
    const cutoff = now - maxHistoryMs
    for (const s of history) {
      if (s.t >= cutoff) return s
    }
    return history[0] ?? null
  }

  function clearPending() {
    if (pendingTimer !== null) {
      clearTimeout(pendingTimer)
      pendingTimer = null
    }
    pendingCandidate = null
    isAiming.value = false
  }

  function clearLeave() {
    if (leaveTimer !== null) {
      clearTimeout(leaveTimer)
      leaveTimer = null
    }
  }

  function evaluatePending(currentPoint: Point2D) {
    if (!pendingCandidate) return
    const targetRect = options.getTargetRect()
    if (!targetRect) {
      const { key, meta } = pendingCandidate
      clearPending()
      options.onActivate(key, meta)
      return
    }
    const origin = getOriginSample()
    if (isAimingAtTarget(origin, currentPoint, targetRect, padding)) {
      // 仍在朝目标移动：延长保护窗口，等待用户到达目标或停下来
      isAiming.value = true
      if (pendingTimer !== null) clearTimeout(pendingTimer)
      pendingTimer = setTimeout(() => {
        if (!pendingCandidate) return
        const { key, meta } = pendingCandidate
        clearPending()
        options.onActivate(key, meta)
      }, aimDelayMs)
    } else {
      // 轨迹已偏离目标：快速切换到新悬停项
      isAiming.value = false
      if (pendingTimer !== null) clearTimeout(pendingTimer)
      pendingTimer = setTimeout(() => {
        if (!pendingCandidate) return
        const { key, meta } = pendingCandidate
        clearPending()
        options.onActivate(key, meta)
      }, switchDelayMs)
    }
  }

  function onGlobalPointerMove(e: PointerEvent) {
    if (e.pointerType === 'touch') return
    const pt = { x: e.clientX, y: e.clientY }
    recordPoint(pt.x, pt.y)

    const targetRect = options.getTargetRect()
    if (targetRect && isPointInRect(pt, targetRect, 4)) {
      // 已安全进入目标区域，撤销路过触发项的待切换请求
      clearPending()
      clearLeave()
      return
    }

    if (pendingCandidate && isAiming.value) {
      evaluatePending(pt)
    }
  }

  function ensureGlobalTracking() {
    if (trackingGlobal || typeof window === 'undefined') return
    trackingGlobal = true
    window.addEventListener('pointermove', onGlobalPointerMove, { passive: true })
  }

  function stopGlobalTracking() {
    if (!trackingGlobal || typeof window === 'undefined') return
    trackingGlobal = false
    window.removeEventListener('pointermove', onGlobalPointerMove)
  }

  function onTriggerEnter(key: T, event: PointerEvent | MouseEvent, meta?: M) {
    if ('pointerType' in event && event.pointerType === 'touch') return
    ensureGlobalTracking()
    clearLeave()

    const pt = { x: event.clientX, y: event.clientY }
    const originBefore = getOriginSample()
    recordPoint(pt.x, pt.y)

    const targetRect = options.getTargetRect()
    clearPending()

    if (!targetRect) {
      // 目标未打开：用轻微停留延时过滤快速路过
      pendingCandidate = { key, meta: meta as M }
      if (enterDelayMs <= 0) {
        clearPending()
        options.onActivate(key, meta as M)
        return
      }
      pendingTimer = setTimeout(() => {
        if (!pendingCandidate) return
        const { key: k, meta: m } = pendingCandidate
        clearPending()
        options.onActivate(k, m)
      }, enterDelayMs)
      return
    }

    // 目标已打开：检查安全三角形，若正朝目标移动则进入保护模式
    pendingCandidate = { key, meta: meta as M }
    if (isAimingAtTarget(originBefore, pt, targetRect, padding)) {
      isAiming.value = true
      pendingTimer = setTimeout(() => {
        if (!pendingCandidate) return
        const { key: k, meta: m } = pendingCandidate
        clearPending()
        options.onActivate(k, m)
      }, aimDelayMs)
    } else {
      isAiming.value = false
      pendingTimer = setTimeout(() => {
        if (!pendingCandidate) return
        const { key: k, meta: m } = pendingCandidate
        clearPending()
        options.onActivate(k, m)
      }, switchDelayMs)
    }
  }

  function onTriggerLeave(event?: PointerEvent | MouseEvent) {
    if (event && 'pointerType' in event && event.pointerType === 'touch') return
    clearPending()
    if (!options.onLeave) return
    scheduleLeave()
  }

  function onTargetEnter() {
    clearPending()
    clearLeave()
  }

  function onTargetLeave() {
    if (!options.onLeave) return
    scheduleLeave()
  }

  function scheduleLeave() {
    clearLeave()
    leaveTimer = setTimeout(() => {
      leaveTimer = null
      if (options.shouldStayOpen?.()) return
      options.onLeave?.()
    }, leaveDelayMs)
  }

  function activateImmediate(key: T, meta?: M) {
    ensureGlobalTracking()
    clearPending()
    clearLeave()
    options.onActivate(key, meta as M)
  }

  function cancel() {
    clearPending()
    clearLeave()
  }

  onScopeDispose(() => {
    cancel()
    stopGlobalTracking()
  })

  return {
    isAiming,
    onTriggerEnter,
    onTriggerLeave,
    onTargetEnter,
    onTargetLeave,
    activateImmediate,
    cancel,
  }
}

export interface HoverDwellOptions<T> {
  /** 从无悬停态进入时的防误触延时，默认 60ms */
  enterDelayMs?: number
  /** 已处于悬停态时切换到相邻项的延时，默认 16ms */
  switchDelayMs?: number
  /** 离开时的宽限延时（防止滑过元素间隙闪烁），默认 90ms */
  leaveDelayMs?: number
  /** 状态变化回调 */
  onChange: (key: T | null) => void
}

/**
 * 轻量悬停驻留与防闪烁控制（用于图表柱子/扇区/雷达图图例与跟随气泡）。
 */
export function useHoverDwell<T>(options: HoverDwellOptions<T>) {
  const enterDelayMs = options.enterDelayMs ?? 60
  const switchDelayMs = options.switchDelayMs ?? 16
  const leaveDelayMs = options.leaveDelayMs ?? 90

  let active: T | null = null
  let enterTimer: ReturnType<typeof setTimeout> | null = null
  let leaveTimer: ReturnType<typeof setTimeout> | null = null

  function clearTimers() {
    if (enterTimer !== null) {
      clearTimeout(enterTimer)
      enterTimer = null
    }
    if (leaveTimer !== null) {
      clearTimeout(leaveTimer)
      leaveTimer = null
    }
  }

  function commit(next: T | null) {
    if (active === next) return
    active = next
    options.onChange(next)
  }

  function enter(key: T) {
    if (leaveTimer !== null) {
      clearTimeout(leaveTimer)
      leaveTimer = null
    }
    if (active === key) {
      if (enterTimer !== null) {
        clearTimeout(enterTimer)
        enterTimer = null
      }
      return
    }
    if (enterTimer !== null) clearTimeout(enterTimer)
    const delay = active === null ? enterDelayMs : switchDelayMs
    if (delay <= 0) {
      commit(key)
      return
    }
    enterTimer = setTimeout(() => {
      enterTimer = null
      commit(key)
    }, delay)
  }

  function leave() {
    if (enterTimer !== null) {
      clearTimeout(enterTimer)
      enterTimer = null
    }
    if (leaveTimer !== null) clearTimeout(leaveTimer)
    if (leaveDelayMs <= 0) {
      commit(null)
      return
    }
    leaveTimer = setTimeout(() => {
      leaveTimer = null
      commit(null)
    }, leaveDelayMs)
  }

  function setImmediate(key: T | null) {
    clearTimers()
    commit(key)
  }

  function cancel() {
    clearTimers()
  }

  onScopeDispose(clearTimers)

  return {
    enter,
    leave,
    setImmediate,
    cancel,
  }
}
