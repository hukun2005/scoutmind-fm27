/** Global data-trust summary endpoint (V4.2.1 P3). */

import { apiGet } from './client'
import type { DataTrustSummary } from '../types/trust'

/**
 * `GET /data-quality/trust` — read-only trust vocabulary, coverage and limitations.
 * @param saveId Optional save override; omitted uses the backend's active save.
 */
export function getDataTrust(saveId?: number | null): Promise<DataTrustSummary> {
  return apiGet<DataTrustSummary>('/data-quality/trust', saveId ? { save_id: saveId } : undefined)
}
