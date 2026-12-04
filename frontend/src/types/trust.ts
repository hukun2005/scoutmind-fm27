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
  thresholds: { verified_at: number; missing_below: number }
  metrics: TrustMetric[]
  notes: string[]
}
