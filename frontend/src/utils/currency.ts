/**
 * 全局货币显示：设置持久化、汇率缓存、离线降级与统一金额格式化。
 *
 * 规则：
 * - 原始金额永远不修改；这里只把“基础币种（EUR）”金额换算成用户选择的显示币种。
 * - 没有可用汇率或汇率缺失时返回 `null`，由调用方显示“无法转换”，绝不编造数字。
 * - 汇率快照带来源与时间；过期时给出提示，但仍允许使用缓存。
 */

import { ref } from 'vue'
import bundledRates from '../data/exchange-rates.json'

/** 支持的显示币种；后续新增只需扩展此列表与符号表。 */
export const CURRENCY_CODES = ['EUR', 'GBP', 'USD', 'CNY', 'JPY'] as const

/** 显示币种 ISO 代码。 */
export type CurrencyCode = (typeof CURRENCY_CODES)[number]

/** 金额与汇率的原始币种（FM27 数据按项目既有约定使用 EUR）。 */
export const BASE_CURRENCY: CurrencyCode = 'EUR'

/** 币种符号。 */
export const CURRENCY_SYMBOLS: Record<CurrencyCode, string> = {
  EUR: '€',
  GBP: '£',
  USD: '$',
  CNY: '¥',
  JPY: '¥',
}

/** 币种中文名，用于设置页。 */
export const CURRENCY_LABELS: Record<CurrencyCode, string> = {
  EUR: '欧元',
  GBP: '英镑',
  USD: '美元',
  CNY: '人民币',
  JPY: '日元',
}

/** 一份可追溯的汇率快照。 */
export interface RatesSnapshot {
  base_currency: string
  rates: Record<string, number>
  source: string
  fetched_at: string
  effective_at: string
  rate_version: number
}

/** 用户货币显示设置。 */
export interface CurrencySettings {
  code: CurrencyCode
  /** 启动时自动尝试更新汇率。 */
  autoRefresh: boolean
  /** 在金额提示中显示汇率来源与时间。 */
  showRateTime: boolean
}

const SETTINGS_KEY = 'scoutmind.currency.settings'
const RATES_KEY = 'scoutmind.currency.rates'
const DAY_MS = 24 * 60 * 60 * 1000
/** 超过该时长视为过期，仅提示，不阻断显示。 */
export const STALE_AFTER_MS = 7 * DAY_MS

const DEFAULT_SETTINGS: CurrencySettings = { code: 'EUR', autoRefresh: true, showRateTime: true }

let currentSettings: CurrencySettings = readSettings()
let currentRates: RatesSnapshot | null = readRates() ?? (bundledRates as RatesSnapshot)

/**
 * 货币/汇率版本号。金额格式化函数在渲染时读取它，
 * 使切换币种或更新汇率后所有正在显示的金额自动重算。
 */
export const currencyRevision = ref(0)

/** 数值转换：只接受有限数字，其余视为未知。 */
function toNumber(value: number | string | null | undefined): number | null {
  if (typeof value === 'number') return Number.isFinite(value) ? value : null
  if (typeof value === 'string') {
    const trimmed = value.trim()
    if (trimmed === '') return null
    const parsed = Number(trimmed)
    return Number.isFinite(parsed) ? parsed : null
  }
  return null
}

/** 去掉小数末尾多余的 0。 */
function trimZeros(text: string): string {
  if (!text.includes('.')) return text
  return text.replace(/\.?0+$/, '')
}

function isCurrencyCode(value: unknown): value is CurrencyCode {
  return typeof value === 'string' && (CURRENCY_CODES as readonly string[]).includes(value)
}

function readSettings(): CurrencySettings {
  try {
    const raw = window.localStorage.getItem(SETTINGS_KEY)
    if (!raw) return { ...DEFAULT_SETTINGS }
    const parsed = JSON.parse(raw) as Partial<CurrencySettings>
    return {
      code: isCurrencyCode(parsed.code) ? parsed.code : DEFAULT_SETTINGS.code,
      autoRefresh: typeof parsed.autoRefresh === 'boolean' ? parsed.autoRefresh : true,
      showRateTime: typeof parsed.showRateTime === 'boolean' ? parsed.showRateTime : true,
    }
  } catch {
    return { ...DEFAULT_SETTINGS }
  }
}

