/** "12.000 200 033" as plain digits. Integer arithmetic keeps every nanosecond. */
export function formatSeconds(ns: number, digits = 9): string {
  const sign = ns < 0 ? '-' : ''
  const abs = Math.abs(Math.round(ns))
  const seconds = Math.floor(abs / 1e9)
  const fraction = String(abs - seconds * 1e9).padStart(9, '0').slice(0, digits)
  return `${sign}${seconds}${digits ? '.' + fraction : ''}`
}

/** Reads seconds typed by a user. Returns null when the text is not a number. */
export function parseSeconds(text: string, signed = false): number | null {
  const minus = signed && /^\s*[-−]/.exec(text)
  if (minus) {
    const ns = parseSeconds(text.slice(minus[0].length))
    return ns && -ns
  }
  const match = /^\s*(\d*)(?:[.,](\d*))?\s*s?\s*$/.exec(text)
  if (!match || !(match[1] || match[2])) return null
  const fraction = (match[2] ?? '').slice(0, 9).padEnd(9, '0')
  return Number(match[1] || 0) * 1e9 + Number(fraction)
}

/** Time difference with a unit that suits its size. */
export function formatDelta(ns: number): string {
  const abs = Math.abs(ns)
  if (abs >= 1e9) return `${formatSeconds(ns)} s`
  if (abs >= 1e6) return `${trim(ns / 1e6, 6)} ms`
  if (abs >= 1e3) return `${trim(ns / 1e3, 3)} µs`
  return `${ns} ns`
}

/** The same, short enough to compare lengths in a table: "140 ms", "1.234 s". */
export function formatLength(ns: number): string {
  const [size, unit] = ns >= 1e9 ? [1e9, 's'] : ns >= 1e6 ? [1e6, 'ms'] : ns >= 1e3 ? [1e3, 'µs'] : [1, 'ns']
  return `${Number((ns / size).toPrecision(4))} ${unit}`
}

/** Time until something is done: "40 s", "12 min", "1 h 5 min". */
export function formatWait(seconds: number): string {
  if (seconds < 55) return `${Math.max(Math.ceil(seconds / 5) * 5, 5)} s`
  const minutes = Math.max(Math.round(seconds / 60), 1)
  if (minutes < 60) return `${minutes} min`
  return `${Math.floor(minutes / 60)} h${minutes % 60 ? ` ${minutes % 60} min` : ''}`
}

const trim = (x: number, digits: number) => String(Number(x.toFixed(digits)))

export function formatValue(value: number | string | null, digits = 8): string {
  if (value === null) return '–'
  if (typeof value === 'string') return value
  if (Number.isInteger(value) && Math.abs(value) < 1e15) return String(value)
  const abs = Math.abs(value)
  if (abs !== 0 && (abs < 1e-4 || abs >= 1e9)) return value.toExponential(5)
  return String(Number(value.toPrecision(digits)))
}

export function formatBytes(bytes: number): string {
  if (bytes < 1000) return `${bytes} B`
  const units = ['kB', 'MB', 'GB', 'TB']
  let value = bytes
  let i = -1
  do {
    value /= 1000
    i++
  } while (value >= 999.5 && i < units.length - 1)
  return `${value < 10 ? value.toFixed(1) : Math.round(value)} ${units[i]}`
}

export function formatCanId(id: number, extended: boolean): string {
  return '0x' + id.toString(16).toUpperCase().padStart(extended ? 8 : 3, '0')
}

export const formatCount = (n: number) => n.toLocaleString('en-US')
/** 1.2M, for where there is little space */
export const formatShort = (n: number) => (n < 100_000 ? formatCount(n) : n.toLocaleString('en-US', { notation: 'compact', maximumFractionDigits: 1 }))

/** "31 Dec 2026, 14:05", in the time zone of the reader. */
export const formatWhen = (iso: string) => new Date(iso).toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short' })

/** CAN logs carry local time without a zone, so it is shown as written in the file. */
export function formatStart(ns: string, local: boolean): string {
  const date = new Date(Number(BigInt(ns) / 1_000_000n))
  return date.toLocaleString('en-GB', {
    dateStyle: 'medium',
    timeStyle: 'medium',
    timeZone: local ? undefined : 'UTC',
  })
}

/** Minutes from UTC to the clock on the wall at this time. */
export const zoneAt = (ns: string) => -new Date(Number(BigInt(ns) / 1_000_000n)).getTimezoneOffset() || 0

/** "2026-12-22 08:01:10.022000", as written in the file. */
export function formatClock(start: string, t_ns: number): string {
  const us = (BigInt(start) + BigInt(t_ns)) / 1000n
  const [day, time] = new Date(Number(us / 1000n)).toISOString().split('T')
  return `${day} ${time!.slice(0, -1)}${String(us % 1000n).padStart(3, '0')}`
}

/** The longest beginning of a text that fits, with dots. */
export function shorten(text: string, width: number, measure: (text: string) => number): string {
  if (measure(text) <= width) return text
  let end = text.length - 1
  while (end > 0 && measure(`${text.slice(0, end)}…`) > width) end--
  return end > 0 ? `${text.slice(0, end)}…` : ''
}

/** "2026-12-23 05:10", in the time zone of the reader. */
export function formatBuilt(iso: string): string {
  const d = new Date(iso)
  const two = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())} ${two(d.getHours())}:${two(d.getMinutes())}`
}
