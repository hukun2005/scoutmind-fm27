/** AI 足球总监（`/agent/director/*`）的类型。 */

export interface DirectorClub {
  id: number
  name: string
  league: string | null
  nation: string | null
}

export interface DirectorContext {
  save: { id: number; name: string | null }
  club: DirectorClub | null
  data_updated_at: string | null
  data_completeness: number
  coverage: Record<string, number>
  counts: {
    players: number
    snapshots: number
    transfers: number
    statistics: number
    watchlist: number
  }
  data_gaps: string[]
  generated_at: string
}

export interface DirectorTable {
  columns: string[]
  rows: string[][]
}

export interface DirectorSection {
  key: string
  title: string
  reliability: 'fact' | 'computed' | 'inference' | 'unavailable' | string
  bullets?: string[]
  table?: DirectorTable
}

export interface DirectorAction {
  label: string
  target: string
}

export interface DirectorRecommendation {
  instance_id: number | null
  name: string | null
  /** 游戏内官方中文名；缺失时为 null，界面保持英文原名。 */
  name_zh?: string | null
  age: number | null
  position: string | null
  club: string | null
  ca: number | null
  pa: number | null
  market_value: number | null
  score: number | null
  reason: string
  actions: DirectorAction[]
}

export interface DirectorCard {
  instance_id: number
  name: string
  name_zh?: string | null
  age: number | null
  position: string | null
  club: string | null
  ca: number | null
  pa: number | null
  market_value: number | null
  source_tool: string
}

export interface DirectorAnswer {
  intent: string
  intent_label: string
  conclusion: string
  sections: DirectorSection[]
  recommendations: DirectorRecommendation[]
  player_cards: DirectorCard[]
  data_gaps: string[]
  citations: Array<{ tool?: string; summary?: string }>
  disclaimers?: string[]
  mode: string
  director?: boolean
  generated_at: string
}

/** V4.3.2 九段式总监简报：结论 + 证据 + 置信度 + 缺失说明。 */
export type BriefConfidence = 'none' | 'low' | 'medium' | 'high'

export interface DirectorBriefItem {
  label: string
  detail: string
  evidence: string[]
  confidence: BriefConfidence
}

export interface DirectorBriefSection {
  key: string
  title: string
  items: DirectorBriefItem[]
  confidence: BriefConfidence
  gaps: string[]
}

export interface DirectorBrief {
  save_id: number
  generated_at: string
  algorithm_version: string
  context_version: string | null
  data_version: string | null
  context: {
    club: { id?: number; name?: string; league?: string | null } | null
    manager: { name?: string | null; identity_state?: string | null } | null
    season: string | null
    game_date: string | null
    diagnostics: { has_baseline?: boolean; stale?: boolean; last_analyzed_at?: string | null } | null
  }
  sections: DirectorBriefSection[]
  confidence: BriefConfidence
  warnings: string[]
  note: string
}
