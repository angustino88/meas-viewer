import type { BusHealth, TimeRange } from '../../api/types'
import { channelCell } from '../../shared/buses'
import { type BusState, type Check, type Finding, gapCount, KINDS, type MessageRow } from './bus'

export type Cell = string | number | null
const seconds = (ns: number) => (ns / 1e9).toFixed(6)
const ms = (ns: number | null | undefined) => (ns == null ? null : ns / 1e6)
const length = (r: TimeRange | null | undefined) => (r ? ms(r.end_ns - r.start_ns) : null)

/** The lists of the bus health as tables for another program. Times are plain numbers there. */
export const findingsTable = (rows: Finding[]): Cell[][] => [
  ['Start (s)', 'End (s)', 'Duration (ms)', 'Channel', 'ID', 'Message', 'Signal', 'Kind', 'Finding'],
  ...rows.map((f) => [seconds(f.start_ns), seconds(f.end_ns), length(f), channelCell(f.channel), f.id, f.name, f.signal ?? null, KINDS[f.kind], f.text]),
]

export const checksTable = (rows: Check[]): Cell[][] => [
  ['Channel', 'ID', 'Message', 'Signal', 'Kind', 'Checked as', 'Result', 'First fault (s)'],
  ...rows.map((c) => [channelCell(c.channel), c.id, c.message, c.signal, KINDS[c.kind], c.how, c.result, c.first && seconds(c.first.start_ns)]),
]

export const messagesTable = (rows: MessageRow[], bus: BusHealth, { limit }: Pick<BusState, 'limit'>): Cell[][] => [
  ['Channel', 'ID', 'Message', 'Findings', 'Frames', 'Cycle (ms)', 'Cycle of the database (ms)', 'Jitter (ms)', 'Shortest (ms)', 'Longest (ms)', `Gaps of ${limit} or more frames`],
  ...rows.map(({ m, pdu, ...r }) => [channelCell(r.channel), r.id, r.name, r.findings, (m ?? pdu)?.count ?? 0, ms((m ?? pdu)?.cycle_ns), ms(r.cycle_ns), ms(m?.jitter_ns), ms(m?.shortest_ns), length(m?.longest), m && gapCount(m, bus, limit)]),
]

/** With a mark at the start, so that Excel reads all letters. */
export const csvText = (rows: Cell[][]) => `\uFEFF${rows.map((row) => row.map((cell) => {
  const text = String(cell ?? '')
  return /[",\r\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text
}).join(',')).join('\r\n')}\r\n`
