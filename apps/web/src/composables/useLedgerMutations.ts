import { useQueryClient } from '@tanstack/vue-query'
import { QUERY_KEYS } from '@/api/queryKeys'
import { invalidateAgentDomains, queryKeysForAgentDomains } from '@/components/agent/agentHelpers'

/**
 * 收支账本统一的 TanStack Query Key 规范（保持向后兼容重导出）。
 */
export const LEDGER_QUERY_KEYS = QUERY_KEYS.ledger

/**
 * 账本写入后需联动失效的全站 Query 前缀（以 `queryKeysForAgentDomains(['ledger'])` 为唯一真相源）：
 * - `['ledger']`：全部账本查询（总览、全景、日历、明细、待确认、划转、导入、规则、对账单）
 * - `['overview']` / `['checks']`：总控台待确认角标、现金流摘要与自检结果
 * - `['car-cars']` / `['car-radar']`：买车可负担与雷达测算（账本实测流水口径联动）
 * - `['house-scenarios']` / `['house-calc']` / `['car-house-plan']`：房产与车房联动实时基线
 */
export const LEDGER_DEPENDENT_QUERY_PREFIXES = queryKeysForAgentDomains(['ledger'])

export function useLedgerMutations() {
  const queryClient = useQueryClient()

  function invalidateLedger() {
    return invalidateAgentDomains(queryClient, ['ledger'])
  }

  return {
    invalidateLedger,
  }
}
