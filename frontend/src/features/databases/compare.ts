import type { Database, DatabaseBus, DatabaseChange, DatabaseFit, DatabaseMessageHead, Importance, MessageDifference, SignalDifference } from '../../api/types'
import { idText } from '../../shared/buses'
import { type BusChoice, busesOf } from '../trace/databases'

const NAMES: Record<string, string> = {
  name: 'Name', id: 'ID', fd: 'CAN FD', cycle_ms: 'Cycle time (ms)', repetition: 'Repetition (cycles)', send_type: 'Send type', senders: 'Sender', containers: 'Container', protection: 'Protection', comment: 'Comment',
  multiplexer: 'Multiplexer', start: 'Start bit', byte_order: 'Byte order', type: 'Type', factor: 'Factor', offset: 'Offset', minimum: 'Minimum', maximum: 'Maximum', unit: 'Unit', initial: 'Initial value', values: 'Names of values', receivers: 'Receiver',
}
export const nameOf = (what: string, signal: boolean) => (what === 'length' ? `Length (${signal ? 'bits' : 'bytes'})` : NAMES[what] ?? what)

export const LEVELS = ['breaks', 'check', 'harmless'] as const satisfies Importance[]
export const LEVEL: Record<Importance, { name: string; hint: string }> = {
  breaks: { name: 'Breaks decoding', hint: 'With the other file, values are incorrect or missing: another ID, place, type, factor or offset, or a removed signal' },
  check: { name: 'Check it', hint: 'The values are correct, but a name, unit, text, length or cycle time differs, or an element was added' },
  harmless: { name: 'Harmless', hint: 'Comments, nodes and limits. They change neither the values nor when they are sent' },
}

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

/** What a level does, in a few words. */
export const EFFECT: Record<Importance, string> = { breaks: 'Values are incorrect or missing', check: 'Names, units, texts or times', harmless: 'Comments, nodes and limits' }

export type Status = MessageDifference['status']
export const STATUS: Record<Status, string> = { changed: 'Changed', added: 'Added', removed: 'Removed' }

/** That of the most important change. */
export function levelOf(changes: DatabaseChange[], signals: SignalDifference[]): Importance {
  const levels = new Set([...changes.map((c) => c.level), ...signals.flatMap((s) => (s.status === 'changed' ? s.changes.map((c) => c.level) : [s.level]))])
  return LEVELS.find((x) => levels.has(x)) ?? 'check'
}

/** Only what is this important, and the most important messages first. */
export function withLevels(differences: MessageDifference[], shown: ReadonlySet<Importance>): MessageDifference[] {
  const left = differences.flatMap((d): MessageDifference[] => {
    if (d.status !== 'changed') return shown.has(d.level) ? [d] : []
    const some = (changes: DatabaseChange[]) => changes.filter((c) => shown.has(c.level))
    const changes = some(d.changes)
    const signals = d.signals.map((s) => ({ ...s, changes: some(s.changes) })).filter((s) => (s.status === 'changed' ? s.changes.length : shown.has(s.level)))
    if (!changes.length && !signals.length) return []
    return [{ ...d, changes, signals, level: levelOf(changes, signals) }]
  })
  return LEVELS.flatMap((level) => left.filter((d) => d.level === level))
}

/** Finds a message again, also when some of its changes are left out. The old and the new file can each have one with this name and number. */
export const keyOf = (d: Pick<MessageDifference, 'before' | 'after'>) => (d.after ? `${d.after.name}/${d.after.number}` : `${d.before!.name}/${d.before!.number}/removed`)

/** How many messages have at least one change of each kind. One message can count for several. */
export const countLevels = (differences: MessageDifference[]): Record<Importance, number> =>
  Object.fromEntries(LEVELS.map((level) => [level, withLevels(differences, new Set([level])).length])) as Record<Importance, number>

// The same change in many messages

/** One change that many messages or signals have, such as a new sender. */
export interface Repeated {
  key: string
  what: string
  ofSignals: boolean
  before: string
  after: string
  level: Importance
  note: string | null
  members: { message: MessageDifference; signal: string | null }[]
  messages: number
}
/** Each message of a repeated change once. */
export const messagesIn = ({ members }: Repeated) => [...new Map(members.map(({ message }) => [keyOf(message), message])).values()]
/** So many messages must have it. Fewer are easier to read one by one. */
export const LEAST_REPEATED = 5
/** These are different in every message, and one has to look at each of them. */
const NEVER_REPEATED = new Set(['id', 'start', 'length', 'multiplexer', 'repetition'])

