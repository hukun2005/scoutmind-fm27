/** V4.4.0–V4.4.4 市场学习、覆盖与预算引援 endpoints。 */

import { apiGet, apiPost } from './client'

export interface MarketWindow {
  id: number
  season_id: string
  window_type: string
  start_date: string | null
  end_date: string | null
  source: string
  coverage_status: string
  scan_status: string
  last_scanned_at: string | null
  discovered: number
}

export interface MarketCoverage {
  windows: MarketWindow[]
  scopes: number
  status_counts: Record<string, number>
  global_status: string
  note: string
}

export interface WindowBatch {
  batch_id: string
  window_name: string
  season_id: string
  window_type: string
  start_date: string | null
  end_date: string | null
  status: string
  source: string
  sources?: string[]
  phase?: 'HISTORICAL' | 'CURRENT'
  data_quality?: string
  discovered: number
  completed: number
  verified: number
  partially_verified?: number
  registration_moves?: number
  with_fee?: number
  learning_eligible: number
  clause_records: number
  transfers_with_clauses: number
  complete_terms: number
  partial_terms: number
  installments: number
  excluded: { total: number; reasons: Record<string, number> }
  learning_version: string
  selection_rule_version: string
  last_scanned_at: string | null
  updated_at: string
  progress: { stage: string; terminal: boolean }
}

export interface WindowSelectionSummary {
  verified_game_date: string | null
  selection_timestamp: string
  selection_rule_version: string
  evidence_source: string
  status: string
  latest_completed_summer_window: Record<string, unknown> | null
  latest_completed_winter_window: Record<string, unknown> | null
}

export interface MarketInitialization {
  status: string
  game_date: string | null
  source: string
  updated_at: string
  completed_at: string | null
  reason: string | null
  selection: WindowSelectionSummary
  batches: WindowBatch[]
  windows: WindowBatch[]
}

export interface MarketLearningStatus {
  save_id: number
  windows: MarketWindow[]
  coverage: MarketCoverage
  /** AI 学习与市场基线使用的赛季来源。 */
  data_source: {
    season: string | null
    label: string
    scope: 'current_season' | 'latest_season' | 'unknown'
    game_date: string | null
    description: string
  }
  transfers: {
    discovered: number
    captured: number
    verified: number
    clauses: number
    clause_by_type: Record<string, number>
    /** V6.6：条款记录只是原始数据统计，不参与 AI 学习。 */
    clauses_note?: string
  }
  /** V6.6：历史条款 AI 学习状态固定为 DISABLED。 */
  clause_learning?: string
  last_learning_at: string | null
  initialized: boolean
  sources: Array<{
    key: string
    label: string
    status: string
    supports_history: boolean
    reason: string
  }>
  global_complete: boolean
  initialization: MarketInitialization | null
  note: string
}

export interface InitializeReport {
  status: string
  save_id: number
  global_complete: boolean
  windows: Array<Record<string, unknown>>
  steps: Array<{ step: string; status: string; detail: string | null }>
  warnings: string[]
}

export interface BudgetAwareItem {
  player: { instance_id: number; name: string; club?: string | null; position?: string | null; age?: number | null }
  estimated_fixed_fee: number | null
  currency: string | null
  fee_basis: string
  transaction_difficulty: string
  recommended_structure: string
  budget_pressure: string
  score: number | null
  confidence: string
  reasons: string[]
  risks: string[]
}

export interface BudgetAwareResponse {
  budget: { total: number | null; currency: string; available: number | null } | null
  budget_status: string
  items: BudgetAwareItem[]
  warnings: string[]
  note: string
}

export function getMarketLearningStatus(saveId?: number): Promise<MarketLearningStatus> {
  return apiGet<MarketLearningStatus>('/market/learning/status', { save_id: saveId })
}

export function initializeMarket(saveId?: number, resume = false): Promise<InitializeReport> {
  return apiPost<InitializeReport>('/market/learning/initialize', { resume }, { params: { save_id: saveId } })
}

export function getBudgetAwareRecommendations(params: {
  budget?: number | null
  currency?: string
  slot?: string
  position_group?: string
  max_age?: number
  limit?: number
}): Promise<BudgetAwareResponse> {
  return apiPost<BudgetAwareResponse>('/recruitment/budget-aware', params)
}
