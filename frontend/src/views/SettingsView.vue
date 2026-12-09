/**
 * 系统设置：普通用户只需要看到版本、游戏连接、存储位置、备份说明、外观与关于。
 *
 * 令牌、后端地址等内部配置收进「开发者选项」，默认折叠。
 * 备份与更新只陈述真实状态，不提供没有后端支撑的假按钮。
 */

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { getAgentConfig, saveAgentConfig, testAgentConfig, type AgentConfigStatus } from '../api/agentConfig'
import { getHealth } from '../api/bootstrap'
import { getDataHubStatus } from '../api/datahub'
import {
  getNamePatchStatus,
  scanNamePatch,
  type NamePatchScan,
  type NamePatchStatus,
} from '../api/localization'
import { asApiError, type ApiError } from '../api/client'
import type { HealthResponse } from '../types/bootstrap'
import type { DataHubStatus } from '../types/datahub'
import { listAlerts } from '../api/watchlist'
import KpiCard from '../components/KpiCard.vue'
import PageHeader from '../components/PageHeader.vue'
import SectionCard from '../components/SectionCard.vue'
import AppLogo from '../components/AppLogo.vue'
import { useSessionStore } from '../stores/session'
import { useOnboardingStore } from '../stores/onboarding'
import { displayText, formatDateTime, formatInt } from '../utils/format'
import { getMotionPreference, setMotionPreference, type MotionPreference } from '../utils/preferences'
import {
  CURRENCY_CODES,
  CURRENCY_LABELS,
  CURRENCY_SYMBOLS,
  getCurrencySettings,
  getRatesSnapshot,
  ratesStatus,
  refreshRates,
  setDisplayCurrency,
  setManualRates,
  updateCurrencySettings,
  type CurrencyCode,
} from '../utils/currency'

const session = useSessionStore()
const aiConfig = ref<AgentConfigStatus | null>(null)
const aiForm = ref({
  enabled: false,
  preset: 'deepseek',
  base_url: 'https://api.deepseek.com',
  model: 'deepseek-chat',
  api_key: '',
})
const aiSaving = ref(false)
const aiTesting = ref(false)

/** 滚动到 AI 配置卡片（页面顶部按钮与 AI 助手页链接共用）。 */
function scrollToAiConfig(): void {
  document.getElementById('ai-config')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
}

async function loadAgentConfig(): Promise<void> {
  try {
    const status = await getAgentConfig()
    aiConfig.value = status
    aiForm.value = {
      enabled: status.enabled,
      preset: status.preset ?? 'deepseek',
      base_url: status.base_url,
      model: status.model,
      api_key: '',
    }
  } catch {
    aiConfig.value = null
  }
}

async function saveAgentConfigForm(): Promise<void> {
  aiSaving.value = true
  try {
    aiConfig.value = await saveAgentConfig({
      enabled: aiForm.value.enabled,
      preset: aiForm.value.preset,
      base_url: aiForm.value.preset === 'custom' ? aiForm.value.base_url : undefined,
      model: aiForm.value.preset === 'custom' ? aiForm.value.model : undefined,
      api_key: aiForm.value.api_key || undefined,
    })
    aiForm.value.api_key = ''
    ElMessage.success('已保存 AI 模型配置')
  } catch (caught) {
    ElMessage.error(asApiError(caught).message)
  } finally {
    aiSaving.value = false
  }
}

async function testAgentConfigConnection(): Promise<void> {
  aiTesting.value = true
  try {
    const result = await testAgentConfig({
      enabled: aiForm.value.enabled,
      preset: aiForm.value.preset,
      base_url: aiForm.value.preset === 'custom' ? aiForm.value.base_url : undefined,
      model: aiForm.value.preset === 'custom' ? aiForm.value.model : undefined,
      api_key: aiForm.value.api_key || undefined,
    })
    if (result.ok) ElMessage.success(result.message)
    else ElMessage.warning(result.message)
  } catch (caught) {
    ElMessage.error(asApiError(caught).message)
  } finally {
    aiTesting.value = false
  }
}

async function clearAgentKey(): Promise<void> {
  aiSaving.value = true
  try {
    aiConfig.value = await saveAgentConfig({ enabled: false, clear_api_key: true })
    ElMessage.success('已清除 API Key')
  } catch (caught) {
    ElMessage.error(asApiError(caught).message)
  } finally {
    aiSaving.value = false
  }
}
const onboarding = useOnboardingStore()

const health = ref<HealthResponse | null>(null)
const hub = ref<DataHubStatus | null>(null)
/** 未读提醒数量：来自提醒接口，读取失败时显示 —。 */
const unreadAlerts = ref<number | null>(null)
const hubUnavailable = ref(false)
const loading = ref(false)
const loadError = ref<ApiError | null>(null)

const desktop = ref<ScoutMindDesktopInfo | null>(null)
const desktopUnavailable = ref(false)

const tokenDraft = ref(session.token)
const motion = ref<MotionPreference>(getMotionPreference())

