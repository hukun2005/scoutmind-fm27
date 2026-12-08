/**
 * 全局货币显示（V4.5.4）：后端统一货币引擎驱动，前端只负责展示。
 *
 * 三条边界：
 * - 原始金额（含原币种）永不修改；这里只做展示换算。
 * - 显示币种是全局偏好，写入后端并本地缓存；切换后所有页面通过 `currencyRevision` 自动刷新。
 * - 汇率缺失/币种未知时返回 `null` 或“无法转换”，绝不编造数字；历史交易优先使用后端
 *   返回的 `currency_trace`（按交易日期汇率），不在前端套用今日汇率。
 */

import { ref } from 'vue'
import bundledRates from '../data/exchange-rates.json'

/** 支持的显示币种（与后端 `SUPPORTED_CURRENCIES` 保持一致）。 */
export const CURRENCY_CODES = [
  'EUR',
  'GBP',
  'USD',
  'CNY',
  'JPY',
  'KRW',
  'BRL',
  'ARS',
  'TRY',
  'CHF',
  'SEK',
  'NOK',
  'DKK',
  'PLN',
  'MXN',
  'CAD',
  'AUD',
  'INR',
] as const

export type CurrencyCode = (typeof CURRENCY_CODES)[number]

/** AI 归一化与项目内部金额的基准币种。 */
export const BASE_CURRENCY: CurrencyCode = 'EUR'

export const CURRENCY_SYMBOLS: Record<CurrencyCode, string> = {
  EUR: '€',
  GBP: '£',
  USD: '$',
  CNY: '¥',
  JPY: '¥',
  KRW: '₩',
  BRL: 'R$',
  ARS: 'AR$',
  TRY: '₺',
  CHF: 'CHF',
  SEK: 'kr',
  NOK: 'kr',
  DKK: 'kr',
  PLN: 'zł',
  MXN: 'MX$',
  CAD: 'C$',
  AUD: 'A$',
  INR: '₹',
}

export const CURRENCY_LABELS: Record<CurrencyCode, string> = {
  EUR: '欧元',
  GBP: '英镑',
  USD: '美元',
  CNY: '人民币',
  JPY: '日元',
  KRW: '韩元',
  BRL: '巴西雷亚尔',
  ARS: '阿根廷比索',
  TRY: '土耳其里拉',
  CHF: '瑞士法郎',
  SEK: '瑞典克朗',
  NOK: '挪威克朗',
  DKK: '丹麦克朗',
  PLN: '波兰兹罗提',
  MXN: '墨西哥比索',
  CAD: '加拿大元',
  AUD: '澳大利亚元',
  INR: '印度卢比',
}

export interface RatesSnapshot {
  base_currency: string
  rates: Record<string, number>
  source: string
  fetched_at: string
  effective_at: string
  rate_version: number
  /** 后端补充：汇率生效日期与过期提示。 */
  effective_date?: string | null
  stale?: boolean
  missing?: string[]
}

export interface CurrencySettings {
  code: CurrencyCode
  autoRefresh: boolean
  showRateTime: boolean
}

/** 后端返回的单笔金额换算追溯（历史交易按交易日期汇率）。 */
export interface CurrencyTrace {
  status: string
  original_amount: number | string | null
  original_currency: string | null
  target_currency: string
  converted_amount: number | string | null
  rate: number | string | null
  rate_date: string | null
  rate_source: string | null
  stale: boolean
  message?: string | null
  display_currency?: string
}

const SETTINGS_KEY = 'scoutmind.currency.settings'
const RATES_KEY = 'scoutmind.currency.rates'
const DAY_MS = 24 * 60 * 60 * 1000
export const STALE_AFTER_MS = 7 * DAY_MS

const DEFAULT_SETTINGS: CurrencySettings = { code: 'EUR', autoRefresh: true, showRateTime: true }

let currentSettings: CurrencySettings = readSettings()
let currentRates: RatesSnapshot | null = readRates() ?? (bundledRates as RatesSnapshot)

/** 货币/汇率版本号：切换币种或更新汇率后所有金额自动重算。 */
export const currencyRevision = ref(0)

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
  const rate = toNumber(candidate.rates.EUR as number | undefined)
  return rate !== null && rate > 0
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

export function getCurrencySettings(): CurrencySettings {
  return { ...currentSettings }
}

