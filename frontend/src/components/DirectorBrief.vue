<script setup lang="ts">
/**
 * V4.3.2 九段式总监简报。
 *
 * 只展示后端 `/director/brief` 返回的结论、证据、置信度与缺失信息；
 * 前端不计算、不补值，unknown 必须原样显示。
 */

import { computed } from 'vue'
import type { DirectorBrief, DirectorBriefSection } from '../types/director'
import ErrorState from './ErrorState.vue'
import LoadingBlock from './LoadingBlock.vue'
import type { ApiError } from '../api/client'

const props = withDefaults(
  defineProps<{
    brief: DirectorBrief | null
    loading?: boolean
    error?: ApiError | null
    compact?: boolean
  }>(),
  { loading: false, error: null, compact: false },
)

const emit = defineEmits<{ retry: [] }>()

const CONFIDENCE_LABELS: Record<string, string> = {
  none: '无数据',
  low: '低置信',
  medium: '中置信',
  high: '高置信',
}

const compactKeys = new Set(['situation', 'problems', 'actions', 'recruitment'])

const sections = computed<DirectorBriefSection[]>(() => {
  const list = props.brief?.sections ?? []
  return props.compact ? list.filter((section) => compactKeys.has(section.key)) : list
})

const contextLine = computed(() => {
  const context = props.brief?.context
  if (!context) return ''
  return [
    context.club?.name ?? '俱乐部未确认',
    context.season ? `赛季 ${context.season}` : '赛季未知',
    context.game_date ?? '日期未知',
    context.diagnostics?.stale ? '诊断需刷新' : context.diagnostics?.has_baseline ? '诊断基线可用' : '无诊断基线',
  ].join(' · ')
})

function confidenceClass(value: string): string {
  return `brief-card--${value}`
}
</script>

<template>
  <section class="brief" aria-label="九段式总监简报">
    <header class="brief__head">
      <div>
        <h2 class="brief__title">九段式总监简报</h2>
        <p class="brief__context">{{ contextLine }}</p>
      </div>
      <span v-if="brief" class="brief__confidence" :class="confidenceClass(brief.confidence)">
        {{ CONFIDENCE_LABELS[brief.confidence] ?? brief.confidence }}
      </span>
    </header>

    <LoadingBlock v-if="loading && !brief" :rows="4" compact label="生成九段式简报" />
    <ErrorState v-else-if="error" :error="error" title="无法生成九段式简报" @retry="emit('retry')" />
    <p v-else-if="!brief" class="brief__empty">还没有可用的简报。先同步游戏数据并建立阵容诊断。</p>

    <template v-else>
      <div class="brief__grid">
        <article
          v-for="(section, index) in sections"
          :key="section.key"
          class="brief-card"
          :class="confidenceClass(section.confidence)"
        >
          <header class="brief-card__head">
            <span class="brief-card__index">{{ index + 1 }}</span>
            <h3 class="brief-card__title">{{ section.title }}</h3>
            <span class="brief-card__badge">{{ CONFIDENCE_LABELS[section.confidence] ?? section.confidence }}</span>
          </header>

          <ul v-if="section.items.length" class="brief-card__items">
            <li v-for="(item, itemIndex) in section.items" :key="`${section.key}-${itemIndex}`" class="brief-card__item">
              <p class="brief-card__label">{{ item.label }}</p>
              <p class="brief-card__detail">{{ item.detail }}</p>
              <details v-if="!compact && item.evidence.length" class="brief-card__evidence">
                <summary>查看依据</summary>
                <ul>
                  <li v-for="source in item.evidence" :key="source">{{ source }}</li>
                </ul>
              </details>
            </li>
          </ul>
          <p v-else class="brief-card__empty">暂无可确认的结论</p>

          <ul v-if="section.gaps.length" class="brief-card__gaps">
            <li v-for="gap in section.gaps" :key="gap">{{ gap }}</li>
          </ul>
        </article>
      </div>

      <footer v-if="!compact" class="brief__foot">
        <p v-if="brief.warnings?.length" class="brief__warn">注意：{{ brief.warnings.join('；') }}</p>
        <p v-if="brief.note">{{ brief.note }}</p>
        <p class="brief__version">
          算法 {{ brief.algorithm_version ?? '未知' }} · 生成
          {{ brief.generated_at ? brief.generated_at.replace('T', ' ').slice(0, 16) : '未知' }}
        </p>
      </footer>
    </template>
  </section>
