<template>
  <section class="governance">
    <PageHeader
      title="数据治理中心"
      description="查看数据冲突与审核记录，确保统计口径一致。"
    >
      <template #actions>
        <el-button size="small" :loading="loading" @click="reloadAll">刷新</el-button>
        <el-button size="small" :disabled="!queue.length" @click="exportCsv">导出当前页 CSV</el-button>
      </template>
    </PageHeader>

    <ErrorState
      v-if="overviewError"
      :error="overviewError"
      title="治理概览加载失败"
      compact
      @retry="loadOverview"
    />

    <div class="governance__kpis">
      <KpiCard label="原始快照" :value="fmt(overview?.total_snapshots)" :loading="overviewLoading" hint="不过滤、不删除" />
      <KpiCard label="独立 game_date" :value="fmt(overview?.unique_game_dates)" :loading="overviewLoading" />
      <KpiCard label="Canonical 组" :value="fmt(overview?.canonical_groups)" :loading="overviewLoading" />
      <KpiCard label="自动确认" :value="fmt(overview?.resolved_auto)" :loading="overviewLoading" hint="单条或内容一致" />
      <KpiCard label="人工确认" :value="fmt(overview?.resolved_manual)" :loading="overviewLoading" tone="accent" />
      <KpiCard label="待审核" :value="fmt(overview?.needs_review)" :loading="overviewLoading" tone="warn" />
      <KpiCard label="已排除" :value="fmt(overview?.excluded)" :loading="overviewLoading" tone="danger" />
      <KpiCard label="质量异常计数" :value="fmt(overview?.quality_anomalies)" :loading="overviewLoading" tone="warn" />
    </div>

    <SectionCard v-if="overview" title="审核进度与冲突类型" dense>
      <div class="governance__progress">
        <div class="governance__progress-head">
          <span>待审核 {{ fmt(overview.needs_review) }} / {{ fmt(overview.canonical_groups) }} 组</span>
          <span>{{ progressLabel }}</span>
        </div>
        <el-progress :percentage="progressPercent" :stroke-width="10" :show-text="false" />
        <div class="governance__types">
          <AppTag
            v-for="item in overview.conflict_types"
            :key="item.type"
            :label="`${conflictLabel(item.type)} · ${fmt(item.count)}`"
            tone="warning"
          />
          <span v-if="!overview.conflict_types.length" class="governance__muted">当前没有待审核冲突类型</span>
        </div>
      </div>
    </SectionCard>

    <SectionCard
      data-testid="trust-panel"
      title="数据可信度（全局）"
      subtitle="每个关键指标都标注来源、覆盖率与适用范围；未知值保持为空，不用 0 补齐"
      dense
    >
      <template #actions>
        <AppTag
          v-if="trust"
          :label="trust.is_demo ? '演示数据' : '真实数据'"
          :tone="trust.is_demo ? 'warning' : 'success'"
        />
      </template>
      <LoadingBlock v-if="trustLoading && !trust" :rows="2" label="正在核对数据覆盖…" />
      <ErrorState v-else-if="trustError" :error="trustError" title="可信度摘要加载失败" compact @retry="loadTrust" />
      <template v-else-if="trust">
        <div class="governance__trust-scroll">
          <table class="governance__trust">
            <thead>
              <tr><th>指标</th><th>状态</th><th>覆盖率</th><th>来源</th><th>说明</th></tr>
            </thead>
            <tbody>
              <tr v-for="metric in trust.metrics" :key="metric.key" data-testid="trust-metric">
                <th>{{ metric.label }}</th>
                <td><TrustBadge :state="metric.state" /></td>
                <td class="sm-num">{{ coverageLabel(metric) }}</td>
                <td>{{ metric.source }}</td>
                <td class="governance__trust-detail">{{ metric.detail }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <ul v-if="trust.notes?.length" class="governance__trust-notes">
          <li v-for="note in trust.notes" :key="note">{{ note }}</li>
        </ul>
        <p v-if="trust.thresholds" class="governance__muted">
          阈值：覆盖率 ≥ {{ Math.round(trust.thresholds.verified_at * 100) }}% 记为已验证，
          低于 {{ Math.round(trust.thresholds.missing_below * 100) }}% 记为数据缺失；生成时间 {{ formatDateTime(trust.generated_at) }}。
        </p>
      </template>
    </SectionCard>

    <SectionCard
      data-testid="field-quality-panel"
      title="五层字段质量（V6.5）"
      subtitle="覆盖 / 格式有效 / 来源验证 / AI 可用四率分开；未知值不按 0 处理"
      dense
    >
      <LoadingBlock v-if="qualityLoading && !quality" :rows="3" label="正在核对字段质量…" />
      <ErrorState v-else-if="qualityError" :error="qualityError" title="字段质量加载失败" compact @retry="loadQuality" />
      <template v-else-if="quality">
        <div class="governance__quality-denominators">
          <AppTag :label="`身份档案 ${formatInt(quality.denominators.player_instances)}`" tone="neutral" />
          <AppTag :label="`有快照球员 ${formatInt(quality.denominators.players_with_snapshot)}`" tone="info" />
          <AppTag :label="`仅转会引用 ${formatInt(quality.denominators.transfer_only_players)}`" tone="warning" />
          <AppTag :label="`独立 game_date ${formatInt(quality.denominators.distinct_game_dates)}`" tone="brand" />
          <AppTag :label="`UID 冲突组 ${formatInt(quality.uid.conflicting_uid_groups)}`" :tone="quality.uid.conflicting_uid_groups ? 'danger' : 'success'" />
        </div>
        <div v-for="layer in quality.layers" :key="layer.key" class="governance__quality-layer">
          <h4 class="governance__quality-title">{{ layer.label }}</h4>
          <div class="governance__trust-scroll">
            <table class="governance__trust">
              <thead>
                <tr>
                  <th>字段</th><th>状态</th><th>覆盖</th><th>格式有效</th><th>来源确认</th><th>交叉验证</th><th>AI 可用</th><th>原因 / 适用范围</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="item in layer.fields" :key="item.key" data-testid="field-quality-item">
                  <th>{{ item.label }}</th>
                  <td><AppTag :label="qualityStatus(item.status).label" :tone="qualityStatus(item.status).tone" /></td>
                  <td class="sm-num">{{ rateLabel(item.available, item.total, item.coverage_rate) }}</td>
                  <td class="sm-num">{{ rateLabel(item.format_valid, item.available, item.format_valid_rate) }}</td>
                  <td class="sm-num">{{ rateLabel(item.source_confirmed, item.available, item.source_confirmed_rate) }}</td>
                  <td class="sm-num">{{ rateLabel(item.cross_checked, item.available, item.authenticity_rate) }}</td>
                  <td class="sm-num">{{ rateLabel(item.ai_eligible, item.total, item.ai_eligible_rate) }}</td>
                  <td class="governance__trust-detail">
                    <div>{{ item.reason }}</div>
                    <div class="governance__muted">
                      来源 {{ item.source }}<template v-if="item.source_version"> · {{ item.source_version }}</template>
                      · 观测 {{ item.observed_date || '—' }}
                      · 更新 {{ item.updated_at ? formatDateTime(item.updated_at) : '—' }}
                      · 范围 {{ item.scope }}
                    </div>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
        <ul v-if="quality.notes?.length" class="governance__trust-notes">
          <li v-for="note in quality.notes" :key="note">{{ note }}</li>
        </ul>
        <p class="governance__muted">
          {{ quality.rate_definitions.coverage_rate }}；{{ quality.rate_definitions.format_valid_rate }}；
          {{ quality.rate_definitions.authenticity_rate }}；{{ quality.rate_definitions.ai_eligible_rate }}。
        </p>
      </template>
    </SectionCard>

    <SectionCard title="Canonical 审核队列" subtitle="冲突组不会被自动选中；打开一组查看快照差异与人工决策" dense>
      <div class="governance__filters">
        <el-select v-model="filters.status" size="small" style="width: 150px" @change="reloadQueue(true)">
          <el-option label="待审核" value="needs_review" />
          <el-option label="人工确认" value="resolved_manual" />
          <el-option label="已排除" value="excluded" />
          <el-option label="需复核" value="review_required" />
          <el-option label="自动确认" value="resolved" />
          <el-option label="全部" value="all" />
        </el-select>
        <el-input
          v-model="filters.player"
          size="small"
          clearable
          placeholder="球员姓名 / UID"
          style="width: 190px"
          @keyup.enter="reloadQueue(true)"
        />
        <el-date-picker
          v-model="filters.game_date"
          size="small"
          type="date"
          value-format="YYYY-MM-DD"
          placeholder="game_date"
          style="width: 140px"
          @change="reloadQueue(true)"
        />
        <el-select v-model="filters.conflict_type" size="small" style="width: 180px" @change="reloadQueue(true)">
          <el-option label="全部冲突类型" value="" />
          <el-option v-for="item in conflictOptions" :key="item" :label="conflictLabel(item)" :value="item" />
        </el-select>
        <el-button size="small" @click="reloadQueue(true)">查询</el-button>
        <el-button size="small" text @click="resetFilters">重置</el-button>
      </div>

      <DataTable
        :columns="queueColumns"
        :rows="queue"
        row-key="id"
        :loading="queueLoading"
        :error="queueError"
        :total="queueTotal"
        :page="page"
        :page-size="pageSize"
        show-pagination
        clickable
        @update:page="onPage"
        @update:page-size="onPageSize"
        @row-click="selectRow"
      >
        <template #cell="{ row, column }">
          <span v-if="column.prop === 'conflict_types'">
            <AppTag
              v-for="type in row.conflict_types || []"
              :key="type"
              :label="conflictLabel(type)"
              tone="warning"
            />
          </span>
          <span v-else-if="column.prop === 'status'">
            <AppTag :tag="row.status" :label="statusLabel(row.status)" />
          </span>
          <span v-else>{{ cellValue(row, column.prop) }}</span>
        </template>
      </DataTable>
    </SectionCard>

    <SectionCard v-if="detail" :title="`${detail.canonical.player_name} · ${detail.canonical.game_date}`" dense>
      <template #actions>
        <AppTag :tag="detail.canonical.status" :label="statusLabel(detail.canonical.status)" />
      </template>

      <div class="governance__detail-meta">
        <span>UID {{ detail.canonical.player_uid }}</span>
        <span>快照 {{ detail.snapshots.length }} 条</span>
        <span>不同内容 {{ detail.canonical.distinct_content_count }} 种</span>
        <span>{{ detail.canonical.reason }}</span>
        <span v-if="detail.suggestion">
          风险 {{ detail.suggestion.risk_score }} · {{ detail.suggestion.priority }} · 建议 #{{ detail.suggestion.recommended_snapshot_id ?? '—' }}（仅建议，未写入）
        </span>
      </div>

      <h4 class="governance__subhead">核心字段差异</h4>
      <div class="governance__diff-scroll">
        <table class="governance__diff">
          <thead>
            <tr>
              <th>字段</th>
              <th v-for="snapshot in detail.snapshots" :key="snapshot.id">
                #{{ snapshot.id }}<br />
                <small>{{ formatDateTime(snapshot.observed_at) }}</small><br />
                <small>{{ snapshot.source || '未知来源' }} · {{ snapshot.reader_version || '—' }}</small>
              </th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in coreRows" :key="row.key" :class="{ 'governance__diff-row--changed': row.changed }">
              <th>{{ row.label }}</th>
              <td v-for="(value, index) in row.values" :key="index" :class="{ 'governance__diff-cell--changed': row.changed }">
                {{ value }}
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <h4 class="governance__subhead">全部属性（来自真实数据字典，缺失显示 —）</h4>
      <div class="governance__diff-scroll">
        <table class="governance__diff">
          <thead>
            <tr>
              <th>属性</th>
              <th v-for="snapshot in detail.snapshots" :key="snapshot.id">#{{ snapshot.id }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in attributeRows" :key="row.key" :class="{ 'governance__diff-row--changed': row.changed }">
              <th>{{ row.label }}</th>
              <td v-for="(value, index) in row.values" :key="index" :class="{ 'governance__diff-cell--changed': row.changed }">
                {{ value }}
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <div class="governance__review">
        <h4 class="governance__subhead">人工决策</h4>
        <el-radio-group v-model="decision.action" size="small">
          <el-radio value="select_snapshot">选择一条作为 canonical</el-radio>
          <el-radio value="exclude_game_date">排除该 game_date</el-radio>
          <el-radio value="keep_pending">保持待审核</el-radio>
        </el-radio-group>
        <el-select
          v-if="decision.action === 'select_snapshot'"
          v-model="decision.selected_snapshot_id"
          size="small"
          placeholder="选择快照"
          style="width: 220px; margin-left: 12px"
        >
          <el-option v-for="snapshot in detail.snapshots" :key="snapshot.id" :label="`#${snapshot.id} · ${formatDateTime(snapshot.observed_at)}`" :value="snapshot.id" />
        </el-select>
        <el-input v-model="decision.reason" size="small" type="textarea" :rows="2" placeholder="审核理由（必填，会写入审计）" class="governance__reason" />
        <div class="governance__submit">
          <el-button type="primary" size="small" :loading="submitting" @click="submitDecision">提交审核</el-button>
          <span class="governance__muted">提交前会二次确认；不会删除任何原始快照。</span>
        </div>
      </div>

      <div class="governance__history">
        <h4 class="governance__subhead">审核历史（只追加）</h4>
        <p v-if="!history.length" class="governance__muted">还没有人工审核记录。</p>
        <ul v-else>
          <li v-for="entry in history" :key="entry.id">
            {{ formatDateTime(entry.created_at) }} · {{ actionLabel(entry.action) }} · {{ entry.previous_status }} → {{ entry.new_status }} · {{ entry.reason }}
          </li>
        </ul>
      </div>

      <h4 class="governance__subhead">成长时间轴（canonical）</h4>
      <table class="governance__timeline">
        <thead><tr><th>game_date</th><th>状态</th><th>canonical 快照</th><th>说明</th></tr></thead>
        <tbody>
          <tr v-for="point in detail.timeline" :key="point.id">
            <td>{{ point.game_date }}</td>
            <td><AppTag :tag="point.status" :label="statusLabel(point.status)" /></td>
            <td>{{ point.canonical_snapshot_id ? `#${point.canonical_snapshot_id}` : '—（不纳入）' }}</td>
            <td>{{ point.reason }}</td>
          </tr>
        </tbody>
      </table>
    </SectionCard>

    <EmptyState v-else title="选择一组 canonical 冲突" hint="左侧队列按冲突严重程度排序；审核会写入审计历史" />
  </section>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { asApiError, type ApiError } from '../api/client'
import { getCanonicalDetail, getGovernanceOverview, getReviewHistory, getReviewQueue, submitReviewDecision } from '../api/governance'
import { getDataTrust, getFieldQuality } from '../api/trust'
import DataTable from '../components/DataTable.vue'
import EmptyState from '../components/EmptyState.vue'
import ErrorState from '../components/ErrorState.vue'
import KpiCard from '../components/KpiCard.vue'
import LoadingBlock from '../components/LoadingBlock.vue'
import PageHeader from '../components/PageHeader.vue'
import SectionCard from '../components/SectionCard.vue'
import AppTag from '../components/AppTag.vue'
import TrustBadge from '../components/TrustBadge.vue'
import type { TableColumn } from '../types/table'
import type {
  CanonicalDetail,
  DecisionAction,
  GovernanceOverview,
  ReviewAction,
  ReviewQueueItem,
} from '../types/governance'
import type { DataTrustSummary, FieldQualityReport, FieldQualityStatus } from '../types/trust'
import { formatDateTime, formatInt, formatMoney, rowPlayerName } from '../utils/format'
import { coverageLabel } from '../utils/trust'
import { useSessionStore } from '../stores/session'

const session = useSessionStore()
const overview = ref<GovernanceOverview | null>(null)
const overviewLoading = ref(false)
const overviewError = ref<ApiError | null>(null)
const trust = ref<DataTrustSummary | null>(null)
const trustLoading = ref(false)
const trustError = ref<ApiError | null>(null)
const quality = ref<FieldQualityReport | null>(null)
const qualityLoading = ref(false)
const qualityError = ref<ApiError | null>(null)
const queue = ref<ReviewQueueItem[]>([])
const queueLoading = ref(false)
const queueError = ref<ApiError | null>(null)
const queueTotal = ref(0)
const page = ref(1)
const pageSize = ref(20)
const detail = ref<CanonicalDetail | null>(null)
const history = ref<ReviewAction[]>([])
const loading = ref(false)
const submitting = ref(false)

/**
 * Request guards (V4.2.1 P2).
 *
 * Each read group owns an AbortController plus a monotonically increasing request id:
 * - starting a new request aborts the previous one, so the backend stops working on stale data;
 * - a late response from an older request is dropped even if the abort lost the race;
 * - an AbortError is never surfaced as "后端离线".
 */
let overviewController: AbortController | null = null
let trustController: AbortController | null = null
let qualityController: AbortController | null = null
let queueController: AbortController | null = null
let detailController: AbortController | null = null
let queueRequestId = 0
let detailRequestId = 0

const decision = ref<{ action: DecisionAction; selected_snapshot_id: number | null; reason: string }>({
  action: 'select_snapshot',
  selected_snapshot_id: null,
  reason: '',
})
const filters = ref({ status: 'needs_review', player: '', game_date: '', conflict_type: '' })

const fmt = (value: number | null | undefined) => formatInt(value ?? 0)
const progressPercent = computed(() => {
  if (!overview.value?.canonical_groups) return 0
  return Math.round((overview.value.needs_review / overview.value.canonical_groups) * 100)
})
const progressLabel = computed(() => `${progressPercent.value}% 待处理`)

const conflictOptions = computed(() => overview.value?.conflict_types.map((item) => item.type) ?? [])

function cellValue(row: ReviewQueueItem, prop: string): string {
  const value = (row as unknown as Record<string, unknown>)[prop]
  return value === null || value === undefined ? '—' : String(value)
}

const queueColumns: TableColumn<ReviewQueueItem>[] = [
  { prop: 'player_name', label: '球员', minWidth: 150, formatter: (row) => rowPlayerName(row) },
  { prop: 'player_uid', label: 'UID', width: 100 },
  { prop: 'game_date', label: 'game_date', width: 110 },
  { prop: 'snapshot_count', label: '快照', width: 70, align: 'right' },
  { prop: 'conflict_types', label: '冲突类型', minWidth: 220 },
  { prop: 'status', label: '状态', width: 100 },
]

interface DiffRow {
  key: string
  label: string
  values: string[]
  changed: boolean
}

const coreFields: Array<{ key: keyof CanonicalDetail['snapshots'][number]; label: string; money?: boolean }> = [
  { key: 'ca', label: 'CA' },
  { key: 'pa', label: 'PA' },
  { key: 'wage', label: '工资', money: true },
  { key: 'market_value', label: '身价', money: true },
  { key: 'contract_end', label: '合同到期' },
  { key: 'club_name', label: '俱乐部' },
  { key: 'position', label: '位置' },
  { key: 'height_cm', label: '身高' },
  { key: 'foot', label: '惯用脚' },
  { key: 'source', label: '来源' },
  { key: 'reader_version', label: 'Reader 版本' },
  { key: 'game_build', label: '游戏构建' },
]

function display(value: unknown, money = false): string {
  if (value === null || value === undefined || value === '') return '—'
  if (money && typeof value === 'number') return formatMoney(value)
  return String(value)
}

const coreRows = computed<DiffRow[]>(() => {
  if (!detail.value) return []
  return coreFields.map((field) => {
    const values = detail.value!.snapshots.map((snapshot) => display(snapshot[field.key], field.money))
    return { key: String(field.key), label: field.label, values, changed: new Set(values).size > 1 }
  })
})

const attributeRows = computed<DiffRow[]>(() => {
  if (!detail.value) return []
  const byKey = new Map<string, { label: string; values: string[] }>()
  detail.value.snapshots.forEach((snapshot, index) => {
    for (const attribute of snapshot.attributes) {
      if (!byKey.has(attribute.key)) {
        byKey.set(attribute.key, { label: attribute.name_zh || attribute.name, values: detail.value!.snapshots.map(() => '—') })
      }
      byKey.get(attribute.key)!.values[index] = String(attribute.value)
    }
  })
  return [...byKey.entries()]
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([key, row]) => ({ key, label: row.label, values: row.values, changed: new Set(row.values).size > 1 }))
})

