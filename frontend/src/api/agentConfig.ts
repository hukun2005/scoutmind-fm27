/** AI 模型配置：客户自带 API Key（`/agent/config`）。 */

import { apiGet, apiPost, apiPut } from './client'

export interface AgentConfigStatus {
  configured: boolean
  enabled: boolean
  base_url: string
  chat_path: string
  model: string
  provider_id: string
  api_key_set: boolean
  api_key_hint: string
  source: 'file' | 'environment'
  preset: string
}

export interface AgentConfigPayload {
  enabled: boolean
  preset?: string
  base_url?: string
  chat_path?: string
  model?: string
  provider_id?: string
  api_key?: string
  clear_api_key?: boolean
}

export interface AgentConfigTestResult {
  ok: boolean
  message: string
  status_code: number | null
}

export function getAgentConfig(): Promise<AgentConfigStatus> {
  return apiGet<AgentConfigStatus>('/agent/config')
}

export function saveAgentConfig(payload: AgentConfigPayload): Promise<AgentConfigStatus> {
  return apiPut<AgentConfigStatus>('/agent/config', payload)
}

export function testAgentConfig(payload: AgentConfigPayload): Promise<AgentConfigTestResult> {
  return apiPost<AgentConfigTestResult>('/agent/config/test', payload)
}
