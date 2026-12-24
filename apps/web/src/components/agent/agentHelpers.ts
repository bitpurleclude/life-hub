import type { QueryClient } from '@tanstack/vue-query'
import { QUERY_KEYS } from '@/api/queryKeys'
import type { AgentSseEvent, AgentUiDomain } from '@/types'

/**
 * 增量解析 SSE 文本缓冲区，返回已完整解析的事件数组和尚未结束的剩余缓冲。
 */
export function parseSseBuffer(buffer: string): { events: AgentSseEvent[]; remainder: string } {
  const normalized = buffer.replace(/\r\n/g, '\n')
  const frames = normalized.split('\n\n')
  const remainder = frames.pop() ?? ''
  const events: AgentSseEvent[] = []

  for (const frame of frames) {
    const dataLines = frame
      .split('\n')
      .filter((line) => line.startsWith('data:'))
      .map((line) => line.slice(5).trim())
    if (!dataLines.length) continue
    const raw = dataLines.join('\n')
    try {
      const parsed = JSON.parse(raw) as AgentSseEvent
      if (parsed && typeof parsed.type === 'string') {
        events.push(parsed)
      }
    } catch {
      // 忽略损坏帧，避免打断主流程
    }
  }
  return { events, remainder }
}

/**
 * 将 Agent 下发的 ui_invalidate 领域列表映射为需失效的 TanStack Query Key 前缀。
 */
export function queryKeysForAgentDomains(domains: AgentUiDomain[]): ReadonlyArray<readonly unknown[]> {
  const keys: Array<readonly unknown[]> = []
  const seen = new Set<string>()
  const add = (k: readonly unknown[]) => {
    const sig = JSON.stringify(k)
    if (!seen.has(sig)) {
      seen.add(sig)
      keys.push(k)
    }
  }

  for (const d of domains) {
    add(QUERY_KEYS.overview)
    add(QUERY_KEYS.checks)
    if (d === 'ledger') {
      add(QUERY_KEYS.ledger.all)
      add(QUERY_KEYS.car.carsPrefix)
      add(QUERY_KEYS.car.radarPrefix)
      add(QUERY_KEYS.car.garageExpensesPrefix)
      add(QUERY_KEYS.house.scenariosPrefix)
      add(QUERY_KEYS.house.calcPrefix)
      add(QUERY_KEYS.house.carHousePlanPrefix)
    } else if (d === 'car') {
      add(QUERY_KEYS.car.carsPrefix)
      add(QUERY_KEYS.car.prefs)
      add(QUERY_KEYS.car.rules)
      add(QUERY_KEYS.car.radarPrefix)
      add(QUERY_KEYS.car.garage)
      add(QUERY_KEYS.car.garageExpensesPrefix)
      add(QUERY_KEYS.house.carHousePlanPrefix)
    } else if (d === 'house') {
      add(QUERY_KEYS.house.scenariosPrefix)
      add(QUERY_KEYS.house.calcPrefix)
      add(QUERY_KEYS.house.carHousePlanPrefix)
      add(QUERY_KEYS.house.renovation)
    } else if (d === 'tasks') {
      add(QUERY_KEYS.tasks())
    }
  }
  return keys
}

export async function invalidateAgentDomains(qc: QueryClient, domains: AgentUiDomain[]): Promise<void> {
  const keys = queryKeysForAgentDomains(domains)
  await Promise.all(keys.map((queryKey) => qc.invalidateQueries({ queryKey })))
}
