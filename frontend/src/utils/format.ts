/**
 * Null-safe display formatting.
 *
 * Rule of the product: `null` is unknown and must render as `—`; a real `0` is
 * data and must render as `0`. Every helper here obeys that distinction.
 */

import dayjs from 'dayjs'

import { formatDisplayMoney, formatDisplayMoneyExact, formatDisplayMoneyFor } from './currency'

/** Placeholder used for every absent value. */
export const EMPTY = '—'

/** Currency symbol used for the documented default currency (`EUR`). */
const CURRENCY_SYMBOLS: Record<string, string> = {
  EUR: '€',
  GBP: '£',
  USD: '$',
  CNY: '¥',
  RMB: '¥',
  JPY: '¥',
}

/** Remove trailing zeros from a fixed-point string (`1.20` → `1.2`, `3.00` → `3`). */
function trimZeros(text: string): string {
  if (!text.includes('.')) return text
  return text.replace(/\.?0+$/, '')
}

/** Numeric input accepted by display formatters; decimal API fields may arrive as strings. */
export type NumericInput = number | string | null | undefined

/**
 * Coerce a wire value to a finite number.
 * @param value Number, numeric string, or absent value.
 * @returns The number, or `null` when the value is absent or not numeric.
 */
export function toFiniteNumber(value: NumericInput): number | null {
  if (typeof value === 'number') return Number.isFinite(value) ? value : null
  if (typeof value === 'string') {
    const trimmed = value.trim()
    if (trimmed === '') return null
    const parsed = Number(trimmed)
    return Number.isFinite(parsed) ? parsed : null
  }
  return null
}

/** Group the integer part with commas. */
function groupThousands(value: number): string {
  const [integer, fraction] = Math.abs(value).toFixed(0).split('.')
  const grouped = integer.replace(/\B(?=(\d{3})+(?!\d))/g, ',')
  const sign = value < 0 ? '-' : ''
  return fraction ? `${sign}${grouped}.${fraction}` : `${sign}${grouped}`
}

/** Symbol for a currency code; unknown codes fall back to the raw code. */
export function currencySymbol(currency?: string | null): string {
  const code = (currency ?? 'EUR').toUpperCase()
  return CURRENCY_SYMBOLS[code] ?? code
}

/**
 * Render text, substituting `—` for absent values.
 * @param value Any displayable scalar.
 * @returns The text or `—`.
 */
export function displayText(value: string | number | null | undefined): string {
  if (value === null || value === undefined) return EMPTY
  const text = String(value).trim()
  return text.length === 0 ? EMPTY : text
}

/**
 * 球员姓名文本：主名称 + 可选辅助名称（单行）。
 * 只有一种语言时返回该名称；不编造翻译。
 */
export function formatPlayerName(name: string | null | undefined, alt?: string | null): string {
  const primary = displayText(name)
  const secondary = (alt ?? '').trim()
  return secondary && secondary !== primary ? `${primary} · ${secondary}` : primary
}

/**
 * 球员姓名（表格用单行文本）：有官方中文名时默认只显示中文。
 * 英文原名仅在 `showOriginal` 明确开启（详情核对）时附加在后；不编造翻译。
 */
export function playerDisplayName(
  player: { name?: string | null; name_zh?: string | null } | null | undefined,
  options: { showOriginal?: boolean } = {},
): string {
  const zh = (player?.name_zh ?? '').trim()
  const en = (player?.name ?? '').trim()
  if (zh && options.showOriginal && en && zh !== en) return `${zh} · ${en}`
  return displayText(zh || en)
}

/**
 * 任意行数据里的球员姓名文本：优先官方中文名，其次 `player_name` / `name`。
 * 用于转会、机会、治理等以 `player_name` 承载姓名的接口。
 */
export function rowPlayerName(
  row:
    | { name_zh?: string | null; player_name?: string | null; name?: string | null }
    | null
    | undefined,
): string {
  const zh = (row?.name_zh ?? '').trim()
  const en = (row?.player_name ?? row?.name ?? '').trim()
  return displayText(zh || en)
}

/**
 * Compact Chinese number with 万 / 亿 units.
 * @param value Number in base units.
 * @returns For example `4200 万`, `12.4 亿`, `850`.
 */
export function formatCompactNumber(value: number): string {
  const abs = Math.abs(value)
  if (abs >= 100_000_000) return `${trimZeros((value / 100_000_000).toFixed(2))} 亿`
  if (abs >= 10_000) return `${trimZeros((value / 10_000).toFixed(2))} 万`
  return trimZeros(value.toFixed(0))
}

/**
 * Integer with thousands separators.
 * @param value Number or `null`.
 * @returns For example `1,240`; `—` when absent.
 */
export function formatInt(value: NumericInput): string {
  const numeric = toFiniteNumber(value)
  if (numeric === null) return EMPTY
  return groupThousands(numeric)
}

