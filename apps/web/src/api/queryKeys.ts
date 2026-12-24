/**
 * 全站 TanStack Query Key 统一注册表。
 *
 * 约定：
 * - 跨模块联动依赖（例如账本写入影响总控台、买车可负担、房产基线、车房联动）通过此处前缀一次性失效，
 *   避免各视图硬编码字符串导致漏刷新或命名漂移。
 */

export const QUERY_KEYS = {
  meta: ['meta'] as const,
  overview: ['overview'] as const,
  checks: ['checks'] as const,
  tasks: (matter?: string) => (matter ? (['tasks', matter] as const) : (['tasks'] as const)),
  matterContent: (matter: string) => ['matter-content', matter] as const,

  car: {
    carsPrefix: ['car-cars'] as const,
    prefs: ['car-prefs'] as const,
    rules: ['car-rules'] as const,
    radarPrefix: ['car-radar'] as const,
    financeCustomPrefix: ['car-finance-custom'] as const,
    garage: ['car-garage'] as const,
    garageExpensesPrefix: ['car-garage-expenses'] as const,
    garageExpenses: (params?: { range?: string; year?: number | null; category?: string | null }) =>
      ['car-garage-expenses', params?.range ?? 'all', params?.year ?? null, params?.category ?? null] as const,
  },

  house: {
    scenariosPrefix: ['house-scenarios'] as const,
    calcPrefix: ['house-calc'] as const,
    carHousePlanPrefix: ['car-house-plan'] as const,
    renovation: ['house-renovation'] as const,
  },

  ledger: {
    all: ['ledger'] as const,
    overview: ['ledger', 'overview'] as const,
    overviewWithTrips: (excludeTrips: boolean) => ['ledger', 'overview', excludeTrips] as const,
    panorama: (demo: boolean) => ['ledger', 'panorama', demo] as const,
    day: (dateStr: string | null, demo: boolean) => ['ledger', 'day', dateStr, demo] as const,
    month: (month: string, excludeTrips = false) => ['ledger', 'month', month, excludeTrips] as const,
    trips: (kind = 'trip') => ['ledger', 'trips', kind] as const,
    tripDetail: (tripId: number | null) => ['ledger', 'trip-detail', tripId] as const,
    tripCandidates: (tripId: number | null, q = '') => ['ledger', 'trip-candidates', tripId, q] as const,
    transactions: (query: unknown) => ['ledger', 'transactions', query] as const,
    txDetail: (txId: number | null) => ['ledger', 'tx-detail', txId] as const,
    aaCandidates: (txId: number | null, windowDays = 7, q = '') =>
      ['ledger', 'aa-candidates', txId, windowDays, q] as const,
    pending: ['ledger', 'pending'] as const,
    transfers: ['ledger', 'transfers'] as const,
    imports: ['ledger', 'imports'] as const,
    bills: ['ledger', 'bills'] as const,
    accounts: ['ledger', 'accounts'] as const,
    secrets: ['ledger', 'secrets'] as const,
    rules: ['ledger', 'rules'] as const,
    categories: ['ledger', 'categories'] as const,
  },

  agent: {
    all: ['agent'] as const,
    status: ['agent', 'status'] as const,
    sessions: ['agent', 'sessions'] as const,
    messages: (sessionId: string | null) => ['agent', 'messages', sessionId] as const,
    proposals: (status: string) => ['agent', 'proposals', status] as const,
    observability: ['agent', 'observability'] as const,
    proactive: (status = 'active') => ['agent', 'proactive', status] as const,
    vault: (domain?: string) => (domain ? (['agent', 'vault', domain] as const) : (['agent', 'vault'] as const)),
    evolution: ['agent', 'evolution'] as const,
  },
} as const