const initialCurrency = getCurrencySettings()
const currency = ref<CurrencyCode>(initialCurrency.code)
const autoRefreshRates = ref(initialCurrency.autoRefresh)
const showRateTime = ref(initialCurrency.showRateTime)
const rateInfo = ref(ratesStatus())
const refreshingRates = ref(false)
/** 存档币种：自动识别为 UNKNOWN 时，由用户显式声明（人工证据，不改原始金额）。 */
const saveCurrency = ref<CurrencyCode>('EUR')
const saveCurrencyStatus = ref('UNKNOWN')
const saveCurrencyStatusText = ref('尚未识别')
const declaringSaveCurrency = ref(false)
/** 游戏内货币偏好（只读）：只有已验证且构建匹配的索引才会自动应用。 */
const fm27PreferenceText = ref('只读偏好：尚未读取')
/** V4.5.7 货币模式：默认跟随 FM27；独立显示需用户明确选择。 */
const currencyMode = ref<'follow_fm27' | 'independent'>('follow_fm27')
const currencyStatusText = ref('尚未读取游戏货币')
const switchingCurrencyMode = ref(false)

/** 中文名称补丁（爆棚）：检测路径、补丁状态与最近一次真实解析结果。 */
const namePatch = ref<NamePatchScan | NamePatchStatus | null>(null)
const scanningNames = ref(false)
const nameScanApplied = ref<NamePatchScan['applied'] | null>(null)

const lastNameScan = computed<NamePatchScan | null>(() =>
  namePatch.value && 'failed_files' in namePatch.value ? namePatch.value : null,
)

function exportNamePatchReport(): void {
  if (!namePatch.value) return
  const blob = new Blob([JSON.stringify(namePatch.value, null, 2)], { type: 'application/json' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `scoutmind-name-patch-report-${Date.now()}.json`
  link.click()
  URL.revokeObjectURL(url)
}

async function loadNamePatch(): Promise<void> {
  try {
    namePatch.value = await getNamePatchStatus()
  } catch {
    namePatch.value = null
  }
}

async function scanNames(force = false): Promise<void> {
  scanningNames.value = true
  try {
    const result = await scanNamePatch(force)
    namePatch.value = result
    nameScanApplied.value = result.applied ?? null
    if (result.failed_files) {
      ElMessage.warning(`扫描完成：${result.parsed_files} 个文件解析成功，${result.failed_files} 个无法解析`)
    } else {
      ElMessage.success(`扫描完成：俱乐部中文名 ${result.club_names} 个，球员中文名 ${result.player_names} 个`)
    }
  } catch (failure) {
    ElMessage.error(asApiError(failure).message || '扫描中文名称补丁失败')
  } finally {
    scanningNames.value = false
  }
}

/** 币种识别状态：把后端枚举翻译成普通用户能读懂的说明。 */
const CURRENCY_STATUS_LABELS: Record<string, string> = {
  UNRESOLVED: '待确认',
  UNKNOWN: '未识别',
  DETECTED: '已自动识别',
  MAPPED: '已映射',
  CONFIRMED: '已确认',
  DECLARED: '已人工声明',
}

function describeCurrencyStatus(status: string | null | undefined): string {
  if (!status) return '待确认'
  return CURRENCY_STATUS_LABELS[status.toUpperCase()] ?? status
}

async function loadFm27Preference(): Promise<void> {
  try {
    const response = await fetch('/api/v1/currency/fm27-preferences', { cache: 'no-store' })
    if (!response.ok) {
      fm27PreferenceText.value = '无法读取游戏内货币偏好'
      return
    }
    const payload = (await response.json()) as {
      available?: boolean
      selected_currency_index?: number | null
      detected_iso?: string | null
      game_build?: string | null
      build_source?: string
      currency_mode?: 'follow_fm27' | 'independent'
      display_currency?: string
      currency_status?: string
      mapping_resolution?: { status?: string; reason?: string } | null
    }
    if (payload.currency_mode) currencyMode.value = payload.currency_mode
    currencyStatusText.value = describeCurrencyStatus(payload.currency_status)
    if (!payload.available) {
      fm27PreferenceText.value = '未找到 FM27 偏好文件（游戏可能尚未运行）'
      return
    }
    const index = payload.selected_currency_index
    if (payload.detected_iso) {
      fm27PreferenceText.value = `索引 ${index} → ${payload.detected_iso}（已验证，构建匹配：${payload.game_build ?? '未知'}）`
    } else {
      const reason = payload.mapping_resolution?.reason ?? '索引未校准'
      fm27PreferenceText.value = `索引 ${index} · 不自动换算：${reason}`
    }
  } catch {
    fm27PreferenceText.value = '无法读取游戏内货币偏好'
  }
}

/** 切换货币模式；切回跟随模式时后端立即重读游戏货币。 */
async function onCurrencyModeChange(value: string | number | boolean | undefined): Promise<void> {
  const mode = value === 'independent' ? 'independent' : 'follow_fm27'
  switchingCurrencyMode.value = true
  try {
    const response = await fetch('/api/v1/currency/preference', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ mode }),
    })
    if (!response.ok) throw new Error('切换失败')
    const payload = (await response.json()) as {
      display_currency?: string
      mode?: 'follow_fm27' | 'independent'
      currency_status?: string
    }
    if (payload.mode) currencyMode.value = payload.mode
    currencyStatusText.value = describeCurrencyStatus(payload.currency_status)
    if (payload.display_currency && (CURRENCY_CODES as readonly string[]).includes(payload.display_currency)) {
      currency.value = payload.display_currency as CurrencyCode
      setDisplayCurrency(currency.value)
    }
    ElMessage.success(
      mode === 'follow_fm27' ? '已切换到跟随 FM27：所有页面使用游戏内货币' : '已切换到独立显示模式',
    )
    void loadFm27Preference()
  } catch {
    ElMessage.warning('货币模式切换失败，请确认后端已启动')
    void loadFm27Preference()
  } finally {
    switchingCurrencyMode.value = false
  }
}

