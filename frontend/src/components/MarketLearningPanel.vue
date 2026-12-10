<script setup lang="ts">
/**
 * V4.4.0 市场学习状态面板。
 *
 * 只展示后端真实统计：已发现 / 已采集 / 已验证分开显示；全球覆盖未完成时明确标注，
 * 不显示含糊的“完成百分比”。
 */

import { computed, onMounted, ref } from 'vue'
import { asApiError, type ApiError } from '../api/client'
import {
  getMarketLearningStatus,
  initializeMarket,
  type MarketLearningStatus,
} from '../api/marketLearning'

const status = ref<MarketLearningStatus | null>(null)
const loading = ref(false)
const running = ref(false)
const error = ref<ApiError | null>(null)

const SOURCE_LABELS: Record<string, string> = {
  AVAILABLE: '可用',
  PARTIAL: '部分可用',
  BLOCKED: '阻断',
  UNSUPPORTED: '不支持',
}

const windows = computed(() => status.value?.windows ?? [])
const initialization = computed(() => status.value?.initialization ?? null)
const batches = computed(() => initialization.value?.batches ?? [])
const transfers = computed(() => status.value?.transfers)
const dataSource = computed(() => status.value?.data_source ?? null)
const selectionWarning = computed(() => {
  const value = initialization.value?.selection?.status
  if (value === 'DATE_UNVERIFIED') return '当前存档没有可信游戏日期：未生成任何历史窗口，等待可信日期恢复后重新计算。'
  if (value === 'WINDOW_RULE_UNKNOWN') return '当前国家/联赛没有可验证的窗口日期规则：未生成窗口，不套用默认赛季。'
  return ''
})

const WINDOW_STATUS_LABELS: Record<string, string> = {
  NOT_STARTED: '未开始',
  SCANNING: '扫描中',
  COMPLETED: '已完成',
  PARTIAL: '部分覆盖',
  BLOCKED_BY_SOURCE: '数据源阻断',
  WINDOW_RULE_UNKNOWN: '窗口规则未知',
  DATE_UNVERIFIED: '日期不可信',
  FAILED: '失败',
}

function statusTagType(value: string): 'success' | 'warning' | 'danger' | 'info' {
  if (value === 'COMPLETED') return 'success'
  if (value === 'PARTIAL' || value === 'SCANNING' || value === 'NOT_STARTED') return 'warning'
  if (value === 'DATE_UNVERIFIED' || value === 'WINDOW_RULE_UNKNOWN') return 'info'
  return 'danger'
}

function windowTypeLabel(value: string): string {
  return value === 'SUMMER' ? '夏窗' : value === 'WINTER' ? '冬窗' : '未知窗口'
}
const coverageLabel = computed(() => {
  const value = status.value?.coverage.global_status
  if (!value) return '未知'
  return { PARTIAL: '部分覆盖', COMPLETED: '完整覆盖', BLOCKED: '阻断', UNKNOWN: '未知' }[value] ?? value
})

async function load(): Promise<void> {
  loading.value = true
  error.value = null
  try {
    status.value = await getMarketLearningStatus()
  } catch (caught) {
    error.value = asApiError(caught)
  } finally {
    loading.value = false
  }
}

async function start(): Promise<void> {
  running.value = true
  error.value = null
  try {
    await initializeMarket()
    await load()
  } catch (caught) {
    error.value = asApiError(caught)
  } finally {
    running.value = false
  }
}

onMounted(load)
</script>

