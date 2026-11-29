/** Single vocabulary for data trust: every page must use these seven states and labels. */

import type { TagTone } from './tags'
import type { TrustMetric, TrustState } from '../types/trust'
import { formatPercent } from './format'

export interface TrustDefinition {
  label: string
  tone: TagTone
  description: string
}

export const TRUST_META: Record<TrustState, TrustDefinition> = {
  verified: {
    label: '已验证',
    tone: 'success',
    description: '来源直接提供该字段，覆盖率达标，可以直接引用。',
  },
  computed: {
    label: '已计算',
    tone: 'info',
    description: '由已验证数据按固定公式计算得出，可复算。',
  },
  rule: {
    label: '规则结论',
    tone: 'brand',
    description: '由明确规则或阈值生成，是判断而不是预测事实。',
  },
  missing: {
    label: '数据缺失',
    tone: 'neutral',
    description: '来源没有提供该字段；未知值保持为空，不会用 0 补齐。',
  },
  insufficient: {
    label: '数据不足',
    tone: 'warning',
    description: '样本或覆盖率不足，结论只在标注的范围内成立。',
  },
  anomaly: {
    label: '数据异常',
    tone: 'danger',
    description: '数值自相矛盾或越界，需要人工确认后才能引用。',
  },
  unavailable: {
    label: '当前不可用',
    tone: 'neutral',
    description: '当前存档没有可用于判断的数据，功能保持关闭。',
  },
}

/** Resolve a raw state string into its label, tone and explanation. */
export function trustMeta(state: string): TrustDefinition {
  return TRUST_META[state as TrustState] ?? { label: state, tone: 'neutral', description: '' }
}

/** Human-readable coverage, e.g. `77.3%（42,162 / 54,570）`. */
export function coverageLabel(metric: TrustMetric): string {
  if (metric.coverage === null || metric.available === null || metric.total === null) return '不适用'
  return `${formatPercent(metric.coverage, 1)}（${metric.available.toLocaleString('zh-CN')} / ${metric.total.toLocaleString('zh-CN')}）`
}