async function loadSaveCurrency(): Promise<void> {
  try {
    const response = await fetch('/api/v1/currency/save-currency', { cache: 'no-store' })
    if (!response.ok) return
    const payload = (await response.json()) as {
      currency?: string | null
      status?: string
      source?: string
    }
    if (payload.currency && (CURRENCY_CODES as readonly string[]).includes(payload.currency)) {
      saveCurrency.value = payload.currency as CurrencyCode
    }
    saveCurrencyStatus.value = payload.status ?? 'UNKNOWN'
    saveCurrencyStatusText.value = payload.currency
      ? `当前：${payload.currency}（${describeCurrencyStatus(payload.status)}）`
      : '尚未识别存档币种：可在此声明存档实际使用的货币'
  } catch {
    saveCurrencyStatusText.value = '无法读取存档币种状态'
  }
}

async function declareSaveCurrency(): Promise<void> {
  declaringSaveCurrency.value = true
  try {
    const response = await fetch('/api/v1/currency/save-currency/declare', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ currency: saveCurrency.value, declared_by: 'settings' }),
    })
    if (!response.ok) throw new Error('声明失败')
    saveCurrencyStatus.value = 'CONFIRMED'
    saveCurrencyStatusText.value = `已声明：${saveCurrency.value}（人工证据）`
    ElMessage.success(`存档币种已声明为 ${saveCurrency.value}`)
  } catch {
    ElMessage.warning('存档币种声明失败，请确认后端已启动')
  } finally {
    declaringSaveCurrency.value = false
  }
}
const manualRateCodes = ['GBP', 'USD', 'CNY', 'JPY'] as const
const manualRates = ref<Record<'GBP' | 'USD' | 'CNY' | 'JPY', number>>({
  GBP: getRatesSnapshot()?.rates.GBP ?? 0,
  USD: getRatesSnapshot()?.rates.USD ?? 0,
  CNY: getRatesSnapshot()?.rates.CNY ?? 0,
  JPY: getRatesSnapshot()?.rates.JPY ?? 0,
})

/** 汇率来源说明；无缓存时明确告知。 */
const rateText = computed(() => {
  const info = rateInfo.value
  if (!info.available) return '暂无可用汇率，金额会显示“无法转换”'
  const age = info.ageDays === null ? '' : ` · ${info.ageDays < 1 ? '今天' : `${Math.floor(info.ageDays)} 天前`}`
  const stale = info.stale ? ' · 已过期，建议更新' : ''
  return `来源 ${info.source} · 更新于 ${formatDateTime(info.fetchedAt)}${age}${stale}`
})

/** 切换显示货币，所有页面金额立即重算。 */
function onCurrencyChange(value: CurrencyCode): void {
  setDisplayCurrency(value)
  ElMessage.success(`金额已切换为 ${CURRENCY_LABELS[value]}（${CURRENCY_SYMBOLS[value]}）`)
}

/** 保存自动更新与显示偏好。 */
function onCurrencyPrefChange(): void {
  updateCurrencySettings({ autoRefresh: autoRefreshRates.value, showRateTime: showRateTime.value })
}

/** 在线更新汇率；失败时保留缓存并提示。 */
async function refreshRatesNow(): Promise<void> {
  refreshingRates.value = true
  try {
    await refreshRates()
    rateInfo.value = ratesStatus()
    ElMessage.success('汇率已更新')
  } catch (caught) {
    rateInfo.value = ratesStatus()
    ElMessage.warning(caught instanceof Error ? caught.message : '汇率更新失败')
  } finally {
    refreshingRates.value = false
  }
}

/** 保存手动汇率（以 EUR 为基准）。 */
function saveManualRates(): void {
  const values = manualRates.value
  if (Object.values(values).some((value) => !Number.isFinite(value) || value <= 0)) {
    ElMessage.warning('汇率必须是大于 0 的数字')
    return
  }
  try {
    setManualRates(values)
    rateInfo.value = ratesStatus()
    ElMessage.success('已使用手动汇率')
  } catch (caught) {
    ElMessage.error(caught instanceof Error ? caught.message : '手动汇率无效')
  }
}

