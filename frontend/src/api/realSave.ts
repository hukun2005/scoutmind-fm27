/** V4.5.1 真实存档状态端点（只读）。 */

import type { SaveStatusOverview } from '../types/realSave'
import { apiGet } from './client'

/** `GET /save-status/overview` — 存档连接、历史数据与运行状态。 */
export function getSaveStatusOverview(): Promise<SaveStatusOverview> {
  return apiGet<SaveStatusOverview>('/save-status/overview')
}
