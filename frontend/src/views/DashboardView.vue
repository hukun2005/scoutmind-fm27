/**
 * 首页：几秒钟内看清球队现状。
 *
 * 页面只回答四个问题：我是谁（存档/俱乐部/连接）、阵容怎么样、哪里有问题、下一步去哪。
 * 图表、覆盖度、导入明细等低频内容收进「更多数据洞察」，能力不删除但默认不占用主视线。
 * 所有数值来自后端接口；缺失显示为 —，无数据时给出明确引导，不使用演示或硬编码数据。
 */

<script setup lang="ts">
import { computed, defineAsyncComponent, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { asApiError, type ApiError } from '../api/client'
import { getOverview } from '../api/analytics'
import { getDataHubStatus } from '../api/datahub'
import { listImports } from '../api/imports'
import { listPlayers } from '../api/players'
import { getHiddenValue } from '../api/recruitment'
import { getSquadOverview } from '../api/squad'
import { getTransferStats, listTransfers } from '../api/transfers'
import AppIcon from '../components/AppIcon.vue'
import ChartCard from '../components/ChartCard.vue'
import ClubBadge from '../components/ClubBadge.vue'
import CoverageBar from '../components/CoverageBar.vue'
import DataTable from '../components/DataTable.vue'
// 首页先渲染简报与卡片，图表库在图表真正挂载时才下载。
const EChart = defineAsyncComponent(() => import('../components/EChart.vue'))
import EmptyState from '../components/EmptyState.vue'
import ErrorState from '../components/ErrorState.vue'
import KpiCard from '../components/KpiCard.vue'
import PageHeader from '../components/PageHeader.vue'
import SectionCard from '../components/SectionCard.vue'
import StatStrip from '../components/StatStrip.vue'
import TransferFlowCard from '../components/TransferFlowCard.vue'
import TrustBadge from '../components/TrustBadge.vue'
import type { OverviewResponse } from '../types/analytics'
import type { DataHubStatus } from '../types/datahub'
import type { ImportJob } from '../types/imports'
import type { PlayerSummary } from '../types/players'
import type { HiddenValueResponse } from '../types/recruitment'
import type { ContractEntry, SquadOverview } from '../types/squad'
import type { TableColumn } from '../types/table'
import type { Transfer, TransferStatsResponse } from '../types/transfers'
import { useSessionStore } from '../stores/session'
import {
  buildAgeDistribution,
  buildFeeHistogram,
  buildPositionDistribution,
  buildSquadRadar,
  buildTrendChart,
} from '../utils/chart'
import {
  EMPTY,
  displayText,
  formatDate,
  formatDateTime,
  formatDecimal,
  formatInt,
  formatMoney,
  formatMoneyFor,
  formatPercent,
  rowPlayerName,
} from '../utils/format'
import PlayerName from '../components/PlayerName.vue'
import {
  coverageLabel,
  importStatusLabel,
  sourceLabel,
  transferStatusLabel,
  transferTypeLabel,
} from '../utils/labels'

const session = useSessionStore()
const router = useRouter()

const overview = ref<OverviewResponse | null>(null)
const overviewLoading = ref(false)
const overviewError = ref<ApiError | null>(null)

const imports = ref<ImportJob[]>([])
const importsLoading = ref(false)
const importsError = ref<ApiError | null>(null)

const stats = ref<TransferStatsResponse | null>(null)
const statsLoading = ref(false)
const statsError = ref<ApiError | null>(null)

const squad = ref<SquadOverview | null>(null)
const squadLoading = ref(false)
const squadError = ref<ApiError | null>(null)

const topPlayers = ref<PlayerSummary[]>([])
const topPlayersLoading = ref(false)
const topPlayersError = ref<ApiError | null>(null)

const recentTransfers = ref<Transfer[]>([])
const transfersLoading = ref(false)
const transfersError = ref<ApiError | null>(null)

const hub = ref<DataHubStatus | null>(null)

const opportunities = ref<HiddenValueResponse | null>(null)
const oppLoading = ref(false)

/** 俱乐部名称：用于首屏标题，缺省时回退到分析员口吻。 */
const clubName = computed(() => squad.value?.club?.name ?? '球队总览')

/** 当前存档的联赛与游戏版本。 */
const leagueLine = computed(() => {
  const league = squad.value?.club?.league
  const version = session.activeSave?.game_version
  const parts = [league, version ? `游戏版本 ${version}` : null].filter(Boolean)
  return parts.length > 0 ? parts.join(' · ') : '联赛与游戏版本未知'
})

/** AI 简报：全部来自当前存档真实字段，界面明确标注为规则生成。 */
const briefing = computed<
  Array<{ key: string; label: string; title: string; detail: string; to?: string; tone: 'info' | 'warn' | 'danger' }>
>(() => {
  const current = squad.value
  const rows: Array<{ key: string; label: string; title: string; detail: string; to?: string; tone: 'info' | 'warn' | 'danger' }> = []
  if (!current) return rows

  const weakestSlot = current.weakness[0]
  rows.push({
    key: 'problem',
    label: '最大问题',
    title: weakestSlot ? `${weakestSlot.slot_name} 人手不足` : '未发现明显短板',
    detail: weakestSlot
      ? `现有 ${weakestSlot.count} 人，模板要求 ${weakestSlot.required} 人。${weakestSlot.suggestion}`
      : '当前阵容每个位置都达到最低人数要求。',
    to: '/squad',
    tone: weakestSlot && weakestSlot.severity >= 2 ? 'danger' : 'warn',
  })

  const top = opportunities.value?.items?.[0]
  rows.push({
    key: 'opportunity',
    label: '引援机会',
    title: top ? top.player.name : '暂无可用引援机会',
    detail: top
      ? `${top.player.club ?? '俱乐部未知'} · ${top.rule_label}。${top.evidence[0] ?? ''}`
      : '需要更多带身价、年龄与合同的扫描数据后，才会生成可追溯的引援机会。',
    to: '/recruitment',
    tone: top ? 'info' : 'warn',
  })

  rows.push({
    key: 'contract',
    label: '合同风险',
    title:
      current.contracts.at_risk_count > 0
        ? `${formatInt(current.contracts.at_risk_count)} 名球员合同已到期或 6 个月内到期`
        : '近期没有合同到期风险',
    detail:
      current.contracts.at_risk_names.slice(0, 4).join('、') ||
      (current.contracts.at_risk_count > 0 ? '到期名单未返回姓名。' : '按当前合同到期日计算。'),
    to: '/squad',
    tone: current.contracts.at_risk_count > 0 ? 'warn' : 'info',
  })

  const watch = current.succession[0]?.player ?? topPlayers.value[0] ?? null
  rows.push({
    key: 'watch',
    label: '值得关注球员',
    title: watch ? watch.name : '暂无可用球员',
    detail: watch
      ? current.succession[0]
        ? current.succession[0].verdict
        : `当前能力 ${watch.ca ?? EMPTY} · 潜力 ${watch.pa ?? EMPTY}`
      : '导入球员数据后，这里会列出最值得跟踪的球员。',
    to: watch ? `/players/${watch.instance_id}` : '/players',
    tone: 'info',
  })

  const next = weakestSlot
    ? `优先补强 ${weakestSlot.slot_name}，并核对合同到期主力。`
    : '继续同步游戏数据，保持阵容与转会样本最新。'
  rows.push({
    key: 'next',
    label: '下一步',
    title: next,
    detail: weakestSlot
      ? '点击右侧进入引援机会，系统会按同一套确定性规则给出候选与理由。'
      : '也可以在 AI 足球总监中提出更具体的问题。',
    to: weakestSlot ? `/recruitment?slot=${encodeURIComponent(weakestSlot.slot)}` : '/director',
    tone: 'info',
  })

  return rows
})

/** 本队是否可分析。 */
const squadAvailable = computed(() => (squad.value?.squad_size ?? 0) > 0)

/** 默认存档是否真的有球员：用于区分「还没导入」与「导入后为空」。 */
const hasPlayers = computed(() => (overview.value?.players ?? 0) > 0 || topPlayers.value.length > 0)

/** 游戏连接状态：优先使用数据中心的真实进程检测，其次退回数据来源。 */
const connection = computed<{ text: string; tone: 'ok' | 'idle' | 'warn' }>(() => {
  const game = hub.value?.game
  if (game) {
    if (game.running) return { text: game.version ? `游戏已连接 · ${game.version}` : '游戏已连接', tone: 'ok' }
    if (game.detected) return { text: '游戏未启动', tone: 'idle' }
    return { text: '未检测到游戏', tone: 'warn' }
  }
  if (session.hasRealScanData) return { text: '已有扫描数据', tone: 'ok' }
  return { text: '尚未导入数据', tone: 'idle' }
})

/** 需要关注的合同。 */
const contracts = computed(() => squad.value?.contracts ?? null)

/** 全部合同分桶球员；用于球队身价与合同风险，不重新估算缺失值。 */
const contractEntries = computed<ContractEntry[]>(() => {
  const buckets = squad.value?.contracts?.buckets ?? {}
  return Object.values(buckets).flat()
})

/** 球队身价：仅累加有身价的球员，缺失人数单独说明，不按 0 补齐。 */
const teamValue = computed<{ total: number | null; known: number; totalPlayers: number }>(() => {
  const rows = contractEntries.value
  const values = rows
    .map((row) => row.market_value)
    .filter((value): value is number => typeof value === 'number' && Number.isFinite(value))
  return {
    total: values.length > 0 ? values.reduce((sum, value) => sum + value, 0) : null,
    known: values.length,
    totalPlayers: rows.length,
  }
})

/** 合同风险：到期日直接来自游戏字段，风险等级按分桶给出，不推断具体月数。 */
const contractRiskRows = computed(() => {
  const buckets = squad.value?.contracts?.buckets ?? {}
  const levels: Array<{ key: string; label: string; tone: 'danger' | 'warning' }> = [
    { key: 'expired', label: '已到期', tone: 'danger' },
    { key: '6m', label: '6 个月内', tone: 'danger' },
    { key: '12m', label: '12 个月内', tone: 'warning' },
  ]
  return levels.flatMap((level) =>
    (buckets[level.key] ?? []).map((entry) => ({
      ...entry,
      riskLabel: level.label,
      tone: level.tone,
    })),
  )
})

const contractRiskTop = computed(() =>
  contractRiskRows.value
    .slice()
    .sort((left, right) => String(left.contract_end ?? '').localeCompare(String(right.contract_end ?? '')))
    .slice(0, 5),
)

/** 合同条目没有位置字段：从阵容深度表按球员实例 ID 建立真实位置映射。 */
const positionById = computed(() => {
  const map = new Map<number, string | null>()
  for (const row of squad.value?.depth ?? []) {
    for (const player of row.players ?? []) {
      map.set(player.instance_id, player.position ?? row.slot_name ?? null)
    }
  }
  return map
})

function positionOf(instanceId: number): string {
  return positionById.value.get(instanceId) ?? EMPTY
}

/** 转会方向：只有当前俱乐部字段真实匹配时才标记新援 / 出售。 */
function transferDirection(row: Transfer): string {
  const club = squad.value?.club?.name
  if (club && row.to_club === club) return '新援'
  if (club && row.from_club === club) return '出售'
  return transferTypeLabel(row.transfer_type, row.source)
}

function transferTone(row: Transfer): 'in' | 'out' | 'neutral' {
  const club = squad.value?.club?.name
  if (club && row.to_club === club) return 'in'
  if (club && row.from_club === club) return 'out'
  return 'neutral'
}

/** 首页锚点页签：点击滚动到对应区域，不使用虚假的第二套路由。 */
const dashboardTab = ref<'overview' | 'squad' | 'transfers' | 'ai'>('overview')
const dashboardTabs: Array<{ id: 'overview' | 'squad' | 'transfers' | 'ai'; label: string; target: string }> = [
  { id: 'overview', label: '概览', target: 'dash-kpi' },
  { id: 'squad', label: '阵容分析', target: 'dash-squad' },
  { id: 'transfers', label: '转会动态', target: 'dash-transfers' },
  { id: 'ai', label: 'AI 建议', target: 'dash-ai' },
]

function jumpToTab(tab: (typeof dashboardTabs)[number]): void {
  dashboardTab.value = tab.id
  document.getElementById(tab.target)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
}

/** 简报优先级标签：第一条为「优先」，其后两条为「建议」。 */
function briefPriority(index: number): string {
  if (index === 0) return '优先'
  if (index < 3) return '建议'
  return '提示'
}


/** 数据完整度：覆盖字段的均值；没有覆盖信息时保持未知。 */
const dataCompleteness = computed(() => {
  const values = Object.values(overview.value?.coverage ?? {}).filter(
    (value): value is number => typeof value === 'number' && Number.isFinite(value),
  )
  if (values.length === 0) return null
  return values.reduce((sum, value) => sum + value, 0) / values.length
})

/** 最近一次成功同步时间：优先使用数据中心，其次首页概览。 */
const lastSyncText = computed(() =>
  formatDateTime(hub.value?.last_sync?.finished_at ?? overview.value?.last_import?.finished_at ?? null),
)

/** 系统健康：数据中心的健康状态优先，避免把连接状态冒充系统状态。 */
const systemHealth = computed(() => {
  if (!hub.value) return { text: connection.value.text, hint: '未获取数据中心状态' }
  const issues = hub.value.health.issues ?? []
  return issues.length > 0
    ? { text: `需要检查 · ${formatInt(issues.length)} 项`, hint: issues.slice(0, 2).join('；') }
    : { text: '数据健康', hint: `游戏：${connection.value.text}` }
})

/** 首页顶部状态条：存档、同步时间、完整度与系统状态。 */
const statusItems = computed(() => [
  {
    label: '当前存档',
    value: displayText(session.activeSave?.name),
    hint: session.activeSave?.game_version ?? '未选择存档',
  },
  {
    label: '最近同步',
    value: lastSyncText.value,
    hint: overview.value ? `${formatInt(overview.value.snapshots)} 个快照 · ${formatInt(overview.value.players)} 名球员` : '尚未获取概览',
  },
  {
    label: '数据完整度',
    value: dataCompleteness.value === null ? EMPTY : formatPercent(dataCompleteness.value, 0),
    hint: dataCompleteness.value === null ? '数据源未提供覆盖字段' : '覆盖字段均值',
  },
  { label: '系统状态', value: systemHealth.value.text, hint: systemHealth.value.hint },
])

/** 首页关注点：只使用后端字段，按严重程度排序，最多 4 条。 */
const highlights = computed<Array<{ tone: 'info' | 'warn' | 'danger'; title: string; detail: string; to?: string }>>(() => {
  const list: Array<{ tone: 'info' | 'warn' | 'danger'; title: string; detail: string; to?: string }> = []
  const current = squad.value
  if (!current) return list

  const weakestSlot = current.weakness[0]
  if (weakestSlot) {
    list.push({
      tone: weakestSlot.severity >= 2 ? 'danger' : 'warn',
      title: `阵容短板：${weakestSlot.slot_name}`,
      detail: `现有 ${weakestSlot.count} 人，模板需要 ${weakestSlot.required} 人。${weakestSlot.suggestion}`,
      to: '/squad',
    })
  }

  if (current.contracts.at_risk_count > 0) {
    const names = current.contracts.at_risk_names.slice(0, 3).join('、')
    list.push({
      tone: 'warn',
      title: `${formatInt(current.contracts.at_risk_count)} 名球员合同需要关注`,
      detail: names + (current.contracts.at_risk_names.length > 3 ? ' 等' : ''),
      to: '/squad',
    })
  }

  const succession = current.succession[0]
  if (succession) {
    list.push({
      tone: 'info',
      title: `接班规划：${succession.player.name}`,
      detail: succession.verdict,
      to: '/squad',
    })
  }

  if ((overview.value?.alerts ?? 0) > 0) {
    list.push({
      tone: 'warn',
      title: `关注名单有 ${formatInt(overview.value?.alerts)} 条提醒`,
      detail: '由关注规则生成，可在关注名单中逐条处理。',
      to: '/watchlist',
    })
  }

  return list.slice(0, 4)
})

/** Top 5 身价最大值，用作条形宽度比例。 */
const topValueMax = computed(() => Math.max(0, ...topPlayers.value.map((row) => row.market_value ?? 0)))

/** 快捷入口：按用户任务组织，而不是按页面模块组织。 */
const quickLinks = [
  { to: '/squad', icon: 'squad' as const, title: '分析阵容', description: '看清强项、短板与补强优先级' },
  { to: '/players', icon: 'players' as const, title: '搜索球员', description: '按位置、年龄与能力筛选目标' },
  { to: '/recruitment', icon: 'scouting' as const, title: '发现引援机会', description: '按确定性规则获得候选与理由' },
  { to: '/compare', icon: 'players' as const, title: '比较球员', description: '2–4 名球员横向比较能力与成本' },
  { to: '/transfer-director', icon: 'transfers' as const, title: '生成转会策略', description: '买入、出售与租借方案与谈判记录' },
  { to: '/director', icon: 'agent' as const, title: '向 AI 足球总监提问', description: '用一句话提出阵容或引援问题' },
]

// ---------- 高级区图表 ----------

const coverageEntries = computed(() => Object.entries(overview.value?.coverage ?? {}))

const feeChartOption = computed(() => buildFeeHistogram(stats.value?.distribution ?? []))
const trendOption = computed(() => buildTrendChart(overview.value?.trend ?? []))
const ageOption = computed(() => buildAgeDistribution(squad.value?.age_structure.buckets ?? []))
const positionOption = computed(() => buildPositionDistribution(squad.value?.depth ?? []))
const squadRadarOption = computed(() => buildSquadRadar(squad.value?.components ?? []))

const lastTrend = computed(() => {
  const points = overview.value?.trend ?? []
  return points.length > 0 ? points[points.length - 1] : null
})

const feeEmpty = computed(() => {
  const value = stats.value
  if (!value) return false
  return value.sample_size === 0 || value.distribution.length === 0
})

const feeFootnote = computed(() => {
  const value = stats.value
  if (!value) return ''
  return `样本 ${formatInt(value.sample_size)} 笔 · 中位数 ${formatMoney(value.median)} · P25 ${formatMoney(value.p25)} · P75 ${formatMoney(value.p75)} · 币种 ${value.currency}`
})

const radarFootnote = computed(() => {
  const components = squad.value?.components ?? []
  if (components.length === 0) return ''
  const missing = components.filter((entry) => entry.value === null).map((entry) => entry.label)
  return missing.length > 0 ? `0–100 为归一化分值；缺失维度：${missing.join('、')}。` : '0–100 为六维归一化分值，权重可在阵容分析中调整。'
})

const trendFootnote = computed(() => {
  const points = overview.value?.trend ?? []
  if (points.length === 0) return ''
  return `共 ${points.length} 个快照点 · 最近 ${points[points.length - 1]?.date ?? EMPTY}`
})

const importsColumns: TableColumn<ImportJob>[] = [
  { prop: 'received_at', label: '接收时间', width: 150, formatter: (row) => formatDateTime(row.received_at) },
  { prop: 'source', label: '来源', width: 110, formatter: (row) => sourceLabel(row.source) },
  { prop: 'status', label: '状态', width: 96, formatter: (row) => importStatusLabel(row.status) },
  { prop: 'player_count', label: '球员', width: 80, align: 'right', formatter: (row) => formatInt(row.player_count) },
  { prop: 'transfer_count', label: '交易', width: 80, align: 'right', formatter: (row) => formatInt(row.transfer_count) },
]

const transferColumns: TableColumn<Transfer>[] = [
  { prop: 'player_name', label: '球员', minWidth: 140, showOverflowTooltip: true, formatter: (row) => rowPlayerName(row) },
  { prop: 'from_club', label: '原俱乐部', width: 130, showOverflowTooltip: true, formatter: (row) => displayText(row.from_club) },
  { prop: 'to_club', label: '新俱乐部', width: 130, showOverflowTooltip: true, formatter: (row) => displayText(row.to_club) },
  { prop: 'transfer_type', label: '类型', width: 96, formatter: (row) => transferTypeLabel(row.transfer_type) },
  { prop: 'status', label: '状态', width: 88, formatter: (row) => transferStatusLabel(row.status) },
  { prop: 'transfer_date', label: '日期', width: 100, formatter: (row) => displayText(row.transfer_date) },
  { prop: 'effective_fee', label: '费用', width: 96, align: 'right', formatter: (row) => formatMoneyFor(row.effective_fee, row.currency) },
]

/** 加载首页需要的全部真实数据。 */
async function loadAll(): Promise<void> {
  const saveId = session.activeSaveId
  overviewLoading.value = true
  overviewError.value = null
  importsLoading.value = true
  importsError.value = null
  statsLoading.value = true
  statsError.value = null
  squadLoading.value = true
  squadError.value = null
  topPlayersLoading.value = true
  topPlayersError.value = null
  transfersLoading.value = true
  transfersError.value = null

  // Opportunity lookup needs the weakest slot from the squad call; it starts as soon as the squad
  // response lands instead of waiting for every other request to finish.
  let markSquadReady: () => void = () => {}
  const squadReady = new Promise<void>((resolve) => {
    markSquadReady = resolve
  })

  await Promise.all([
    (async () => {
      try {
        overview.value = await getOverview(saveId ?? undefined)
      } catch (caught) {
        overviewError.value = asApiError(caught)
        overview.value = null
      } finally {
        overviewLoading.value = false
      }
    })(),
    (async () => {
      try {
        const response = await listImports({ save_id: saveId ?? undefined, limit: 5 })
        imports.value = response.items ?? []
        session.markSources(imports.value.map((job) => job.source))
      } catch (caught) {
        importsError.value = asApiError(caught)
        imports.value = []
      } finally {
        importsLoading.value = false
      }
    })(),
    (async () => {
      try {
        stats.value = await getTransferStats({ save_id: saveId ?? undefined })
      } catch (caught) {
        statsError.value = asApiError(caught)
        stats.value = null
      } finally {
        statsLoading.value = false
      }
    })(),
    (async () => {
      try {
        squad.value = await getSquadOverview({ save_id: saveId ?? undefined })
      } catch (caught) {
        squadError.value = asApiError(caught)
        squad.value = null
      } finally {
        squadLoading.value = false
        markSquadReady()
      }
    })(),
    (async () => {
      try {
        const response = await listPlayers({
          save_id: saveId ?? undefined,
          sort: '-market_value',
          limit: 5,
          offset: 0,
        })
        topPlayers.value = response.items ?? []
      } catch (caught) {
        topPlayersError.value = asApiError(caught)
        topPlayers.value = []
      } finally {
        topPlayersLoading.value = false
      }
    })(),
    (async () => {
      try {
        const response = await listTransfers({ save_id: saveId ?? undefined, limit: 5, offset: 0, sort: '-transfer_date' })
        recentTransfers.value = response.items ?? []
      } catch (caught) {
        transfersError.value = asApiError(caught)
        recentTransfers.value = []
      } finally {
        transfersLoading.value = false
      }
    })(),
    (async () => {
      await squadReady
      oppLoading.value = true
      opportunities.value = null
      try {
        opportunities.value = await getHiddenValue(squad.value?.weakness[0]?.slot, 3)
      } catch {
        // 引援引擎不可用时，简报会明确说明「暂无可用引援机会」。
        opportunities.value = null
      } finally {
        oppLoading.value = false
      }
    })(),
    (async () => {
      try {
        hub.value = await getDataHubStatus()
      } catch {
        // 数据中心接口不可用时只隐藏连接细节，不影响首页其它内容。
        hub.value = null
      }
    })(),
  ])
}

function go(path: string): void {
  void router.push(path)
}

watch([() => session.activeSaveId, () => session.dataRevision], () => void loadAll(), { immediate: true })
</script>

<template>
  <div class="sm-page dashboard">
    <PageHeader :title="clubName" :description="leagueLine">
      <template #leading>
        <ClubBadge :name="clubName" :size="56" />
      </template>
      <template #meta>
        <span class="hero-chip" :class="`hero-chip--${connection.tone}`">
          <i aria-hidden="true" />{{ connection.text }}
        </span>
      </template>
      <template #actions>
        <div class="season-card">
          <span class="season-card__label">当前存档</span>
          <strong class="season-card__value">{{ displayText(session.activeSave?.name) }}</strong>
          <span class="season-card__meta">{{ displayText(session.activeSave?.game_version) }}</span>
        </div>
        <el-button type="primary" @click="go('/data')">同步游戏数据</el-button>
        <el-button :loading="overviewLoading || squadLoading" @click="loadAll">刷新</el-button>
      </template>
      <template #tabs>
        <button
          v-for="tab in dashboardTabs"
          :key="tab.id"
          type="button"
          :class="{ 'is-active': dashboardTab === tab.id }"
          @click="jumpToTab(tab)"
        >
          {{ tab.label }}
        </button>
      </template>
    </PageHeader>

    <template v-if="overviewError && !overview">
      <ErrorState :error="overviewError" title="首页数据加载失败" @retry="loadAll" />
      <div class="first-run-actions">
        <el-button type="primary" @click="go('/data')">打开数据中心</el-button>
      </div>
    </template>

    <EmptyState
      v-else-if="!overviewLoading && !hasPlayers"
      title="还没有球队数据"
      description="查看球队当前状况、重要情报和需要优先处理的事项。"
    >
      <el-button size="small" type="primary" @click="go('/data')">同步游戏数据</el-button>
      <el-button size="small" @click="go('/players')">先看看球员探索</el-button>
    </EmptyState>

    <template v-else>
      <div id="dash-kpi" class="sm-grid sm-grid--4">
        <KpiCard
          label="一线队人数"
          icon="players"
          icon-tone="blue"
          :value="squadAvailable ? formatInt(squad?.squad_size) : EMPTY"
          unit="人"
          :hint="squadAvailable ? `全库球员 ${formatInt(overview?.players)}` : '未指定本队'"
          :loading="squadLoading && !squad"
          to="/squad"
        />
        <KpiCard
          label="平均年龄"
          icon="development"
          icon-tone="green"
          :value="formatDecimal(squad?.age_structure.average_age, 1)"
          unit="岁"
          :hint="squad?.age_structure.median_age ? `中位 ${formatDecimal(squad.age_structure.median_age, 1)} 岁` : '需要阵容数据'"
          :loading="squadLoading && !squad"
        />
        <KpiCard
          label="阵容评分"
          icon="performance"
          icon-tone="violet"
          :value="formatDecimal(squad?.score ?? null, 1)"
          :hint="squad?.profile?.name ? `模板：${squad.profile.name}` : '需要阵容数据'"
          tone="accent"
          :loading="squadLoading && !squad"
          to="/squad"
        />
        <KpiCard
          label="球队身价"
          icon="transfers"
          icon-tone="orange"
          :value="teamValue.total === null ? EMPTY : formatMoney(teamValue.total)"
          :hint="
            teamValue.totalPlayers > 0
              ? `覆盖 ${formatInt(teamValue.known)} / ${formatInt(teamValue.totalPlayers)} 名球员`
              : '需要球员身价数据'
          "
          :loading="squadLoading && !squad"
          to="/players"
        />
      </div>

      <div class="dash-main">
        <div id="dash-ai" class="dash-main__col">
          <SectionCard
            title="AI 总监关键建议"
            subtitle="基于当前存档真实字段生成，按优先级排序"
            accent
          >
            <template #actions>
              <el-button link type="primary" size="small" @click="go('/director')">查看全部 →</el-button>
            </template>
            <el-skeleton v-if="(squadLoading && !squad) || (oppLoading && !opportunities)" :rows="5" animated />
            <EmptyState
              v-else-if="!squad"
              title="还没有球队上下文"
              description="指定本队并导入扫描后，这里会给出最大问题、引援机会、合同风险与下一步建议。"
              compact
            >
              <el-button size="small" type="primary" @click="go('/data')">同步游戏数据</el-button>
            </EmptyState>
            <ol v-else class="advice-list">
              <li
                v-for="(row, index) in briefing"
                :key="row.key"
                class="advice"
                :class="`advice--${row.tone}`"
              >
                <span class="advice__badge">{{ briefPriority(index) }}</span>
                <div class="advice__body">
                  <p class="advice__label">{{ row.label }}</p>
                  <p class="advice__title">{{ row.title }}</p>
                  <p class="advice__detail">{{ row.detail }}</p>
                </div>
                <el-button v-if="row.to" size="small" @click="go(row.to)">查看详情</el-button>
              </li>
            </ol>
            <template #footer>
              <div class="brief-footer">
                <span>只使用当前存档可观测字段；缺失字段会说明原因，不会被记为 0。</span>
                <el-button link type="primary" size="small" @click="go('/director')">查看九段式结论 →</el-button>
              </div>
            </template>
          </SectionCard>
        </div>

        <div id="dash-squad" class="dash-main__col">
          <ChartCard
            title="阵容短板分析"
            subtitle="六维归一化评分；缺失维度不按 0 绘入"
            :loading="squadLoading && !squad"
            :empty="!squadLoading && !squadAvailable"
            empty-title="暂无六维评分"
            empty-description="指定本队后，后端会返回覆盖、深度、年龄、契合、薪资与潜力六个维度。"
            :footnote="radarFootnote"
          >
            <EChart :option="squadRadarOption" height="248px" aria-label="阵容六维能力雷达" />
          </ChartCard>
        </div>

        <div id="dash-transfers" class="dash-main__col">
          <SectionCard title="近期转会动态" subtitle="按转会日期倒序">
            <template #actions>
              <el-button link type="primary" size="small" @click="go('/transfers')">查看全部 →</el-button>
            </template>
            <el-skeleton v-if="transfersLoading && recentTransfers.length === 0" :rows="4" animated />
            <ErrorState v-else-if="transfersError" :error="transfersError" compact @retry="loadAll" />
            <EmptyState
              v-else-if="recentTransfers.length === 0"
              title="还没有转会记录"
              description="导入包含转会数据的扫描后，最近交易会显示在这里。"
              compact
            />
            <ul v-else class="feed">
              <li v-for="row in recentTransfers" :key="row.id">
                <button type="button" class="feed__row" @click="go('/transfers')">
                  <ClubBadge :name="row.to_club || row.from_club" :size="30" />
                  <span class="feed__main">
                    <span class="feed__name"><PlayerName :name="row.player_name" density="inline" size="sm" /></span>
                    <span class="feed__meta">{{ displayText(row.from_club) }} → {{ displayText(row.to_club) }}</span>
                  </span>
                  <span class="feed__side">
                    <span class="feed__tag" :class="`feed__tag--${transferTone(row)}`">{{ transferDirection(row) }}</span>
                    <span class="feed__fee sm-num">{{ formatMoneyFor(row.effective_fee, row.currency) }}</span>
                    <span class="feed__date">{{ displayText(row.transfer_date) }}</span>
                  </span>
                </button>
              </li>
            </ul>
          </SectionCard>
        </div>
      </div>

      <div class="dash-bottom">
        <TransferFlowCard :save-id="session.activeSaveId" />

        <SectionCard title="合同风险提醒" subtitle="按合同到期日分桶，只展示最近 5 名球员">
          <template #actions>
            <el-button link type="primary" size="small" @click="go('/squad')">查看全部 →</el-button>
          </template>
          <el-skeleton v-if="squadLoading && !squad" :rows="4" animated />
          <EmptyState
            v-else-if="contractRiskTop.length === 0"
            title="近期没有合同到期风险"
            :description="contracts?.today ? `按游戏日期 ${contracts.today} 计算。` : '游戏日期暂不可用，合同分桶已暂停。'"
            compact
          />
          <table v-else class="risk-table">
            <thead>
              <tr>
                <th scope="col">球员</th>
                <th scope="col">位置</th>
                <th scope="col">合同到期</th>
                <th scope="col">风险等级</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in contractRiskTop" :key="row.instance_id" @click="go('/squad')">
                <td>
                  <PlayerName :name="row.name" :name-zh="row.name_zh" density="inline" size="sm" />
                </td>
                <td>{{ positionOf(row.instance_id) }}</td>
                <td class="sm-num">{{ formatDate(row.contract_end) }}</td>
                <td>
                  <span class="risk-pill" :class="`risk-pill--${row.tone}`">{{ row.riskLabel }}</span>
                </td>
              </tr>
            </tbody>
          </table>
          <template #footer>
            <div class="risk-footer">
              <TrustBadge state="computed" label="合同日期来自游戏字段" />
            </div>
          </template>
        </SectionCard>
      </div>

      <div class="sm-grid sm-grid--wide-left">
        <SectionCard title="值得关注的球员" subtitle="按身价排序的前 5 名">
          <el-skeleton v-if="topPlayersLoading && topPlayers.length === 0" :rows="5" animated />
          <ErrorState v-else-if="topPlayersError" :error="topPlayersError" compact @retry="loadAll" />
          <EmptyState
            v-else-if="topPlayers.length === 0"
            title="暂无身价数据"
            description="当前存档没有球员身价，或尚未导入扫描数据。"
            compact
          />
          <ul v-else class="value-list">
            <li v-for="player in topPlayers" :key="player.instance_id" class="value-row">
              <router-link class="value-row__main" :to="`/players/${player.instance_id}`">
                <span class="value-row__name"><PlayerName :name="player.name" :name-zh="player.name_zh" density="inline" size="sm" /></span>
                <span class="value-row__meta">
                  {{ displayText(player.position) }} · {{ player.age ?? EMPTY }} 岁 · 当前能力 {{ player.ca ?? EMPTY }}
                </span>
              </router-link>
              <span class="value-row__amount sm-num">{{ formatMoney(player.market_value) }}</span>
              <span class="value-row__bar" aria-hidden="true">
                <i :style="{ width: `${topValueMax > 0 ? Math.max(6, ((player.market_value ?? 0) / topValueMax) * 100) : 0}%` }" />
              </span>
            </li>
          </ul>
          <template #footer>
            <button type="button" class="link-btn" @click="go('/players')">查看全部球员 →</button>
          </template>
        </SectionCard>

        <SectionCard title="重要提醒" subtitle="需要你处理或了解的事项" dense>
          <EmptyState
            v-if="highlights.length === 0"
            title="暂时没有需要处理的事项"
            description="位置短板、合同风险与关注提醒会在这里集中出现。"
            compact
          />
          <ul v-else class="highlights">
            <li v-for="item in highlights" :key="item.title" class="highlight" :class="`highlight--${item.tone}`">
              <span class="highlight__dot" aria-hidden="true" />
              <div class="highlight__body">
                <p class="highlight__title">{{ item.title }}</p>
                <p class="highlight__detail">{{ item.detail }}</p>
              </div>
              <button v-if="item.to" type="button" class="highlight__link" :aria-label="`查看 ${item.title}`" @click="go(item.to)">
                →
              </button>
            </li>
          </ul>
        </SectionCard>
      </div>

      <SectionCard title="快捷入口" dense>
        <div class="quick-links">
          <router-link v-for="link in quickLinks" :key="link.to" :to="link.to" class="quick-link">
            <span class="quick-link__icon"><AppIcon :name="link.icon" :size="16" /></span>
            <span class="quick-link__text">
              <span class="quick-link__title">{{ link.title }}</span>
              <span class="quick-link__desc">{{ link.description }}</span>
            </span>
          </router-link>
        </div>
      </SectionCard>

      <SectionCard title="最近转会记录" subtitle="按转会日期倒序的前 5 条" flush>
        <DataTable
          :columns="transferColumns"
          :rows="recentTransfers"
          :loading="transfersLoading"
          :error="transfersError"
          row-key="id"
          clickable
          empty-title="还没有转会记录"
          empty-description="导入包含转会数据的扫描后，最近交易会显示在这里。"
          @row-click="go('/transfers')"
          @retry="loadAll"
        />
      </SectionCard>

      <details class="sm-details">
        <summary>更多数据洞察（状态、图表、覆盖度与导入记录）</summary>
        <div class="sm-details__body advanced">
          <StatStrip :items="statusItems" dense />

          <div class="sm-grid sm-grid--wide-left">
            <ChartCard
              title="球队实力趋势"
              subtitle="总身价与阵容当前能力均值随时间变化"
              :loading="overviewLoading && !overview"
              :empty="!overviewLoading && (overview?.trend.length ?? 0) === 0"
              empty-title="暂无趋势数据"
              empty-description="导入至少两次扫描后，趋势才会出现。"
              :footnote="trendFootnote"
            >
              <EChart :option="trendOption" height="240px" aria-label="总身价与当前能力均值时间序列" />
            </ChartCard>

            <ChartCard
              title="阵容年龄分布"
              subtitle="实际占比与理想占比"
              :loading="squadLoading && !squad"
              :empty="!squadLoading && !squadAvailable"
              empty-title="未指定本队"
              empty-description="在阵容分析中选择本队后，这里会显示年龄结构。"
              :footnote="squadAvailable ? `平均年龄 ${formatDecimal(squad?.age_structure.average_age, 1)} 岁 · 中位 ${formatDecimal(squad?.age_structure.median_age, 1)} 岁` : ''"
            >
              <EChart :option="ageOption" height="220px" aria-label="阵容年龄结构占比" />
            </ChartCard>
          </div>

          <div class="sm-grid sm-grid--wide-left">
            <ChartCard
              title="位置结构"
              subtitle="各位置现有球员数与模板需求人数"
              :loading="squadLoading && !squad"
              :empty="!squadLoading && !squadAvailable"
              empty-title="暂无位置数据"
              empty-description="数据源没有提供可识别的位置代码，或尚未指定本队。"
            >
              <EChart :option="positionOption" height="230px" aria-label="位置结构条形图" />
            </ChartCard>
          </div>

          <div class="sm-grid sm-grid--wide-left">
            <SectionCard title="数据覆盖度" subtitle="各字段的非空比例">
              <EmptyState
                v-if="coverageEntries.length === 0"
                title="覆盖度未提供"
                description="当前存档尚未导入任何扫描数据。"
                compact
              />
              <div v-else class="coverage-list">
                <CoverageBar
                  v-for="[key, value] in coverageEntries"
                  :key="key"
                  :label="coverageLabel(key)"
                  :value="value"
                  :hint="value === null ? '后端未提供该字段的覆盖度' : ''"
                />
              </div>
            </SectionCard>

            <ChartCard
              title="成交费用分布"
              subtitle="已完成交易的费用直方图"
              :loading="statsLoading && !stats"
              :empty="!statsLoading && feeEmpty"
              empty-title="暂无成交样本"
              empty-description="当前窗口内没有可统计的已完成交易。"
              :footnote="feeFootnote"
            >
              <EChart :option="feeChartOption" height="210px" aria-label="成交费用直方图" />
            </ChartCard>
          </div>

          <ErrorState v-if="statsError && !stats" :error="statsError" compact @retry="loadAll" />
          <ErrorState v-if="squadError && !squad" :error="squadError" compact title="阵容数据加载失败" @retry="loadAll" />

          <SectionCard title="最近导入记录" subtitle="按接收时间倒序的前 5 条" flush>
            <DataTable
              :columns="importsColumns"
              :rows="imports"
              :loading="importsLoading"
              :error="importsError"
              row-key="id"
              clickable
              empty-title="还没有导入记录"
              empty-description="在游戏数据中导入扫描文件后，这里会显示导入结果。"
              @row-click="go('/data')"
              @retry="loadAll"
            />
          </SectionCard>

          <SectionCard title="统计口径" dense>
            <ul class="notes">
              <li>所有比率（覆盖度、置信度）来自后端字段，页面不做二次估算。</li>
              <li>金额按记录币种显示，只做 万/亿 换算，不做汇率转换。</li>
              <li>成交统计只包含已完成的交易；未触发的附加条款不计入已支付金额。</li>
              <li>最近一次快照的当前能力均值 {{ formatDecimal(lastTrend?.ca_avg, 1) }}。</li>
              <li>覆盖度合计：{{ formatPercent(stats?.coverage ? (stats.coverage.fee ?? null) : null) }}（费用字段）。</li>
            </ul>
          </SectionCard>
        </div>
      </details>
    </template>
  </div>
</template>

<style scoped>
/* ---------- 首页 Hero ---------- */
.hero-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 2px 9px;
  border: 1px solid var(--sm-border);
  border-radius: var(--sm-radius-pill);
  background: var(--sm-surface-2);
  color: var(--sm-text-2);
  font-size: var(--sm-fs-2xs);
  white-space: nowrap;
}