/** 游戏连接文案。 */
const gameText = computed(() => {
  if (hubUnavailable.value) return '数据中心接口暂不可用'
  const game = hub.value?.game
  if (!game) return '状态未知'
  if (game.running) return game.version ? `已连接 · 版本 ${game.version}` : '已连接'
  if (game.detected) return '未检测到 Football Manager 27'
  return game.message || '无法检测'
})

/** 数据存储位置：桌面版显示真实数据目录，浏览器模式给出说明。 */
const storagePath = computed(() => {
  if (desktop.value) return desktop.value.dataDir
  if (desktopUnavailable.value) return '浏览器模式：由本机后端管理数据目录'
  return '正在读取桌面信息…'
})

/** 备份说明。 */
const backupHint = computed(() =>
  desktop.value
    ? '退出 ScoutMind 后，把数据目录整体复制到安全位置即可完成备份；恢复时把备份目录放回原位置再启动。'
    : '桌面版会把数据保存在本机数据目录。浏览器模式下请通过桌面版进行备份与恢复。',
)

/** 版本号：优先桌面版版本，其次后端版本。 */
const versionText = computed(() => desktop.value?.version ?? session.version)

/** 记录数摘要。 */
const recordsText = computed(() => {
  const records = hub.value?.records
  if (!records) return '—'
  return `球员 ${formatInt(records.players)} · 转会 ${formatInt(records.transfers)} · 俱乐部 ${formatInt(records.clubs)}`
})

/** 加载健康状态与数据中心状态。 */
async function load(): Promise<void> {
  loading.value = true
  loadError.value = null
  try {
    health.value = await getHealth()
  } catch (caught) {
    loadError.value = asApiError(caught)
  }
  try {
    hub.value = await getDataHubStatus()
    hubUnavailable.value = false
  } catch {
    hub.value = null
    hubUnavailable.value = true
  }
  loading.value = false
}

/** 读取未读提醒数量；接口不可用时保持 —。 */
async function loadUnreadAlerts(): Promise<void> {
  try {
    const response = await listAlerts(session.activeSaveId ?? undefined, true)
    unreadAlerts.value = response.total ?? 0
  } catch {
    unreadAlerts.value = null
  }
}

/** 读取桌面外壳信息；浏览器中静默跳过。 */
async function loadDesktop(): Promise<void> {
  const bridge = window.scoutmindDesktop
  if (!bridge) {
    desktopUnavailable.value = true
    return
  }
  try {
    desktop.value = await bridge.getInfo()
  } catch {
    desktopUnavailable.value = true
  }
}

/** 复制存储路径。 */
async function copyPath(): Promise<void> {
  const text = desktop.value?.dataDir
  if (!text) {
    ElMessage.warning('当前没有可复制的数据目录')
    return
  }
  try {
    await navigator.clipboard.writeText(text)
    ElMessage.success('数据目录已复制')
  } catch {
    ElMessage.warning('复制失败，请手动选中路径复制')
  }
}

/** 切换界面动效。 */
function onMotionChange(value: string | number | boolean): void {
  const next: MotionPreference = value === true ? 'reduced' : 'auto'
  motion.value = next
  setMotionPreference(next)
  ElMessage.success(next === 'reduced' ? '已关闭界面动效' : '界面动效将跟随系统设置')
}

/** 保存 API 令牌。 */
async function saveToken(): Promise<void> {
  session.applyToken(tokenDraft.value)
  await session.load()
  ElMessage.success(tokenDraft.value ? '令牌已保存' : '令牌已清除')
}

/** 清除 API 令牌。 */
function clearToken(): void {
  tokenDraft.value = ''
  session.applyToken('')
  void session.load()
  ElMessage.success('令牌已清除')
}

onMounted(() => {
  void load()
  void loadDesktop()
  void loadUnreadAlerts()
  void loadSaveCurrency()
  void loadFm27Preference()
  void loadNamePatch()
  void loadAgentConfig()
  if (window.location.hash === '#ai-config') { setTimeout(scrollToAiConfig, 300) }
  if (autoRefreshRates.value) {
    refreshRates()
      .then(() => {
        rateInfo.value = ratesStatus()
      })
      .catch(() => {
        // 离线时继续使用缓存汇率。
      })
  }
})
</script>

