/**
 * 球员发展：成长曲线、成长速率、发展建议与潜力区间（区间与等级，不是精确 CA 预测）。
 */

<script setup lang="ts">
import { computed, defineAsyncComponent, onMounted, ref } from 'vue'
import type { EChartsOption } from 'echarts'
import { asApiError, type ApiError } from '../api/client'
import { getDevelopmentBoard, getGrowthProfile } from '../api/development'
import { getDataTrust } from '../api/trust'
import ChartCard from '../components/ChartCard.vue'
import DataTable from '../components/DataTable.vue'
const EChart = defineAsyncComponent(() => import('../components/EChart.vue'))
import EmptyState from '../components/EmptyState.vue'
import ErrorState from '../components/ErrorState.vue'
import InsightPanel from '../components/InsightPanel.vue'
import KpiCard from '../components/KpiCard.vue'
import LoadingBlock from '../components/LoadingBlock.vue'
import PageHeader from '../components/PageHeader.vue'
import SectionCard from '../components/SectionCard.vue'
import StatHeader from '../components/StatHeader.vue'
import StatStrip from '../components/StatStrip.vue'
import AppTag from '../components/AppTag.vue'
import TrustBadge from '../components/TrustBadge.vue'
import { useSessionStore } from '../stores/session'
import type { DevelopmentBoardRow, GrowthPoint, GrowthProfile } from '../types/development'
import type { TableColumn } from '../types/table'
import type { TrustMetric } from '../types/trust'
import type { InsightItem } from '../types/ui'
import { CHART_COLORS } from '../utils/chart'
import { EMPTY, displayText, formatDecimal, formatInt, formatMoney, playerDisplayName } from '../utils/format'
import { positionLabel } from '../utils/labels'

const session = useSessionStore()

const board = ref<DevelopmentBoardRow[]>([])
const boardTotal = ref(0)
const algorithmVersion = ref('')
const boardLoading = ref(false)
const boardError = ref<ApiError | null>(null)
const minAge = ref(23)

const profile = ref<GrowthProfile | null>(null)
const profileLoading = ref(false)
const profileError = ref<ApiError | null>(null)
const selectedId = ref<number | null>(null)

/** Global growth-trust metric: how many players can actually produce a growth conclusion. */
const growthTrust = ref<TrustMetric | null>(null)

async function loadTrust(): Promise<void> {
  try {
    const summary = await getDataTrust()
    growthTrust.value = Array.isArray(summary?.metrics)
      ? (summary.metrics.find((metric) => metric.key === 'growth') ?? null)
      : null
  } catch {
    // The trust strip is advisory; a failure here must not block the development page.
    growthTrust.value = null
  }
}

/** Growth chart: CA and PA over the observed snapshots. */
const growthOption = computed<EChartsOption | null>(() => {
  const points = profile.value?.points ?? []
  if (points.length === 0) return null
  const labels = points.map((point) => point.date)
  return {
    animationDuration: 240,
    grid: { left: 8, right: 16, top: 28, bottom: 24, containLabel: true },
    legend: {
      bottom: 0,
      icon: 'roundRect',
      itemWidth: 10,
      itemHeight: 10,
      textStyle: { color: '#475569', fontSize: 11 },
    },
    tooltip: { trigger: 'axis', confine: true },
    xAxis: {
      type: 'category',
      data: labels,
      axisLabel: { color: '#64748b', fontSize: 11 },
      axisLine: { lineStyle: { color: '#e5eaf1' } },
      axisTick: { show: false },
    },
    yAxis: {
      type: 'value',
      name: 'CA / PA',
      nameTextStyle: { color: '#64748b', fontSize: 11 },
      axisLabel: { color: '#64748b', fontSize: 11 },
      splitLine: { lineStyle: { color: '#eef2f7' } },
    },
    series: [
      {
        name: 'CA',
        type: 'line',
        symbolSize: 5,
        connectNulls: true,
        data: points.map((point) => point.ca),
        lineStyle: { width: 2, color: CHART_COLORS.ca },
        itemStyle: { color: CHART_COLORS.ca },
      },
      {
        name: 'PA',
        type: 'line',
        symbolSize: 4,
        connectNulls: true,
        data: points.map((point) => point.pa),
        lineStyle: { width: 2, color: CHART_COLORS.pa, type: 'dashed' },
        itemStyle: { color: CHART_COLORS.pa },
      },
    ],
  }
})

