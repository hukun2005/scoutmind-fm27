/** §3 存档 endpoints. */

import type { Save, SaveSummary } from '../types/bootstrap'
import type { Paged } from '../types/common'
import { apiDeleteJson, apiGet, apiPost } from './client'

/**
 * `GET /saves` — every save known to the backend.
 * @returns Paged saves.
 */
export function listSaves(): Promise<Paged<Save>> {
  return apiGet<Paged<Save>>('/saves')
}

/**
 * `POST /saves` — create a save.
 * @param body Save name plus optional game version/build.
 * @returns The created save.
 */
export function createSave(body: { name: string; game_version?: string; game_build?: string }): Promise<Save> {
  return apiPost<Save>('/saves', body)
}

/**
 * `GET /saves/{id}/summary` — coverage counters and the latest import job.
 * @param saveId Save identifier.
 * @returns Save, coverage and last import.
 */
export function getSaveSummary(saveId: number): Promise<SaveSummary> {
  return apiGet<SaveSummary>(`/saves/${saveId}/summary`)
}

/** `POST /saves/{id}/activate` — 把选择写回后端，保证只有一个活动存档。 */
export function activateSave(saveId: number): Promise<{ save: Save; save_id: number }> {
  return apiPost<{ save: Save; save_id: number }>(`/saves/${saveId}/activate`, {})
}

export interface SaveDeletePreview {
  save_id: number
  name: string
  is_active: boolean
  scope: {
    players: number
    snapshots: number
    transfers: number
    import_jobs: number
    deletes_fm27_save_file: boolean
    deletes_patch_files: boolean
  }
  recoverable: boolean
}

/** `GET /saves/{id}/delete-preview` — 删除前的影响范围。 */
export function getSaveDeletePreview(saveId: number): Promise<SaveDeletePreview> {
  return apiGet<SaveDeletePreview>(`/saves/${saveId}/delete-preview`)
}

/** `DELETE /saves/{id}` — 只删除应用内部数据，不触碰 FM27 原始存档与补丁。 */
export function deleteSave(saveId: number): Promise<{
  save_id: number
  deleted: Record<string, number>
  preview: SaveDeletePreview['scope']
  files: { deleted: boolean; path: string; reason?: string }
}> {
  return apiDeleteJson(`/saves/${saveId}`)
}

/** `POST /saves/{id}/reconcile-user-club` — 按最近扫描报文修复本队。 */
export function reconcileUserClub(saveId: number): Promise<{
  status: string
  changed: boolean
  club_id?: number
  club_name?: string
  reason?: string
}> {
  return apiPost(`/saves/${saveId}/reconcile-user-club`, {})
}