<template>
  <div class="sm-page">
    <PageHeader icon="settings" title="系统设置" description="管理货币显示、游戏连接、存档与界面偏好。">
      <template #meta>
        <span class="settings-meta">版本 v{{ versionText }}</span>
        <span class="settings-meta">当前存档 {{ displayText(session.activeSave?.name) }}</span>
      </template>
      <template #actions>
        <el-button size="small" @click="scrollToAiConfig">配置 AI Key</el-button>
        <el-button size="small" :loading="loading" @click="load">刷新</el-button>
      </template>
    </PageHeader>

    <div class="sm-grid sm-grid--4">
      <KpiCard
        label="显示货币"
        :value="currency"
        :unit="CURRENCY_SYMBOLS[currency]"
        hint="原始金额与币种保持不变"
        icon="transfers"
        icon-tone="orange"
      />
      <KpiCard
        label="游戏连接"
        :value="hub?.game.running ? '已连接' : hub ? '未连接' : '未知'"
        hint="FM27 · 后台被动读取"
        icon="data"
        icon-tone="green"
        :loading="loading && !hub"
      />
      <KpiCard
        label="当前存档"
        :value="formatInt(session.saves.length)"
        unit="个"
        :hint="displayText(session.activeSave?.name)"
        icon="overview"
        icon-tone="blue"
      />
      <KpiCard
        label="未读通知"
        :value="unreadAlerts === null ? '—' : formatInt(unreadAlerts)"
        unit="项"
        hint="合同到期与关注球员提醒"
        icon="alert"
        icon-tone="violet"
      />
    </div>

    <el-alert
      v-if="loadError"
      type="error"
      :closable="false"
      show-icon
      :title="loadError.isNetworkError ? '无法连接本地服务' : '部分设置无法读取'"
    >
      <span class="sm-text-xs">{{ loadError.message }}</span>
    </el-alert>

    <div class="sm-grid sm-grid--2">
      <SectionCard title="软件版本" subtitle="当前运行的 ScoutMind FM27">
        <dl class="kv">
          <div><dt>版本</dt><dd>v{{ versionText }}</dd></div>
          <div><dt>产品</dt><dd>{{ displayText(desktop?.product ?? session.product) }}</dd></div>
          <div><dt>运行方式</dt><dd>{{ desktop ? 'Windows 桌面版 · 完全本地运行' : '浏览器界面 · 连接本机服务' }}</dd></div>
        </dl>
      </SectionCard>

      <SectionCard title="游戏连接" subtitle="Football Manager 27 与本机服务的连接状态">
        <dl class="kv">
          <div>
            <dt>游戏</dt>
            <dd>
              <span class="dot" :class="hub?.game.running ? 'dot--ok' : 'dot--idle'" aria-hidden="true" />
              {{ gameText }}
            </dd>
          </div>
          <div><dt>当前存档</dt><dd>{{ displayText(hub?.save.name ?? session.activeSave?.name) }}</dd></div>
          <div><dt>后端服务</dt><dd>{{ health ? '运行中' : '未连接' }}<span v-if="health" class="sm-text-2xs sm-text-faint"> · {{ health.database }}</span></dd></div>
        </dl>
      </SectionCard>

      <SectionCard title="数据存储位置" subtitle="所有数据保存在本机，不会上传">
        <p class="path">{{ storagePath }}</p>
        <div class="row">
          <el-button size="small" :disabled="!desktop" @click="copyPath">复制路径</el-button>
          <span class="sm-text-2xs sm-text-faint">记录：{{ recordsText }}</span>
        </div>
      </SectionCard>

      <SectionCard title="备份与恢复" subtitle="由数据目录整体备份">
        <p class="sm-hint">{{ backupHint }}</p>
        <p v-if="desktop" class="sm-text-2xs sm-text-faint">日志目录：{{ desktop.logsDir }}</p>
      </SectionCard>

      <SectionCard title="外观" subtitle="浅色专业界面">
        <dl class="kv">
          <div><dt>主题</dt><dd>Premium Light（固定）</dd></div>
          <div>
            <dt>界面动效</dt>
            <dd>
              <el-switch
                :model-value="motion === 'reduced'"
                active-text="关闭"
                inactive-text="跟随系统"
                inline-prompt
                @update:model-value="onMotionChange"
              />
            </dd>
          </div>
        </dl>
        <p class="sm-text-2xs sm-text-faint">关闭后仍保留全部功能，只停止过渡与微光动画。</p>
      </SectionCard>

      <SectionCard title="货币与汇率" subtitle="统一决定所有页面的金额显示，原始金额不会被修改">
        <dl class="kv">
          <div>
            <dt>货币模式</dt>
            <dd>
              <el-radio-group
                v-model="currencyMode"
                size="small"
                data-testid="currency-mode"
                :disabled="switchingCurrencyMode"
                @change="onCurrencyModeChange"
              >
                <el-radio-button value="follow_fm27">跟随 FM27（推荐）</el-radio-button>
                <el-radio-button value="independent">独立显示</el-radio-button>
              </el-radio-group>
              <span class="sm-text-2xs sm-text-faint">{{ currencyStatusText }}</span>
            </dd>
          </div>
          <div>
            <dt>显示货币</dt>
            <dd>
              <el-select v-model="currency" size="small" style="width: 220px" data-testid="currency-select" @change="onCurrencyChange">
                <el-option
                  v-for="code in CURRENCY_CODES"
                  :key="code"
                  :value="code"
                  :label="`${code} ${CURRENCY_SYMBOLS[code]} — ${CURRENCY_LABELS[code]}`"
                />
              </el-select>
            </dd>
          </div>
          <div>
            <dt>自动更新</dt>
            <dd>
              <el-switch v-model="autoRefreshRates" @change="onCurrencyPrefChange" />
              <span class="sm-text-2xs sm-text-faint">启动时尝试获取最新汇率</span>
            </dd>
          </div>
          <div>
            <dt>存档币种</dt>
            <dd>
              <el-select v-model="saveCurrency" size="small" style="width: 160px" data-testid="save-currency-select">
                <el-option v-for="code in CURRENCY_CODES" :key="code" :value="code" :label="`${code} ${CURRENCY_SYMBOLS[code]}`" />
              </el-select>
              <el-button size="small" :loading="declaringSaveCurrency" @click="declareSaveCurrency">声明</el-button>
              <span class="sm-text-2xs sm-text-faint">{{ saveCurrencyStatusText }}</span>
            </dd>
          </div>
          <div>
            <dt>游戏内货币</dt>
            <dd>
              <span class="sm-text-2xs sm-text-faint">{{ fm27PreferenceText }}</span>
              <span class="sm-text-2xs sm-text-faint">只读偏好文件，不改游戏设置；未校准不换算。</span>
            </dd>
          </div>
          <div>
            <dt>汇率信息</dt>
            <dd>
              <span class="sm-text-xs">{{ rateText }}</span>
              <el-switch v-model="showRateTime" size="small" active-text="在提示中显示来源与时间" @change="onCurrencyPrefChange" />
            </dd>
          </div>
        </dl>
        <div class="row">
          <el-button size="small" :loading="refreshingRates" @click="refreshRatesNow">更新汇率</el-button>
        </div>
        <p class="sm-text-2xs sm-text-faint">
          汇率只用于界面金额换算，不会改变游戏数据、转会记录或 AI 的财务判断。
        </p>
        <el-collapse class="rate-manual">
          <el-collapse-item title="手动设置汇率（EUR 为基准）" name="manual">
            <div class="rate-grid">
              <label v-for="code in manualRateCodes" :key="code" class="rate-item">
                <span>{{ code }}</span>
                <el-input-number v-model="manualRates[code]" :min="0.0001" :step="0.01" :precision="4" size="small" controls-position="right" />
              </label>
            </div>
            <el-button size="small" type="primary" @click="saveManualRates">使用手动汇率</el-button>
          </el-collapse-item>
        </el-collapse>
      </SectionCard>

      <SectionCard
        title="游戏数据 · 中文名称同步"
        subtitle="读取用户已安装的 FM27/爆棚补丁，英文原名始终保留"
      >
        <dl class="kv">
          <div>
            <dt>游戏安装目录</dt>
            <dd><span class="sm-text-xs">{{ namePatch?.install_dir || '未检测到' }}</span></dd>
          </div>
          <div>
            <dt>当前数据库版本</dt>
            <dd>
              <span class="sm-text-xs">{{ namePatch?.selected_version || '未检测到' }}</span>
              <span class="sm-text-2xs sm-text-faint">可用版本：{{ namePatch?.versions?.join(' / ') || '—' }}</span>
            </dd>
          </div>
          <div>
            <dt>补丁检测状态</dt>
            <dd>
              <el-tag :type="namePatch?.patch_detected ? 'success' : 'info'" size="small">
                {{ namePatch?.patch_detected ? '已检测到补丁目录' : '未检测到补丁目录' }}
              </el-tag>
              <span class="sm-text-2xs sm-text-faint">补丁由用户自行安装，本应用只读解析</span>
            </dd>
          </div>
          <div>
            <dt>最近扫描时间</dt>
            <dd><span class="sm-text-xs">{{ namePatch?.scanned_at ? formatDateTime(namePatch.scanned_at) : '尚未扫描' }}</span></dd>
          </div>
          <div>
            <dt>俱乐部中文名称</dt>
            <dd>
              <span class="sm-text-xs">{{ lastNameScan ? `${lastNameScan.club_names} 条解析结果` : '尚未扫描' }}</span>
              <span v-if="nameScanApplied" class="sm-text-2xs sm-text-faint">
                已写入 {{ nameScanApplied.clubs_with_chinese_name }} / {{ nameScanApplied.clubs_total }} 家俱乐部
              </span>
            </dd>
          </div>
          <div>
            <dt>球员中文名称</dt>
            <dd>
              <span class="sm-text-xs">{{ lastNameScan ? `${lastNameScan.player_names} 条补丁记录` : '尚未扫描' }}</span>
              <span v-if="nameScanApplied" class="sm-text-2xs sm-text-faint">
                已写入 {{ nameScanApplied.players_with_chinese_name }} / {{ nameScanApplied.players_total }} 名球员（官方词典 + 补丁）
              </span>
            </dd>
          </div>
          <div>
            <dt>无中文名称数量</dt>
            <dd>
              <span v-if="nameScanApplied" class="sm-text-xs">
                球员 {{ nameScanApplied.players_without_chinese_name }}，俱乐部 {{ nameScanApplied.clubs_without_chinese_name }}
              </span>
              <span v-else class="sm-text-xs">扫描后显示，缺失时保留英文原名</span>
            </dd>
          </div>
          <div>
            <dt>解析失败文件</dt>
            <dd>
              <span class="sm-text-xs">{{ lastNameScan ? `${lastNameScan.failed_files} 个` : '尚未扫描' }}</span>
              <span class="sm-text-2xs sm-text-faint">二进制 DBC/DAT 会记录原因，不按文本误读</span>
            </dd>
          </div>
        </dl>
        <div class="row">
          <el-button size="small" :loading="scanningNames" @click="scanNames(false)">增量同步</el-button>
          <el-button size="small" :loading="scanningNames" @click="scanNames(true)">重建索引</el-button>
          <el-button size="small" :disabled="!namePatch" @click="exportNamePatchReport">导出扫描报告</el-button>
        </div>
        <p class="sm-text-2xs sm-text-faint">
          只读扫描 FM27 数据库目录，不会覆盖原始数据库，也不会修改爆棚补丁文件。没有可信中文名时保留英文原名。
        </p>
      </SectionCard>

      <div id="ai-config">
      <SectionCard title="AI 模型（可选）" subtitle="客户自带 API Key；只保存在本机，不会上传">
        <div class="ai-config">
          <p class="sm-text-xs sm-text-muted">
            只需选择服务商并粘贴 API Key，Base URL 与模型名会自动填好；未配置时仍可用推荐问题与本地规则作答。
          </p>
          <el-form label-position="top" size="small" class="ai-config__form">
            <el-form-item label="服务商">
              <el-select v-model="aiForm.preset" class="ai-config__preset">
                <el-option label="DeepSeek（推荐）" value="deepseek" />
                <el-option label="OpenAI" value="openai" />
                <el-option label="Kimi（月之暗面）" value="kimi" />
                <el-option label="通义千问（兼容模式）" value="qwen" />
                <el-option label="自定义（手动填地址与模型）" value="custom" />
              </el-select>
            </el-form-item>
            <template v-if="aiForm.preset === 'custom'">
              <el-form-item label="Base URL">
                <el-input v-model="aiForm.base_url" placeholder="https://api.example.com/v1" />
              </el-form-item>
              <el-form-item label="模型名">
                <el-input v-model="aiForm.model" placeholder="model-name" />
              </el-form-item>
            </template>
            <el-form-item>
              <template #label>
                <span>API Key</span>
                <span v-if="aiConfig?.api_key_set" class="sm-text-2xs sm-text-faint">
                  （已保存 {{ aiConfig.api_key_hint }}；留空则不修改）
                </span>
              </template>
              <el-input
                v-model="aiForm.api_key"
                type="password"
                show-password
                placeholder="sk-..."
                autocomplete="off"
              />
            </el-form-item>
            <el-form-item label="启用 AI">
              <el-switch v-model="aiForm.enabled" />
            </el-form-item>
          </el-form>
          <div class="ai-config__actions">
            <el-button type="primary" size="small" :loading="aiSaving" @click="saveAgentConfigForm">保存</el-button>
            <el-button size="small" :loading="aiTesting" @click="testAgentConfigConnection">测试连接</el-button>
            <el-button v-if="aiConfig?.api_key_set" size="small" text type="danger" @click="clearAgentKey">
              清除 Key
            </el-button>
            <el-tag :type="aiConfig?.configured ? 'success' : 'info'" size="small">
              {{ aiConfig?.configured ? 'AI 已配置' : '本地规则模式' }}
            </el-tag>
          </div>
        </div>
      </SectionCard>
      </div>

      <SectionCard title="更新信息" subtitle="通过安装包更新">
        <dl class="kv">
          <div><dt>当前版本</dt><dd>v{{ versionText }}</dd></div>
          <div><dt>更新方式</dt><dd>运行新版本安装包覆盖安装</dd></div>
        </dl>
        <p class="sm-text-2xs sm-text-faint">本地版不联网检查更新，也不会自动下载。</p>
      </SectionCard>
    </div>

    <SectionCard title="关于 ScoutMind" subtitle="专业足球情报软件">
      <div class="about-brand">
        <AppLogo variant="app" :size="56" />
        <div class="about-brand__text">
          <p class="about-brand__name">ScoutMind FM27</p>
          <p class="about-brand__tagline">Football Intelligence &amp; AI Sporting Director Platform</p>
        </div>
      </div>
      <p class="sm-hint">
        ScoutMind FM27 把复杂的球队数据整理成容易理解的页面：球员、阵容、引援、转会、成长与 AI 分析都在本地完成，
        不需要网络，也不会上传你的存档。
      </p>
      <div class="row">
        <el-button size="small" @click="onboarding.reopen()">重新打开首次启动引导</el-button>
      </div>
    </SectionCard>

    <details class="sm-details">
      <summary>开发者选项（内部配置）</summary>
      <div class="sm-details__body developer">
        <div class="dev-block">
          <p class="dev-title">接口令牌</p>
          <p class="sm-hint">
            后端配置了 SCOUTMIND_API_TOKEN 时，请求需要携带令牌。令牌只保存在本机浏览器。
          </p>
          <div class="row">
            <el-input
              v-model="tokenDraft"
              type="password"
              show-password
              size="small"
              placeholder="粘贴访问令牌"
              aria-label="访问令牌"
            />
            <el-button size="small" type="primary" @click="saveToken">保存</el-button>
            <el-button size="small" @click="clearToken">清除</el-button>
          </div>
          <p class="sm-text-2xs sm-text-faint">
            当前状态：{{ session.token ? '已配置' : '未配置' }}
            <span v-if="session.authRequired" class="dev-danger"> · 后端返回 401</span>
          </p>
        </div>

        <div class="dev-block">
          <p class="dev-title">诊断入口</p>
          <div class="row row--wrap">
            <router-link class="dev-link" to="/data">数据与导入诊断</router-link>
            <router-link class="dev-link" to="/governance">数据治理</router-link>
            <router-link class="dev-link" to="/identity">身份复核</router-link>
            <router-link class="dev-link" to="/save-identity">存档身份</router-link>
          </div>
        </div>

        <div class="dev-block">
          <p class="dev-title">服务地址</p>
          <p class="sm-text-2xs sm-text-faint">
            接口前缀 /api/v1；桌面版由本地服务提供：{{ desktop?.backend.url ?? 'http://127.0.0.1:8000' }}
          </p>
        </div>
      </div>
    </details>
  </div>
