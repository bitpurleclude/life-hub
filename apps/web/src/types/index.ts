import type { components } from '@/api/schema'

/**
 * 所有接口类型均直接来自 `openapi-typescript` 从 `contracts/openapi.json` 生成的 `src/api/schema.d.ts`，
 * 不再手写重复的契约模型。
 */
export type Schemas = components['schemas']

export type AuthStatusOut = Schemas['AuthStatusOut']
export type AuthLoginIn = Schemas['AuthLoginIn']
export type AuthLogoutOut = Schemas['AuthLogoutOut']

export type MetaOut = Schemas['MetaOut']
export type OverviewOut = Schemas['OverviewOut']
export type MatterCardOut = Schemas['MatterCardOut']
export type FreshnessOut = Schemas['FreshnessOut']
export type CashflowPointOut = Schemas['CashflowPointOut']
export type ChecksOut = Schemas['ChecksOut']
export type TaskListOut = Schemas['TaskListOut']
export type TaskOut = Schemas['TaskOut']
export type TaskPatch = Schemas['TaskPatch']
export type MatterContentOut = Schemas['MatterContentOut']

export type CarsOut = Schemas['CarsOut']
export type CarOut = Schemas['CarOut']
export type CarBrandOut = Schemas['CarBrandOut']
export type FinancePolicyOut = Schemas['FinancePolicyOut']
export type WarrantyOut = Schemas['WarrantyOut']
export type CarSpecsOut = Schemas['CarSpecsOut']
export type CarTagOut = Schemas['CarTagOut']
export type TagRulesOut = Schemas['TagRulesOut']
export type CarAffordabilityOut = Schemas['CarAffordabilityOut']
export type CarAffordabilityCheckOut = Schemas['CarAffordabilityCheckOut']
export type CarFinanceOut = Schemas['CarFinanceOut']
export type CarFinanceOptionOut = Schemas['CarFinanceOptionOut']
export type CarPrefsOut = Schemas['CarPrefsOut']
export type CarPrefsUpdate = Schemas['CarPrefsUpdate']
export type CarRulesOut = Schemas['CarRulesOut']
export type CarRadarOut = Schemas['CarRadarOut']
export type CarRadarItemOut = Schemas['CarRadarItemOut']
export type CarRadarRunOut = Schemas['CarRadarRunOut']
export type CarRadarConfigOut = Schemas['CarRadarConfigOut']
export type CarRadarConfigUpdate = Schemas['CarRadarConfigUpdate']
export type CarRadarRunRequest = Schemas['CarRadarRunRequest']
export type CarRadarRunTriggerOut = Schemas['CarRadarRunTriggerOut']
export type CarRadarItemPatch = Schemas['CarRadarItemPatch']
export type AxisOut = Schemas['AxisOut']
export type StatusDefOut = Schemas['StatusDefOut']

export type HouseScenariosOut = Schemas['HouseScenariosOut']
export type HouseScenarioOut = Schemas['HouseScenarioOut']
export type HouseScenarioUpsertIn = Schemas['HouseScenarioUpsertIn']
export type HouseResultOut = Schemas['HouseResultOut']
export type HouseBaselineOut = Schemas['HouseBaselineOut']
export type HousePolicyMetaOut = Schemas['HousePolicyMetaOut']
export type CostItemOut = Schemas['CostItemOut']
export type CostItemIn = Schemas['CostItemIn']
export type LoanOut = Schemas['LoanOut']
export type TimelinePointOut = Schemas['TimelinePointOut']
export type CarHousePlanOut = Schemas['CarHousePlanOut']

export type LedgerOverviewOut = Schemas['LedgerOverviewOut']
export type CalendarOut = Schemas['CalendarOut']
export type PanoramaOut = Schemas['PanoramaOut']
export type PanoramaYearOut = Schemas['PanoramaYearOut']
export type PanoramaMonthOut = Schemas['PanoramaMonthOut']
export type PanoramaDayOut = Schemas['PanoramaDayOut']
export type DayOut = Schemas['DayOut']
export type MonthOut = Schemas['MonthOut']
export type TransactionListOut = Schemas['TransactionListOut']
export type TransactionOut = Schemas['TransactionOut']
export type TransactionPatch = Schemas['TransactionPatch']
export type LinkOut = Schemas['LinkOut']
export type PendingOut = Schemas['PendingOut']
export type TransfersOut = Schemas['TransfersOut']
export type ImportsOut = Schemas['ImportsOut']
export type ImportRunOut = Schemas['ImportRunOut']
export type StoredFilesOut = Schemas['StoredFilesOut']
export type ReconOut = Schemas['ReconOut']
export type ReportFileOut = Schemas['ReportFileOut']
export type RuleListOut = Schemas['RuleListOut']
export type RuleOut = Schemas['RuleOut']
export type RuleCreate = Schemas['RuleCreate']
export type CategoryListOut = Schemas['CategoryListOut']
export type CategoryOut = Schemas['CategoryOut']
export type BillStatementOut = Schemas['BillStatementOut']
export type MailSyncStateOut = Schemas['MailSyncStateOut']
export type MailSyncRunOut = Schemas['MailSyncRunOut']
export type StatementsOut = Schemas['StatementsOut']
export type StatementSyncResultOut = Schemas['StatementSyncResultOut']
export type StatementActionOut = Schemas['StatementActionOut']

