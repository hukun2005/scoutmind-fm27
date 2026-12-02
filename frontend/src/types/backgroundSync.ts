/** V4.5.3 后台同步状态类型。 */

export interface BackgroundSyncSource {
  source_type: string
  status: string
  capability_status: string
  latency_ms: number | null
  last_ok_at: string | null
  last_error: string | null
  consecutive_failures: number
}

export interface BackgroundSyncCounts {
  clubs_in_database: number
  events_total: number
  events_verified: number
  events_completed_or_loaned: number
  events_pending: number
  learned_transfers: number
  learning_events: number
}

export interface BackgroundSyncStatus {
  engine_version: string
  running?: boolean
  phase: string
  enabled?: boolean
  identity_status: string
  save_scope_key?: string
  save_id?: number | null
  game_date?: string | null
  last_tick_at?: string | null
  last_success_at?: string | null
  last_error?: string | null
  consecutive_failures?: number
  counts?: BackgroundSyncCounts
  sources?: BackgroundSyncSource[]
  notes?: string[]
  interval_seconds?: number
}