/** 保存并应用显示币种；同时异步同步到后端（失败不影响本地显示）。 */
export function setDisplayCurrency(code: CurrencyCode): boolean {
  if (currentSettings.code === code) return false
  currentSettings = { ...currentSettings, code }
  persistSettings()
  currencyRevision.value += 1
  void persistPreferenceToBackend(code)
  return true
}

export function updateCurrencySettings(patch: Partial<CurrencySettings>): void {
  const previous = currentSettings.code
  currentSettings = { ...currentSettings, ...patch }
  if (patch.code && !isCurrencyCode(patch.code)) currentSettings.code = DEFAULT_SETTINGS.code
  persistSettings()
  currencyRevision.value += 1
  if (currentSettings.code !== previous) void persistPreferenceToBackend(currentSettings.code)
}

function persistSettings(): void {
  try {
    window.localStorage.setItem(SETTINGS_KEY, JSON.stringify(currentSettings))
  } catch {
    // 存储失败只影响下次启动。
  }
}

/** 后端偏好与本地保持一致；失败时保留本地选择。 */
async function persistPreferenceToBackend(code: CurrencyCode): Promise<void> {
  try {
    await fetch('/api/v1/currency/preference', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ display_currency: code }),
    })
  } catch {
    // 后端不可用时仅本地生效，下次启动会重新同步。
  }
}

export function getRatesSnapshot(): RatesSnapshot | null {
  return currentRates ? { ...currentRates, rates: { ...currentRates.rates } } : null
}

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
    stale: Boolean(currentRates.stale) || (ageDays !== null && ageDays * DAY_MS > STALE_AFTER_MS),
    source: currentRates.source,
    fetchedAt: currentRates.fetched_at,
    ageDays,
  }
}

/** 写入一份已校验的汇率快照；允许部分币种缺失（缺失时显示“无法转换”）。 */
export function applyRates(snapshot: RatesSnapshot): void {
  if (!isSnapshot(snapshot)) throw new Error('汇率数据无效')
  const cleaned: Record<string, number> = { EUR: 1 }
  for (const [code, raw] of Object.entries(snapshot.rates)) {
    const rate = toNumber(raw)
    if (rate !== null && rate > 0) cleaned[code] = rate
  }
  if (cleaned.EUR !== 1) cleaned.EUR = 1
  currentRates = { ...snapshot, rates: cleaned }
  try {
    window.localStorage.setItem(RATES_KEY, JSON.stringify(currentRates))
  } catch {
    // 缓存失败时当前会话仍然生效。
  }
  currencyRevision.value += 1
}

function buildSnapshotFromBackend(payload: Record<string, unknown>): RatesSnapshot | null {
  const rates = payload.rates as Record<string, string> | undefined
  if (!rates || typeof rates !== 'object') return null
  const numeric: Record<string, number> = {}
  for (const [code, value] of Object.entries(rates)) {
    const parsed = toNumber(value)
    if (parsed !== null && parsed > 0) numeric[code] = parsed
  }
  if (!numeric.EUR) numeric.EUR = 1
  const fetchedAt = typeof payload.fetched_at === 'string' ? payload.fetched_at : new Date().toISOString()
  return {
    base_currency: typeof payload.base_currency === 'string' ? payload.base_currency : BASE_CURRENCY,
    rates: numeric,
    source: typeof payload.source === 'string' ? payload.source : 'backend',
    fetched_at: fetchedAt,
    effective_at: fetchedAt,
    rate_version: (currentRates?.rate_version ?? 0) + 1,
    effective_date: typeof payload.effective_date === 'string' ? payload.effective_date : null,
    stale: Boolean(payload.stale),
    missing: Array.isArray(payload.missing) ? (payload.missing as string[]) : [],
  }
}

let hydrating: Promise<boolean> | null = null

/**
 * 应用启动时从后端加载全局货币配置（汇率快照 + 用户显示币种）。
 * 后端不可用或返回不完整时保留打包快照，避免界面空白。
 */
