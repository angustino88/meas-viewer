import type { Algorithm, AlgorithmUse, ChecksumFit, ChecksumPlace } from '../../api/types'
import type { Check, ChecksumOf } from './bus'
import { messageName, withUse } from './checksum'

/** What the window for many messages starts with, when it is opened from that of one message. */
export interface ManyStart { algorithm: string; draft: Algorithm | null; values: Record<string, string>; first: string; last: string; of: ChecksumOf }

/** A checksum that an algorithm can be chosen for. The same message can be on several channels, or from several senders. */
export interface ManyRow {
  key: string
  message: string
  signal: string
  places: ChecksumPlace[]
  channels: number[]
  state: Check['state'] // the worst one of all places, as it is checked now
  how: string
  result: string
}

export const keyFor = (message: string, signal: string) => `${messageName(message)}\n${signal}`.toLowerCase()

/** The checksums of a recording, in the order of the list: those that are not OK come first. */
export function rowsOf(checks: Check[]): ManyRow[] {
  const rows = new Map<string, ManyRow>()
  for (const { checksum: c, channel, state, how, result } of checks) {
    if (!c) continue
    const place = { channel: c.channel, can_id: c.can_id, extended: c.extended, pdu: c.pdu ? c.message : null, signal: c.signal }
    const key = keyFor(c.message, c.signal)
    const row = rows.get(key)
    if (!row) rows.set(key, { key, message: messageName(c.message), signal: c.signal, places: [place], channels: [channel], state, how, result })
    else {
      row.places.push(place)
      if (!row.channels.includes(channel)) row.channels.push(channel)
    }
  }
  return [...rows.values()]
}

export type RowFit = Omit<ChecksumFit, 'needs'>

/** What an algorithm gives for each row, from all of its places. `fits` has the places of all rows, in their order. */
export function fitsOf(rows: ManyRow[], fits: ChecksumFit[]): RowFit[] {
  let next = 0
  return rows.map(({ places }) => {
    const mine = fits.slice(next, (next += places.length))
    const tried = mine.filter((x) => x.frames)
    const sum = (of: 'frames' | 'right') => mine.reduce((n, x) => n + x[of], 0)
    return { frames: sum('frames'), right: sum('right'), fits: tried.length > 0 && tried.every((x) => x.fits), problem: mine.find((x) => x.problem)?.problem ?? null }
  })
}

/** The names in the algorithm. With a signal only when every message has one that is used without a value. */
export function needsOf(fits: ChecksumFit[] | undefined): ChecksumFit['needs'] {
  const all = new Map<string, string | null>()
  for (const { needs } of fits ?? []) for (const { name, signal } of needs) all.set(name, all.has(name) && all.get(name) !== signal ? (signal && all.get(name) ? 'of each message' : null) : signal)
  return [...all].map(([name, signal]) => ({ name, signal }))
}

const NUMBER = /^(0x[0-9a-f]+|\d[0-9a-f]*h|\d+)$/i
const isNumbers = (text: string) => text.split(/[\s,;]+/).filter(Boolean).every((x) => NUMBER.test(x))

/** The value for one message, read as in backend/app/processing/algorithms.py: from the lines of a table, or the same for all. '': none. */
export function valueFor(text: string, message: string): string {
  const all = text.trim()
  if (isNumbers(all) || /^[\p{L}_][\p{L}\p{N}_]*$/u.test(all)) return all
  for (const line of all.split(/\r?\n/)) {
    const [name, ...rest] = line.trim().split(/[\s,;:=]+/).filter(Boolean)
    if (name?.toLowerCase() === message.toLowerCase() && rest.length && rest.every((x) => NUMBER.test(x))) return rest.join(', ')
  }
  return ''
}

/** The algorithm for each of these rows, with its own values, instead of what was chosen for them. */
export function withMany(uses: AlgorithmUse[], rows: ManyRow[], now: Omit<AlgorithmUse, 'message' | 'signal'>): AlgorithmUse[] {
  return [...rows].reverse().reduce((all, { message, signal }) => {
    const values = Object.fromEntries(Object.entries(now.values).map(([name, text]) => [name, valueFor(text, message)]).filter(([, value]) => value))
    return withUse(all, null, { ...now, message, signal, values })
  }, uses)
}

/** What was chosen for exactly this message and signal, not with a wildcard. */
export const chosenFor = (uses: AlgorithmUse[], { key }: ManyRow) => uses.find((u) => keyFor(u.message, u.signal) === key) ?? null

/** These rows are checked by the viewer itself again. */
export function withoutMany(uses: AlgorithmUse[], rows: ManyRow[]): AlgorithmUse[] {
  const keys = new Set(rows.map((r) => r.key))
  return uses.filter((u) => !keys.has(keyFor(u.message, u.signal)))
}