function isSnapshot(value: unknown): value is RatesSnapshot {
  if (!value || typeof value !== 'object') return false
  const candidate = value as Partial<RatesSnapshot>
  if (!candidate.rates || typeof candidate.rates !== 'object') return false
  const rate = candidate.rates.EUR
  return typeof rate === 'number' && rate > 0
}

function readRates(): RatesSnapshot | null {
  try {
    const raw = window.localStorage.getItem(RATES_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw)
    return isSnapshot(parsed) ? parsed : null
  } catch {
    return null
  }
}

/** 当前用户货币设置（只读副本）。 */
export function getCurrencySettings(): CurrencySettings {
  return { ...currentSettings }
}

/** 保存并应用显示币种；返回是否发生变化。 */
export function setDisplayCurrency(code: CurrencyCode): boolean {
  if (currentSettings.code === code) return false
  currentSettings = { ...currentSettings, code }
  persistSettings()
  currencyRevision.value += 1
  return true
}

/** 更新自动更新与显示偏好。 */
export function updateCurrencySettings(patch: Partial<CurrencySettings>): void {
  currentSettings = { ...currentSettings, ...patch }
  if (patch.code && !isCurrencyCode(patch.code)) currentSettings.code = DEFAULT_SETTINGS.code
  persistSettings()
  currencyRevision.value += 1
}

function persistSettings(): void {
  try {
    window.localStorage.setItem(SETTINGS_KEY, JSON.stringify(currentSettings))
  } catch {
    // 存储失败只影响下次启动。
  }
}

/** 当前生效的汇率快照。 */
export function getRatesSnapshot(): RatesSnapshot | null {
  return currentRates ? { ...currentRates, rates: { ...currentRates.rates } } : null
}

/** 汇率状态：是否可用、是否过期、来源与时间。 */
export function ratesStatus(): {
  available: boolean
  stale: boolean
  source: string
  fetchedAt: string
  ageDays: number | null
} {
  if (!currentRates) {
    return { available: false, stale: false, source: '', fetchedAt: '', ageDays: null }
  }
  const fetched = Date.parse(currentRates.fetched_at)
  const ageDays = Number.isFinite(fetched) ? Math.max(0, (Date.now() - fetched) / DAY_MS) : null
  return {
    available: true,
    stale: ageDays !== null && ageDays * DAY_MS > STALE_AFTER_MS,
    source: currentRates.source,
    fetchedAt: currentRates.fetched_at,
    ageDays,
  }
}

/** 写入一份已校验的汇率快照（在线更新或手动设置）。 */
export function applyRates(snapshot: RatesSnapshot): void {
  if (!isSnapshot(snapshot)) throw new Error('汇率数据无效')
  for (const code of CURRENCY_CODES) {
    const rate = snapshot.rates[code]
    if (typeof rate !== 'number' || !Number.isFinite(rate) || rate <= 0) {
      throw new Error(`汇率缺失或非法：${code}`)
    }
  }
  currentRates = snapshot
  try {
    window.localStorage.setItem(RATES_KEY, JSON.stringify(snapshot))
  } catch {
    // 缓存失败时当前会话仍然生效。
  }
  currencyRevision.value += 1
}

/** 在线更新汇率；网络失败时保留缓存并抛出可读错误。 */
export async function refreshRates(fetchImpl: typeof fetch = fetch): Promise<RatesSnapshot> {
  let response: Response
  try {
    response = await fetchImpl('https://open.er-api.com/v6/latest/EUR', { cache: 'no-store' })
  } catch {
    throw new Error('无法连接汇率服务，继续使用最近一次缓存的汇率')
  }
  if (!response.ok) throw new Error(`汇率服务返回 ${response.status}，继续使用缓存汇率`)
  const payload = (await response.json()) as {
    result?: string
    time_last_update_utc?: string
    rates?: Record<string, number>
  }
  if (payload.result !== 'success' || !payload.rates) throw new Error('汇率服务返回的数据无效')
  const now = payload.time_last_update_utc ? new Date(payload.time_last_update_utc) : new Date()
  const snapshot: RatesSnapshot = {
    base_currency: BASE_CURRENCY,
    rates: {
      EUR: 1,
      GBP: Number(payload.rates.GBP),
      USD: Number(payload.rates.USD),
      CNY: Number(payload.rates.CNY),
      JPY: Number(payload.rates.JPY),
    },
    source: 'open.er-api.com',
    fetched_at: Number.isNaN(now.getTime()) ? new Date().toISOString() : now.toISOString(),
    effective_at: new Date().toISOString(),
    rate_version: (currentRates?.rate_version ?? 0) + 1,
  }
  applyRates(snapshot)
  return snapshot
}