const boardColumns: TableColumn<DevelopmentBoardRow>[] = [
  { prop: 'name', label: '球员', minWidth: 150, formatter: (row) => playerDisplayName(row.player) },
  { prop: 'age', label: '年龄', width: 64, align: 'right', formatter: (row) => displayText(row.player.age) },
  { prop: 'position', label: '位置', width: 92, formatter: (row) => positionLabel(row.player.position) },
  {
    prop: 'overall',
    label: '月均成长',
    width: 104,
    align: 'right',
    formatter: (row) => (row.overall_per_month === null ? EMPTY : formatDecimal(row.overall_per_month, 2)),
  },
  {
    prop: 'recent',
    label: '最近区间',
    width: 104,
    align: 'right',
    formatter: (row) => (row.recent_per_month === null ? EMPTY : formatDecimal(row.recent_per_month, 2)),
  },
  { prop: 'ca_delta', label: 'CA 变化', width: 92, align: 'right', formatter: (row) => displayText(row.ca_delta) },
  {
    prop: 'classification',
    label: '成长分类',
    width: 96,
    formatter: (row) => classificationLabel(row.classification),
  },
  { prop: 'outlook', label: '潜力判断', width: 148, formatter: (row) => row.outlook.label },
  { prop: 'advice', label: '建议', minWidth: 180, formatter: (row) => row.advice_top?.action ?? EMPTY },
]

const pointColumns: TableColumn<GrowthPoint>[] = [
  { prop: 'date', label: '日期', width: 104 },
  { prop: 'age', label: '年龄', width: 64, align: 'right', formatter: (row) => displayText(row.age) },
  { prop: 'ca', label: 'CA', width: 64, align: 'right', formatter: (row) => displayText(row.ca) },
  { prop: 'pa', label: 'PA', width: 64, align: 'right', formatter: (row) => displayText(row.pa) },
  { prop: 'market_value', label: '身价', width: 110, align: 'right', formatter: (row) => formatMoney(row.market_value) },
  { prop: 'minutes_played', label: '出场分钟', width: 96, align: 'right', formatter: (row) => displayText(row.minutes_played) },
  { prop: 'ca_delta', label: 'CA 变化', width: 92, align: 'right', formatter: (row) => displayText(row.ca_delta) },
  { prop: 'change_label', label: '主要变化', minWidth: 140 },
]

/** 区间变化：仅重排后端返回的成长区间字段，不做重新计算。 */
const intervalItems = computed(() =>
  (profile.value?.rates.intervals ?? []).map((interval) => ({
    label: `${interval.from} → ${interval.to}`,
    value: interval.per_month === null ? EMPTY : formatDecimal(interval.per_month, 2),
    hint: `${interval.months ?? EMPTY} 个月 · CA ${displayText(interval.ca_delta)}`,
  })),
)

/** Growth classification labels, matching the backend threshold rules. */
function classificationLabel(value: string): string {
  return (
    {
      fast: '快速成长',
      steady: '稳定成长',
      flat: '停滞',
      declining: '下滑',
      unknown: '数据不足',
    }[value] ?? value
  )
}

/** Rows with a clearly positive trend among the loaded page. */
const growingRows = computed(() =>
  board.value.filter((row) => row.classification === 'fast' || row.classification === 'steady'),
)

/** Rows that are flat or declining among the loaded page. */
const stalledRows = computed(() =>
  board.value.filter(
    (row) => row.classification === 'flat' || row.classification === 'declining' || row.outlook.band === 'stalled',
  ),
)

/** Young players with an on-track / close outlook band among the loaded page. */
const focusRows = computed(() =>
  board.value.filter(
    (row) => (row.player.age ?? 99) <= 21 && (row.outlook.band === 'on_track' || row.outlook.band === 'close'),
  ),
)

/** Observed window of the selected player's snapshots; `—` when no profile is loaded. */
const sampleWindow = computed(() => {
  const points = profile.value?.points ?? []
  if (points.length === 0) return EMPTY
  return `${points[0].date} → ${points[points.length - 1].date}`
})

/** Compact counters above the table. Counts are marked as the loaded page, not the whole save. */
const summaryStats = computed(() => [
  { label: '可分析球员', value: `${formatInt(boardTotal.value)} 名`, hint: `至少 2 个游戏日期 · 年龄 ≤ ${minAge.value}` },
  { label: '成长中', value: `${formatInt(growingRows.value.length)} 名`, hint: '当前展示行内' },
  { label: '停滞 / 下滑', value: `${formatInt(stalledRows.value.length)} 名`, hint: '当前展示行内' },
  { label: '21 岁以下重点', value: `${formatInt(focusRows.value.length)} 名`, hint: '潜力判断为达标或接近' },
])