function statusLabel(status: string): string {
  return ({ resolved: '自动确认', resolved_auto: '自动确认', resolved_manual: '人工确认', needs_review: '待审核', excluded: '已排除', review_required: '需复核' } as Record<string, string>)[status] ?? status
}
function conflictLabel(type: string): string {
  return ({ ability_changed: '能力', contract_changed: '合同', valuation_changed: '身价', club_changed: '俱乐部', position_changed: '位置', physical_data_changed: '身体', missing_vs_present: '缺失/有值', source_changed: '来源', reader_version_changed: '读取器版本', mixed_changes: '混合变化' } as Record<string, string>)[type] ?? type
}
function actionLabel(action: string): string {
  return ({ select_snapshot: '选择快照', exclude_game_date: '排除日期', keep_pending: '保持待审' } as Record<string, string>)[action] ?? action
}

async function loadOverview(): Promise<void> {
  overviewController?.abort()
  const controller = new AbortController()
  overviewController = controller
  overviewLoading.value = true
  overviewError.value = null
  try {
    overview.value = await getGovernanceOverview({ signal: controller.signal })
  } catch (error) {
    const apiError = asApiError(error)
    if (apiError.isCanceled) return
    overviewError.value = apiError
    ElMessage.error(apiError.message)
  } finally {
    if (overviewController === controller) overviewLoading.value = false
  }
}