/**
 * Fixed-point decimal, trailing zeros trimmed.
 * @param value Number or `null`.
 * @param digits Maximum fraction digits.
 */
export function formatDecimal(value: NumericInput, digits = 2): string {
  const numeric = toFiniteNumber(value)
  if (numeric === null) return EMPTY
  return trimZeros(numeric.toFixed(digits))
}

/**
 * 用户选择币种后的紧凑金额，含货币符号；原始金额不修改。
 * @param value 以 EUR 记录的金额。
 * @returns 例如 `€6516 万`；未知显示 `—`，无汇率显示 `无法转换`。
 */
export function formatMoney(value: NumericInput): string {
  return formatDisplayMoney(value)
}

/**
 * 记录币种已知的金额显示：非 EUR/未知币种不按 EUR 换算。
 * @param value 原始金额。
 * @param currency 记录币种；`null` 视为 EUR 基准。
 */
export function formatMoneyFor(value: NumericInput, currency?: string | null): string {
  return formatDisplayMoneyFor(value, currency)
}

/**
 * 精确金额（千分位 + 显示币种符号），用于提示与详情。
 * @param value 以 EUR 记录的金额。
 * @param currency 记录原始币种；非 EUR 时无法换算。
 */
export function formatMoneyExact(value: NumericInput, currency?: string | null): string {
  return formatDisplayMoneyExact(value, currency)
}

/**
 * Signed money delta, for development panels.
 * @param value Delta in the record's currency.
 */
export function formatSignedMoney(value: NumericInput): string {
  const numeric = toFiniteNumber(value)
  if (numeric === null) return EMPTY
  const text = formatDisplayMoney(numeric)
  if (text === EMPTY || text === '无法转换') return text
  return numeric > 0 ? `+${text}` : text
}

/**
 * Signed integer, for CA/PA or minute deltas.
 * @param value Delta or `null`.
 */
export function formatSignedInt(value: NumericInput): string {
  const numeric = toFiniteNumber(value)
  if (numeric === null) return EMPTY
  return `${numeric > 0 ? '+' : ''}${groupThousands(numeric)}`
}

/**
 * Ratio (`0.93`) as a percentage (`93%`).
 * @param value Ratio where `1` means 100%.
 * @param digits Maximum fraction digits.
 */
export function formatPercent(value: NumericInput, digits = 1): string {
  const numeric = toFiniteNumber(value)
  if (numeric === null) return EMPTY
  return `${trimZeros((numeric * 100).toFixed(digits))}%`
}

/**
 * Ratio clamped to a CSS width percentage.
 * @param value Ratio where `1` means 100%.
 * @returns Width in percent, `0` when absent.
 */
export function toPercentWidth(value: NumericInput): number {
  const numeric = toFiniteNumber(value)
  if (numeric === null) return 0
  return Math.min(100, Math.max(0, numeric * 100))
}

/**
 * Game date (`YYYY-MM-DD`); ISO timestamps are rendered in local time.
 * @param value Date string or `null`.
 */
export function formatDate(value: string | null | undefined): string {
  if (!value) return EMPTY
  const parsed = dayjs(value)
  return parsed.isValid() ? parsed.format('YYYY-MM-DD') : EMPTY
}

/**
 * UTC timestamp as local `YYYY-MM-DD HH:mm`.
 * @param value ISO-8601 timestamp or `null`.
 */
export function formatDateTime(value: string | null | undefined): string {
  if (!value) return EMPTY
  const parsed = dayjs(value)
  return parsed.isValid() ? parsed.format('YYYY-MM-DD HH:mm') : EMPTY
}

/**
 * Short local time (`HH:mm`) for conversation timestamps.
 * @param value ISO-8601 timestamp or `null`.
 */
export function formatTime(value: string | null | undefined): string {
  if (!value) return EMPTY
  const parsed = dayjs(value)
  return parsed.isValid() ? parsed.format('HH:mm') : EMPTY
}

/**
 * Contract length in months.
 * @param months Remaining months or `null`.
 */
export function formatMonths(months: NumericInput): string {
  const numeric = toFiniteNumber(months)
  if (numeric === null) return EMPTY
  return `${numeric} 个月`
}

/**
 * One attribute value on the 1–20 scale.
 * @param value Attribute value or `null`.
 */
export function formatScale(value: NumericInput): string {
  const numeric = toFiniteNumber(value)
  if (numeric === null) return EMPTY
  return String(numeric)
}

/**
 * Human-readable byte count for raw payload paths' metadata.
 * @param bytes Size in bytes or `null`.
 */
export function formatBytes(bytes: NumericInput): string {
  const numeric = toFiniteNumber(bytes)
  if (numeric === null) return EMPTY
  if (numeric < 1024) return `${numeric} B`
  if (numeric < 1024 * 1024) return `${trimZeros((numeric / 1024).toFixed(1))} KB`
  return `${trimZeros((numeric / (1024 * 1024)).toFixed(1))} MB`
}