function playerRate(row: DevelopmentBoardRow): string {
  return row.overall_per_month === null ? EMPTY : `${formatDecimal(row.overall_per_month, 2)} CA/月`
}

/** First-screen conclusions: coverage, fastest growth, stagnation and focus players. */
const insights = computed<InsightItem[]>(() => {
  const items: InsightItem[] = []
  items.push({
    label: '覆盖与规模',
    text: `共 ${formatInt(boardTotal.value)} 名球员在两个以上游戏日期有观测（年龄 ≤ ${minAge.value} 岁），当前展示成长最快的前 ${formatInt(board.value.length)} 名；样本时间窗 ${sampleWindow.value}（选中球员）。`,
  })
  items.push({
    label: '成长最快',
    text:
      growingRows.value.length > 0
        ? growingRows.value
            .slice(0, 3)
            .map((row) => `${row.player.name}（${playerRate(row)}）`)
            .join('、')
        : '当前展示中没有判定为成长中的球员。',
    tone: growingRows.value.length > 0 ? 'success' : 'neutral',
  })
  items.push({
    label: '停滞或下滑',
    text:
      stalledRows.value.length > 0
        ? `${stalledRows.value
            .slice(0, 3)
            .map((row) => `${row.player.name}（${classificationLabel(row.classification)}，CA ${displayText(row.ca_delta)}）`)
            .join('、')}；建议复核出场时间与训练环境。`
        : '当前展示中没有判定为停滞或下滑的球员。',
    tone: stalledRows.value.length > 0 ? 'warning' : 'neutral',
  })
  items.push({
    label: '重点关注',
    text:
      focusRows.value.length > 0
        ? focusRows.value
            .slice(0, 3)
            .map((row) => `${row.player.name}（${row.player.age ?? EMPTY} 岁 · ${row.outlook.label}）`)
            .join('、')
        : '当前展示中没有 21 岁以下、潜力判断达标或接近的球员。',
    tone: 'info',
  })
  items.push({
    label: '下一步',
    text: '点击表格任意球员查看成长曲线、建议与潜力区间；同步新的快照后，“最近区间”会反映最新变化。',
  })
  return items
})

/** Facts shown when the board has no analysable players; never fabricates a snapshot count. */
const emptyFacts = computed(() => [
  { label: '可分析球员', value: `${formatInt(boardTotal.value)} 名` },
  { label: '快照要求', value: '同一球员至少 2 个游戏日期' },
  { label: '当前年龄上限', value: `≤ ${minAge.value} 岁` },
])

/** Backend-provided reason when the board is empty (single game date, no snapshots, …). */
const boardReason = ref<{ code: string; message: string } | null>(null)
const emptyDescription = computed(
  () =>
    boardReason.value?.message ??
    '成长速率需要同一球员在两个以上游戏日期的真实快照；同一游戏日的重复扫描只算一个观测点，不会生成成长结论。',
)

/** Request guards: a stale response must not overwrite a newer board/profile. */
let boardSeq = 0
let profileSeq = 0

/** Load the development board. */
async function loadBoard(): Promise<void> {
  const seq = ++boardSeq
  boardLoading.value = true
  boardError.value = null
  try {
    const result = await getDevelopmentBoard(session.activeSaveId ?? undefined, 30, minAge.value)
    if (seq !== boardSeq) return
    board.value = result.items ?? []
    boardTotal.value = result.total ?? board.value.length
    boardReason.value = result.empty_reason ?? null
    algorithmVersion.value = result.algorithm_version ?? ''
    if (selectedId.value === null && board.value.length > 0) {
      await select(board.value[0].player.instance_id)
    } else if (selectedId.value !== null) {
      await loadProfile(selectedId.value)
    }
  } catch (caught) {
    if (seq !== boardSeq) return
    // Keep the last successful board on screen; the error banner explains the failed refresh.
    boardError.value = asApiError(caught)
  } finally {
    if (seq === boardSeq) boardLoading.value = false
  }
}