async function loadTrust(): Promise<void> {
  trustController?.abort()
  const controller = new AbortController()
  trustController = controller
  trustLoading.value = true
  trustError.value = null
  try {
    const result = await getDataTrust()
    // Unexpected/partial payloads must not break the governance page; show nothing instead.
    trust.value = Array.isArray(result?.metrics) ? result : null
  } catch (error) {
    const apiError = asApiError(error)
    if (apiError.isCanceled) return
    trustError.value = apiError
  } finally {
    if (trustController === controller) trustLoading.value = false
  }
}

async function loadQuality(): Promise<void> {
  qualityController?.abort()
  const controller = new AbortController()
  qualityController = controller
  qualityLoading.value = true
  qualityError.value = null
  try {
    const result = await getFieldQuality()
    quality.value = Array.isArray(result?.layers) ? result : null
  } catch (error) {
    const apiError = asApiError(error)
    if (apiError.isCanceled) return
    qualityError.value = apiError
  } finally {
    if (qualityController === controller) qualityLoading.value = false
  }
}

const QUALITY_STATUS: Record<FieldQualityStatus, { label: string; tone: 'success' | 'brand' | 'warning' | 'danger' | 'neutral' | 'info' }> = {
  VALID: { label: '已验证（结构）', tone: 'success' },
  PARTIAL: { label: '部分数据', tone: 'brand' },
  MISSING: { label: '数据缺失', tone: 'neutral' },
  NOT_READ: { label: '尚未读取', tone: 'warning' },
  INVALID: { label: '数据异常', tone: 'danger' },
  STALE: { label: '已过期', tone: 'warning' },
  NOT_APPLICABLE: { label: '不适用', tone: 'neutral' },
}
function qualityStatus(status: FieldQualityStatus) {
  return QUALITY_STATUS[status] ?? { label: status, tone: 'neutral' as const }
}

