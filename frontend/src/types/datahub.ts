/**
 * V3.3.0 数据中心契约（与后端 `routes_datahub.py` 对应）。
 *
 * 只描述界面真正消费的字段；缺失字段不猜测，展示时显示「—」。
 */

/** 游戏进程检测结果（后端只读进程元数据，不读取游戏内存）。 */
export interface DataHubGame {
  running: boolean
  detected: boolean
  pid: number | null
  version: string | null
  /** Steam 构建号（`appmanifest` 的 `buildid`）；兼容性按它判断。 */
  build_id?: string | null
  exe_path: string | null
  message: string | null
  /** `supported` | `unknown` | `unsupported`（兼容旧字段） */
  compatibility: string
  compatibility_message: string
  /** 细分状态，后端是唯一可信来源。 */
  compatibility_state?: string
  compatibility_detail?: BuildCompatibilityDetail
}

/** 构建兼容性细分状态（`UNKNOWN` / `DETECTED` / `PENDING_VALIDATION` / `VALIDATING` / `COMPATIBLE` ...）。 */
export interface BuildCompatibilityDetail {
  build: string | null
  raw_build: string | null
  state: string
  label: string
  message: string
  can_sync: boolean
  source: string
  plugin_version: string | null
  reader_version: string | null
  validation_rules_version: string | null
  last_checked_at: string | null
  capabilities: string[]
  needs_validation: boolean
  parse_error: string | null
}

/** `GET/POST /data-hub/compatibility/validate` 的任务状态。 */
export interface BuildValidationJob {
  build: string
  /** `idle` | `queued` | `running` | `done` | `failed` */
  state: string
  stage: string
  message: string | null
  started_at: string | null
  finished_at: string | null
  verdict: string | null
}

/** 存档身份与可写状态。 */
export interface DataHubSave {
  id: number
  name: string
  recognized: boolean
  identity_status: string
  can_sync: boolean
  message: string
}

/** 当前存档的记录数。 */
export interface DataHubRecords {
  players: number
  clubs: number
  transfers: number
  snapshots: number
}

/** 最近一次导入摘要。 */
export interface DataHubLastSync {
  job_id: number
  status: string
  source: string
  received_at: string | null
  finished_at: string | null
  players: number | null
  transfers: number | null
}

/** `GET /data-hub/status` 响应。 */
export interface DataHubStatus {
  game: DataHubGame
  save: DataHubSave
  records: DataHubRecords
  last_sync: DataHubLastSync | null
  health: { status: string; issues: string[] }
  needs_confirmation: {
    unresolved_players: number
    identity_conflicts: number
    quarantined_rows: number
    total: number
  }
  repairs: Record<string, number>
}

/** 自动识别结果。 */
export interface DataHubDetection {
  source: string
  format: string
  schema_version: string | null
  encoding: string | null
  compatible: boolean
  code: string | null
  message: string | null
  warnings: string[]
}

/** 一条自动修复记录。 */
export interface DataHubRepair {
  entity: string
  row: number
  rule: string
  field: string | null
  before: unknown
  after: unknown
  level: number
  reason: string | null
}

/** 一条被隔离的行。 */
export interface DataHubQuarantineRow {
  row: number
  entity: string
  code: string
  message: string
}

/** 导入阶段进度（`pass` | `warn` | `blocked` | `skipped`）。 */
export interface DataHubStage {
  id: string
  label: string
  status: string
}

/** 导入计数（后端 `counts`）。 */
export interface DataHubCounts {
  created: number
  updated: number
  duplicates: number
  repaired: number
  quarantined: number
  rejected: number
  players?: number
  snapshots?: number
  clubs?: number
  transfers?: number
}

/** 导入后自检结果。 */
export interface DataHubVerification {
  status?: string
  checks?: Array<{ id: string; status: string; detail: string }>
}

/** `POST /data-hub/import` 响应。 */
export interface DataHubImportResponse {
  /** `PASS` | `PARTIAL` | `BLOCKED` | 其他后端状态。 */
  status: string
  stages: DataHubStage[]
  detection: DataHubDetection
  counts: DataHubCounts
  import: {
    dry_run: boolean
    job_id?: number
    save_id?: number
    scan_id?: string | null
    duplicate?: boolean
    status?: string
  }
  verification: DataHubVerification
  warnings: string[]
  repairs: DataHubRepair[]
  repairs_total: number
  quarantine: DataHubQuarantineRow[]
  quarantine_total: number
  adapted_by?: Record<string, unknown>
}

/** 兼容命名：导入报告与导入响应是同一结构。 */
export type DataHubImportReport = DataHubImportResponse

/** `GET /data-hub/capabilities` 响应。 */
export interface DataHubCapabilities {
  schema_major: string
  sources: Array<{ id: string; label: string }>
  formats: Array<{ id: string; label: string }>
  auto_detection: boolean
  repair_levels: number[]
}

/** FM27 存档文件候选（`GET /data-hub/save-files`）。 */
export interface SaveFileEntry {
  name: string
  path: string
  size: number
  modified_at: string
}

/** 一键扫描任务状态（`GET/POST /data-hub/live-scan`）。 */
export interface LiveScanJob {
  /** `idle` | `starting` | `scanning` | `importing` | `done` | `failed` */
  state: string
  stage: string
  message: string | null
  save_id: number | null
  started_at: string | null
  finished_at: string | null
  status: string | null
  elapsed_seconds?: number | null
  dump_path?: string | null
  counts?: DataHubCounts | null
}

/** 自动扫描监督器状态（`GET /data-hub/auto-scan`）。 */
export interface AutoScanStatus {
  /** `disabled` | `idle` | `waiting_game` | `waiting_save` | `scanning` | `importing` | `retrying` | `done` | `failed` | `awaiting_confirmation` */
  phase: string
  message: string
  enabled: boolean
  running: boolean
  interval_seconds: number
  next_attempt_at: string | null
  candidate: SaveFileEntry | null
  last_success: {
    fingerprint: string
    save_file: string | null
    save_name: string | null
    players: number | null
    clubs: number | null
    at: string | null
  } | null
  last_attempt: {
    fingerprint: string
    status: string
    message: string | null
    retryable: boolean
    attempts: number
    at: string | null
  } | null
}
