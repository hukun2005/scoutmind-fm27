/** V4.3 Phase 4：阵容诊断状态（工作台展示「上次分析 / 是否过期」）。 */

import { apiGet } from './client'

export interface SquadDiagnosisChanges {
  initial?: boolean
  changed_sections?: string[]
  new_risks?: string[]
  resolved_risks?: string[]
  summary?: string | null
}

export interface SquadDiagnosisStatus {
  save_id: number
  has_baseline: boolean
  stale: boolean
  reason: string
  last_analyzed_at?: string | null
  last_trigger?: string | null
  confidence?: string | null
  game_date?: string | null
  completed_transfers?: number
  changes?: SquadDiagnosisChanges | null
}

export interface SquadDiagnosisPayload {
  club?: { name?: string | null } | null
  manager?: { name?: string | null; status?: string } | null
  risks?: Array<{ slot_name?: string | null; severity?: string | null }>
  affected_modules?: string[]
  affected_sections?: string[]
  data_version?: string
  diagnostic_version?: string
}

export interface SquadDiagnosisLatest {
  id: number
  trigger: string
  captured_at: string
  game_date?: string | null
  confidence?: string | null
  inputs?: { career_spell_id?: number | null; module_digests?: Record<string, string> }
  payload?: SquadDiagnosisPayload
  changes?: SquadDiagnosisChanges | null
}

export interface SquadDiagnosticsResponse {
  status: SquadDiagnosisStatus
  latest: SquadDiagnosisLatest | null
}

/** `GET /squad/diagnostics` — 最新诊断状态，不触发重算。 */
export function getSquadDiagnostics(): Promise<SquadDiagnosticsResponse> {
  return apiGet<SquadDiagnosticsResponse>('/squad/diagnostics')
}

/** 经理/俱乐部身份状态机（任务书 §4.4 的五种状态）。 */
export interface ManagerIdentityState {
  save_id: number
  state: 'VERIFIED' | 'PENDING_CONFIRMATION' | 'CHANGED' | 'UNAVAILABLE' | 'CONFLICT'
  transition: string
  manager: {
    name: string | null
    status: string
    source: string | null
    confidence: string | null
    verified: boolean
  }
  club: { club_id: number | null; club_name: string | null; source?: string } | null
  game_date: string | null
  game_date_source: string | null
  career_spell_id: number | null
  spell_count: number
  blocked_reasons: string[]
}

export interface CareerResponse {
  status: Record<string, unknown>
  identity: ManagerIdentityState
  current: Record<string, unknown> | null
  history: Array<Record<string, unknown>>
}

/** `GET /squad/career` — 当前经理、俱乐部、游戏日期与身份验证状态。 */
export function getCareerContext(): Promise<CareerResponse> {
  return apiGet<CareerResponse>('/squad/career')
}
