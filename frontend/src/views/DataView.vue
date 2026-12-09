/** 数据与诊断：扫描上传、导入历史、覆盖度、兼容性与真实数据获取说明。 */

<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from 'vue'
import type { UploadRequestOptions } from 'element-plus'
import { ElMessage } from 'element-plus'
import { asApiError, type ApiError } from '../api/client'
import {
  getAutoScanStatus,
  getBuildValidationStatus,
  getDataHubStatus,
  getLiveScanStatus,
  getSaveFiles,
  importDataFile,
  startBuildValidation,
  startLiveScan,
} from '../api/datahub'
import { getCompatibility, getOverview } from '../api/analytics'
import { listImports, uploadScan } from '../api/imports'
import { getFmscoutAdapter, importFmscoutDump, previewFmscoutDump } from '../api/fmscout'
import { validateFmscoutDump } from '../api/status'
import { fetchSquadCsvTemplate, uploadSquadCsv } from '../api/clubResolution'
import type { SquadCsvResult, SquadCsvRow } from '../types/clubResolution'
import { getSaveSummary } from '../api/saves'
import { getDataHealth, runDiagnostics, runRepair } from '../api/system'
import type { DataHealthResponse, DiagnosticsResponse } from '../api/system'
import CapturePanel from '../components/CapturePanel.vue'
import CoverageBar from '../components/CoverageBar.vue'
import DataTable from '../components/DataTable.vue'
import EmptyState from '../components/EmptyState.vue'
import ErrorState from '../components/ErrorState.vue'
import InsightPanel from '../components/InsightPanel.vue'
import KpiCard from '../components/KpiCard.vue'
import PageHeader from '../components/PageHeader.vue'
import SectionCard from '../components/SectionCard.vue'
import AppTag from '../components/AppTag.vue'
import type { CompatibilityItem, CompatibilityResponse, OverviewResponse } from '../types/analytics'
import type { ImportJob, ScanImportResponse } from '../types/imports'
import type {
  FmscoutAdapterInfo,
  FmscoutImportResponse,
  FmscoutReport,
  FmscoutSamplePlayer,
} from '../types/fmscout'
import type { ValidationResponse } from '../types/status'
import type {
  AutoScanStatus,
  BuildValidationJob,
  DataHubImportResponse,
  DataHubStatus,
  LiveScanJob,
  SaveFileEntry,
} from '../types/datahub'
import type { SaveSummary } from '../types/bootstrap'
import type { TableColumn } from '../types/table'
import type { InsightItem } from '../types/ui'
import { useSessionStore } from '../stores/session'
import {
  EMPTY,
  displayText,
  formatBytes,
  formatDateTime,
  formatInt,
  formatMoney,
  formatPercent,
} from '../utils/format'
import { coverageLabel, importStatusLabel, sourceLabel } from '../utils/labels'

const session = useSessionStore()

// ---------- V3.3.0 数据中心：三块主区域 ----------

const hub = ref<DataHubStatus | null>(null)
const hubLoading = ref(false)
const hubError = ref<ApiError | null>(null)
const hubImporting = ref(false)
const hubResult = ref<DataHubImportResponse | null>(null)
const hubImportError = ref<ApiError | null>(null)
const hubStageCursor = ref(0)
const hubFileInput = ref<HTMLInputElement | null>(null)
const devOpen = ref<string[]>([])
let hubStageTimer: ReturnType<typeof setInterval> | null = null

// ---------- D-03：一键扫描（后端调用本机读取器并自动导入） ----------
const liveScan = ref<LiveScanJob | null>(null)
const liveScanStarting = ref(false)
let liveScanTimer: ReturnType<typeof setInterval> | null = null

const saveFileDialog = ref(false)
const saveFiles = ref<SaveFileEntry[]>([])
const saveFilesLoading = ref(false)
const selectedSaveFile = ref('')

const liveScanning = computed<boolean>(
  () => liveScan.value !== null && ['starting', 'scanning', 'importing'].includes(liveScan.value.state),
)
const liveScanLabel = computed<string>(() => {
  if (liveScanStarting.value) return '正在启动'
  const job = liveScan.value
  if (!job || job.state === 'idle') return '同步游戏数据'
  if (job.state === 'done') return '同步完成'
  if (job.state === 'failed') return '重新同步'
  return job.stage || '正在扫描'
})

const HUB_STAGES = [
  '正在识别数据',
  '正在检查数据',
  '正在匹配球员和俱乐部',
  '正在自动修复',
  '正在导入数据库',
  '正在验证导入结果',
]

const HEALTH_LABELS: Record<string, string> = {
  ok: '正常',
  attention: '需要关注',
  empty: '尚未导入',
}

const COMPAT_LABELS: Record<string, string> = {
  supported: '已验证',
  unknown: '未验证',
  unsupported: '不支持',
  UNKNOWN: '无法识别版本',
  DETECTED: '已识别，等待验证',
  PENDING_VALIDATION: '等待验证',
  VALIDATING: '正在验证当前游戏版本',
  COMPATIBLE: '已通过兼容性验证',
  PARTIALLY_COMPATIBLE: '部分兼容',
  INCOMPATIBLE: '暂不受支持',
  VALIDATION_FAILED: '验证未完成',
  BLOCKED: '存在安全阻塞',
}

const HUB_STATUS_LABELS: Record<string, string> = {
  PASS: '导入成功',
  PARTIAL: '部分成功',
  FAIL: '导入未完成',
  ROLLED_BACK: '已回滚',
  BLOCKED: '无法导入',
}

const SOURCE_LABELS: Record<string, string> = {
  scan_json: '扫描数据',
  scan_ndjson: '扫描数据',
  fmscout_dump: 'FMSuperScout 导出',
  squad_csv: '阵容名单',
}

const VERIFY_LABELS: Record<string, string> = {
  PASS: '通过',
  PARTIAL: '部分通过',
  FAIL: '未通过',
}

function verifyLabel(status?: string): string {
  if (!status) return EMPTY
  return VERIFY_LABELS[status] ?? status
}

/** Load the three data-center panels from real backend queries. */
async function loadHubStatus(): Promise<void> {
  hubLoading.value = true
  hubError.value = null
  try {
    hub.value = await getDataHubStatus()
    void ensureBuildValidation()
  } catch (caught) {
    hubError.value = asApiError(caught)
    hub.value = null
  } finally {
    hubLoading.value = false
  }
}

/** Open the OS file picker; format and version are decided by the backend. */
function pickHubFile(): void {
  hubFileInput.value?.click()
}

function handleHubFileInput(event: Event): void {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (file) void runHubImport(file)
  input.value = ''
}

/** One-click import: the backend detects, validates, repairs, deduplicates and verifies. */
async function runHubImport(file: File): Promise<void> {
  if (hubImporting.value) return
  hubImporting.value = true
  hubResult.value = null
  hubImportError.value = null
  hubStageCursor.value = 0
  if (hubStageTimer) clearInterval(hubStageTimer)
  hubStageTimer = setInterval(() => {
    // 只推进到第 5 步：最后一步必须由真实响应确认，不能提前宣称已完成。
    if (hubStageCursor.value < 5) hubStageCursor.value += 1
  }, 900)
  try {
    const result = await importDataFile(file, { save_id: session.activeSaveId ?? undefined })
    hubResult.value = result
    hubStageCursor.value = 6
    const label = HUB_STATUS_LABELS[result.status] ?? result.status
    if (result.status === 'PASS') {
      ElMessage.success(`${label}：新增 ${formatInt(result.counts.created)}，修复 ${formatInt(result.counts.repaired)}`)
    } else if (result.status === 'PARTIAL') {
      ElMessage.warning(`${label}：隔离 ${formatInt(result.counts.quarantined)} 条，合法数据已安全导入`)
    } else {
      ElMessage.error(label)
    }
    await Promise.all([loadHubStatus(), loadDataset(), session.load()])
  } catch (caught) {
    hubImportError.value = asApiError(caught)
    hubStageCursor.value = 0
    ElMessage.error(`导入未完成：${hubImportError.value.message}`)
  } finally {
    if (hubStageTimer) {
      clearInterval(hubStageTimer)
      hubStageTimer = null
    }
    hubImporting.value = false
  }
}

/** "同步游戏数据": 未确认存档时先让用户选当前存档，再由后端调用读取器扫描并自动导入。 */
async function runHubSync(): Promise<void> {
  const status = hub.value
  if (!status) {
    ElMessage.warning('正在读取游戏状态，请稍候再试')
    void loadHubStatus()
    return
  }
  if (!status.game.running) {
    ElMessage.warning(status.game.detected ? '请先启动 Football Manager 27' : '无法检测游戏进程，请确认 FM27 已启动')
    return
  }
  const detail = status.game.compatibility_detail
  if (detail && detail.state === 'VALIDATING') {
    ElMessage.info(detail.message || '正在验证当前游戏版本，请稍候')
    return
  }
  if (detail && detail.state === 'PENDING_VALIDATION') {
    void ensureBuildValidation()
    ElMessage.info('正在验证当前游戏版本，请稍候')
    return
  }
  if (detail && detail.build && detail.state !== 'COMPATIBLE') {
    ElMessage.error(detail.message || '当前 FM27 版本未通过兼容性验证')
    return
  }
  if (!status.save.can_sync) {
    ElMessage.error(status.save.message || '当前存档不能安全同步')
    return
  }
  if (liveScanning.value) return
  if (!status.save.recognized) {
    await openSaveFileDialog()
    return
  }
  await launchLiveScan()
}

async function openSaveFileDialog(): Promise<void> {
  saveFileDialog.value = true
  saveFilesLoading.value = true
  try {
    const result = await getSaveFiles()
    saveFiles.value = result.items
    if (!selectedSaveFile.value && result.items.length > 0) {
      selectedSaveFile.value = result.items[0].path
    }
  } catch (caught) {
    const error = asApiError(caught)
    ElMessage.error(error.message || '无法读取 FM27 存档列表')
    saveFileDialog.value = false
  } finally {
    saveFilesLoading.value = false
  }
}

async function confirmSaveFile(): Promise<void> {
  if (!selectedSaveFile.value) {
    ElMessage.warning('请选择当前正在玩的存档文件')
    return
  }
  saveFileDialog.value = false
  await launchLiveScan(selectedSaveFile.value)
}

