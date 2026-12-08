import { apiGet, apiPost } from './client'

export interface NamePatchStatus {
  install_dir: string | null
  database_root: string | null
  versions: string[]
  selected_version: string | null
  database_xml: string | null
  patch_detected: boolean
  scanned_at?: string | null
  cached_version?: string | null
  cached_file_count?: number
}

export interface NamePatchFile {
  path: string
  suffix: string
  size: number
  sha256: string
  kind: string
  parsed: boolean
  clubs: number
  players: number
  competitions: number
  error: string | null
}

export interface NamePatchScan extends NamePatchStatus {
  file_count: number
  parsed_files: number
  failed_files: number
  club_names: number
  club_short_names: number
  player_names: number
  used_cache: boolean
  errors: string[]
  failed_details: NamePatchFile[]
  files?: NamePatchFile[]
  applied?: {
    club_rows_updated: number
    club_uids_matched: number
    player_rows_updated_from_lnc: number
    player_rows_updated_from_dictionary: number
    players_total: number
    players_with_chinese_name: number
    players_without_chinese_name: number
    clubs_total: number
    clubs_with_chinese_name: number
    clubs_without_chinese_name: number
  }
}

/** 读取补丁检测状态（不触发扫描）。 */
export function getNamePatchStatus(): Promise<NamePatchStatus> {
  return apiGet<NamePatchStatus>('/localization/name-patch/status')
}

/** 扫描已安装的补丁，可选强制重扫。 */
export function scanNamePatch(force = false): Promise<NamePatchScan> {
  return apiPost<NamePatchScan>(`/localization/name-patch/scan?force=${force ? 'true' : 'false'}`, {})
}