export function hydrateCurrencyFromBackend(fetchImpl: typeof fetch = fetch): Promise<boolean> {
  if (hydrating) return hydrating
  hydrating = (async () => {
    try {
      const response = await fetchImpl('/api/v1/currency/config', { cache: 'no-store' })
      if (!response.ok) return false
      const payload = (await response.json()) as Record<string, unknown>
      const snapshot = buildSnapshotFromBackend(
        (payload.rates as Record<string, unknown>) ?? (payload as Record<string, unknown>),
      )
      if (!snapshot) return false
      const preference = payload.preference as { display_currency?: string } | undefined
      if (preference && isCurrencyCode(preference.display_currency) && preference.display_currency !== currentSettings.code) {
        currentSettings = { ...currentSettings, code: preference.display_currency }
        persistSettings()
      }
      applyRates(snapshot)
      return true
    } catch {
      return false
    } finally {
      hydrating = null
    }
  })()
  return hydrating
}

/** 通过后端刷新在线汇率；失败保留缓存并抛出可读错误。 */
export async function refreshRates(fetchImpl: typeof fetch = fetch): Promise<RatesSnapshot> {
  let response: Response
  try {
    response = await fetchImpl('/api/v1/currency/rates/refresh', { method: 'POST' })
  } catch {
    throw new Error('无法连接后端汇率服务，继续使用最近一次缓存的汇率')
  }
  if (!response.ok) throw new Error('在线汇率刷新失败，继续使用缓存的汇率')
  const payload = (await response.json()) as Record<string, unknown>
  const summary = (payload.summary as Record<string, unknown>) ?? payload
  const snapshot = buildSnapshotFromBackend(summary)
  if (!snapshot) throw new Error('汇率服务返回的数据无效')
  applyRates(snapshot)
  return snapshot
}

/** 汇率表以 EUR 为基准：`rates[code]` 表示 1 EUR 等于多少 code。 */
function rateOf(code: string): number | null {
  if (code.toUpperCase() === BASE_CURRENCY) return 1
  const rate = currentRates?.rates[code.toUpperCase()]
  return typeof rate === 'number' && Number.isFinite(rate) && rate > 0 ? rate : null
}

/** 任意已知币种 → 显示币种；任一方向缺汇率时返回 `null`，绝不编造。 */
export function convertCurrency(
  value: number | string | null | undefined,
  fromCurrency: string | null | undefined,
  toCurrency: string = currentSettings.code,
): number | null {
  const numeric = toNumber(value)
  if (numeric === null) return null
  const from = (fromCurrency || BASE_CURRENCY).toUpperCase()
  const to = toCurrency.toUpperCase()
  if (from === to) return numeric
  const fromRate = rateOf(from)
  const toRate = rateOf(to)
  if (fromRate === null || toRate === null) return null
  return (numeric / fromRate) * toRate
}

/** 把基准币种金额换算为显示币种；无汇率返回 `null`。 */
export function convertToDisplay(value: number | string | null | undefined): number | null {
  return convertCurrency(value, BASE_CURRENCY)
}

/** 后端已按交易日期换算好的金额：优先使用，避免前端套用今日汇率。 */
export function convertWithTrace(
  fallback: number | string | null | undefined,
  trace: CurrencyTrace | null | undefined,
): number | null {
  if (!trace) return convertToDisplay(fallback)
  if (trace.display_currency && trace.display_currency !== currentSettings.code) {
    return convertToDisplay(fallback)
  }
  return toNumber(trace.converted_amount)
}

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

function compactEn(value: number): string {
  const abs = Math.abs(value)
  if (abs >= 1_000_000_000) return `${trimZeros((value / 1_000_000_000).toFixed(1))}B`
  if (abs >= 1_000_000) return `${trimZeros((value / 1_000_000).toFixed(1))}M`
  if (abs >= 1_000) return `${trimZeros((value / 1_000).toFixed(1))}K`
  return String(Math.round(value))
}

function useChineseUnits(): boolean {
  const lang = typeof document !== 'undefined' ? document.documentElement.lang : 'zh-CN'
  return !lang.toLowerCase().startsWith('en')
}

export function formatDisplayMoney(value: number | string | null | undefined): string {
  void currencyRevision.value
  const converted = convertToDisplay(value)
  if (converted === null) {
    return toNumber(value) === null ? '—' : '无法转换'
  }
  const body = useChineseUnits() ? compactZh(converted) : compactEn(converted)
  return `${CURRENCY_SYMBOLS[currentSettings.code]}${body}`
}

/**
 * 记录币种已知时的金额显示。
 *
 * 只有 EUR 基准金额才允许套用“EUR → 显示币种”的今日汇率；
 * 非 EUR/未知币种一律显示原始数字并标注币种，绝不按 EUR 解释。
 */
