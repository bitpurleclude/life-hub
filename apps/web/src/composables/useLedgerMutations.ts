import { useQueryClient } from '@tanstack/vue-query'
import { QUERY_KEYS } from '@/api/queryKeys'

/**
 * 收支账本统一的 TanStack Query Key 规范（保持向后兼容重导出）。
 */
export const LEDGER_QUERY_KEYS = QUERY_KEYS.ledger

/**
 * 账本写入后需联动失效的全站 Query 前缀：
 * - `['ledger']`：全部账本查询（总览、全景、日历、明细、待确认、划转、导入、规则、对账单）
 * - `['overview']`：总控台待确认角标与现金流摘要
 * - `['car-cars']` / `['car-radar']`：买车可负担与雷达测算（账本实测流水口径联动）
 * - `['house-scenarios']` / `['house-calc']` / `['car-house-plan']`：房产与车房联动实时基线
 */
export const LEDGER_DEPENDENT_QUERY_PREFIXES = [
  QUERY_KEYS.ledger.all,
  QUERY_KEYS.overview,
  QUERY_KEYS.car.carsPrefix,
  QUERY_KEYS.car.radarPrefix,
  QUERY_KEYS.house.scenariosPrefix,
  QUERY_KEYS.house.calcPrefix,
  QUERY_KEYS.house.carHousePlanPrefix,
] as const

export function useLedgerMutations() {
  const queryClient = useQueryClient()

  function invalidateLedger() {
    return Promise.all(
      LEDGER_DEPENDENT_QUERY_PREFIXES.map((queryKey) =>
        queryClient.invalidateQueries({ queryKey }),
      ),
    )
  }

  return {
    invalidateLedger,
  }
}