function rateLabel(available: number, total: number, rate: number | null): string {
  if (rate === null || !total) return '—'
  return `${(rate * 100).toFixed(1)}%（${formatInt(available)} / ${formatInt(total)}）`
}

async function reloadQueue(reset = false): Promise<void> {
  if (reset) page.value = 1
  queueController?.abort()
  const controller = new AbortController()
  queueController = controller
  const requestId = ++queueRequestId
  queueLoading.value = true
  queueError.value = null
  try {
    const response = await getReviewQueue(
      {
        status: filters.value.status === 'all' ? undefined : filters.value.status,
        player: filters.value.player || undefined,
        game_date: filters.value.game_date || undefined,
        conflict_type: filters.value.conflict_type || undefined,
        limit: pageSize.value,
        offset: (page.value - 1) * pageSize.value,
      },
      { signal: controller.signal },
    )
    if (requestId !== queueRequestId) return
    queue.value = response.items
    queueTotal.value = response.total
  } catch (error) {
    const apiError = asApiError(error)
    if (apiError.isCanceled || requestId !== queueRequestId) return
    queueError.value = apiError
  } finally {
    if (requestId === queueRequestId) queueLoading.value = false
  }
}

async function selectRow(row: ReviewQueueItem): Promise<void> {
  detailController?.abort()
  const controller = new AbortController()
  detailController = controller
  const requestId = ++detailRequestId
  try {
    const [nextDetail, nextHistory] = await Promise.all([
      getCanonicalDetail(row.id, { signal: controller.signal }),
      getReviewHistory(row.id, { signal: controller.signal }),
    ])
    if (requestId !== detailRequestId) return
    detail.value = nextDetail
    history.value = nextHistory.items
    decision.value = { action: 'select_snapshot', selected_snapshot_id: null, reason: '' }
  } catch (error) {
    const apiError = asApiError(error)
    if (apiError.isCanceled || requestId !== detailRequestId) return
    ElMessage.error(apiError.message)
  }
}