/** 按当前设置把基础币种金额换算为显示币种；无汇率返回 `null`。 */
export function convertToDisplay(value: number | string | null | undefined): number | null {
  const numeric = toNumber(value)
  if (numeric === null) return null
  if (!currentRates) return null
  const target = currentSettings.code
  if (target === BASE_CURRENCY) return numeric
  const rate = currentRates.rates[target]
  if (typeof rate !== 'number' || !Number.isFinite(rate) || rate <= 0) return null
  return numeric * rate
}

/** 万/亿紧凑格式（中文界面）。 */
function compactZh(value: number): string {
  const abs = Math.abs(value)
  if (abs >= 100_000_000) return `${trimZeros((value / 100_000_000).toFixed(2))} 亿`
  if (abs >= 10_000) {
    const wan = value / 10_000
    if (Math.abs(wan) >= 100) return `${Math.round(wan)} 万`
    return `${trimZeros(wan.toFixed(1))} 万`
  }
  return String(Math.round(value))
}

/** K/M/B 紧凑格式（英文界面）。 */
function compactEn(value: number): string {
  const abs = Math.abs(value)
  if (abs >= 1_000_000_000) return `${trimZeros((value / 1_000_000_000).toFixed(1))}B`
  if (abs >= 1_000_000) return `${trimZeros((value / 1_000_000).toFixed(1))}M`
  if (abs >= 1_000) return `${trimZeros((value / 1_000).toFixed(1))}K`
  return String(Math.round(value))
}

/** 界面语言决定金额缩写习惯。 */
function useChineseUnits(): boolean {
  const lang = typeof document !== 'undefined' ? document.documentElement.lang : 'zh-CN'
  return !lang.toLowerCase().startsWith('en')
}

/**
 * 统一金额显示：符号 + 紧凑单位。
 * `null` 保持 `—`；有金额但无汇率时返回“无法转换”，避免显示错误数字。
 */
export function formatDisplayMoney(value: number | string | null | undefined): string {
  void currencyRevision.value
  const converted = convertToDisplay(value)
  if (converted === null) {
    return toNumber(value) === null ? '—' : '无法转换'
  }
  const body = useChineseUnits() ? compactZh(converted) : compactEn(converted)
  return `${CURRENCY_SYMBOLS[currentSettings.code]}${body}`
}

/** 精确金额：符号 + 千分位。仅支持以 EUR 记录的金额换算。 */
export function formatDisplayMoneyExact(
  value: number | string | null | undefined,
  fromCurrency?: string | null,
): string {
  void currencyRevision.value
  const numeric = toNumber(value)
  if (numeric === null) return '—'
  if (fromCurrency && fromCurrency.toUpperCase() !== BASE_CURRENCY) return '无法转换'
  const converted = convertToDisplay(numeric)
  if (converted === null) return '无法转换'
  const grouped = Math.round(converted)
    .toString()
    .replace(/\B(?=(\d{3})+(?!\d))/g, ',')
  return `${CURRENCY_SYMBOLS[currentSettings.code]}${grouped}`
}

/** 手动汇率：以 EUR 为基准写入用户输入的 rate。 */
export function setManualRates(rates: Partial<Record<CurrencyCode, number>>, base: RatesSnapshot | null = currentRates): void {
  const merged: RatesSnapshot = {
    base_currency: BASE_CURRENCY,
    rates: {
      EUR: 1,
      GBP: Number(rates.GBP ?? base?.rates.GBP),
      USD: Number(rates.USD ?? base?.rates.USD),
      CNY: Number(rates.CNY ?? base?.rates.CNY),
      JPY: Number(rates.JPY ?? base?.rates.JPY),
    },
    source: '手动设置',
    fetched_at: new Date().toISOString(),
    effective_at: new Date().toISOString(),
    rate_version: (base?.rate_version ?? 0) + 1,
  }
  applyRates(merged)
}

/** 供测试注入：重置为打包快照。 */
export function resetRatesForTest(): void {
  currentRates = bundledRates as RatesSnapshot
}
