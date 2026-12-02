/** V4.5.1 真实存档状态（只读）。 */

export interface SaveConnectionStatus {
  game_running: boolean | null
  save_name: string | null
  manager_name: string | null
  club_name: string | null
  game_date: string | null
  game_build: string | null
  identity_status: string
  identity_label: string
  last_read_at: string | null
  can_auto_write: boolean
}

export interface HistoricalDataStatus {
  contract_players: number
  contract_records: number
  contract_verification: Record<string, number>
  reconstructed_transfers: number
  verified_transfers: number
  pending_verification: number
  evidence_records: number
  field_verification: string
  data_source_note: string
}

export interface RunStatus {
  phase: string
  label: string
  note: string
}

export interface SaveStatusOverview {
  save_id: number
  save_connection: SaveConnectionStatus
  historical_data: HistoricalDataStatus
  run_status: RunStatus
  honesty_note: string
}