async function launchLiveScan(saveFile?: string): Promise<void> {
  if (liveScanning.value) return
  liveScanStarting.value = true
  try {
    liveScan.value = await startLiveScan(saveFile)
    ElMessage.success(saveFile ? '已确认当前存档并启动扫描，完成后自动导入' : '已启动扫描：完成后自动导入')
    startLiveScanPolling()
  } catch (caught) {
    const error = asApiError(caught)
    ElMessage.error(error.message || '无法启动扫描')
  } finally {
    liveScanStarting.value = false
  }
}

function startLiveScanPolling(): void {
  if (liveScanTimer) return
  liveScanTimer = setInterval(() => {
    void pollLiveScan()
  }, 2000)
}

function stopLiveScanPolling(): void {
  if (liveScanTimer) {
    clearInterval(liveScanTimer)
    liveScanTimer = null
  }
}

async function pollLiveScan(): Promise<void> {
  try {
    const job = await getLiveScanStatus()
    liveScan.value = job
    if (job.state === 'done') {
      stopLiveScanPolling()
      const players = job.counts?.players ?? 0
      ElMessage.success(`扫描与导入完成：${formatInt(players)} 名球员`)
      await Promise.all([loadHubStatus(), loadDataset(), loadDataHealth(), session.load()])
    } else if (job.state === 'failed') {
      stopLiveScanPolling()
      ElMessage.error(job.message || '扫描失败')
    }
  } catch {
    stopLiveScanPolling()
  }
}

/** 页面重新进入时恢复仍在运行的任务，避免重复点击。 */
async function initLiveScan(): Promise<void> {
  try {
    const job = await getLiveScanStatus()
    liveScan.value = job
    if (['starting', 'scanning', 'importing'].includes(job.state)) startLiveScanPolling()
  } catch {
    liveScan.value = null
  }
}

onUnmounted(stopLiveScanPolling)

// ---------- V4.5.7：自动扫描（游戏重启 / 存档载入后后端自动触发） ----------
const autoScan = ref<AutoScanStatus | null>(null)
let autoScanTimer: ReturnType<typeof setInterval> | null = null
let autoScanPolling = false

async function pollAutoScan(): Promise<void> {
  if (autoScanPolling) return
  autoScanPolling = true
  try {
    const previous = autoScan.value?.phase
    const status = await getAutoScanStatus()
    autoScan.value = status
    if (previous !== 'done' && status.phase === 'done') {
      await Promise.all([loadHubStatus(), loadDataset(), loadDataHealth(), session.load()])
      const players = status.last_success?.players
      if (players) ElMessage.success(`自动同步完成：${formatInt(players)} 名球员`)
    }
  } catch {
    // 旧后端没有该接口时保持静默，不影响手动同步
  } finally {
    autoScanPolling = false
  }
}

const AUTO_SCAN_VISIBLE = ['scanning', 'importing', 'retrying', 'awaiting_confirmation', 'failed']

function stopAutoScanPolling(): void {
  if (autoScanTimer) {
    clearInterval(autoScanTimer)
    autoScanTimer = null
  }
}

onUnmounted(stopAutoScanPolling)

// ---------- V4.5.7：构建兼容性自动验证 ----------
const buildValidation = ref<BuildValidationJob | null>(null)
let buildValidationTimer: ReturnType<typeof setInterval> | null = null
let requestedValidationBuild: string | null = null

const buildDetail = computed(() => hub.value?.game.compatibility_detail ?? null)
const buildState = computed(() => buildDetail.value?.state ?? hub.value?.game.compatibility_state ?? '')

function stopBuildValidationPolling(): void {
  if (buildValidationTimer) {
    clearInterval(buildValidationTimer)
    buildValidationTimer = null
  }
}

function startBuildValidationPolling(): void {
  if (buildValidationTimer) return
  buildValidationTimer = setInterval(() => {
    void pollBuildValidation()
  }, 2000)
}

async function pollBuildValidation(): Promise<void> {
  const build = buildDetail.value?.build ?? undefined
  try {
    const job = await getBuildValidationStatus(build)
    buildValidation.value = job
    if (job.state === 'done') {
      stopBuildValidationPolling()
      if (job.verdict === 'compatible') {
        ElMessage.success('当前游戏版本已通过兼容性验证')
      } else if (job.verdict === 'partially_compatible') {
        ElMessage.warning(job.message || '当前版本仅通过部分验证，未验证的数据不会写入正式库')
      } else {
        ElMessage.error(job.message || '当前游戏版本未通过兼容性验证')
      }
      await loadHubStatus()
    } else if (job.state === 'failed') {
      stopBuildValidationPolling()
      ElMessage.error(job.message || '兼容性验证失败')
      await loadHubStatus()
    }
  } catch {
    stopBuildValidationPolling()
  }
}

/** 识别到未验证构建时自动触发一次验证；同一构建不会重复触发。 */
async function ensureBuildValidation(): Promise<void> {
  const detail = buildDetail.value
  if (!detail || !detail.build || !detail.needs_validation) return
  if (!hub.value?.game.running) return
  if (requestedValidationBuild === detail.build) return
  if (buildValidation.value && ['queued', 'running'].includes(buildValidation.value.state)) return
  requestedValidationBuild = detail.build
  try {
    buildValidation.value = await startBuildValidation(detail.build)
    startBuildValidationPolling()
  } catch (caught) {
    const error = asApiError(caught)
    ElMessage.warning(error.message || '暂时无法启动兼容性验证')
    requestedValidationBuild = null
  }
}

onUnmounted(stopBuildValidationPolling)

void loadHubStatus()
void initLiveScan()
void pollAutoScan()
autoScanTimer = setInterval(() => {
  void pollAutoScan()
}, 5000)
void getBuildValidationStatus()
  .then((job) => {
    buildValidation.value = job
    if (['queued', 'running'].includes(job.state)) startBuildValidationPolling()
  })
  .catch(() => {
    buildValidation.value = null
  })

// ---------- V3.3.2-07 数据健康卡片：概览、检查与安全修复 ----------

const health = ref<DataHealthResponse | null>(null)
const healthLoading = ref(false)
const healthError = ref<ApiError | null>(null)
const diagnostics = ref<DiagnosticsResponse | null>(null)
const checkLoading = ref(false)
const healthRepairing = ref(false)

/** True when the save has no players/clubs/transfers/opportunities at all. */
const healthIsEmpty = computed(() => {
  const value = health.value
  if (!value) return false
  return (
    value.players.count === 0 &&
    value.clubs.count === 0 &&
    value.transfers.count === 0 &&
    value.opportunities.active === 0
  )
})

/** 同步状态结论：只复述数据健康与游戏连接接口的真实字段。 */
const syncItems = computed<InsightItem[]>(() => {
  const status = hub.value
  const view = health.value
  if (!status && !view) return []
  const items: InsightItem[] = []
  if (status) {
    items.push({
      label: '游戏连接',
      text: status.game.running
        ? `FM27 正在运行${status.game.version ? `（版本 ${status.game.version}）` : ''}`
        : 'FM27 未运行；可以直接导入扫描文件。',
      tone: status.game.running ? 'success' : 'neutral',
    })
    items.push({
      label: '当前存档',
      text: `${status.save.name}${status.save.recognized ? '（已识别）' : '（待确认）'}`,
      tone: status.save.recognized ? 'neutral' : 'warning',
    })
    items.push({
      label: '最近同步',
      text: status.last_sync?.finished_at ? formatDateTime(status.last_sync.finished_at) : '暂无同步记录',
    })
    items.push({
      label: '待确认问题',
      text: `${formatInt(status.needs_confirmation.total)} 项`,
      tone: status.needs_confirmation.total > 0 ? 'warning' : 'neutral',
    })
  } else if (view) {
    items.push({ label: '数据状态', text: view.status.label })
    items.push({ label: '最后更新', text: formatDateTime(view.last_updated_at) })
  }
  items.push({
    label: '下一步',
    text: '优先点击「一键导入」或「同步游戏数据」；异常会先自动修复，只有无法安全修复时才需要你确认。',
  })
  return items
})

/** 游戏连接文案：只反映后端返回状态，未知时显示 —。 */
const connectionText = computed(() => {
  if (hub.value) return hub.value.game.running ? '已连接' : '未连接'
  if (health.value) return '未知'
  return EMPTY
})

/** 最近同步时间：优先 data-hub，其次数据健康接口。 */
const lastSyncText = computed(() => {
  const finished = hub.value?.last_sync?.finished_at
  if (finished) return formatDateTime(finished)
  if (health.value?.last_updated_at) return formatDateTime(health.value.last_updated_at)
  return EMPTY
})

/** Load the unified data-health view (read-only). */
async function loadDataHealth(): Promise<void> {
  healthLoading.value = true
  healthError.value = null
  try {
    health.value = await getDataHealth()
  } catch (caught) {
    healthError.value = asApiError(caught)
    health.value = null
  } finally {
    healthLoading.value = false
  }
}

void loadDataHealth()

/** Deal Table 读取状态的人类可读说明；读取能力问题不能显示成“0 条转会”。 */
function transferReadLabel(status: string | null): string {
  const labels: Record<string, string> = {
    NOT_STARTED: '尚未读取交易表',
    READING: '正在读取交易表',
    DATA_FOUND: '已读取交易记录',
    SUPPORTED_EMPTY: '交易表可用，当前确实没有记录',
    LAYOUT_UNSUPPORTED: '当前游戏版本的交易表结构暂不支持读取',
    READ_FAILED: '交易表读取失败',
    IDENTITY_UNRESOLVED: '已读到记录，但球员/俱乐部身份无法匹配',
    PARTIAL_DATA: '只读到部分交易记录',
    BLOCKED: '交易读取被安全规则阻止',
  }
  return status ? labels[status] ?? status : ''
}

/** Run read-only diagnostics and show the per-check result inside the card. */
async function runHealthDiagnostics(): Promise<void> {
  if (checkLoading.value) return
  checkLoading.value = true
  diagnostics.value = null
  try {
    const result = await runDiagnostics()
    diagnostics.value = result
    const { pass, warn, fail } = result.summary
    if (fail > 0) {
      ElMessage.warning(`检查完成：${pass} 项通过，${warn} 项需要关注，${fail} 项未通过`)
    } else {
      ElMessage.success(`检查完成：${pass} 项通过，${warn} 项需要关注`)
    }
  } catch (caught) {
    ElMessage.error(`检查失败：${asApiError(caught).message}`)
  } finally {
    checkLoading.value = false
  }
}

