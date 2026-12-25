import type { Database, DatabaseBus, DatabaseChange, DatabaseMessageHead, MessageDifference } from '../../api/types'
import { idText } from '../../shared/buses'
import { type BusChoice, busesOf } from '../trace/databases'

const NAMES: Record<string, string> = {
  name: 'Name', id: 'ID', fd: 'CAN FD', cycle_ms: 'Cycle time (ms)', repetition: 'Repetition (cycles)', send_type: 'Send type', senders: 'Sender', containers: 'Container', protection: 'Protection', comment: 'Comment',
  multiplexer: 'Multiplexer', start: 'Start bit', byte_order: 'Byte order', type: 'Type', factor: 'Factor', offset: 'Offset', minimum: 'Minimum', maximum: 'Maximum', unit: 'Unit', initial: 'Initial value', values: 'Names of values', receivers: 'Receiver',
}
export const nameOf = (what: string, signal: boolean) => (what === 'length' ? `Length (${signal ? 'bits' : 'bytes'})` : NAMES[what] ?? what)

/** What one can leave out: it changes neither which values are read nor when they are sent. */
const MINOR = new Set(['comment', 'senders', 'receivers', 'minimum', 'maximum', 'initial', 'send_type'])

const ORDERS: Record<string, string> = { little_endian: 'Intel', big_endian: 'Motorola' }

/** A value as text, with all of its digits, because two of them can be nearly the same. */
export function valueText(what: string, value: DatabaseChange['before']): string {
  if (value === null) return '–'
  if (typeof value === 'boolean') return value ? 'Yes' : 'No'
  return what === 'byte_order' ? ORDERS[value] ?? String(value) : String(value)
}

/** A PDU in a container only has the ID of its header, or none. */
export function messageId(bus: number, m: Pick<DatabaseMessageHead, 'id' | 'extended' | 'containers'>): string {
  if (m.id === null) return '–'
  if (m.containers.length) return `0x${m.id.toString(16).toUpperCase()}`
  return idText({ channel: bus * 1000 + 1, can_id: m.id, extended: m.extended })
}

export type Status = MessageDifference['status']
export const STATUS: Record<Status, string> = { changed: 'Changed', added: 'Added', removed: 'Removed' }

/** Those that are left without the minor changes. */
export function withoutMinor(differences: MessageDifference[]): MessageDifference[] {
  const major = <T extends { changes: DatabaseChange[] }>(x: T): T => ({ ...x, changes: x.changes.filter((c) => !MINOR.has(c.what)) })
  return differences.map((d) => ({ ...major(d), signals: d.signals.map(major).filter((s) => s.status !== 'changed' || s.changes.length) }))
    .filter((d) => d.status !== 'changed' || d.changes.length || d.signals.length)
}

/** One line of the details: a change of the message, or of one of its signals. */
export interface Line { signal: string | null; status: Status; what: string; before: string; after: string }

export function linesOf(d: MessageDifference, bus: number): Line[] {
  const line = (signal: string | null, c: DatabaseChange): Line => ({
    signal, status: 'changed', what: nameOf(c.what, signal !== null),
    before: c.what === 'id' ? messageId(bus, d.before!) : valueText(c.what, c.before),
    after: c.what === 'id' ? messageId(bus, d.after!) : valueText(c.what, c.after),
  })
  return [
    ...d.changes.map((c) => line(null, c)),
    ...d.signals.flatMap((s) => (s.status === 'changed'
      ? s.changes.map((c) => line(s.after, c))
      : [{ signal: s.after ?? s.before, status: s.status, what: `${STATUS[s.status]} signal`, before: s.before ?? '–', after: s.after ?? '–' }])),
  ]
}

/** What has changed, short enough for a list. */
export const summary = ({ changes, signals }: MessageDifference) =>
  [...changes.map((c) => nameOf(c.what, false)), ...(signals.length ? [`${signals.length} signal${signals.length === 1 ? '' : 's'}`] : [])].join(', ')

/** All differences as a table for another program, for example for the supplier of the file. */
export const differencesTable = (differences: MessageDifference[], bus: number) => [
  ['ID', 'Message', 'Difference', 'Signal', 'What', 'Before', 'After'],
  ...differences.flatMap((d) => {
    const m = (d.after ?? d.before)!
    const start = [messageId(bus, m), m.name]
    return d.status === 'changed' ? linesOf(d, bus).map((x) => [...start, STATUS[x.status], x.signal, x.what, x.before, x.after]) : [[...start, STATUS[d.status], null, `${STATUS[d.status]} message`, d.before?.name ?? '–', d.after?.name ?? '–']]
  }),
]

export const sameBus = (a: DatabaseBus | null, b: DatabaseBus | null) => a?.id === b?.id && a?.cluster === b?.cluster

/** The bus of a file that belongs to one of another file: with the same name, or else the first of this kind. */
export function partner(database: Database, of: BusChoice | null): BusChoice | null {
  const all = busesOf([database])
  if (!of) return all[0] ?? null
  const usable = all.filter((c) => c.bus === of.bus && !sameBus(c, of))
  return usable.find((c) => c.cluster === of.cluster) ?? usable[0] ?? null
}