/** Load one player's growth profile. */
async function loadProfile(instanceId: number): Promise<void> {
  const seq = ++profileSeq
  profileLoading.value = true
  profileError.value = null
  try {
    const result = await getGrowthProfile(instanceId)
    if (seq !== profileSeq) return
    profile.value = result
  } catch (caught) {
    if (seq !== profileSeq) return
    profileError.value = asApiError(caught)
    profile.value = null
  } finally {
    if (seq === profileSeq) profileLoading.value = false
  }
}

/** Select a board row and load its profile. */
async function select(instanceId: number): Promise<void> {
  selectedId.value = instanceId
  await loadProfile(instanceId)
}

/** Confidence label of one piece of advice. */
function confidenceLabel(value: string): string {
  return { high: '高置信', medium: '中等', low: '参考', none: '无' }[value] ?? value
}

onMounted(() => {
  void loadBoard()
  void loadTrust()
})
</script>

<template>
  <div class="sm-page">
    <PageHeader
      icon="development"
      title="球员发展"
      description="跟踪球员成长变化，发现培养机会和发展风险。"
    >
      <template #actions>
        <el-input-number v-model="minAge" :min="14" :max="45" size="small" controls-position="right" />
        <span class="sm-text-2xs sm-text-faint">年龄上限</span>
        <el-button size="small" :loading="boardLoading" @click="loadBoard">刷新</el-button>
      </template>
    </PageHeader>

    <div v-if="growthTrust" class="dev-trust" data-testid="development-trust">
      <TrustBadge :state="growthTrust.state" />
      <span class="dev-trust__text">
        成长结论覆盖 {{ formatInt(growthTrust.available ?? 0) }} / {{ formatInt(growthTrust.total ?? 0) }} 名球员（需至少 2 个观测日期）
      </span>
      <span class="dev-trust__detail">{{ growthTrust.detail }}</span>
    </div>

    <ErrorState
      v-if="boardError"
      :error="boardError"
      title="成长数据加载失败"
      :retained="board.length > 0"
      @retry="loadBoard"
    />
    <InsightPanel
      v-if="boardTotal > 0 || board.length > 0"
      title="成长结论"
      subtitle="先看规模、成长最快、停滞与重点关注，再进入完整列表与单人曲线"
      tone="info"
      badge="规则生成"
      :items="insights"
      :footnote="`成长分类阈值来自后端确定性规则；算法版本 ${algorithmVersion || EMPTY}。没有快照的球员不会出现在榜单中。`"
    />
    <StatStrip v-if="boardTotal > 0 || board.length > 0" :items="summaryStats" />

    <SectionCard
      v-if="!boardError || board.length > 0"
      title="成长排行"
      :subtitle="`共 ${formatInt(boardTotal)} 名可分析球员，当前展示前 ${formatInt(board.length)} 名`"
    >
      <LoadingBlock v-if="boardLoading && board.length === 0" :rows="3" label="正在计算成长速率…" />
      <DataTable
        v-else
        :columns="boardColumns"
        :rows="board"
        :row-key="(row) => String(row.player.instance_id)"
        clickable
        @row-click="(row) => select(row.player.instance_id)"
      >
        <template #empty>
          <EmptyState
            variant="insufficient"
            title="还没有可分析的成长样本"
            :description="emptyDescription"
            :facts="emptyFacts"
            next-step="在「游戏数据」同步带时间点的扫描；已有快照但样本偏少时，可放宽上方年龄上限后重试。"
          >
            <router-link to="/data"><el-button size="small" type="primary">同步游戏数据</el-button></router-link>
            <el-button size="small" @click="loadBoard">重新加载</el-button>
          </EmptyState>
        </template>
      </DataTable>
    </SectionCard>

    <template v-if="profile">
      <section class="sm-grid sm-grid--kpi">
        <KpiCard
          label="月均成长"
          :value="profile.rates.overall_per_month === null ? EMPTY : formatDecimal(profile.rates.overall_per_month, 2)"
          :hint="`分类 ${profile.rates.classification} · 样本 ${profile.rates.sample_size ?? 0} 个区间`"
          :tone="(profile.rates.overall_per_month ?? 0) > 0 ? 'accent' : 'warn'"
        />
        <KpiCard
          label="最近区间"
          :value="profile.rates.recent_per_month === null ? EMPTY : formatDecimal(profile.rates.recent_per_month, 2)"
          hint="最后一次快照之间的变化"
        />
        <KpiCard label="潜力判断" :value="profile.outlook.label" :hint="`概率 ${profile.outlook.probability ?? EMPTY}`" />
        <KpiCard
          label="外推区间"
          :value="
            profile.outlook.projected_low === null
              ? EMPTY
              : `${formatDecimal(profile.outlook.projected_low, 0)} – ${formatDecimal(profile.outlook.projected_high, 0)}`
          "
          :hint="`到 ${profile.outlook.horizon_age ?? 24} 岁的 CA 区间`"
        />
      </section>

      <div class="sm-grid sm-grid--wide-left">
        <ChartCard :title="`${profile.player.name} 成长曲线`" subtitle="CA 与 PA 随快照的变化">
          <ErrorState v-if="profileError" :error="profileError" title="球员成长加载失败" @retry="loadProfile(selectedId as number)" />
          <LoadingBlock v-else-if="profileLoading" :rows="3" />
          <EChart v-else-if="growthOption" :option="growthOption" height="300px" aria-label="球员 CA 与 PA 成长曲线" />
          <EmptyState v-else title="没有快照" description="该球员没有任何历史快照" />
        </ChartCard>

        <SectionCard title="发展建议" subtitle="每条建议都给出依据与置信度">
          <ul class="dev__advice">
            <li v-for="item in profile.advice" :key="item.action">
              <div class="sm-row sm-row--between">
                <strong>{{ item.action }}</strong>
                <AppTag tag="unknown" :label="confidenceLabel(item.confidence)" tone="info" />
              </div>
              <p class="sm-text-xs sm-text-2">{{ item.reason }}</p>
              <p class="sm-text-2xs sm-text-faint">{{ item.evidence.join('；') }}</p>
            </li>
          </ul>
          <p class="sm-text-2xs sm-text-faint dev__rationale">{{ profile.outlook.rationale }}</p>
        </SectionCard>
      </div>

      <SectionCard title="成长记录" subtitle="每次快照的年龄、能力、身价与主要变化">
        <StatHeader
          v-if="intervalItems.length > 0"
          class="dev__deltas"
          :items="intervalItems"
          :footnote="profile.rates.formula ?? ''"
        />
        <DataTable :columns="pointColumns" :rows="profile.points" row-key="snapshot_id" dense :show-pagination="false" />
        <el-alert
          v-if="profile.data_gaps.length > 0"
          class="dev__gaps"
          type="warning"
          :closable="false"
          show-icon
          title="数据缺口"
        >
          <ul class="dev__list">
            <li v-for="gap in profile.data_gaps" :key="gap">{{ gap }}</li>
          </ul>
        </el-alert>
      </SectionCard>
    </template>

    <EmptyState
      v-else-if="!boardLoading && board.length > 0"
      title="选择一名球员"
      description="点击上方表格中的球员查看成长曲线、建议与潜力区间"
    />
  </div>