export function formatDisplayMoneyFor(
  value: number | string | null | undefined,
  currency?: string | null,
): string {
  void currencyRevision.value
  const numeric = toNumber(value)
  if (numeric === null) return '—'
  const code = (currency || BASE_CURRENCY).toUpperCase()
  const symbol = CURRENCY_SYMBOLS[code as CurrencyCode]
  if (!symbol) {
    return `${Math.round(numeric).toLocaleString()}（币种未知，未换算）`
  }
  const target = currentSettings.code
  if (code === target) {
    return `${CURRENCY_SYMBOLS[target]}${Math.round(numeric).toLocaleString()}`
  }
  const converted = convertCurrency(numeric, code, target)
  if (converted === null) {
    return `${symbol}${Math.round(numeric).toLocaleString()}（${code} 原币，缺少汇率无法换算）`
  }
  const body = useChineseUnits() ? compactZh(converted) : compactEn(converted)
  return `${CURRENCY_SYMBOLS[target]}${body}（原 ${code} ${Math.round(numeric).toLocaleString()}）`
}

/** 带历史汇率追溯的金额显示：转换失败时退回原始金额并标注币种。 */
export function formatDisplayMoneyWithTrace(
  value: number | string | null | undefined,
  trace: CurrencyTrace | null | undefined,
): string {
  void currencyRevision.value
  const numeric = toNumber(value)
  if (numeric === null) return '—'
  const converted = convertWithTrace(numeric, trace)
  if (converted === null) {
    const currency = (trace?.original_currency || '').toUpperCase()
    return `${currency ? `${currency} ` : ''}${Math.round(numeric).toString().replace(/\B(?=(\d{3})+(?!\d))/g, ',')}（未换算）`
  }
  const body = useChineseUnits() ? compactZh(converted) : compactEn(converted)
  return `${CURRENCY_SYMBOLS[currentSettings.code]}${body}`
}

/** 金额追溯说明：原始金额 → 显示金额（汇率 / 日期 / 来源）。 */
export function describeCurrencyTrace(trace: CurrencyTrace | null | undefined): string {
  if (!trace) return ''
  const original = trace.original_amount === null ? '—' : String(trace.original_amount)
  const currency = trace.original_currency ?? '未知币种'
  if (trace.converted_amount === null) {
    return `原始金额 ${currency} ${original}；${trace.message || '缺少可用汇率，未换算'}`
  }
  const rate = trace.rate === null ? '—' : String(trace.rate)
  return `原始金额 ${currency} ${original} → 显示 ${trace.target_currency} ${trace.converted_amount}（汇率 ${rate}，${trace.rate_date ?? '日期未知'}，${trace.rate_source ?? '来源未知'}${trace.stale ? '，汇率已过期' : ''}）`
}

export function formatDisplayMoneyExact(
  value: number | string | null | undefined,
  fromCurrency?: string | null,
): string {
  void currencyRevision.value
  const numeric = toNumber(value)
  if (numeric === null) return '—'
  const converted = fromCurrency
    ? convertCurrency(numeric, fromCurrency)
    : convertToDisplay(numeric)
  if (converted === null) return '无法转换'
  const grouped = Math.round(converted)
    .toString()
    .replace(/\B(?=(\d{3})+(?!\d))/g, ',')
  return `${CURRENCY_SYMBOLS[currentSettings.code]}${grouped}`
}

/** 手动汇率：以 EUR 为基准写入并同步后端快照（来源标记为 manual）。 */
export function setManualRates(rates: Partial<Record<CurrencyCode, number>>, base: RatesSnapshot | null = currentRates): void {
  const merged: RatesSnapshot = {
    base_currency: BASE_CURRENCY,
    rates: {
      EUR: 1,
      ...Object.fromEntries(
        Object.entries(rates).filter((entry): entry is [string, number] => toNumber(entry[1]) !== null),
      ),
    },
    source: '手动设置',
    fetched_at: new Date().toISOString(),
    effective_at: new Date().toISOString(),
    rate_version: (base?.rate_version ?? 0) + 1,
  }
  applyRates(merged)
  void fetch('/api/v1/currency/rates/manual', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ rates: merged.rates }),
  }).catch(() => undefined)
}

/** 供测试注入：重置为打包快照。 */
export function resetRatesForTest(): void {
  currentRates = bundledRates as RatesSnapshot
}