/** What of a name was replaced, in whole words: ESP → ESP2 for ESP_Speed → ESP2_Speed. */
export function replaced(a: string, b: string): [string, string] {
  const border = (x: string, i: number) => i <= 0 || i >= x.length || x[i] === '_' || x[i - 1] === '_' || (/[A-Z]/.test(x[i]!) && !/[A-Z]/.test(x[i - 1]!))
  const least = Math.min(a.length, b.length)
  let start = 0, end = 0
  while (start < least && a[start] === b[start]) start++
  while (end < least - start && a[a.length - 1 - end] === b[b.length - 1 - end]) end++
  while (!border(a, start) || !border(b, start)) start--
  while (!border(a, a.length - end) || !border(b, b.length - end)) end--
  return [a.slice(start, a.length - end), b.slice(start, b.length - end)]
}

function groupOf(c: DatabaseChange, ofSignals: boolean): Omit<Repeated, 'members' | 'messages'> | null {
  if (NEVER_REPEATED.has(c.what)) return null
  const [before, after] = c.what === 'name' ? replaced(String(c.before), String(c.after)).map((x) => x || '–') as [string, string] : [valueText(c.what, c.before), valueText(c.what, c.after)]
  return { key: JSON.stringify([ofSignals, c.what, before, after]), what: c.what, ofSignals, before, after, level: c.level, note: c.note }
}

/** Takes repeated changes together. The rest is without them, and without messages where nothing else has changed. */
export function combine(differences: MessageDifference[]): { repeated: Repeated[]; rest: MessageDifference[] } {
  const found = new Map<string, Repeated>()
  const each = (d: MessageDifference, use: (c: DatabaseChange, signal: string | null) => void) => {
    for (const c of d.changes) use(c, null)
    for (const s of d.signals) for (const c of s.changes) use(c, s.after)
  }
  // What only probably belongs together has to be looked at.
  const usable = (d: MessageDifference) => d.status === 'changed' && d.sure && d.signals.every((s) => s.sure)
  for (const d of differences.filter(usable)) {
    each(d, (c, signal) => {
      const group = groupOf(c, signal !== null)
      if (!group) return
      const known = found.get(group.key) ?? { ...group, members: [], messages: 0 }
      if (known.members.at(-1)?.message !== d) known.messages++
      if (LEVELS.indexOf(group.level) < LEVELS.indexOf(known.level)) known.level = group.level
      known.members.push({ message: d, signal })
      found.set(group.key, known)
    })
  }
  const repeated = [...found.values()].filter((x) => x.messages >= LEAST_REPEATED)
  const keys = new Set(repeated.map((x) => x.key))
  const rest = differences.flatMap((d): MessageDifference[] => {
    if (!usable(d)) return [d]
    const own = (changes: DatabaseChange[], ofSignals: boolean) => changes.filter((c) => !keys.has(groupOf(c, ofSignals)?.key ?? ''))
    const changes = own(d.changes, false)
    const signals = d.signals.map((s) => ({ ...s, changes: own(s.changes, true) })).filter((s) => s.status !== 'changed' || s.changes.length)
    return changes.length || signals.length ? [{ ...d, changes, signals, level: levelOf(changes, signals) }] : []
  })
  return { repeated: repeated.sort((a, b) => b.messages - a.messages), rest }
}

/** One row of the list: a message, or a change that many of them have. */
export type ListRow = { key: string; level: Importance } & ({ d: MessageDifference; group?: never } | { group: Repeated; d?: never })

/** The most important ones first. A repeated change comes before the messages of its kind. */
export function listRows(differences: MessageDifference[], combined: boolean): ListRow[] {
  const { repeated, rest } = combined ? combine(differences) : { repeated: [], rest: differences }
  return LEVELS.flatMap((level) => [
    ...repeated.filter((x) => x.level === level).map((group): ListRow => ({ key: group.key, level, group })),
    ...rest.filter((d) => d.level === level).map((d): ListRow => ({ key: keyOf(d), level, d })),
  ])
}

/** The names of a signal on both sides, for everything of a message that has changed. */
export const partnerNames = (d: MessageDifference) => new Map(d.signals.flatMap((s) => (s.before !== null && s.after !== null ? [[s.after, s.before] as const] : [])))

export const repeatedText = (x: Repeated) => `${nameOf(x.what, x.ofSignals)}: ${x.before} → ${x.after}`

// Showing it

/** One line of the details: a change of the message, or of one of its signals. */
export interface Line { signal: string | null; status: Status; sure: boolean; what: string; before: string; after: string; level: Importance; note: string | null }

export function linesOf(d: MessageDifference, bus: number): Line[] {
  const line = (signal: string | null, c: DatabaseChange, sure: boolean): Line => ({
    signal, status: 'changed', sure, what: nameOf(c.what, signal !== null), level: c.level, note: c.note,
    before: c.what === 'id' ? messageId(bus, d.before!) : valueText(c.what, c.before),
    after: c.what === 'id' ? messageId(bus, d.after!) : valueText(c.what, c.after),
  })
  return [
    ...d.changes.map((c) => line(null, c, d.sure)),
    ...d.signals.flatMap((s): Line[] => (s.status === 'changed'
      ? s.changes.map((c) => line(s.after, c, s.sure))
      : [{ signal: s.after ?? s.before, status: s.status, sure: true, what: `${STATUS[s.status]} signal`, before: s.before ?? '–', after: s.after ?? '–', level: s.level, note: s.moved && (s.after ? `It was in ${s.moved}.` : `It is in ${s.moved} now.`) }])),
  ]
}