</template>

<style scoped>
.brief {
  display: flex;
  flex-direction: column;
  gap: var(--sm-space-3);
}

.brief__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--sm-space-3);
}

.brief__title {
  color: var(--sm-text-primary);
  font-size: var(--sm-fs-md);
  font-weight: var(--sm-fw-semibold);
}

.brief__context {
  margin-top: 2px;
  color: var(--sm-text-3);
  font-size: var(--sm-fs-xs);
}

.brief__confidence {
  padding: 2px var(--sm-space-3);
  border: 1px solid var(--sm-border);
  border-radius: var(--sm-radius-pill);
  font-size: var(--sm-fs-2xs);
  white-space: nowrap;
}

.brief__confidence.brief-card--high {
  border-color: color-mix(in srgb, var(--sm-status-success) 45%, transparent);
  color: var(--sm-status-success);
}

.brief__confidence.brief-card--medium {
  border-color: color-mix(in srgb, var(--sm-status-warning) 45%, transparent);
  color: var(--sm-status-warning);
}

.brief__confidence.brief-card--low,
.brief__confidence.brief-card--none {
  border-color: color-mix(in srgb, var(--sm-status-danger) 40%, transparent);
  color: var(--sm-status-danger);
}

.brief__grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
  gap: var(--sm-space-3);
}

.brief-card {
  display: flex;
  flex-direction: column;
  gap: var(--sm-space-2);
  padding: var(--sm-space-3);
  border: 1px solid var(--sm-border);
  border-radius: var(--sm-radius-lg);
  background: var(--sm-surface);
}

.brief-card--high {
  border-left: 3px solid var(--sm-status-success);
}

.brief-card--medium {
  border-left: 3px solid var(--sm-status-warning);
}

.brief-card--low,
.brief-card--none {
  border-left: 3px solid var(--sm-status-danger);
}

.brief-card__head {
  display: flex;
  align-items: center;
  gap: var(--sm-space-2);
}

.brief-card__index {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 20px;
  height: 20px;
  border-radius: 50%;
  background: var(--sm-surface-muted, rgba(49, 95, 206, 0.08));
  color: var(--sm-text-3);
  font-size: var(--sm-fs-2xs);
}

.brief-card__title {
  flex: 1;
  color: var(--sm-text-primary);
  font-size: var(--sm-fs-sm);
  font-weight: var(--sm-fw-semibold);
}

.brief-card__badge {
  color: var(--sm-text-3);
  font-size: var(--sm-fs-2xs);
}

.brief-card__items {
  display: flex;
  flex-direction: column;
  gap: var(--sm-space-2);
  margin: 0;
  padding: 0;
  list-style: none;
}

.brief-card__item {
  padding-left: var(--sm-space-2);
  border-left: 2px solid var(--sm-border);
}

.brief-card__label {
  color: var(--sm-text-secondary);
  font-size: var(--sm-fs-xs);
  font-weight: var(--sm-fw-semibold);
}

.brief-card__detail {
  margin-top: 2px;
  color: var(--sm-text-primary);
  font-size: var(--sm-fs-sm);
  line-height: 1.55;
}

.brief-card__evidence summary {
  margin-top: 2px;
  color: var(--sm-text-3);
  font-size: var(--sm-fs-2xs);
  cursor: pointer;
}

.brief-card__evidence ul {
  margin: 2px 0 0;
  padding-left: var(--sm-space-4);
  color: var(--sm-text-3);
  font-size: var(--sm-fs-2xs);
  line-height: 1.5;
}

.brief-card__empty {
  color: var(--sm-text-3);
  font-size: var(--sm-fs-xs);
}

.brief-card__gaps {
  margin: 0;
  padding-left: var(--sm-space-4);
  color: var(--sm-text-3);
  font-size: var(--sm-fs-2xs);
  line-height: 1.5;
}

.brief__empty,
.brief__foot {
  color: var(--sm-text-3);
  font-size: var(--sm-fs-xs);
  line-height: 1.6;
}

.brief__warn {
  color: var(--sm-status-warning);
}

.brief__version {
  margin-top: 2px;
  font-size: var(--sm-fs-2xs);
}

@media (max-width: 720px) {
  .brief__grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