</template>

<style scoped>
.dev-trust {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--sm-space-2);
  padding: var(--sm-space-2) var(--sm-space-3);
  border: 1px solid var(--sm-border);
  border-radius: var(--sm-radius-md);
  background: var(--sm-surface-2);
  font-size: var(--sm-fs-sm);
  color: var(--sm-text-2);
}

.dev-trust__text {
  color: var(--sm-text-primary);
  font-weight: var(--sm-fw-medium);
}

.dev-trust__detail {
  color: var(--sm-text-3);
  font-size: var(--sm-fs-xs);
}

.dev__advice {
  margin: 0;
  padding: 0;
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: var(--sm-space-3);
}

.dev__advice li {
  padding: var(--sm-space-2) var(--sm-space-3);
  border: 1px solid var(--sm-border);
  border-left: 2px solid rgba(52, 120, 246, 0.3);
  border-radius: var(--sm-radius-md);
  background:
    linear-gradient(140deg, rgba(52, 120, 246, 0.05), transparent 60%),
    var(--sm-surface-2);
}

.dev__advice strong {
  color: var(--sm-text);
  font-weight: var(--sm-fw-semibold);
}

.dev__deltas {
  margin-bottom: var(--sm-space-4);
}

.dev__rationale {
  margin-top: var(--sm-space-3);
  line-height: 1.7;
}

.dev__gaps {
  margin-top: var(--sm-space-3);
}

.dev__list {
  margin: 0;
  padding-left: var(--sm-space-4);
  font-size: var(--sm-fs-xs);
  line-height: 1.6;
}
</style>