/** Execute only safe repairs (club links) and refresh the health snapshot. */
async function runHealthRepair(): Promise<void> {
  if (healthRepairing.value) return
  healthRepairing.value = true
  try {
    const result = await runRepair(['club_links'])
    health.value = result.health
    const linked = result.executed.reduce((sum, item) => sum + item.linked, 0)
    ElMessage.success(`修复完成：已修复 ${formatInt(linked)} 处关联，跳过 ${result.skipped.length} 项`)
  } catch (caught) {
    ElMessage.error(`修复失败：${asApiError(caught).message}`)
  } finally {
    healthRepairing.value = false
  }
}

/** Jump to the existing import panel instead of adding a second import flow. */
function goToImport(): void {
  const target = document.getElementById('import')
  if (target) target.scrollIntoView({ behavior: 'smooth', block: 'start' })
  else window.location.hash = 'import'
}

/** Human label for a diagnostic check status. */
function checkStatusLabel(status: string): string {
  if (status === 'pass') return '通过'
  if (status === 'warn') return '需关注'
  return '未通过'
}

const imports = ref<ImportJob[]>([])
const importsLoading = ref(false)
const importsError = ref<ApiError | null>(null)

const summary = ref<SaveSummary | null>(null)
const summaryLoading = ref(false)
const summaryError = ref<ApiError | null>(null)

const overview = ref<OverviewResponse | null>(null)
const overviewLoading = ref(false)
const overviewError = ref<ApiError | null>(null)

const compatibility = ref<CompatibilityResponse | null>(null)
const compatibilityLoading = ref(false)
const compatibilityError = ref<ApiError | null>(null)

const uploading = ref(false)
const uploadResult = ref<ScanImportResponse | null>(null)
const uploadError = ref<ApiError | null>(null)

// ---------- FMSuperScout 适配层 ----------

const fmscoutInfo = ref<FmscoutAdapterInfo | null>(null)
const validation = ref<ValidationResponse | null>(null)
const fmscoutReport = ref<FmscoutReport | null>(null)
const fmscoutImport = ref<FmscoutImportResponse['import'] | null>(null)
const fmscoutPreviewPlayers = ref<FmscoutSamplePlayer[]>([])
const fmscoutBusy = ref(false)
const fmscoutError = ref<ApiError | null>(null)

/** Counts reported by the save summary (these are record counts, not ratios). */
const summaryCounts = computed(() => {
  const coverage = summary.value?.coverage
  if (!coverage) return []
  return [
    // V6.5：身份档案与有快照球员是两个分母，必须同时显示，不能用其中一个代替另一个。
    { label: '身份档案', value: coverage.players },
    { label: '有快照球员', value: coverage.players_with_snapshot ?? null },
    { label: '仅转会引用', value: coverage.transfer_only_players ?? null },
    { label: '快照', value: coverage.snapshots },
    { label: '转会', value: coverage.transfers },
    { label: '俱乐部', value: coverage.clubs },
  ]
})

const fieldCoverage = computed(() => Object.entries(overview.value?.coverage ?? {}))

const capabilities = computed(() => {
  const capabilitiesValue = session.capabilities
  return [
    { label: '实时读取器', enabled: capabilitiesValue.live_reader },
    { label: '存档解析', enabled: capabilitiesValue.save_parser },
    { label: 'LLM 回答', enabled: capabilitiesValue.agent_llm },
    { label: '关注名单', enabled: capabilitiesValue.watchlist },
    { label: '转会情报', enabled: capabilitiesValue.transfer_intelligence },
  ]
})

const importColumns: TableColumn<ImportJob>[] = [
  { prop: 'received_at', label: '接收时间', width: 146, formatter: (row) => formatDateTime(row.received_at) },
  { prop: 'source', label: '来源', width: 108, formatter: (row) => sourceLabel(row.source) },
  { prop: 'status', label: '状态', width: 88, formatter: (row) => importStatusLabel(row.status) },
  { prop: 'player_count', label: '球员', width: 76, align: 'right' },
  { prop: 'transfer_count', label: '交易', width: 76, align: 'right' },
  {
    prop: 'warnings',
    label: '警告',
    width: 76,
    align: 'right',
    formatter: (row) => (row.warnings.length === 0 ? '0' : String(row.warnings.length)),
  },
  { prop: 'scan_id', label: 'scan_id', width: 190, formatter: (row) => displayText(row.scan_id) },
  { prop: 'raw_payload_path', label: '原始报文', minWidth: 220, showOverflowTooltip: true, formatter: (row) => displayText(row.raw_payload_path) },
]

/** 预览用的样例球员列：证明适配层把哪些字段落到了协议上。 */
const fmscoutPreviewColumns: TableColumn<FmscoutSamplePlayer>[] = [
  { prop: 'name', label: '球员', minWidth: 160 },
  { prop: 'age', label: '年龄', width: 64, align: 'right' },
  { prop: 'position', label: '位置', width: 88 },
  { prop: 'ca', label: 'CA', width: 60, align: 'right' },
  { prop: 'pa', label: 'PA', width: 60, align: 'right' },
  { prop: 'market_value', label: '身价', width: 110, align: 'right', formatter: (row) => formatMoney(row.market_value) },
  { prop: 'wage', label: '工资', width: 100, align: 'right', formatter: (row) => formatMoney(row.wage) },
  { prop: 'contract_end', label: '合同到期', width: 108 },
  { prop: 'attributes', label: '属性数', width: 84, align: 'right', formatter: (row) => String(Object.keys(row.attributes).length) },
]

const compatibilityColumns: TableColumn<CompatibilityItem>[] = [  { prop: 'app_id', label: 'App ID', width: 110, formatter: (row) => displayText(row.app_id) },
  { prop: 'build_id', label: 'Build ID', width: 130, formatter: (row) => displayText(row.build_id) },
  { prop: 'plugin_version', label: '读取器版本', width: 150, formatter: (row) => displayText(row.plugin_version) },
  { prop: 'status', label: '状态', width: 100 },
  { prop: 'notes', label: '备注', minWidth: 220, formatter: (row) => displayText(row.notes) },
]

/** Coverage entries with an explicit value type for the template. */
function coverageEntries(map: Record<string, number | null> | null | undefined): Array<[string, number | null]> {
  return Object.entries(map ?? {})
}

/** Stable key for compatibility rows (app + build can repeat across plugin versions). */
function compatibilityKey(row: CompatibilityItem): string {
  return `${row.app_id ?? 'unknown'}-${row.build_id ?? 'unknown'}-${row.plugin_version ?? 'unknown'}`
}