async function submitDecision(): Promise<void> {
  if (!detail.value) return
  if (!decision.value.reason.trim()) {
    ElMessage.warning('必须填写审核理由')
    return
  }
  if (decision.value.action === 'select_snapshot' && !decision.value.selected_snapshot_id) {
    ElMessage.warning('请选择一条快照')
    return
  }
  try {
    await ElMessageBox.confirm(
      `确认对 ${detail.value.canonical.player_name}（${detail.value.canonical.game_date}）执行“${actionLabel(decision.value.action)}”？`,
      '确认审核',
      { type: 'warning' },
    )
  } catch {
    return
  }
  submitting.value = true
  try {
    await submitReviewDecision(detail.value.canonical.id, {
      action: decision.value.action,
      selected_snapshot_id: decision.value.action === 'select_snapshot' ? decision.value.selected_snapshot_id : null,
      reason: decision.value.reason.trim(),
    })
    ElMessage.success('审核已记录')
    await Promise.all([loadOverview(), reloadQueue(), selectRow(detail.value.canonical)])
  } catch (error) {
    ElMessage.error(asApiError(error).message)
  } finally {
    submitting.value = false
  }
}

function resetFilters(): void {
  filters.value = { status: 'needs_review', player: '', game_date: '', conflict_type: '' }
  void reloadQueue(true)
}