</template>

<style scoped>
.rate-manual {
  margin-top: var(--sm-space-3);
}

.rate-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
  gap: var(--sm-space-2);
  margin-bottom: var(--sm-space-2);
}

.rate-item {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: var(--sm-text-xs);
  color: var(--sm-text-muted);
}

.about-brand {
  display: flex;
  align-items: center;
  gap: var(--sm-space-4);
  margin-bottom: var(--sm-space-3);
  padding-bottom: var(--sm-space-3);
  border-bottom: 1px solid var(--sm-border);
}

.about-brand__text {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.about-brand__name {
  margin: 0;
  color: var(--sm-text-primary);
  font-size: var(--sm-fs-lg);
  font-weight: var(--sm-fw-semibold);
  letter-spacing: 0.02em;
}

.about-brand__tagline {
  margin: 0;
  color: var(--sm-text-3);
  font-size: var(--sm-fs-2xs);
  letter-spacing: 0.04em;
}

.kv {
  display: flex;
  flex-direction: column;
  gap: var(--sm-space-2);
  margin: 0;
}

.kv > div {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sm-space-3);
  padding-bottom: var(--sm-space-2);
  border-bottom: 1px solid var(--sm-border);
}

.kv > div:last-child {
  padding-bottom: 0;
  border-bottom: 0;
}

