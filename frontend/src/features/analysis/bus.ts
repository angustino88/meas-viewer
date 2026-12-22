import { create } from 'zustand'
import type { BusChannel, BusHealth, BusMessage, TimeRange } from '../../api/types'
import { formatCanId, formatCount, formatLength, formatSeconds } from '../../shared/format'

export type BusView = 'findings' | 'messages' | 'load'
interface BusState {
  view: BusView
  search: string
  channel: number | null
  rates: Record<number, { nominal?: number; data?: number }> // by channel, in kbit/s
  limit: number // missing frames in a row from which a gap is reported
}
const LIMIT = 'bus-missing-frames'
const DEFAULT_LIMIT = 2 // one lost frame alone is common on a busy bus
function savedLimit(): number {
  try {
    return Number(localStorage.getItem(LIMIT)) || DEFAULT_LIMIT
  } catch {
    return DEFAULT_LIMIT // storage not available
  }
}
const initial = { view: 'findings' as const, search: '', channel: null, rates: {} }
/** What the user has set. A log file does not say which bit rate the bus had. */
export const useBus = create<BusState>()(() => ({ ...initial, limit: savedLimit() }))
export const resetBus = () => useBus.setState(initial) // the limit stays, for the next file too

export function setLimit(limit: number) {
  useBus.setState({ limit })
  try {
    localStorage.setItem(LIMIT, String(limit))
  } catch { /* storage not available */ }
}

/** How often at least `limit` frames in a row were missing. */
export const gapCount = (m: BusMessage, { limits }: Pick<BusHealth, 'limits'>, limit: number) => m.gap_counts[limits.indexOf(limit)] ?? 0

export const NOMINAL = [125, 250, 500, 1000]
export const DATA = [1000, 2000, 4000, 5000, 8000]

export interface Finding extends TimeRange {
  channel: number
  id: string // "" when it is about the whole channel
  name: string
  text: string
}

/** Everything unusual on the bus, in the order of time. */
export function findingsOf({ channels, messages, duration_ns }: BusHealth, limit: number): Finding[] {
  const result: Finding[] = []
  for (const c of channels) {
    const about = { channel: c.channel, id: '', name: 'Whole channel' }
    for (const s of c.silences) result.push({ ...about, ...s, text: s.end_ns === duration_ns ? 'No more frames until the end' : 'No frames from any message' })
    for (const { count, ...range } of c.bursts) result.push({ ...about, ...range, text: `${formatCount(count)} error frame${count > 1 ? 's' : ''}` })
  }
  for (const m of messages) {
    const about = { channel: m.channel, id: formatCanId(m.can_id, m.extended), name: m.name ?? '' }
    if (!m.cycle_ns) continue
    const cycle = `sent every ${formatLength(m.cycle_ns)}`
    for (const { missing, ...range } of m.gaps) {
      if (missing >= limit) result.push({ ...about, ...range, text: `${formatCount(missing)} frame${missing > 1 ? 's' : ''} missing, ${cycle}` })
    }
    if (m.starts_late) result.push({ ...about, start_ns: 0, end_ns: m.first_ns, text: `First frame only at ${formatSeconds(m.first_ns, 3)} s, ${cycle}` })
    if (m.stops_early) result.push({ ...about, start_ns: m.last_ns, end_ns: duration_ns, text: `No more frames until the end, ${cycle}` })
  }
  return result.sort((a, b) => a.start_ns - b.start_ns || a.channel - b.channel)
}

/** Whether only the longest gaps, silences or bursts are listed. */
export const isShortened = (bus: BusHealth, limit: number) =>
  bus.messages.some((m) => gapCount(m, bus, limit) > m.gaps.filter((g) => g.missing >= limit).length) ||
  bus.channels.some((c) => c.silence_count > c.silences.length || c.burst_count > c.bursts.length)

export function matches(row: Pick<BusMessage, 'channel'> & { id: string; name: string | null }, { search, channel }: Pick<BusState, 'search' | 'channel'>): boolean {
  if (channel !== null && row.channel !== channel) return false
  const text = `${row.id} ${row.name ?? ''}`.toLowerCase()
  return search.toLowerCase().split(/\s+/).every((word) => text.includes(word))
}

export interface Load { percent: number[]; average: number; peak: number; peakAt: number }

/** Bus load of every window in percent. */
export function loadOf(c: BusChannel, { window_ns, duration_ns }: Pick<BusHealth, 'window_ns' | 'duration_ns'>, nominal: number, data: number): Load {
  // Bits divided by kbit/s are milliseconds on the bus.
  const busy = c.slow_bits.map((bits, i) => bits / nominal + (c.fast_bits?.[i] ?? 0) / data)
  const window = window_ns / 1e6
  const rest = duration_ns / 1e6 - (busy.length - 1) * window
  // A short piece at the end says nothing about the load of a whole window.
  const kept = busy.length > 1 && rest < window / 2 ? busy.slice(0, -1) : busy
  const percent = kept.map((ms, i) => (100 * ms) / (i === busy.length - 1 ? Math.max(rest, 1) : window))
  // Scaled to its length, the last piece is good enough to draw but could look like a peak.
  const full = percent.length > 1 && percent.length === busy.length && rest < window ? percent.slice(0, -1) : percent
  const peak = full.reduce((a, b) => Math.max(a, b), 0)
  return { percent, peak, peakAt: percent.indexOf(peak), average: (100 * busy.reduce((a, b) => a + b, 0)) / Math.max(duration_ns / 1e6, 1) }
}

/** The usual 500 kbit/s, or 1 Mbit/s when the frames would not fit. */
export const guessRate = (c: BusChannel, bus: BusHealth, data: number) => (loadOf(c, bus, 500, data).peak > 100 ? 1000 : 500)

/** At most `most` values, each the highest of its part, so that no peak is lost. */
export function highest(values: number[], most: number): number[] {
  const size = Math.ceil(values.length / most)
  if (size <= 1) return values
  return Array.from({ length: Math.ceil(values.length / size) }, (_, i) => Math.max(...values.slice(i * size, (i + 1) * size)))
}