/** What has changed, short enough for a list. */
export const summary = ({ changes, signals }: MessageDifference) =>
  [...changes.map((c) => nameOf(c.what, false)), ...(signals.length ? [`${signals.length} signal${signals.length === 1 ? '' : 's'}`] : [])].join(', ')

export const PROBABLY = 'Probably renamed'

/** Who has looked at something, and what people say about it, as text for a table. */
export type ReviewText = (row: ListRow) => { by: string | null; comments: string | null }

/** All differences as a table for another program, for example for the supplier of the file. What was reviewed as a repeated change comes last. */
export const differencesTable = (differences: MessageDifference[], bus: number, repeated: Repeated[], reviewOf: ReviewText) => [
  ['ID', 'Message', 'Difference', 'Effect', 'Signal', 'What', 'Before', 'After', 'Note', 'Alike', 'Reviewed by', 'Comments'],
  ...differences.flatMap((d) => {
    const m = (d.after ?? d.before)!
    const start = [messageId(bus, m), m.name]
    const { by, comments } = reviewOf({ key: keyOf(d), level: d.level, d })
    return d.status === 'changed'
      ? linesOf(d, bus).map((x) => [...start, x.sure ? STATUS[x.status] : PROBABLY, LEVEL[x.level].name, x.signal, x.what, x.before, x.after, x.note, d.alike === null ? null : alikeText(d.alike), by, comments])
      : [[...start, STATUS[d.status], LEVEL[d.level].name, null, `${STATUS[d.status]} message`, d.before?.name ?? '–', d.after?.name ?? '–', d.notes.join(' ') || null, null, by, comments]]
  }),
  ...repeated.flatMap((group) => {
    const { by, comments } = reviewOf({ key: group.key, level: group.level, group })
    return by || comments ? [[null, `${group.messages} messages`, STATUS.changed, LEVEL[group.level].name, null, nameOf(group.what, group.ofSignals), group.before, group.after, group.note, null, by, comments]] : []
  }),
]

/** Which file a recording fits to, in words. */
export function verdict({ fits, before, after }: Pick<DatabaseFit, 'fits' | 'before' | 'after'>, names: [string, string]): string {
  if (fits) return `${names[fits === 'before' ? 0 : 1]} fits better.`
  if (before.signs || after.signs) return 'It is not clear: some messages fit to one file, and some to the other.'
  return 'Both files match equally well. IDs, lengths and cycle times are identical for all messages in this recording.'
}

export const sameBus = (a: DatabaseBus | null, b: DatabaseBus | null) => a?.id === b?.id && a?.cluster === b?.cluster

/** The bus of a file that belongs to one of another file: with the same name, or else the first of this kind. */
export function partner(database: Database, of: BusChoice | null): BusChoice | null {
  const all = busesOf([database])
  if (!of) return all[0] ?? null
  const usable = all.filter((c) => c.bus === of.bus && !sameBus(c, of))
  return usable.find((c) => c.cluster === of.cluster) ?? usable[0] ?? null
}

/** The line of a small curve. It has a gap where there is no value. */
export function linePath(values: (number | null)[], x: (i: number) => number, y: (v: number) => number): string {
  let path = '', open = false
  values.forEach((v, i) => {
    if (v === null) { open = false; return }
    // A single point between two gaps is drawn as a dot, by a line of no length.
    path += `${open ? 'L' : 'M'}${x(i).toFixed(1)} ${y(v).toFixed(1)}${open || (values[i + 1] ?? null) !== null ? '' : 'h0'}`
    open = true
  })
  return path
}

/** Never 0 % when it happens, and never 100 % when it is not always. */
export function percent(share: number): string {
  if (share < 0.01) return 'Less than 1%'
  return share > 0.99 && share < 1 ? 'More than 99%' : `${Math.round(100 * share)}%`
}

/** How much of two messages is the same. 100 % is only said when nothing is different. */
export const alikeText = (alike: number) => (alike === 0 ? '0%' : percent(alike))

/** The first bus of a file that can be compared with one of another file. */
export function commonBus(a: Database, b: Database): { first: BusChoice; second: BusChoice; overview: boolean } | null {
  for (const first of busesOf([a])) {
    const second = partner(b, first)
    if (second) return { first, second, overview: a.clusters.length > 1 && b.clusters.length > 1 }
  }
  return null
}