.kv dt {
  color: var(--sm-text-3);
  font-size: var(--sm-fs-xs);
}

.kv dd {
  display: inline-flex;
  align-items: center;
  gap: var(--sm-space-2);
  margin: 0;
  color: var(--sm-text-primary);
  font-size: var(--sm-fs-sm);
  text-align: right;
}

.dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--sm-text-3);
}

.dot--ok {
  background: var(--sm-success);
  box-shadow: 0 0 8px rgba(52, 211, 153, 0.7);
}

.path {
  padding: var(--sm-space-2) var(--sm-space-3);
  border: 1px solid var(--sm-border);
  border-radius: var(--sm-radius-sm);
  background: var(--sm-surface-2);
  color: var(--sm-text);
  font-family: var(--sm-font-mono);
  font-size: var(--sm-fs-xs);
  word-break: break-all;
}

.row {
  display: flex;
  align-items: center;
  gap: var(--sm-space-2);
  margin-top: var(--sm-space-2);
  flex-wrap: wrap;
}

.row--wrap {
  flex-wrap: wrap;
}

.developer {
  display: flex;
  flex-direction: column;
  gap: var(--sm-space-4);
  padding-top: var(--sm-space-3);
}

.dev-block {
  display: flex;
  flex-direction: column;
  gap: var(--sm-space-2);
}

.dev-title {
  color: var(--sm-text-primary);
  font-size: var(--sm-fs-sm);
  font-weight: var(--sm-fw-semibold);
}

.dev-danger {
  color: var(--sm-danger);
}

.dev-link {
  padding: 3px var(--sm-space-2);
  border: 1px solid var(--sm-border);
  border-radius: var(--sm-radius-sm);
  color: var(--sm-text-2);
  font-size: var(--sm-fs-xs);
}

.dev-link:hover {
  border-color: var(--sm-border-glow);
  color: var(--sm-text-primary);
  text-decoration: none;
}

.settings-meta {
  display: inline-flex;
  align-items: center;
  height: 22px;
  padding: 0 9px;
  border: 1px solid var(--sm-border);
  border-radius: var(--sm-radius-pill);
  background: var(--sm-surface-2);
  color: var(--sm-text-secondary);
  font-size: var(--sm-fs-2xs);
  white-space: nowrap;
}
.ai-config {
  display: flex;
  flex-direction: column;
  gap: 12px;
  max-width: 720px;
}

.ai-config__preset {
  width: 100%;
}
.ai-config__form {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
  gap: 0 16px;
}

.ai-config__actions {
  display: flex;
  align-items: center;
  gap: 10px;
}
</style>