/** Load import history, save summary and overview coverage. */
async function loadDataset(): Promise<void> {
  const saveId = session.activeSaveId
  importsLoading.value = true
  importsError.value = null
  summaryLoading.value = true
  summaryError.value = null
  overviewLoading.value = true
  overviewError.value = null

  await Promise.all([
    (async () => {
      try {
        const response = await listImports({ save_id: saveId ?? undefined, limit: 50 })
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
      if (saveId === null) {
        summary.value = null
        summaryLoading.value = false
        return
      }
      try {
        summary.value = await getSaveSummary(saveId)
      } catch (caught) {
        summaryError.value = asApiError(caught)
        summary.value = null
      } finally {
        summaryLoading.value = false
      }
    })(),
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
  ])
}

/** Load the compatibility list. */
async function loadCompatibility(): Promise<void> {
  compatibilityLoading.value = true
  compatibilityError.value = null
  try {
    compatibility.value = await getCompatibility()
  } catch (caught) {
    compatibilityError.value = asApiError(caught)
    compatibility.value = null
  } finally {
    compatibilityLoading.value = false
  }
}

/** Upload one scan file through `POST /imports/scan` (multipart `file`). */
async function runUpload(file: File): Promise<void> {
  uploading.value = true
  uploadError.value = null
  uploadResult.value = null
  try {
    const result = await uploadScan(file)
    uploadResult.value = result
    if (result.duplicate) {
      ElMessage.warning(`该 scan_id 已导入过（duplicate=true），后端未写入任何数据`)
    } else if (result.status === 'partial') {
      ElMessage.warning(`导入部分成功：${formatInt(result.rows_rejected)} 行被拒绝，详见下方错误列表`)
    } else {
      ElMessage.success('导入完成')
    }
    await loadDataset()
    await session.load()
  } catch (caught) {
    uploadError.value = asApiError(caught)
    ElMessage.error(`导入失败：${uploadError.value.message}`)
  } finally {
    uploading.value = false
  }
}

/** Element Plus upload hook: take the raw file and post it manually. */
function handleUpload(options: UploadRequestOptions): Promise<void> {
  return runUpload(options.file)
}

/** Convert a dump and show the field-mapping report without writing anything. */
async function runFmscoutPreview(file: File): Promise<void> {
  fmscoutBusy.value = true
  fmscoutError.value = null
  fmscoutReport.value = null
  fmscoutImport.value = null
  fmscoutPreviewPlayers.value = []
  try {
    const result = await previewFmscoutDump(file)
    fmscoutReport.value = result.report
    fmscoutPreviewPlayers.value = result.sample_players
    ElMessage.success(`映射预览完成：可导入 ${formatInt(result.report.players_converted)} 名球员`)
  } catch (caught) {
    fmscoutError.value = asApiError(caught)
    ElMessage.error(`预览失败：${fmscoutError.value.message}`)
  } finally {
    fmscoutBusy.value = false
  }
}

/** Convert and import a dump; the backend deduplicates on the dump's content hash. */
async function runFmscoutImport(file: File): Promise<void> {
  fmscoutBusy.value = true
  fmscoutError.value = null
  try {
    const result = await importFmscoutDump(file, session.activeSaveId ?? undefined)
    fmscoutReport.value = result.report
    fmscoutImport.value = result.import
    fmscoutPreviewPlayers.value = []
    if (result.import.duplicate) {
      ElMessage.warning('这份导出已经导入过，后端未写入新数据')
    } else {
      ElMessage.success(
        `导入完成：新建 ${formatInt(result.import.players_created)} 名球员、${formatInt(result.import.snapshots_created)} 个快照`,
      )
    }
    await loadDataset()
    await session.load()
  } catch (caught) {
    fmscoutError.value = asApiError(caught)
    ElMessage.error(`导入失败：${fmscoutError.value.message}`)
  } finally {
    fmscoutBusy.value = false
  }
}

/** 真实数据审查（P0-1）：只读检查，不写库。 */
async function runFmscoutValidate(file: File): Promise<void> {
  fmscoutBusy.value = true
  fmscoutError.value = null
  validation.value = null
  try {
    validation.value = await validateFmscoutDump(file)
    const status = validation.value.verdict.status
    if (status === 'blocked') ElMessage.error('审查发现阻塞项，先不要导入')
    else if (status === 'review') ElMessage.warning('审查有需要复核的项，见下方报告')
    else ElMessage.success('审查通过，可以导入')
  } catch (caught) {
    fmscoutError.value = asApiError(caught)
    ElMessage.error(`审查失败：${fmscoutError.value.message}`)
  } finally {
    fmscoutBusy.value = false
  }
}

/** See {@link runFmscoutValidate}. */
function handleFmscoutValidate(options: UploadRequestOptions): Promise<void> {
  return runFmscoutValidate(options.file)
}

/** Upload hooks for the two FMSuperScout actions. */
function handleFmscoutPreview(options: UploadRequestOptions): Promise<void> {
  return runFmscoutPreview(options.file)
}

/** See {@link handleFmscoutPreview}. */
function handleFmscoutImport(options: UploadRequestOptions): Promise<void> {
  return runFmscoutImport(options.file)
}

/** Reload everything on this page. */
function reloadAll(): void {
  void loadHubStatus()
  void loadDataHealth()
  void loadDataset()
  void loadCompatibility()
  void loadFmscoutInfo()
}

watch(
  [() => session.activeSaveId, () => session.dataRevision],
  () => {
    void loadDataset()
  },
  { immediate: true },
)

void loadCompatibility()

/** Adapter metadata: upstream identity, license and the field policy. */
async function loadFmscoutInfo(): Promise<void> {
  try {
    fmscoutInfo.value = await getFmscoutAdapter()
  } catch {
    fmscoutInfo.value = null
  }
}

void loadFmscoutInfo()
// -- 阵容名单 CSV ---------------------------------------------------------------------------------------------

const squadCsvUploading = ref(false)
const squadCsvResult = ref<SquadCsvResult | null>(null)

/** Upload a squad CSV; low-confidence rows are reported, never applied silently. */
async function runSquadCsvImport(file: File): Promise<void> {
  if (!session.activeSaveId) return
  squadCsvUploading.value = true
  try {
    const result = await uploadSquadCsv(session.activeSaveId, file)
    squadCsvResult.value = result
    const assigned = result.counts.assigned ?? 0
    const review = (result.counts.review ?? 0) + (result.counts.unmatched ?? 0)
    ElMessage.success(`阵容名单：已关联 ${assigned} 人${review > 0 ? `，${review} 行需人工确认` : ''}`)
  } catch (cause) {
    ElMessage.error(cause instanceof Error ? cause.message : '阵容名单导入失败')
  } finally {
    squadCsvUploading.value = false
  }
}

/** Download the CSV template so the operator can fill it in Excel. */
async function downloadSquadCsvTemplate(): Promise<void> {
  try {
    const template = await fetchSquadCsvTemplate()
    const blob = new Blob([template.content], { type: 'text/csv;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = template.filename
    anchor.click()
    URL.revokeObjectURL(url)
  } catch (cause) {
    ElMessage.error(cause instanceof Error ? cause.message : '模板下载失败')
  }
}

const squadCsvInput = ref<HTMLInputElement | null>(null)

/** Records imported through the FMSuperScout adapter, from the backend data-source counters. */
const fmscoutImported = computed(() => {
  const entry = session.dataSources.find((item) => item.source === 'fmsuperscout')
  return entry ? entry.records : 0
})

const SQUAD_LABELS: Record<string, string> = {
  senior: '一线队',
  reserve: '预备队',
  youth: '青年队',
  unknown: '未知',
}

const LOAN_LABELS: Record<string, string> = {
  none: '无',
  loaned_in: '租入',
  loaned_out: '外租',
  permanent: '自有',
  on_loan: '租借中',
  free_agent: '自由球员',
  registered_elsewhere: '注册在其他队',
  unknown: '未知',
}

const STATUS_LABELS: Record<string, string> = {
  assigned: '已关联',
  review: '待确认',
  unmatched: '未匹配',
  invalid: '无效行',
}

const squadCsvColumns: TableColumn<SquadCsvRow>[] = [
  { prop: 'name', label: '姓名', minWidth: 140 },
  { prop: 'club', label: '俱乐部', minWidth: 140 },
  { prop: 'squad_type', label: '阵容', width: 92, formatter: (row) => SQUAD_LABELS[row.squad_type] ?? row.squad_type },
  { prop: 'loan_status', label: '租借', width: 84, formatter: (row) => LOAN_LABELS[row.loan_status] ?? row.loan_status },
  { prop: 'status', label: '结果', width: 88, formatter: (row) => STATUS_LABELS[row.status] ?? row.status },
  {
    prop: 'confidence',
    label: '置信度',
    width: 84,
    align: 'right',
    formatter: (row) => (row.confidence === null ? '—' : row.confidence.toFixed(2)),
  },
  { prop: 'reason', label: '说明', minWidth: 200 },
]
</script>

<template>
  <div class="sm-page">
    <PageHeader
      icon="data"
      title="游戏数据"
      description="导入、同步和管理 FM27 存档数据。"
    >
      <template #meta>
        <AppTag
          :tag="session.hasRealScanData ? 'synced' : 'not_synced'"
          :label="session.hasRealScanData ? '已有真实扫描数据' : '尚无真实扫描数据'"
        />
        <AppTag v-if="session.demoMode" tag="demo" label="演示数据" />
        <span class="sm-text-xs sm-text-faint">
          后端版本 {{ session.version }} · 存档 {{ session.activeSave ? session.activeSave.name : EMPTY }}
        </span>
      </template>
      <template #actions>
        <el-button size="small" :loading="hubLoading || importsLoading" @click="reloadAll">刷新</el-button>
      </template>
    </PageHeader>

    <el-alert
      v-if="!session.hasRealScanData"
      type="warning"
      :closable="false"
      show-icon
      class="real-data-warning"
    >
      <template #title>
        <span class="sm-text-xs">
          当前没有真实 FM27 扫描数据：页面中的数值要么为空，要么来自 demo_mode 演示数据（source =
          synthetic_fixture），不可用于真实决策。
        </span>
      </template>
    </el-alert>

    <div class="sm-grid sm-grid--4">
      <KpiCard
        label="游戏连接"
        :value="connectionText"
        :hint="hub?.game.version ? `FM27 · ${hub.game.version}` : '读取本机游戏状态'"
        :tone="hub?.game.running ? 'default' : 'warn'"
        icon="data"
        :icon-tone="hub?.game.running ? 'green' : 'slate'"
        :loading="hubLoading && !hub && !health"
      />
      <KpiCard
        label="已导入球员"
        :value="formatInt(hub?.records.players ?? health?.players.count)"
        unit="人"
        hint="当前存档真实记录"
        icon="players"
        icon-tone="blue"
        :loading="hubLoading && !hub && !health"
      />
      <KpiCard
        label="数据问题"
        :value="hub ? formatInt(hub.needs_confirmation.total) : EMPTY"
        unit="项"
        hint="需要人工确认的问题"
        icon="alert"
        icon-tone="orange"
        :tone="hub && hub.needs_confirmation.total > 0 ? 'warn' : 'default'"
      />
      <KpiCard
        label="最近同步"
        :value="lastSyncText"
        hint="最近一次导入或同步完成时间"
        icon="development"
        icon-tone="violet"
      />
    </div>

    <InsightPanel
      title="同步状态"
      badge="数据事实"
      :tone="hub?.needs_confirmation.total ? 'warning' : hub?.health.status === 'ok' ? 'success' : 'info'"
      :items="syncItems"
      footnote="结论只使用数据健康与游戏连接接口的返回值；异常会先自动修复，无法修复时才需要确认。"
    />

    <SectionCard
      title="数据健康"
      subtitle="当前存档概况、检查与安全修复；只读诊断，不会改动原始数据"
      data-testid="data-health-card"
    >
      <div v-if="healthLoading && !health" class="sm-stack">
        <el-skeleton :rows="3" animated />
      </div>
      <ErrorState v-else-if="healthError" :error="healthError" compact @retry="loadDataHealth" />
      <template v-else-if="health">
        <div class="hub-status-grid">
          <div class="hub-status-cell">
            <span class="sm-label">当前存档</span>
            <span class="sm-num">{{ health.save.name }}</span>
            <span v-if="health.save.game_clock?.game_date" class="sm-text-2xs sm-text-faint">
              游戏日期 {{ health.save.game_clock.game_date }}
            </span>
            <span v-else-if="health.save.game_clock?.reference_date" class="sm-text-2xs sm-text-faint">
              游戏日期未验证 · 赛程参考日期 {{ health.save.game_clock.reference_date }}
            </span>
            <span v-else class="sm-text-2xs sm-text-faint">游戏日期未确认</span>
          </div>
          <div class="hub-status-cell">
            <span class="sm-label">球员 / 俱乐部</span>
            <span class="sm-num">{{ formatInt(health.players.count) }} / {{ formatInt(health.clubs.count) }}</span>
          </div>
          <div class="hub-status-cell">
            <span class="sm-label">转会 / 机会</span>
            <span class="sm-num">
              {{ formatInt(health.transfers.count) }} / {{ formatInt(health.opportunities.active) }}
            </span>
            <span
              v-if="health.transfers.read_status && health.transfers.read_status !== 'DATA_FOUND'"
              class="sm-text-2xs sm-text-faint"
            >
              {{ transferReadLabel(health.transfers.read_status) }}
            </span>
          </div>
          <div class="hub-status-cell">
            <span class="sm-label">数据状态</span>
            <span class="sm-num">
              <AppTag :tag="health.status.level" :label="health.status.label" />
            </span>
          </div>
          <div class="hub-status-cell">
            <span class="sm-label">最后更新</span>
            <span class="sm-num">{{ formatDateTime(health.last_updated_at) }}</span>
          </div>
          <div class="hub-status-cell">
            <span class="sm-label">后台任务</span>
            <span class="sm-num">{{ formatInt(health.background.active) }}</span>
            <span v-if="health.background.latest" class="sm-text-2xs sm-text-faint">
              {{ health.background.latest.message }}
            </span>
          </div>
        </div>

        <ul v-if="health.status.reasons.length > 0" class="fmscout__list health-reasons">
          <li v-for="reason in health.status.reasons" :key="reason">{{ reason }}</li>
        </ul>
        <p v-else-if="health.notes.length > 0" class="sm-text-2xs sm-text-faint">
          {{ health.notes.join('；') }}
        </p>

        <el-alert
          v-if="healthIsEmpty"
          type="info"
          :closable="false"
          show-icon
          title="还没有导入数据，请先点击一键导入"
          class="health-empty"
        />

        <div class="health-actions">
          <el-button type="primary" :loading="checkLoading" data-testid="data-check" @click="runHealthDiagnostics">
            一键检查
          </el-button>
          <el-button data-testid="data-import" @click="goToImport">一键导入</el-button>
          <el-button
            :loading="healthRepairing"
            :disabled="healthRepairing"
            data-testid="data-repair"
            @click="runHealthRepair"
          >
            一键修复
          </el-button>
        </div>

        <ul v-if="diagnostics" class="health-checks">
          <li v-for="check in diagnostics.checks" :key="check.key">
            <span>{{ check.label }}</span>
            <AppTag :tag="check.status" :label="checkStatusLabel(check.status)" />
            <span v-if="check.detail" class="sm-text-2xs sm-text-faint">{{ check.detail }}</span>
          </li>
        </ul>
      </template>
    </SectionCard>

    <ErrorState v-if="hubError" :error="hubError" compact @retry="loadHubStatus" />

    <div class="sm-grid hub-grid">
      <SectionCard title="游戏连接" subtitle="检测 FM27 与当前存档，判断是否可以安全同步">
        <div v-if="hubLoading && !hub" class="sm-stack">
          <el-skeleton :rows="4" animated />
        </div>
        <template v-else-if="hub">
          <dl class="hub-list">
            <div>
              <dt>FM27</dt>
              <dd>
                <AppTag :tag="hub.game.running ? 'game_running' : 'game_stopped'" />
                <span v-if="hub.game.version" class="sm-text-2xs sm-text-faint">版本 {{ hub.game.version }}</span>
              </dd>
            </div>
            <div>
              <dt>版本兼容</dt>
              <dd>
                {{ buildDetail?.label ?? COMPAT_LABELS[buildState] ?? COMPAT_LABELS[hub.game.compatibility] ?? hub.game.compatibility }}
                <span v-if="buildDetail?.build" class="sm-text-2xs sm-text-faint">构建 {{ buildDetail.build }}</span>
              </dd>
            </div>
            <div v-if="buildDetail?.reader_version || buildDetail?.last_checked_at">
              <dt>读取器</dt>
              <dd>
                <span v-if="buildDetail?.reader_version">{{ buildDetail.reader_version }}</span>
                <span v-if="buildDetail?.last_checked_at" class="sm-text-2xs sm-text-faint">
                  最后验证 {{ formatDateTime(buildDetail.last_checked_at) }}
                </span>
              </dd>
            </div>
            <div>
              <dt>当前存档</dt>
              <dd>
                {{ hub.save.name }}
                <AppTag :tag="hub.save.recognized ? 'recognized' : 'unrecognized'" />
              </dd>
            </div>
          </dl>
          <el-alert v-if="hub.save.message" type="warning" :closable="false" show-icon :title="hub.save.message" />
          <el-button
            type="primary"
            :disabled="!hub.save.can_sync || liveScanning"
            :loading="liveScanStarting || liveScanning"
            @click="runHubSync"
          >
            {{ liveScanLabel }}
          </el-button>
          <p v-if="liveScan && liveScan.state !== 'idle'" class="sm-text-2xs sm-text-faint">
            {{ liveScan.stage }}
            <span v-if="liveScan.state === 'importing' && liveScan.elapsed_seconds">
              · 已用 {{ Math.round(liveScan.elapsed_seconds / 60) }} 分钟
            </span>
            <span v-else-if="liveScan.state === 'failed' && liveScan.message"> · {{ liveScan.message }}</span>
          </p>
          <p v-else-if="buildValidation && ['queued', 'running'].includes(buildValidation.state)" class="sm-text-2xs sm-text-faint">
            兼容性验证：{{ buildValidation.stage || '正在验证当前游戏版本' }}
          </p>
          <p v-else class="sm-text-2xs sm-text-faint">
            同步会用本机读取器扫描当前存档并自动导入；也可以点右侧「导入数据」手动选择扫描文件。
          </p>
          <p
            v-if="autoScan && AUTO_SCAN_VISIBLE.includes(autoScan.phase)"
            class="sm-text-2xs sm-text-faint"
          >
            自动同步：{{ autoScan.message }}
          </p>
        </template>
      </SectionCard>

      <SectionCard id="import" title="文件导入" subtitle="只需选择文件，格式与版本由系统自动识别">
        <input
          ref="hubFileInput"
          type="file"
          class="hub-file"
          accept=".json,.ndjson,.txt,application/json,application/x-ndjson"
          @change="handleHubFileInput"
        />
        <el-button type="primary" size="large" :loading="hubImporting" @click="pickHubFile">导入数据</el-button>
        <p class="sm-text-2xs sm-text-faint">
          支持 FM27 扫描文件与 FMSuperScout 导出；不需要选择 JSON 或 NDJSON，系统会自动判断。
        </p>

        <div v-if="hubImporting" class="hub-progress">
          <el-steps :active="hubStageCursor" finish-status="success" align-center simple>
            <el-step v-for="label in HUB_STAGES" :key="label" :title="label" />
          </el-steps>
        </div>

        <ErrorState v-if="hubImportError" :error="hubImportError" compact :show-retry="false" />

        <div v-if="hubResult" class="hub-result">
          <el-alert
            :type="hubResult.status === 'PASS' ? 'success' : hubResult.status === 'PARTIAL' ? 'warning' : 'error'"
            :closable="false"
            show-icon
            :title="`${HUB_STATUS_LABELS[hubResult.status] ?? hubResult.status} · ${
              SOURCE_LABELS[hubResult.detection.source] ?? '数据文件'
            }`"
          />
          <div class="result-grid">
            <div class="result-cell">
              <span class="sm-label">新增记录</span>
              <span class="sm-num">{{ formatInt(hubResult.counts.created) }}</span>
            </div>
            <div class="result-cell">
              <span class="sm-label">更新记录</span>
              <span class="sm-num">{{ formatInt(hubResult.counts.updated) }}</span>
            </div>
            <div class="result-cell">
              <span class="sm-label">自动去重</span>
              <span class="sm-num">{{ formatInt(hubResult.counts.duplicates) }}</span>
            </div>
            <div class="result-cell">
              <span class="sm-label">自动修复</span>
              <span class="sm-num">{{ formatInt(hubResult.counts.repaired) }}</span>
            </div>
            <div class="result-cell">
              <span class="sm-label">被隔离</span>
              <span class="sm-num">{{ formatInt(hubResult.counts.quarantined) }}</span>
            </div>
            <div class="result-cell">
              <span class="sm-label">最终校验</span>
              <span class="sm-num">{{ verifyLabel(hubResult.verification.status) }}</span>
            </div>
          </div>
          <p v-if="hubResult.import.duplicate" class="sm-text-xs sm-text-soft">
            这份数据已经导入过，本次没有写入重复记录（幂等检查通过）。
          </p>
          <p v-if="hubResult.status === 'PARTIAL'" class="sm-text-xs sm-text-soft">
            合法的数据已经安全导入；被隔离的记录不会进入正式数据，可在下方「开发者诊断」中查看原因。
          </p>
          <p v-if="hubResult.status !== 'PASS' && hubResult.status !== 'PARTIAL'" class="sm-text-xs sm-text-soft">
            本次没有写入数据，原有数据保持不变。请确认文件来自当前 FM27 版本，或重新生成扫描文件后再试。
          </p>
          <ul v-if="hubResult.warnings.length > 0" class="warnings-list">
            <li v-for="warning in hubResult.warnings" :key="warning">{{ warning }}</li>
          </ul>
          <ul v-if="hubResult.quarantine.length > 0" class="hub-quarantine">
            <li v-for="item in hubResult.quarantine" :key="`${item.entity}-${item.row}`">
              第 {{ item.row + 1 }} 行（{{ item.entity }}）：{{ item.message }}
            </li>
          </ul>
        </div>
      </SectionCard>
    </div>

    <SectionCard title="数据状态" subtitle="全部数字来自当前存档的真实数据库查询">
      <div v-if="hubLoading && !hub" class="sm-stack">
        <el-skeleton :rows="3" animated />
      </div>
      <template v-else-if="hub">
        <div class="hub-status-grid">
          <div class="hub-status-cell">
            <span class="sm-label">已导入球员</span>
            <span class="sm-num">{{ formatInt(hub.records.players) }}</span>
          </div>
          <div class="hub-status-cell">
            <span class="sm-label">已导入俱乐部</span>
            <span class="sm-num">{{ formatInt(hub.records.clubs) }}</span>
          </div>
          <div class="hub-status-cell">
            <span class="sm-label">已导入转会</span>
            <span class="sm-num">{{ formatInt(hub.records.transfers) }}</span>
          </div>
          <div class="hub-status-cell">
            <span class="sm-label">最近同步</span>
            <span class="sm-num">{{ formatDateTime(hub.last_sync?.finished_at ?? null) }}</span>
          </div>
          <div class="hub-status-cell">
            <span class="sm-label">数据健康</span>
            <span class="sm-num">
              <AppTag :tag="hub.health.status" :label="HEALTH_LABELS[hub.health.status] ?? hub.health.status" />
            </span>
          </div>
          <div class="hub-status-cell">
            <span class="sm-label">待确认问题</span>
            <span class="sm-num">{{ formatInt(hub.needs_confirmation.total) }}</span>
          </div>
        </div>
        <ul v-if="hub.health.issues.length > 0" class="warnings-list">
          <li v-for="issue in hub.health.issues" :key="issue">{{ issue }}</li>
        </ul>
        <p v-else class="sm-text-2xs sm-text-faint">
          没有需要用户处理的数据问题；自动修复与隔离记录保留在开发者诊断中。
        </p>
      </template>
    </SectionCard>

    <el-collapse v-model="devOpen" class="dev-diagnostics">
      <el-collapse-item name="dev">
        <template #title>
          <span class="dev-title">开发者诊断（高级）</span>
        </template>
        <CapturePanel />

    <SectionCard title="上传扫描数据" subtitle="支持 .json 与 .ndjson（multipart 字段名 file）">
      <div class="upload-layout">
        <el-upload
          class="uploader"
          drag
          accept=".json,.ndjson,application/json,application/x-ndjson"
          :show-file-list="false"
          :disabled="uploading"
          :http-request="handleUpload"
        >
          <div class="uploader__inner">
            <p class="uploader__title">拖入扫描文件，或点击选择</p>
            <p class="uploader__hint">
              JSON 为单对象报文；NDJSON 首行为 header，其后每行一条实体。同一 scan_id 重复导入会返回
              duplicate=true 且不写入数据。
            </p>
          </div>
        </el-upload>

        <div class="upload-meta">
          <p class="sm-label">当前能力</p>
          <div class="capability-list">
            <AppTag
              v-for="capability in capabilities"
              :key="capability.label"
              :tag="capability.enabled ? 'enabled' : 'disabled'"
              :label="`${capability.label} ${capability.enabled ? '启用' : '未启用'}`"
            />
          </div>
          <p class="sm-text-2xs sm-text-faint">
            数据源记录数：{{ session.dataSources.length === 0 ? EMPTY : session.dataSources.map((entry) => `${sourceLabel(entry.source)} ${formatInt(entry.records)}`).join(' · ') }}
          </p>
        </div>
      </div>

      <div v-if="uploading" class="sm-stack upload-pending">
        <el-skeleton :rows="3" animated />
      </div>

      <ErrorState v-if="uploadError" :error="uploadError" compact :show-retry="false" />

      <div v-if="uploadResult" class="upload-result">
        <el-alert
          :type="uploadResult.duplicate ? 'warning' : uploadResult.status === 'partial' ? 'warning' : 'success'"
          :closable="false"
          show-icon
        >
          <template #title>
            <span class="sm-text-xs">
              导入任务 #{{ uploadResult.job_id }} · 状态 {{ importStatusLabel(uploadResult.status) }}
              <template v-if="uploadResult.duplicate"> · duplicate=true（未写入数据）</template>
            </span>
          </template>
        </el-alert>

        <div class="result-grid">
          <div class="result-cell">
            <span class="sm-label">新建球员</span>
            <span class="sm-num">{{ formatInt(uploadResult.players_created) }}</span>
          </div>
          <div class="result-cell">
            <span class="sm-label">更新球员</span>
            <span class="sm-num">{{ formatInt(uploadResult.players_updated) }}</span>
          </div>
          <div class="result-cell">
            <span class="sm-label">匹配实例</span>
            <span class="sm-num">{{ formatInt(uploadResult.instances_matched) }}</span>
          </div>
          <div class="result-cell">
            <span class="sm-label">新建快照</span>
            <span class="sm-num">{{ formatInt(uploadResult.snapshots_created) }}</span>
          </div>
          <div class="result-cell">
            <span class="sm-label">新建交易</span>
            <span class="sm-num">{{ formatInt(uploadResult.transfers_created) }}</span>
          </div>
          <div class="result-cell">
            <span class="sm-label">跳过交易</span>
            <span class="sm-num">{{ formatInt(uploadResult.transfers_skipped) }}</span>
          </div>
          <div class="result-cell">
            <span class="sm-label">拒绝行</span>
            <span class="sm-num">{{ formatInt(uploadResult.rows_rejected) }}</span>
          </div>
          <div class="result-cell">
            <span class="sm-label">scan_id</span>
            <span class="sm-mono">{{ displayText(uploadResult.scan_id) }}</span>
          </div>
        </div>

        <div v-if="Object.keys(uploadResult.coverage ?? {}).length > 0" class="result-coverage">
          <CoverageBar
            v-for="[key, value] in Object.entries(uploadResult.coverage ?? {})"
            :key="key"
            :label="coverageLabel(key)"
            :value="value"
            dense
          />
        </div>

        <ul v-if="uploadResult.warnings.length > 0" class="warnings-list">
          <li v-for="warning in uploadResult.warnings" :key="warning">{{ warning }}</li>
        </ul>

        <div v-if="uploadResult.errors.length > 0" class="errors">
          <p class="sm-label">被拒绝的行（{{ uploadResult.errors.length }}）</p>
          <table class="error-table">
            <thead>
              <tr>
                <th>行号</th>
                <th>实体</th>
                <th>错误码</th>
                <th>说明</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(error, index) in uploadResult.errors" :key="`${error.code}-${index}`">
                <td class="sm-num">{{ formatInt(error.row) }}</td>
                <td>{{ displayText(error.entity) }}</td>
                <td class="sm-mono">{{ error.code }}</td>
                <td>{{ error.message }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <template #footer>
        导入按 `docs/DATA_PROTOCOL.md` 校验：缺 save_local_uid/name 的行被拒绝并记录，不会用默认值填充；部分失败时
        status=partial。
      </template>
    </SectionCard>

    <SectionCard
      title="FMSuperScout 接入"
      subtitle="第三方开源读取器（MIT）导出的 dump 由适配层转换成本系统的扫描协议；只读文件，不改游戏、存档或对方数据，并给出字段映射报告"
    >
      <div class="fmscout">
        <div class="fmscout__actions">
          <el-upload
            class="fmscout__uploader"
            accept=".json,application/json"
            :show-file-list="false"
            :disabled="fmscoutBusy"
            :http-request="handleFmscoutPreview"
          >
            <el-button size="small" :loading="fmscoutBusy">预览字段映射</el-button>
          </el-upload>
          <el-upload
            class="fmscout__uploader"
            accept=".json,application/json"
            :show-file-list="false"
            :disabled="fmscoutBusy"
            :http-request="handleFmscoutImport"
          >
            <el-button size="small" type="primary" :loading="fmscoutBusy">转换并导入</el-button>
          </el-upload>
          <el-upload
            class="fmscout__uploader"
            accept=".json,application/json"
            :show-file-list="false"
            :disabled="fmscoutBusy"
            :http-request="handleFmscoutValidate"
          >
            <el-button size="small" :loading="fmscoutBusy">真实数据审查</el-button>
          </el-upload>
          <span class="sm-text-2xs sm-text-faint">
            也可以直接把 dump 文件拖到上方「上传扫描数据」，后端会自动识别来源
          </span>
        </div>

        <p v-if="fmscoutInfo" class="sm-text-2xs sm-text-faint">
          上游 <a :href="fmscoutInfo.upstream.url" target="_blank" rel="noreferrer">{{ fmscoutInfo.upstream.name }}</a>
          ·{{ fmscoutInfo.upstream.license }} ·适配器 v{{ fmscoutInfo.version }} ·{{ fmscoutInfo.upstream.note }}
        </p>

        <ErrorState v-if="fmscoutError" :error="fmscoutError" compact title="FMSuperScout 处理失败" />
        <EmptyState
          v-else-if="!fmscoutReport && !fmscoutBusy && !fmscoutImported"
          title="还没有导入过 FMSuperScout 数据"
          description="在 FMSuperScout 里按 F9 导出，然后选择该 dump 文件预览或导入"
        />
        <div v-else-if="!fmscoutReport && fmscoutImported" class="sm-text-xs sm-text-soft">
          已从 FMSuperScout 导入
          {{ fmscoutImported }} 条记录（来自数据来源统计）；导入明细见下方「导入历史」。
        </div>

        <div v-if="validation" class="fmscout__validation">
          <el-alert
            :type="validation.verdict.status === 'pass' ? 'success' : validation.verdict.status === 'review' ? 'warning' : 'error'"
            :closable="false"
            show-icon
            :title="`审查结论：${validation.verdict.status} · ${validation.verdict.ready_to_import ? '可以导入' : '先处理阻塞项'}`"
          >
            <ul v-if="validation.verdict.blockers.length > 0" class="fmscout__list">
              <li v-for="item in validation.verdict.blockers" :key="item">阻塞：{{ item }}</li>
            </ul>
            <ul v-if="validation.verdict.review.length > 0" class="fmscout__list">
              <li v-for="item in validation.verdict.review" :key="item">复核：{{ item }}</li>
            </ul>
          </el-alert>
          <div class="fmscout__sections">
            <div v-for="section in validation.sections" :key="section.id" class="fmscout__section">
              <p class="sm-label">{{ section.title }}</p>
              <ul class="fmscout__list">
                <li v-for="row in section.rows" :key="`${section.id}-${row.label}`">
                  <span>{{ row.label }}</span>
                  <strong class="sm-num">{{ row.value }}</strong>
                  <span v-if="row.detail" class="sm-text-2xs sm-text-faint">{{ row.detail }}</span>
                </li>
              </ul>
            </div>
          </div>
        </div>

        <template v-if="fmscoutReport">
          <div class="fmscout__summary">
            <span>导出时间 {{ displayText(fmscoutReport.dump_generated) }}</span>
            <span>球员 {{ formatInt(fmscoutReport.players_converted) }} / {{ formatInt(fmscoutReport.players_total) }}</span>
            <span>球队 {{ formatInt(fmscoutReport.clubs_converted) }}</span>
            <span>我的俱乐部 {{ displayText(fmscoutReport.user_club) }}</span>
            <span>映射属性 {{ formatInt(fmscoutReport.attributes_mapped) }}</span>
            <span v-if="fmscoutReport.players_skipped > 0">跳过幽灵记录 {{ formatInt(fmscoutReport.players_skipped) }}</span>
          </div>

          <div v-if="fmscoutImport" class="fmscout__result">
            <el-alert
              :type="fmscoutImport.duplicate ? 'warning' : 'success'"
              :closable="false"
              show-icon
              :title="
                fmscoutImport.duplicate
                  ? `这份导出已导入过（scan_id=${displayText(fmscoutImport.scan_id)}），未写入新数据`
                  : `导入完成：新建球员 ${formatInt(fmscoutImport.players_created)}、快照 ${formatInt(fmscoutImport.snapshots_created)}、拒绝 ${formatInt(fmscoutImport.rows_rejected)}`
              "
            />
          </div>

          <div class="fmscout__grid">
            <div>
              <p class="sm-label">已映射字段</p>
              <p class="sm-text-xs sm-text-2">{{ fmscoutReport.mapped_fields.join('、') || EMPTY }}</p>
            </div>
            <div>
              <p class="sm-label">导出中不存在的字段（相关功能显示为不可用）</p>
              <p class="sm-text-xs sm-text-2">{{ fmscoutReport.absent_fields.join('、') || EMPTY }}</p>
            </div>
            <div>
              <p class="sm-label">忽略的属性</p>
              <p class="sm-text-xs sm-text-2">{{ fmscoutReport.attributes_ignored.join('、') || EMPTY }}</p>
            </div>
            <div>
              <p class="sm-label">字段覆盖率</p>
              <p class="sm-text-xs sm-text-2">
                {{
                  Object.entries(fmscoutReport.coverage)
                    .map(([key, value]) => `${key} ${formatPercent(value, 0)}`)
                    .join(' · ') || EMPTY
                }}
              </p>
            </div>
          </div>

          <el-collapse v-if="fmscoutReport.ignored_fields.length > 0" class="fmscout__ignored">
            <el-collapse-item :title="`被忽略的字段（${fmscoutReport.ignored_fields.length}）`" name="ignored">
              <ul class="fmscout__list">
                <li v-for="item in fmscoutReport.ignored_fields" :key="item.field">
                  <span class="sm-mono">{{ item.field }}</span> — {{ item.reason }}
                </li>
              </ul>
            </el-collapse-item>
          </el-collapse>

          <ul v-if="fmscoutReport.warnings.length > 0" class="fmscout__list">
            <li v-for="warning in fmscoutReport.warnings" :key="warning">{{ warning }}</li>
          </ul>

          <DataTable
            v-if="fmscoutPreviewPlayers.length > 0"
            :columns="fmscoutPreviewColumns"
            :rows="fmscoutPreviewPlayers"
            row-key="save_local_uid"
            dense
            :show-pagination="false"
            caption="转换后的样例球员（预览模式不写库）"
          />
        </template>
      </div>
    </SectionCard>

    <SectionCard
      title="阵容名单 CSV"
      subtitle="FMSuperScout 不提供一线队/预备队/青年队与租借状态；导入名单后阵容分析才能分梯队"
    >
      <div class="squad-csv">
        <div class="squad-csv__actions">
          <input
            ref="squadCsvInput"
            type="file"
            accept=".csv,text/csv"
            class="squad-csv__file"
            @change="(event: Event) => {
              const input = event.target as HTMLInputElement
              const file = input.files?.[0]
              if (file) void runSquadCsvImport(file)
              input.value = ''
            }"
          />
          <el-button size="small" :loading="squadCsvUploading" @click="(squadCsvInput as HTMLInputElement | null)?.click()">
            选择 CSV 并导入
          </el-button>
          <el-button size="small" text @click="downloadSquadCsvTemplate">下载模板</el-button>
        </div>
        <p class="squad-csv__hint">
          列名可用中文或英文：姓名/Name、球员ID、俱乐部/Club、阵容/Squad、租借/Loan、出生日期、国籍。
          有球员 ID 时按 ID 关联（置信度 1.0）；否则用姓名+生日+国籍+俱乐部打分，低于 0.8 只报告、不关联。
        </p>

        <template v-if="squadCsvResult">
          <div class="squad-csv__counts">
            <AppTag tag="synced" :label="`已关联 ${squadCsvResult.counts.assigned ?? 0}`" />
            <AppTag tag="needs_confirmation" :label="`待确认 ${squadCsvResult.counts.review ?? 0}`" />
            <AppTag tag="unknown" :label="`未匹配 ${squadCsvResult.counts.unmatched ?? 0}`" />
            <AppTag v-if="squadCsvResult.clubs_created > 0" tag="unknown" :label="`新建俱乐部 ${squadCsvResult.clubs_created}`" />
          </div>
          <ul v-if="squadCsvResult.warnings.length > 0" class="squad-csv__warnings">
            <li v-for="warning in squadCsvResult.warnings" :key="warning">{{ warning }}</li>
          </ul>
          <DataTable
            :columns="squadCsvColumns"
            :rows="squadCsvResult.rows"
            row-key="index"
            dense
            :show-pagination="false"
            caption="每行匹配结果（待确认/未匹配的行不会写入归属）"
          />
        </template>
      </div>
    </SectionCard>

    <div class="sm-grid sm-grid--wide-left">
      <SectionCard title="导入历史" subtitle="后端保留原始报文路径，便于重新解析" flush>
        <DataTable
          :columns="importColumns"
          :rows="imports"
          :loading="importsLoading"
          :error="importsError"
          row-key="id"
          expandable
          :empty-title="imports.length === 0 ? '还没有导入记录' : '暂无数据'"
          empty-description="导入第一份扫描文件后，这里会显示每次导入的状态、计数与警告。"
          @retry="loadDataset"
        >
          <template #expand="{ row }">
            <div class="import-detail">
              <p class="sm-text-2xs sm-text-faint">
                scan_id {{ displayText(row.scan_id) }} · 原始报文 {{ displayText(row.raw_payload_path) }} ·
                完成于 {{ formatDateTime(row.finished_at) }}
              </p>
              <ul v-if="row.warnings.length > 0" class="warnings-list">
                <li v-for="warning in row.warnings" :key="warning">{{ warning }}</li>
              </ul>
              <p v-else class="sm-text-2xs sm-text-faint">该任务没有警告。</p>
              <div v-if="row.coverage" class="import-coverage">
                <CoverageBar
                  v-for="[key, value] in coverageEntries(row.coverage)"
                  :key="key"
                  :label="coverageLabel(key)"
                  :value="value"
                  dense
                />
              </div>
            </div>
          </template>
        </DataTable>
      </SectionCard>

      <SectionCard title="数据覆盖度" subtitle="身份档案 / 有快照球员 / 字段非空比例；两个分母不得混用">
        <div v-if="summaryLoading && !summary" class="sm-stack">
          <el-skeleton :rows="4" animated />
        </div>
        <ErrorState v-else-if="summaryError" :error="summaryError" compact @retry="loadDataset" />
        <template v-else>
          <div class="coverage-counts">
            <div v-for="count in summaryCounts" :key="count.label" class="coverage-count">
              <span class="sm-label">{{ count.label }}</span>
              <span class="sm-num">{{ formatInt(count.value) }}</span>
            </div>
          </div>
          <p v-if="summaryCounts.length === 0" class="sm-text-2xs sm-text-faint">存档摘要中未返回记录数。</p>

          <hr class="sm-divider" />

          <div v-if="overviewLoading && !overview" class="sm-stack">
            <el-skeleton :rows="3" animated />
          </div>
          <ErrorState v-else-if="overviewError" :error="overviewError" compact @retry="loadDataset" />
          <div v-else-if="fieldCoverage.length === 0">
            <EmptyState
              title="字段覆盖度不可用"
              description="概览接口没有返回 coverage 字段，通常是因为尚未导入扫描数据。"
              compact
            />
          </div>
          <div v-else class="coverage-list">
            <CoverageBar
              v-for="[key, value] in fieldCoverage"
              :key="key"
              :label="coverageLabel(key)"
              :value="value"
              dense
            />
          </div>
        </template>
        <template #footer>
          最近导入 {{ formatDateTime(summary?.last_import?.finished_at ?? null) }} ·
          覆盖度低于 60% 时相关统计会不稳定
        </template>
      </SectionCard>
    </div>

    <SectionCard title="客户端兼容性" subtitle="读取器版本与游戏 build 的已知组合" flush>
      <DataTable
        :columns="compatibilityColumns"
        :rows="compatibility?.items ?? []"
        :loading="compatibilityLoading"
        :error="compatibilityError"
        :row-key="compatibilityKey"
        dense
        :empty-title="compatibilityLoading ? '正在加载' : '没有兼容性记录'"
        empty-description="后端 /compatibility 未返回任何记录；导入前请先用 Live Reader 的 probe 命令确认版本。"
        @retry="loadCompatibility"
      >
        <template #cell="{ row, column }">
          <template v-if="column.prop === 'status'">
            <AppTag
              :tag="row.status === 'verified' ? 'verified' : row.status === 'unsupported' ? 'error' : 'candidate'"
              :label="row.status === 'verified' ? '已验证' : row.status === 'unsupported' ? '不支持' : row.status === 'candidate' ? '待验证' : row.status"
            />
          </template>
          <template v-else>
            {{ column.formatter ? column.formatter(row) : EMPTY }}
          </template>
        </template>
        <template #toolbar>
          <span class="sm-text-2xs sm-text-faint">读取器版本：</span>
          <AppTag
            v-for="version in compatibility?.reader_versions ?? []"
            :key="version"
            :label="version"
            tone="neutral"
            allow-internal
          />
          <span v-if="(compatibility?.reader_versions ?? []).length === 0" class="sm-text-2xs sm-text-faint">未上报</span>
        </template>
      </DataTable>
    </SectionCard>

    <SectionCard title="如何生成真实数据" subtitle="Live Reader CLI 是当前唯一的真实数据来源">
      <div class="cli-layout">
        <div class="sm-stack sm-stack--tight">
          <p class="sm-label">命令</p>
          <pre class="sm-code">ScoutMind.LiveReader.exe status
ScoutMind.LiveReader.exe probe
ScoutMind.LiveReader.exe scan --out D:\scans\scan.json</pre>
          <p class="sm-text-2xs sm-text-faint">
            status 检查进程与读取器状态；probe 探测游戏 build 与兼容性；scan 输出符合 DATA_PROTOCOL v1 的扫描报文。
          </p>
        </div>
        <ol class="steps">
          <li>启动 FM27 并进入存档，保持游戏运行。</li>
          <li>运行 status / probe，确认版本出现在上方兼容性列表中。</li>
          <li>运行 scan 生成 .json（或 .ndjson）扫描文件。</li>
          <li>把文件拖入本页「上传扫描数据」，等待任务状态变为 succeeded / partial。</li>
          <li>回到概览与球员中心，确认球员数、快照数与覆盖度已更新。</li>
        </ol>
      </div>
      <template #footer>
        未导入扫描文件之前，界面不会显示任何伪造的球员或成交数据；demo_mode 下的 synthetic_fixture 记录会带横幅提示。
        派生的统计（分位数、估值、角色评分）都要求足够的真实样本。
      </template>
    </SectionCard>

    <p class="page-note">
      诊断提示：所有错误响应遵循 <code>{"error": {"code", "message", "details"}}</code> 结构；401 表示缺少
      X-ScoutMind-Token，503 表示数据库不可用。后端地址由 Vite 代理 <code>/api</code> → 127.0.0.1:8000 提供。
    </p>
      </el-collapse-item>
    </el-collapse>
    <el-dialog v-model="saveFileDialog" title="确认当前存档" width="600px" :close-on-click-modal="false">
      <p class="sm-text-xs sm-text-faint">
        读取器在存档目录中找到多个文件，无法自动判断当前载入的是哪一个。请选择你正在玩的存档；
        本次选择会记为人工确认，之后同步不再询问。
      </p>
      <div v-loading="saveFilesLoading" class="save-file-list">
        <el-radio-group v-model="selectedSaveFile">
          <el-radio v-for="file in saveFiles" :key="file.path" :value="file.path">
            <span class="save-file-name">{{ file.name }}</span>
            <span class="sm-text-2xs sm-text-faint">
              {{ formatBytes(file.size) }} · {{ formatDateTime(file.modified_at) }}
            </span>
          </el-radio>
        </el-radio-group>
        <p v-if="!saveFilesLoading && saveFiles.length === 0" class="sm-text-xs sm-text-faint">
          没有找到 .fm 存档文件，请确认 FM27 存档目录可读。
        </p>
      </div>
      <template #footer>
        <el-button @click="saveFileDialog = false">取消</el-button>
        <el-button type="primary" :disabled="!selectedSaveFile" :loading="liveScanStarting" @click="confirmSaveFile">
          确认并同步
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.save-file-list {
  margin-top: var(--sm-space-3);
  min-height: 80px;
}

.save-file-list :deep(.el-radio-group) {
  display: flex;
  flex-direction: column;
  align-items: stretch;
  gap: var(--sm-space-2);
}

.save-file-list :deep(.el-radio) {
  height: auto;
  padding: var(--sm-space-2);
  margin-right: 0;
  border: 1px solid var(--sm-border);
  border-radius: var(--sm-radius-sm);
}

.save-file-name {
  display: block;
  font-weight: 600;
}

.fmscout {
  display: flex;
  flex-direction: column;
  gap: var(--sm-space-3);
}

.fmscout__actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--sm-space-2);
}

.fmscout__uploader {
  display: inline-flex;
}

.fmscout__summary {
  display: flex;
  flex-wrap: wrap;
  gap: var(--sm-space-4);
  padding: var(--sm-space-2) var(--sm-space-3);
  border: 1px solid var(--sm-border);
  border-radius: var(--sm-radius-md);
  background: var(--sm-surface-2);
  font-size: var(--sm-fs-xs);
  color: var(--sm-text-2);
}

.fmscout__grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
  gap: var(--sm-space-3);
}

.fmscout__list {
  margin: 0;
  padding-left: var(--sm-space-4);
  font-size: var(--sm-fs-xs);
  line-height: 1.65;
  color: var(--sm-text-2);
}

.fmscout__validation {
  display: flex;
  flex-direction: column;
  gap: var(--sm-space-3);
}

.fmscout__sections {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
  gap: var(--sm-space-3);
}

.fmscout__section {
  padding: var(--sm-space-3);
  border: 1px solid var(--sm-border);
  border-radius: var(--sm-radius-md);
  background: var(--sm-surface-2);
}

.fmscout__section .fmscout__list li {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: var(--sm-space-2);
}

.fmscout__ignored {
  border-top: 1px solid var(--sm-border);
  padding-top: var(--sm-space-2);
}
.real-data-warning {
  margin-bottom: 0;
}

.upload-layout {
  display: grid;
  grid-template-columns: minmax(0, 1.6fr) minmax(280px, 1fr);
  gap: var(--sm-space-4);
}

.uploader :deep(.el-upload-dragger) {
  padding: var(--sm-space-5) var(--sm-space-4);
  border-radius: var(--sm-radius-md);
  background: var(--sm-surface-2);
}

.uploader__title {
  color: var(--sm-text);
  font-size: var(--sm-fs-sm);
  font-weight: var(--sm-fw-medium);
}

.uploader__hint {
  margin-top: var(--sm-space-1);
  color: var(--sm-text-3);
  font-size: var(--sm-fs-2xs);
  line-height: 1.6;
}

.upload-meta {
  display: flex;
  flex-direction: column;
  gap: var(--sm-space-2);
  min-width: 0;
}

.capability-list {
  display: flex;
  flex-wrap: wrap;
  gap: var(--sm-space-1);
}

.upload-pending {
  margin-top: var(--sm-space-3);
}

.upload-result {
  display: flex;
  flex-direction: column;
  gap: var(--sm-space-3);
  margin-top: var(--sm-space-4);
  padding-top: var(--sm-space-3);
  border-top: 1px solid var(--sm-border);
}

.result-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(128px, 1fr));
  gap: var(--sm-space-2);
}

.result-cell {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: var(--sm-space-2);
  border: 1px solid var(--sm-border);
  border-radius: var(--sm-radius-md);
  background: var(--sm-surface-2);
  font-size: var(--sm-fs-sm);
}

.result-cell .sm-num {
  font-weight: var(--sm-fw-semibold);
}

.result-coverage {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: var(--sm-space-2);
}

.warnings-list {
  display: flex;
  flex-direction: column;
  gap: 2px;
  margin: 0;
  padding-left: var(--sm-space-4);
  color: var(--sm-warn);
  font-size: var(--sm-fs-2xs);
  line-height: 1.6;
}

.errors {
  display: flex;
  flex-direction: column;
  gap: var(--sm-space-1);
}

.error-table {
  width: 100%;
  border-collapse: collapse;
  font-size: var(--sm-fs-xs);
}

.error-table th,
.error-table td {
  padding: var(--sm-space-1) var(--sm-space-2);
  border-bottom: 1px solid var(--sm-border);
  text-align: left;
}

.error-table th {
  color: var(--sm-text-3);
  font-weight: var(--sm-fw-medium);
}

.import-detail {
  display: flex;
  flex-direction: column;
  gap: var(--sm-space-2);
}

.import-coverage {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: var(--sm-space-2);
}

.coverage-counts {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--sm-space-2);
  margin-bottom: var(--sm-space-3);
}

.coverage-count {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: var(--sm-space-2);
  border: 1px solid var(--sm-border);
  border-radius: var(--sm-radius-md);
  background: var(--sm-surface-2);
  font-size: var(--sm-fs-lg);
  font-weight: var(--sm-fw-semibold);
}

.coverage-list {
  display: flex;
  flex-direction: column;
  gap: var(--sm-space-2);
}

.cli-layout {
  display: grid;
  grid-template-columns: minmax(0, 1.2fr) minmax(0, 1fr);
  gap: var(--sm-space-4);
}

.steps {
  display: flex;
  flex-direction: column;
  gap: var(--sm-space-1);
  margin: 0;
  padding-left: var(--sm-space-4);
  color: var(--sm-text-2);
  font-size: var(--sm-fs-xs);
  line-height: 1.7;
}

.page-note {
  color: var(--sm-text-3);
  font-size: var(--sm-fs-2xs);
  line-height: 1.7;
}

.page-note code {
  padding: 0 3px;
  border-radius: 3px;
  background: var(--sm-surface-3);
  font-family: var(--sm-font-mono);
}

@media (max-width: 1180px) {
  .upload-layout,
  .cli-layout {
    grid-template-columns: minmax(0, 1fr);
  }
}
.squad-csv {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.squad-csv__actions {
  display: flex;
  gap: 8px;
  align-items: center;
}

.squad-csv__file {
  display: none;
}

.squad-csv__hint {
  margin: 0;
  color: var(--el-text-color-secondary);
  font-size: 12px;
}

.squad-csv__counts {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

.squad-csv__warnings {
  margin: 0;
  padding-left: 18px;
  color: var(--el-color-warning);
  font-size: 12px;
}

/* ---------- V3.3.0 数据中心 ---------- */

.hub-grid {
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
}

.hub-list {
  display: flex;
  flex-direction: column;
  gap: var(--sm-space-2);
  margin: 0;
}

.hub-list > div {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sm-space-2);
  padding-bottom: var(--sm-space-1);
  border-bottom: 1px solid var(--sm-border);
}

.hub-list dt {
  color: var(--sm-text-2);
  font-size: var(--sm-fs-xs);
}

.hub-list dd {
  display: flex;
  align-items: center;
  gap: var(--sm-space-1);
  margin: 0;
  font-size: var(--sm-fs-sm);
  color: var(--sm-text);
}

.hub-file {
  display: none;
}

.hub-progress {
  margin-top: var(--sm-space-4);
}

.hub-result {
  display: flex;
  flex-direction: column;
  gap: var(--sm-space-3);
  margin-top: var(--sm-space-4);
  padding-top: var(--sm-space-3);
  border-top: 1px solid var(--sm-border);
}

.hub-quarantine {
  display: flex;
  flex-direction: column;
  gap: 2px;
  margin: 0;
  padding-left: var(--sm-space-4);
  color: var(--sm-warn);
  font-size: var(--sm-fs-2xs);
  line-height: 1.6;
}

.hub-status-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(148px, 1fr));
  gap: var(--sm-space-2);
}

.hub-status-cell {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: var(--sm-space-2);
  border: 1px solid var(--sm-border);
  border-radius: var(--sm-radius-md);
  background: var(--sm-surface-2);
  font-size: var(--sm-fs-sm);
}

.hub-status-cell .sm-num {
  font-weight: var(--sm-fw-semibold);
}

.health-reasons {
  margin-top: var(--sm-space-3);
}

.health-empty {
  margin-top: var(--sm-space-3);
}

.health-actions {
  display: flex;
  flex-wrap: wrap;
  gap: var(--sm-space-2);
  margin-top: var(--sm-space-3);
}

.health-checks {
  display: flex;
  flex-direction: column;
  gap: var(--sm-space-1);
  margin-top: var(--sm-space-3);
  padding: 0;
  list-style: none;
  font-size: var(--sm-fs-xs);
}

.health-checks li {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--sm-space-2);
}

.dev-diagnostics {
  margin-top: var(--sm-space-4);
}

.dev-title {
  color: var(--sm-text-2);
  font-size: var(--sm-fs-xs);
  letter-spacing: 0.02em;
}

@media (max-width: 1180px) {
  .hub-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>

