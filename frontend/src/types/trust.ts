/** V4.2.1 data-trust contract shared by the API and the UI badges. */

export type TrustState =
  | 'verified'
  | 'partial'
  | 'unverified'
  | 'computed'
  | 'rule'
  | 'ai_inferred'
  | 'missing'
  | 'insufficient'
  | 'demo'
  | 'anomaly'
  | 'unavailable'

/** One metric in the save-scoped trust summary. */
export interface TrustMetric {
  key: string
  label: string
  state: TrustState
  /** Number of rows carrying a value; `null` when the metric is a boolean presence check. */
  available: number | null
  /** Denominator used for coverage; `null` when not applicable. */
  total: number | null
  coverage: number | null
  source: string
  detail: string
}

export interface TrustSource {
  source: string
  records: number
}

export interface DataTrustSummary {
  save_id: number
  generated_at: string
  is_demo: boolean
  sources: TrustSource[]
  players: number
  /** V6.5: identities with at least one readable snapshot (field-coverage denominator). */
  players_with_snapshot?: number
  /** V6.5: identities referenced only by transfer history and never scanned. */
  transfer_only_players?: number
  thresholds: { verified_at: number; missing_below: number }
  metrics: TrustMetric[]
  notes: string[]
}

/** V6.5 five-layer field-quality contract. */
export type FieldQualityStatus =
  | 'VALID'
  | 'PARTIAL'
  | 'MISSING'
  | 'NOT_READ'
  | 'INVALID'
  | 'STALE'
  | 'NOT_APPLICABLE'

export interface FieldQualityItem {
  key: string
  label: string
  status: FieldQualityStatus
  available: number
  total: number
  coverage_rate: number | null
  format_valid: number
  format_valid_rate: number | null
  source_confirmed: number
  source_confirmed_rate: number | null
  cross_checked: number
  authenticity_rate: number | null
  ai_eligible: number
  ai_eligible_rate: number | null
  ai_status: 'ELIGIBLE' | 'INELIGIBLE' | 'NOT_APPLICABLE'
  source: string
  source_version: string | null
  observed_date: string | null
  updated_at: string | null
  scope: string
  reason: string
}

export interface FieldQualityLayer {
  key: string
  label: string
  fields: FieldQualityItem[]
}

export interface FieldQualityReport {
  save_id: number
  generated_at: string
  status_vocabulary: Record<string, string>
  rate_definitions: Record<string, string>
  denominators: {
    player_instances: number
    players_with_snapshot: number
    players_without_snapshot: number
    transfer_only_players: number
    latest_snapshot_players: number
    distinct_game_dates: number
    players_with_two_dates: number
    statistics_rows: number
    verified_game_dates: number
  }
  uid: {
    distinct_uids: number
    duplicate_uid_groups: number
    duplicate_uid_rows: number
    conflicting_uid_groups: number
  }
  layers: FieldQualityLayer[]
  notes: string[]
}
