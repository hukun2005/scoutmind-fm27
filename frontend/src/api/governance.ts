/** Data Governance Center endpoints (`/data-quality/*`). */

import type {
  CanonicalDetail,
  DecisionPayload,
  GovernanceOverview,
  ReviewHistory,
  ReviewQueueResponse,
} from '../types/governance'
import { apiGet, apiPost } from './client'

export interface QueueQuery {
  status?: string
  player?: string
  game_date?: string
  conflict_type?: string
  limit?: number
  offset?: number
}

/** Optional cancellation for the read-only governance requests. */
export interface RequestOptions {
  signal?: AbortSignal
}

function abortConfig(options?: RequestOptions) {
  return options?.signal ? { signal: options.signal } : undefined
}

/** `GET /data-quality/governance/overview` — KPI totals for the active save. */
export function getGovernanceOverview(options?: RequestOptions): Promise<GovernanceOverview> {
  return apiGet<GovernanceOverview>('/data-quality/governance/overview', undefined, abortConfig(options))
}

/** `GET /data-quality/canonical/review-queue` — paginated review queue. */
export function getReviewQueue(query: QueueQuery, options?: RequestOptions): Promise<ReviewQueueResponse> {
  return apiGet<ReviewQueueResponse>('/data-quality/canonical/review-queue', query, abortConfig(options))
}

/** `GET /data-quality/canonical/{id}` — snapshots, attributes and timeline. */
export function getCanonicalDetail(canonicalId: number, options?: RequestOptions): Promise<CanonicalDetail> {
  return apiGet<CanonicalDetail>(`/data-quality/canonical/${canonicalId}`, undefined, abortConfig(options))
}

/** `GET /data-quality/canonical/{id}/history` — append-only audit trail. */
export function getReviewHistory(canonicalId: number, options?: RequestOptions): Promise<ReviewHistory> {
  return apiGet<ReviewHistory>(`/data-quality/canonical/${canonicalId}/history`, undefined, abortConfig(options))
}

/** `POST /data-quality/canonical/{id}/decision` — select/exclude/keep pending. */
export function submitReviewDecision(canonicalId: number, payload: DecisionPayload): Promise<unknown> {
  return apiPost(`/data-quality/canonical/${canonicalId}/decision`, payload)
}
