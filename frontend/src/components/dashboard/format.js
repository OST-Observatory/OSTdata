// Number and size formatting for the dashboard (UI language is English)
const LOCALE = 'en'

const integerFormat = new Intl.NumberFormat(LOCALE)
const compactFormat = new Intl.NumberFormat(LOCALE, { notation: 'compact', maximumFractionDigits: 1 })
const monthFormat = new Intl.DateTimeFormat(LOCALE, { month: 'long', year: 'numeric', timeZone: 'UTC' })
const shortMonthFormat = new Intl.DateTimeFormat(LOCALE, { month: 'short', timeZone: 'UTC' })

/** Full number below 100,000, compact above (123,456 -> 123.5K). */
export function formatCount(value) {
  const n = Number(value) || 0
  return Math.abs(n) < 100000 ? integerFormat.format(n) : compactFormat.format(n)
}

export function formatInteger(value) {
  return integerFormat.format(Number(value) || 0)
}

/** Bytes in decimal units (1 TB = 10^12 bytes), as file managers show them. */
export function formatBytes(bytes) {
  const n = Number(bytes) || 0
  const units = ['B', 'kB', 'MB', 'GB', 'TB', 'PB']
  let value = n
  let unit = 0
  while (value >= 1000 && unit < units.length - 1) {
    value /= 1000
    unit += 1
  }
  const digits = value >= 100 || unit === 0 ? 0 : 1
  return `${value.toFixed(digits)} ${units[unit]}`
}

/** 'YYYY-MM' -> Date (UTC, first day of the month) */
export function monthToDate(month) {
  const [y, m] = String(month).split('-').map(Number)
  return new Date(Date.UTC(y, (m || 1) - 1, 1))
}

/** 'YYYY-MM' -> 'March 2024' */
export function formatMonth(month) {
  return monthFormat.format(monthToDate(month))
}

/** 'YYYY-MM' -> 'Mar' */
export function formatShortMonth(month) {
  return shortMonthFormat.format(monthToDate(month))
}