.hero-chip i {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--sm-success);
}

.hero-chip--ok {
  color: var(--sm-status-success);
}

.hero-chip--warn i {
  background: var(--sm-warn);
}

.hero-chip--idle {
  color: var(--sm-text-3);
}

.hero-chip--idle i {
  background: var(--sm-text-3);
}

.first-run-actions {
  display: flex;
  gap: var(--sm-space-2);
}

.season-card {
  display: flex;
  flex-direction: column;
  gap: 1px;
  min-width: 148px;
  padding: 7px 12px;
  border: 1px solid var(--sm-border);
  border-radius: var(--sm-radius-md);
  background: var(--sm-surface-2);
}

.season-card__label {
  color: var(--sm-text-3);
  font-size: 10px;
  letter-spacing: 0.06em;
}

.season-card__value {
  max-width: 200px;
  overflow: hidden;
  color: var(--sm-text-primary);
  font-size: var(--sm-fs-sm);
  font-weight: var(--sm-fw-semibold);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.season-card__meta {
  color: var(--sm-text-3);
  font-size: 10px;
}

/* ---------- 主网格 ---------- */
.dash-main {
  display: grid;
  grid-template-columns: minmax(0, 1.4fr) minmax(260px, 1fr) minmax(260px, 1fr);
  gap: var(--sm-space-4);
  align-items: stretch;
}

.dash-main__col {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.dash-main__col > * {
  flex: 1 1 auto;
}

.dash-bottom {
  display: grid;
  grid-template-columns: minmax(0, 1.55fr) minmax(320px, 1fr);
  gap: var(--sm-space-4);
  align-items: start;
}

@media (max-width: 1180px) {
  .dash-main {
    grid-template-columns: minmax(0, 1.3fr) minmax(0, 1fr);
  }

  .dash-main__col:last-child {
    grid-column: 1 / -1;
  }
}

@media (max-width: 980px) {
  .dash-main,
  .dash-bottom {
    grid-template-columns: minmax(0, 1fr);
  }

  .dash-main__col:last-child {
    grid-column: auto;
  }
}

/* ---------- AI 建议 ---------- */
.advice-list {
  display: flex;
  flex-direction: column;
  gap: var(--sm-space-2);
  margin: 0;
  padding: 0;
  list-style: none;
}

.advice {
  display: flex;
  align-items: center;
  gap: var(--sm-space-3);
  padding: 10px 12px;
  border: 1px solid var(--sm-border);
  border-radius: var(--sm-radius-md);
  background: var(--sm-surface-2);
}

.advice__badge {
  flex: 0 0 auto;
  padding: 2px 8px;
  border-radius: var(--sm-radius-pill);
  background: var(--sm-accent-weak);
  color: var(--sm-accent-blue);
  font-size: 10px;
  font-weight: var(--sm-fw-semibold);
}

.advice--danger .advice__badge {
  background: var(--sm-danger-weak);
  color: var(--sm-status-danger);
}

.advice--warn .advice__badge {
  background: var(--sm-warn-weak);
  color: var(--sm-status-warning);
}

.advice__body {
  flex: 1 1 auto;
  min-width: 0;
}

.advice__label {
  color: var(--sm-text-3);
  font-size: 10px;
  letter-spacing: 0.06em;
}

.advice__title {
  color: var(--sm-text-primary);
  font-size: var(--sm-fs-sm);
  font-weight: var(--sm-fw-semibold);
  line-height: 1.45;
}

.advice__detail {
  color: var(--sm-text-2);
  font-size: var(--sm-fs-xs);
  line-height: 1.55;
}

.brief-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sm-space-3);
  color: var(--sm-text-3);
  font-size: var(--sm-fs-2xs);
}