<template>
  <section class="market-learning">
    <header class="market-learning__head">
      <div>
        <h3>市场学习</h3>
        <p class="market-learning__note">
          最近夏窗 / 冬窗的真实交易学习情况；全球覆盖未完成时会明确标注。
        </p>
      </div>
      <div class="market-learning__actions">
        <el-button size="small" :loading="loading" @click="load">刷新</el-button>
        <el-button size="small" type="primary" :loading="running" @click="start">
          开始市场学习
        </el-button>
      </div>
    </header>

    <el-alert v-if="error" type="error" :closable="false" :title="error.message" show-icon />

    <p v-if="dataSource" class="market-learning__source">
      <span class="sm-label">数据来源</span>
      <el-tag size="small" :type="dataSource.scope === 'current_season' ? 'success' : 'warning'" effect="plain">
        {{ dataSource.label }}
      </el-tag>
      <span class="sm-text-2xs sm-text-faint">{{ dataSource.description }}</span>
    </p>


    <div v-if="status" class="market-learning__stats">
      <div class="market-learning__stat">
        <span class="label">已发现</span>
        <strong>{{ transfers?.discovered ?? 0 }}</strong>
      </div>
      <div class="market-learning__stat">
        <span class="label">已采集</span>
        <strong>{{ transfers?.captured ?? 0 }}</strong>
      </div>
      <div class="market-learning__stat">
        <span class="label">已验证完成</span>
        <strong>{{ transfers?.verified ?? 0 }}</strong>
      </div>
      <div class="market-learning__stat">
        <span class="label">原始条款记录</span>
        <strong>{{ transfers?.clauses ?? 0 }}</strong>
      </div>
      <div class="market-learning__stat">
        <span class="label">全球覆盖</span>
        <strong>{{ coverageLabel }}</strong>
      </div>
    </div>

    <p v-if="transfers?.clauses_note" class="market-learning__source">
      <span class="sm-text-2xs sm-text-faint">{{ transfers.clauses_note }}</span>
    </p>

    <el-alert
      v-if="selectionWarning"
      type="info"
      :closable="false"
      :title="selectionWarning"
      show-icon
    />

    <div v-if="batches.length" class="market-learning__windows">
      <div v-for="batch in batches" :key="batch.batch_id" class="market-learning__window">
        <div class="row">
          <strong>{{ batch.window_name }} · {{ batch.season_id }}</strong>
          <el-tag size="small" type="info" effect="plain">{{ windowTypeLabel(batch.window_type) }}</el-tag>
          <el-tag v-if="batch.phase" size="small" type="info" effect="plain">
            {{ batch.phase === 'CURRENT' ? '当前窗口增量' : '历史初始' }}
          </el-tag>
          <el-tag size="small" :type="statusTagType(batch.status)" effect="plain">
            {{ WINDOW_STATUS_LABELS[batch.status] ?? batch.status }}
          </el-tag>
        </div>
        <div class="meta">
          <span>{{ batch.start_date || '日期未知' }} → {{ batch.end_date || '日期未知' }}</span>
          <span>发现 {{ batch.discovered }}</span>
          <span>验证 {{ batch.verified }}</span>
          <span v-if="batch.registration_moves">注册变更 {{ batch.registration_moves }}</span>
          <span v-if="batch.with_fee">含费用 {{ batch.with_fee }}</span>
          <span>学习准入 {{ batch.learning_eligible }}</span>
          <span>条款 {{ batch.clause_records }}</span>
          <span>排除 {{ batch.excluded.total }}</span>
        </div>
        <div class="meta">
          <span>来源 {{ (batch.sources?.length ? batch.sources : [batch.source]).join(' + ') }}</span>
          <span>完整/部分条款 {{ batch.complete_terms }}/{{ batch.partial_terms }}</span>
          <span>更新 {{ batch.updated_at }}</span>
          <span>规则 {{ batch.selection_rule_version }}</span>
        </div>
      </div>
    </div>

    <div v-if="!batches.length && windows.length" class="market-learning__windows">
      <div v-for="window in windows" :key="window.id" class="market-learning__window">
        <div class="row">
          <strong>{{ window.season_id }}</strong>
          <el-tag size="small" effect="plain">
            {{ window.window_type === 'SUMMER' ? '夏窗' : window.window_type === 'WINTER' ? '冬窗' : '未知窗口' }}
          </el-tag>
          <el-tag size="small" type="info" effect="plain">{{ window.coverage_status }}</el-tag>
        </div>
        <div class="meta">
          <span>{{ window.start_date || '日期未知' }} → {{ window.end_date || '日期未知' }}</span>
          <span>交易 {{ window.discovered }} 条</span>
        </div>
      </div>
    </div>

    <div v-if="status?.sources.length" class="market-learning__sources">
      <div v-for="source in status.sources" :key="source.key" class="market-learning__source">
        <el-tag
          size="small"
          :type="source.status === 'AVAILABLE' ? 'success' : source.status === 'BLOCKED' ? 'danger' : 'warning'"
          effect="plain"
        >
          {{ SOURCE_LABELS[source.status] ?? source.status }}
        </el-tag>
        <span class="name">{{ source.label }}</span>
        <span class="reason">{{ source.reason }}</span>
      </div>
    </div>

    <p v-if="status && !status.global_complete" class="market-learning__warning">
      全球完整采集尚未完成：当前统计只覆盖已导入或已读取的真实交易，不能视为全球市场已全部采集。
    </p>
  </section>
</template>

<style scoped>
.market-learning__source {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin: 4px 0 0;
}
.market-learning {
  background: var(--sm-surface, #fff);
  border: 1px solid var(--sm-border, #e5e7eb);
  border-radius: 12px;
  padding: 16px;
  margin-bottom: 16px;
}
.market-learning__head {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  align-items: flex-start;
}
.market-learning__head h3 {
  margin: 0 0 4px;
  font-size: 15px;
}
.market-learning__note {
  margin: 0;
  color: var(--sm-text-muted, #6b7280);
  font-size: 12px;
}
.market-learning__actions {
  display: flex;
  gap: 8px;
}
.market-learning__stats {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(96px, 1fr));
  gap: 8px;
  margin: 14px 0;
}
.market-learning__stat {
  background: var(--sm-surface-muted, #f8fafc);
  border-radius: 8px;
  padding: 8px 10px;
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.market-learning__stat .label {
  font-size: 12px;
  color: var(--sm-text-muted, #6b7280);
}
.market-learning__stat strong {
  font-size: 16px;
}
.market-learning__window {
  border-top: 1px dashed var(--sm-border, #e5e7eb);
  padding: 8px 0;
}
.market-learning__window .row {
  display: flex;
  align-items: center;
  gap: 8px;
}
.market-learning__window .meta {
  display: flex;
  gap: 12px;
  font-size: 12px;
  color: var(--sm-text-muted, #6b7280);
  margin-top: 4px;
}
.market-learning__source {
  display: flex;
  gap: 8px;
  align-items: baseline;
  font-size: 12px;
  padding: 4px 0;
}
.market-learning__source .name {
  font-weight: 600;
}
.market-learning__source .reason {
  color: var(--sm-text-muted, #6b7280);
}
.market-learning__warning {
  margin: 12px 0 0;
  font-size: 12px;
  color: #b45309;
}
</style>