function onPage(value: number): void { page.value = value; void reloadQueue() }
function onPageSize(value: number): void { pageSize.value = value; page.value = 1; void reloadQueue() }

async function reloadAll(): Promise<void> {
  loading.value = true
  try {
    await Promise.all([loadOverview(), loadTrust(), loadQuality(), reloadQueue()])
  } finally {
    loading.value = false
  }
}

function exportCsv(): void {
  const head = ['id', 'player_name', 'player_uid', 'game_date', 'snapshot_count', 'conflict_types', 'status', 'reason']
  const rows = queue.value.map((item) => [item.id, item.player_name, item.player_uid, item.game_date, item.snapshot_count, item.conflict_types.join('|'), item.status, item.reason])
  const escape = (value: unknown) => `"${String(value ?? '').replaceAll('"', '""')}"`
  const csv = [head, ...rows].map((row) => row.map(escape).join(',')).join('\r\n')
  const blob = new Blob([`\ufeff${csv}`], { type: 'text/csv;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `canonical-review-${new Date().toISOString().slice(0, 10)}.csv`
  link.click()
  URL.revokeObjectURL(url)
}

watch(() => session.activeSaveId, () => {
  detail.value = null
  history.value = []
  void reloadAll()
})
onMounted(() => { void reloadAll() })
onBeforeUnmount(() => {
  overviewController?.abort()
  trustController?.abort()
  qualityController?.abort()
  queueController?.abort()
  detailController?.abort()
})
</script>

<style scoped>
.governance { display: flex; flex-direction: column; gap: var(--sm-space-4); }
.governance__kpis { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: var(--sm-space-3); }
.governance__progress { display: flex; flex-direction: column; gap: 10px; }
.governance__progress-head { display: flex; justify-content: space-between; color: var(--sm-text-2); font-size: var(--sm-fs-sm); }
.governance__types { display: flex; flex-wrap: wrap; gap: 6px; }
.governance__filters { display: flex; flex-wrap: wrap; gap: 8px; padding: 0 var(--sm-space-3) var(--sm-space-3); }
.governance__tag { margin-right: 4px; }
.governance__detail-meta { display: flex; flex-wrap: wrap; gap: 16px; padding: 0 var(--sm-space-4) var(--sm-space-3); color: var(--sm-text-2); font-size: var(--sm-fs-sm); }
.governance__subhead { margin: var(--sm-space-3) var(--sm-space-4) 8px; font-size: var(--sm-fs-sm); color: var(--sm-text-2); }
.governance__diff-scroll { overflow: auto; max-height: 360px; margin: 0 var(--sm-space-4); border: 1px solid var(--sm-border); border-radius: var(--sm-radius-md); }
.governance__diff { width: 100%; border-collapse: collapse; font-size: var(--sm-fs-sm); }
.governance__diff th, .governance__diff td { padding: 6px 10px; border-bottom: 1px solid var(--sm-border); text-align: left; white-space: nowrap; }
.governance__diff thead th { position: sticky; top: 0; z-index: 1; background: var(--sm-surface-2); color: var(--sm-text-2); font-size: var(--sm-fs-xs); }
.governance__diff-row--changed th, .governance__diff-cell--changed { background: rgba(210, 150, 60, 0.12); }
.governance__review { margin: var(--sm-space-4); padding: var(--sm-space-3); border: 1px solid var(--sm-border); border-radius: var(--sm-radius-md); background: var(--sm-surface-2); }
.governance__reason { margin-top: 10px; max-width: 780px; }
.governance__submit { display: flex; align-items: center; gap: 12px; margin-top: 10px; }
.governance__history { margin: 0 var(--sm-space-4); font-size: var(--sm-fs-sm); color: var(--sm-text-2); }
.governance__history ul { margin: 0; padding-left: 18px; }
.governance__timeline { width: calc(100% - var(--sm-space-8)); margin: 0 var(--sm-space-4) var(--sm-space-4); border-collapse: collapse; font-size: var(--sm-fs-sm); }
.governance__timeline th, .governance__timeline td { padding: 6px 10px; border-bottom: 1px solid var(--sm-border); text-align: left; }
.governance__trust-scroll { overflow: auto; }
.governance__trust { width: 100%; border-collapse: collapse; font-size: var(--sm-fs-sm); }
.governance__trust th, .governance__trust td { padding: 6px 10px; border-bottom: 1px solid var(--sm-border); text-align: left; vertical-align: top; }
.governance__trust thead th { background: var(--sm-surface-2); color: var(--sm-text-2); font-size: var(--sm-fs-xs); }
.governance__trust tbody th { font-weight: var(--sm-fw-medium); white-space: nowrap; }
.governance__trust-detail { color: var(--sm-text-2); min-width: 260px; }
.governance__trust-notes { margin: var(--sm-space-3) 0 0; padding-left: 18px; color: var(--sm-text-2); font-size: var(--sm-fs-sm); }
.governance__muted { color: var(--sm-text-3); font-size: var(--sm-fs-sm); }
.governance__quality-denominators { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: var(--sm-space-3); }
.governance__quality-layer + .governance__quality-layer { margin-top: var(--sm-space-4); }
.governance__quality-title { margin: 0 0 var(--sm-space-2); font-size: var(--sm-fs-sm); color: var(--sm-text-1); }
@media (max-width: 1100px) { .governance__kpis { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
</style>