/* ---------- 转会动态 ---------- */
.feed {
  display: flex;
  flex-direction: column;
  gap: 2px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.feed__row {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 7px 4px;
  border: 0;
  border-bottom: 1px solid var(--sm-border);
  background: none;
  color: inherit;
  font: inherit;
  text-align: left;
  cursor: pointer;
  transition: background-color var(--sm-dur-1) var(--sm-ease-out);
}

.feed li:last-child .feed__row {
  border-bottom: 0;
}

.feed__row:hover {
  background: var(--sm-surface-hover);
}

.feed__main {
  display: flex;
  flex-direction: column;
  gap: 1px;
  flex: 1 1 auto;
  min-width: 0;
}

.feed__name {
  overflow: hidden;
  color: var(--sm-text-primary);
  font-size: var(--sm-fs-sm);
  font-weight: var(--sm-fw-medium);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.feed__meta {
  overflow: hidden;
  color: var(--sm-text-3);
  font-size: 10px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.feed__side {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 1px;
  flex: 0 0 auto;
}

.feed__tag {
  padding: 0 6px;
  border-radius: var(--sm-radius-pill);
  background: var(--sm-surface-3);
  color: var(--sm-text-2);
  font-size: 10px;
}

.feed__tag--in {
  background: var(--sm-success-weak);
  color: var(--sm-status-success);
}

.feed__tag--out {
  background: var(--sm-warn-weak);
  color: var(--sm-status-warning);
}

.feed__fee {
  color: var(--sm-text-primary);
  font-size: var(--sm-fs-xs);
  font-weight: var(--sm-fw-medium);
}

.feed__date {
  color: var(--sm-text-3);
  font-size: 10px;
}

/* ---------- 合同风险 ---------- */
.risk-table {
  width: 100%;
  border-collapse: collapse;
  font-size: var(--sm-fs-sm);
}

.risk-table th {
  padding: 6px 8px;
  border-bottom: 1px solid var(--sm-border);
  background: var(--sm-surface-2);
  color: var(--sm-text-2);
  font-size: var(--sm-fs-2xs);
  font-weight: var(--sm-fw-semibold);
  text-align: left;
  white-space: nowrap;
}

.risk-table td {
  padding: 8px;
  border-bottom: 1px solid var(--sm-border);
  color: var(--sm-text);
  white-space: nowrap;
}

.risk-table tbody tr {
  cursor: pointer;
}

.risk-table tbody tr:hover td {
  background: var(--sm-surface-hover);
}

.risk-table tbody tr:last-child td {
  border-bottom: 0;
}

.risk-pill {
  display: inline-flex;
  padding: 1px 8px;
  border-radius: var(--sm-radius-pill);
  background: var(--sm-warn-weak);
  color: var(--sm-status-warning);
  font-size: 10px;
  font-weight: var(--sm-fw-medium);
}

.risk-pill--danger {
  background: var(--sm-danger-weak);
  color: var(--sm-status-danger);
}

.risk-footer {
  display: flex;
  align-items: center;
  justify-content: flex-end;
}

/* ---------- 值得关注 ---------- */
.value-list {
  display: flex;
  flex-direction: column;
  gap: 2px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.value-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  gap: 4px 12px;
  padding: 7px 4px;
  border-bottom: 1px solid var(--sm-border);
}

.value-row:last-child {
  border-bottom: 0;
}

.value-row__main {
  display: flex;
  flex-direction: column;
  gap: 1px;
  min-width: 0;
  color: inherit;
}

.value-row__main:hover {
  text-decoration: none;
}

.value-row__name {
  overflow: hidden;
  color: var(--sm-text-primary);
  font-size: var(--sm-fs-sm);
  font-weight: var(--sm-fw-medium);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.value-row__meta {
  color: var(--sm-text-3);
  font-size: 10px;
}

.value-row__amount {
  color: var(--sm-text-primary);
  font-size: var(--sm-fs-sm);
  font-weight: var(--sm-fw-semibold);
}

.value-row__bar {
  grid-column: 1 / -1;
  display: block;
  height: 3px;
  border-radius: 3px;
  background: var(--sm-surface-3);
  overflow: hidden;
}

.value-row__bar i {
  display: block;
  height: 100%;
  border-radius: 3px;
  background: var(--sm-accent-blue);
  opacity: 0.7;
}

.link-btn {
  padding: 0;
  border: 0;
  background: none;
  color: var(--sm-accent-blue);
  font: inherit;
  font-size: var(--sm-fs-xs);
  cursor: pointer;
}

/* ---------- 重要提醒 ---------- */
.highlights {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.highlight {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: 8px 10px;
  border: 1px solid var(--sm-border);
  border-radius: var(--sm-radius-sm);
  background: var(--sm-surface-2);
}

.highlight__dot {
  width: 6px;
  height: 6px;
  margin-top: 6px;
  border-radius: 50%;
  background: var(--sm-accent-blue);
}

.highlight--warn .highlight__dot {
  background: var(--sm-warn);
}

.highlight--danger .highlight__dot {
  background: var(--sm-danger);
}

.highlight__body {
  flex: 1 1 auto;
  min-width: 0;
}

.highlight__title {
  color: var(--sm-text-primary);
  font-size: var(--sm-fs-sm);
  font-weight: var(--sm-fw-medium);
}

.highlight__detail {
  color: var(--sm-text-2);
  font-size: var(--sm-fs-xs);
}

.highlight__link {
  flex: 0 0 auto;
  padding: 0;
  border: 0;
  background: none;
  color: var(--sm-accent-blue);
  font-size: var(--sm-fs-sm);
  cursor: pointer;
}

/* ---------- 快捷入口 ---------- */
.quick-links {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
  gap: var(--sm-space-2);
}

.quick-link {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px;
  border: 1px solid var(--sm-border);
  border-radius: var(--sm-radius-md);
  background: var(--sm-surface-2);
  color: inherit;
  transition:
    border-color var(--sm-dur-1) var(--sm-ease-out),
    background-color var(--sm-dur-1) var(--sm-ease-out);
}

.quick-link:hover {
  border-color: var(--sm-border-glow);
  background: var(--sm-surface-hover);
  text-decoration: none;
}

.quick-link__icon {
  display: grid;
  place-items: center;
  width: 30px;
  height: 30px;
  border-radius: var(--sm-radius-sm);
  background: var(--sm-accent-weak);
  color: var(--sm-accent-blue);
}

.quick-link__text {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.quick-link__title {
  color: var(--sm-text-primary);
  font-size: var(--sm-fs-sm);
  font-weight: var(--sm-fw-medium);
}

.quick-link__desc {
  overflow: hidden;
  color: var(--sm-text-3);
  font-size: 10px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* ---------- 高级区 ---------- */
.advanced {
  display: flex;
  flex-direction: column;
  gap: var(--sm-space-4);
  padding-top: var(--sm-space-3);
}

.coverage-list {
  display: flex;
  flex-direction: column;
  gap: var(--sm-space-2);
}

.notes {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin: 0;
  padding-left: 18px;
  color: var(--sm-text-2);
  font-size: var(--sm-fs-xs);
  line-height: 1.6;
}

@media (max-width: 720px) {
  .season-card {
    width: 100%;
  }

  .advice {
    flex-wrap: wrap;
  }

  .brief-footer {
    flex-direction: column;
    align-items: flex-start;
  }
}
</style>
