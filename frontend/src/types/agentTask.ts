/** V3.3.3-01 Agent 任务（可恢复执行 + 人工确认）类型。 */

import type { AgentAnswer } from './agent'

export type AgentTaskStatus =
  | 'queued'
  | 'running'
  | 'waiting_approval'
  | 'paused'
  | 'completed'
  | 'failed'
  | 'cancelled'
  | 'stale_context'

export interface AgentTaskDiagnostics {
  task_type?: string | null
  provider_id?: string | null
  model_id?: string | null
  step_count?: number | null
  tool_call_count?: number | null
  truncated?: boolean
}

/** V4.3：任务绑定的经理任期（俱乐部切换后旧建议不得冒充当前建议）。 */
export interface CareerSpellSummary {
  id: number
  club_id: number | null
  club_name: string | null
  manager_name: string | null
  manager_status: string
  start_game_date: string | null
  end_game_date: string | null
  is_current: boolean
}

/** 专业 Agent 的一次确定性分析结果。 */
export interface OrchestratorSpecialist {
  agent: string
  label?: string
  status: string
  summary?: string
  gaps?: string[]
  findings?: Array<Record<string, unknown>>
  checks?: Array<Record<string, unknown>>
}

/** 决策复盘结果（冲突、证据缺口与置信度上限）。 */
export interface DecisionReviewSummary {
  agent?: string
  label?: string
  status?: string
  summary?: string
  conflicts?: Array<Record<string, unknown>>
  checks?: Array<Record<string, unknown>>
  confidence_cap?: string | null
}

/** V4.3 编排层视图：上下文、证据状态、专业 Agent 与决策复盘。 */
export interface OrchestratorReport {
  manager_identity?: { status?: string; name?: string | null; source?: string | null }
  career_spell?: CareerSpellSummary | null
  club_identity?: { status?: string; name?: string | null; club_id?: number | null }
  game_date?: string | null
  game_date_source?: string | null
  confidence_level?: string | null
  evidence_status?: string | null
  warnings?: string[]
  specialists?: OrchestratorSpecialist[]
  decision_review?: DecisionReviewSummary
}

/** 任务报告沿用会话回答结构，额外带降级原因与诊断信息。 */
export interface AgentTaskReport extends AgentAnswer {
  llm_fallback?: string | null
  task?: AgentTaskDiagnostics
  orchestrator?: OrchestratorReport
}

export interface AgentTask {
  id: string
  task_type: string
  user_goal: string
  status: AgentTaskStatus | string
  progress: number
  current_step: string | null
  mode: string | null
  provider_id: string | null
  model_id: string | null
  step_count: number
  tool_call_count: number
  pending_approvals: number
  report: AgentTaskReport | null
  error: { code: string; message: string } | null
  created_at: string | null
  updated_at: string | null
  started_at: string | null
  finished_at: string | null
}

export interface AgentTaskListResponse {
  items: AgentTask[]
  total: number
}

export interface AgentTaskEvent {
  id: number
  seq: number
  type: string
  payload: Record<string, unknown>
  created_at: string | null
}

export interface AgentTaskEventListResponse {
  items: AgentTaskEvent[]
  next: number
  total: number
}

export interface AgentApproval {
  id: string
  task_id: string
  approval_type: string
  operation_type: string
  payload: Record<string, unknown>
  reason: string
  status: string
  expires_at: string | null
  created_at: string | null
  decided_at: string | null
  consumed_at: string | null
}

export interface AgentApprovalListResponse {
  items: AgentApproval[]
  total: number
}