export type WorkspaceChecklistItemSchema = Schemas['WorkspaceChecklistItemSchema']
export type WorkspacePitfallOut = Schemas['WorkspacePitfallOut']
export type WorkspaceStageOut = Schemas['WorkspaceStageOut']

export type RenovationProfileIn = Schemas['RenovationProfileIn']
export type RenovationProfileOut = Schemas['RenovationProfileOut']
export type RenovationWishlistOut = Schemas['RenovationWishlistOut']
export type RenovationNoteOut = Schemas['RenovationNoteOut']
export type RenovationGroupBudgetOut = Schemas['RenovationGroupBudgetOut']
export type RenovationHouseRefOut = Schemas['RenovationHouseRefOut']
export type RenovationHouseScenarioOptionOut = Schemas['RenovationHouseScenarioOptionOut']
export type RenovationSummaryOut = Schemas['RenovationSummaryOut']
export type RenovationWorkspaceOut = Schemas['RenovationWorkspaceOut']
export type RenovationEntryUpsertIn = Schemas['RenovationEntryUpsertIn']

export type CarGarageProfileIn = Schemas['CarGarageProfileIn']
export type CarGarageProfileOut = Schemas['CarGarageProfileOut']
export type GarageAccessoryOut = Schemas['GarageAccessoryOut']
export type GarageScheduleOut = Schemas['GarageScheduleOut']
export type GarageCostBreakdownOut = Schemas['GarageCostBreakdownOut']
export type CarGarageSummaryOut = Schemas['CarGarageSummaryOut']
export type CarGarageWorkspaceOut = Schemas['CarGarageWorkspaceOut']
export type CarGarageEntryUpsertIn = Schemas['CarGarageEntryUpsertIn']

export type AgentStatusOut = Schemas['AgentStatusOut']
export type AgentSessionCreateIn = Schemas['AgentSessionCreateIn']
export type AgentSessionOut = Schemas['AgentSessionOut']
export type AgentSessionListOut = Schemas['AgentSessionListOut']
export type AgentMessageOut = Schemas['AgentMessageOut']
export type AgentMessageListOut = Schemas['AgentMessageListOut']
export type AgentMessageCreateIn = Schemas['AgentMessageCreateIn']
export type AgentProposalOut = Schemas['AgentProposalOut']
export type AgentProposalListOut = Schemas['AgentProposalListOut']
export type AgentProposalDecideIn = Schemas['AgentProposalDecideIn']
export type CacheLayerMetricOut = Schemas['CacheLayerMetricOut']
export type EpochStateOut = Schemas['EpochStateOut']
export type AuditEntryOut = Schemas['AuditEntryOut']
export type AgentObservabilityOut = Schemas['AgentObservabilityOut']
export type CachePurgeOut = Schemas['CachePurgeOut']
export type ProactiveConfigOut = Schemas['ProactiveConfigOut']
export type ProactiveConfigUpdateIn = Schemas['ProactiveConfigUpdateIn']
export type ProactiveAlertOut = Schemas['ProactiveAlertOut']
export type ProactiveAlertPatchIn = Schemas['ProactiveAlertPatchIn']
export type ProactiveRunOut = Schemas['ProactiveRunOut']
export type ProactiveRunRequestIn = Schemas['ProactiveRunRequestIn']
export type ProactiveOverviewOut = Schemas['ProactiveOverviewOut']

export type AgentUiDomain = 'ledger' | 'car' | 'house' | 'tasks'

export type AgentSseEvent =
  | { type: 'tool_start'; callId: string; toolName: string; tier: 'T0' | 'T1' | 'T2' }
  | { type: 'tool_end'; callId: string; toolName: string; cacheOutcome: string; spilled: boolean; latencyMs: number }
  | { type: 'text_delta'; delta: string }
  | { type: 'proposal_created'; proposalId: string; title: string; targetPath: string }
  | { type: 'ui_invalidate'; domains: AgentUiDomain[] }
  | {
      type: 'trace_summary'
      epochs: Record<string, string | number>
      prefixHash: string
      tokenUsage: { input: number; cachedInput: number; output: number; estCostCny: number }
      tools?: Array<{ tool: string; tier: string; cacheOutcome: string; spilled: boolean; latencyMs: number }>
    }
  | { type: 'error'; code: string; message: string }
  | { type: 'done'; messageId: string }
