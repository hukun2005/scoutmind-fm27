/** Global data-trust summary endpoint (V4.2.1 P3). */

import { apiGet } from './client'
import type { DataTrustSummary, FieldQualityReport } from '../types/trust'

/**
 * `GET /data-quality/trust` — read-only trust vocabulary, coverage and limitations.
 * @param saveId Optional save override; omitted uses the backend's active save.
 */
export function getDataTrust(saveId?: number | null): Promise<DataTrustSummary> {
  return apiGet<DataTrustSummary>('/data-quality/trust', saveId ? { save_id: saveId } : undefined)
}

/** `GET /data-quality/fields` — five-layer field coverage, format, authenticity and AI eligibility. */
export function getFieldQuality(saveId?: number | null): Promise<FieldQualityReport> {
  return apiGet<FieldQualityReport>('/data-quality/fields', saveId ? { save_id: saveId } : undefined)
}
