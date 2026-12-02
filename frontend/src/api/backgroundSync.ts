/** V4.5.3 被动后台同步（只读）。 */

import type { BackgroundSyncStatus } from '../types/backgroundSync'
import { apiGet, apiPost } from './client'

/** `GET /background-sync/status` — 后台同步阶段、身份状态与真实计数。 */
export function getBackgroundSyncStatus(): Promise<BackgroundSyncStatus> {
  return apiGet<BackgroundSyncStatus>('/background-sync/status')
}

/** `POST /background-sync/start` — 由桌面 Agent 或用户开启后台同步。 */
export function startBackgroundSync(): Promise<BackgroundSyncStatus> {
  return apiPost<BackgroundSyncStatus>('/background-sync/start')
}

/** `POST /background-sync/pause` — 暂停但保留检查点。 */
export function pauseBackgroundSync(reason = 'user_paused'): Promise<BackgroundSyncStatus> {
  return apiPost<BackgroundSyncStatus>(`/background-sync/pause?reason=${encodeURIComponent(reason)}`)
}
