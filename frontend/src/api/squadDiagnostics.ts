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

export interface SquadDiagnosticsResponse {
  status: SquadDiagnosisStatus
  latest: Record<string, unknown> | null
}

/** `GET /squad/diagnostics` — 最新诊断状态，不触发重算。 */
export function getSquadDiagnostics(): Promise<SquadDiagnosticsResponse> {
  return apiGet<SquadDiagnosticsResponse>('/squad/diagnostics')
}
