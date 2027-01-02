import { create } from 'zustand'
import type { BitTiming, BusChannel, BusHealth, BusMessage, BusPdu, Checked, ControllerState, Faults, Group, InvalidSignal, Protected, SignalInfo, TimeRange } from '../../api/types'
import { usable } from '../workspace/compare'
import { sentLength } from '../trace/bytes'
import { keyOf } from '../trace/messages'
import { channelName, idText } from '../../shared/buses'
import { formatCount, formatLength, formatSeconds } from '../../shared/format'
import { onSetting, readSetting, saveSetting } from '../../shared/settings'

export type BusView = 'findings' | 'checks' | 'messages' | 'load'
export const KINDS = { timing: 'Timing', counter: 'Live counter', checksum: 'Checksum', invalid: 'Invalid value', error: 'Error frame', state: 'Controller', dbc: 'Unlike database' }
export type Kind = keyof typeof KINDS
export const RESULTS = { wrong: 'Wrong', lost: 'Lost frames', unknown: 'Cannot be checked', ok: 'OK' }
export const MESSAGE_FILTERS = { findings: 'With findings', unknown: 'Not in a database', never: 'Never sent' }
export type MessageFilter = keyof typeof MESSAGE_FILTERS
export interface BusState {
  view: BusView
  search: string
  kind: Kind | null
  result: Check['state'] | null // of the counters and checksums
  only: MessageFilter | null // of the messages
  channel: number | null
  rates: Record<number, { nominal?: number; data?: number }> // by channel, in kbit/s
  limit: number // missing frames in a row from which a gap is reported
}
const LIMIT = 'bus-missing-frames'
export const LIMITS = [1, 2, 3, 5, 10] // as in the backend
const DEFAULT_LIMIT = 2 // one lost frame alone is common on a busy bus
const savedLimit = () => { const n = Number(readSetting(LIMIT)); return LIMITS.includes(n) ? n : DEFAULT_LIMIT }
const initial = { view: 'findings' as const, search: '', kind: null, result: null, only: null, channel: null, rates: {} }
let own = savedLimit()
/** What the user has set. Many log files do not say which bit rate the bus had. */
export const useBus = create<BusState>()(() => ({ ...initial, limit: own }))
onSetting(LIMIT, () => { own = savedLimit(); useBus.setState({ limit: own }) })
export const resetBus = () => useBus.setState({ ...initial, limit: own }) // that of the user, for the next file too

export function setLimit(limit: number) {
  own = limit
  useBus.setState({ limit })
  saveSetting(LIMIT, limit)
}

export interface Mark { from: number; to: number; finding: Finding } // 0 to 1

/** Where the findings are in the recording. One about all of it says nothing about a time. */
export const marksOf = (findings: Finding[], duration: number): Mark[] => (duration > 0
  ? findings.filter((f) => f.end_ns - f.start_ns < duration * 0.9).map((finding) => ({ from: Math.min(finding.start_ns / duration, 1), to: Math.min(finding.end_ns / duration, 1), finding }))
  : [])

/** The mark at this place, or the closest one within reach. Of several, the shortest, because a long one can be met elsewhere. */
export function markAt(marks: Mark[], x: number, reach: number): number | null {
  let found: number | null = null
  let best = [reach, Infinity] as const
  marks.forEach(({ from, to }, i) => {
    const [away, length] = [Math.max(from - x, x - to, 0), to - from]
    if (away < best[0] || (away === best[0] && length < best[1])) { best = [away, length]; found = i }
  })
  return found
}

/** How often at least `limit` frames in a row were missing. */
export const gapCount = (m: BusMessage, { limits }: Pick<BusHealth, 'limits'>, limit: number) => m.gap_counts[limits.indexOf(limit)] ?? 0

export const NOMINAL = [125, 250, 500, 1000]
export const DATA = [1000, 2000, 4000, 5000, 8000]

export interface Finding extends TimeRange {
  kind: Kind
  channel: number
  id: string // "" when it is about the whole channel
  name: string
  text: string
  signal?: string // when it is about one signal
  pdu?: boolean // name is that of a PDU in containers
  messages: string[] | null // that the trace shall show with it: null for all, [] when there is nothing to see
}

const frames = (count: number) => `${formatCount(count)} frame${count > 1 ? 's' : ''}`

function errorText(channel: number, { count, types, ids }: Omit<BusChannel['errors']['list'][number], keyof TimeRange>): string {
  let text = `${formatCount(count)} error frame${count > 1 ? 's' : ''}`
  if (types.length) text += `: ${types.map((t) => (t.count === count ? t.type : `${formatCount(t.count)} × ${t.type}`)).join(', ')}`
  const [id] = ids
  if (id) text += `, ${id.count === count ? '' : `${formatCount(id.count)} × `}ID ${idText({ channel, ...id })}${id.name ? ` ${id.name}` : ''}`
  return text
}

function stateText({ state, count, tx_errors, rx_errors, code, chip_state }: ControllerState): string {
  const counters = tx_errors === null ? '' : `TxErr ${tx_errors}, RxErr ${rx_errors}`
  const driver = code ? `driver code ${code}${chip_state === null ? '' : `, state ${chip_state}`}` : ''
  if (state !== 'unknown') return [{ warning: 'Error warning', passive: 'Error passive', bus_off: 'Bus off' }[state], counters, driver].filter(Boolean).join(', ')
  return `Unknown state: ${[driver || `driver code ${code}`, counters].filter(Boolean).join(', ')}${count > 1 ? `, ${formatCount(count)} times` : ''}`
}

function describe({ unit, min, max }: InvalidSignal, value: number | null, reason: InvalidSignal['list'][number]['reason'], text: string | null): string {
  if (reason === 'named') return `is "${text}"`
  if (reason === 'range' && value !== null) return `is ${withUnit(value, unit)}, allowed ${withUnit(min!, '')} to ${withUnit(max!, unit)}`
  return reason === 'error' ? 'reports an error' : `is ${reason === 'range' ? 'out of range' : reason}`
}
const withUnit = (value: number, unit: string) => `${Number(value.toPrecision(7))}${unit && ` ${unit}`}`

const NAMED = 5
/** "A, B and 3 more" */
const some = (names: string[]) => (names.length > NAMED + 1 ? `${names.slice(0, NAMED).join(', ')} and ${formatCount(names.length - NAMED)} more` : names.join(', '))

const TOLERANCE = 0.1 // of the cycle time. The clocks of two ECUs differ much less
const LEAST_CYCLES = 10 // that a message had time for, before too few frames say something

/** Whether it is sent in another cycle than the DBC says. */
export function hasOtherCycle({ cycle_ns: now, expected }: BusMessage): boolean {
  const wanted = [expected?.cycle_ns, expected?.fast_ns].filter((ns) => !!ns) as number[]
  return !!now && !!expected?.cycle_ns && wanted.every((ns) => Math.abs(now - ns) > TOLERANCE * ns)
}

/** Where a message is not as the DBC says. */
function unlikeDbc(m: BusMessage, awake_ns: number): (TimeRange & { text: string })[] {
  if (!m.expected) return []
  const { cycle_ns: cycle, fixed, length } = m.expected
  const whole = { start_ns: m.first_ns, end_ns: m.last_ns }
  const result: (TimeRange & { text: string })[] = []
  if (hasOtherCycle(m)) result.push({ ...whole, text: `Sent every ${formatLength(m.cycle_ns!)}, the database specifies ${formatLength(cycle!)}` })
  if (cycle && fixed && !m.cycle_ns && awake_ns >= LEAST_CYCLES * cycle) result.push({ ...whole, text: `Not sent in a fixed cycle, the database specifies every ${formatLength(cycle)}` })
  if (length !== null) {
    for (const { bytes, count, first_ns } of m.lengths) {
      if (bytes !== sentLength(length)) result.push({ start_ns: first_ns, end_ns: first_ns, text: `${formatCount(bytes)} byte${bytes === 1 ? '' : 's'} in ${frames(count)}, the database specifies ${length}` })
    }
  }
  return result
}

type About = Pick<Finding, 'channel' | 'id' | 'name' | 'pdu'> & { messages: string[] }

/** Of a PDU, its containers: these are the frames that the trace can show. */
const aboutPdu = ({ channel, name, containers }: BusPdu): About => ({
  channel, name, pdu: true, id: containers.map((c) => idText({ channel, ...c })).join(', '),
  messages: containers.map((c) => keyOf({ channel, ...c, error: false })!),
})
const aboutMessage = (m: BusMessage): About => ({ channel: m.channel, id: idText(m), name: m.name ?? '', messages: [keyOf({ ...m, error: false })!] })
const contents = ({ messages, pdus }: BusHealth): [About, BusMessage | BusPdu][] => [
  ...messages.map((m): [About, BusMessage] => [aboutMessage(m), m]),
  ...pdus.map((p): [About, BusPdu] => [aboutPdu(p), p]),
]

/** "E2E P01 with DataID 0x0123". A list of IDs would be too long. */
export const settingText = ({ algorithm, values }: Checked['misfits'][number]) =>
  `${algorithm}${values.DataID ? ` with DataID ${values.DataID}` : ''}`

/** Faults in what the frames of a message contain. */
function contentFindings(all: About, m: BusMessage | BusPdu): Finding[] {
  const result: Finding[] = []
  const whole = { start_ns: m.first_ns, end_ns: m.last_ns }
  for (const c of m.counters) {
    const about = { ...all, kind: 'counter' as const, signal: c.signal }
    for (const { count, ...range } of c.stuck.list) result.push({ ...about, ...range, text: `${c.signal} stands still in ${frames(count)}` })
    for (const { count, ...range } of c.lost.list) result.push({ ...about, ...range, text: `${c.signal} skips ${count > 1 ? `values ${formatCount(count)} times` : 'a value'}: ${all.pdu ? 'PDUs' : 'frames'} were lost` })
    for (const { count, ...range } of c.gaps.list) result.push({ ...about, ...range, text: `${c.signal} continues with another value after a gap in time${count > 1 ? `, ${formatCount(count)} times` : ''}` })
    for (const { count, ...range } of c.jumps.list) result.push({ ...about, ...range, text: `${c.signal} jumps${count > 1 ? ` ${formatCount(count)} times` : ''}` })
  }
  for (const name of m.dead_counters) result.push({ ...all, ...whole, kind: 'counter', signal: name, text: `${name} never changes` })
  for (const c of m.checksums) {
    for (const { count, ...range } of c.wrong.list) result.push({ ...all, ...range, kind: 'checksum', signal: c.signal, text: `${c.signal} is wrong in ${frames(count)}` })
  }
  for (const x of m.misfits) result.push({ ...all, ...whole, kind: 'dbc', signal: x.signal, text: `${x.signal} is not calculated as specified in the ARXML file: ${settingText(x)}` })
  for (const s of m.invalid) for (const { value, reason, text, ...range } of s.list) result.push({ ...all, ...range, kind: 'invalid', signal: s.signal, text: `${s.signal} ${describe(s, value, reason, text)}` })
  const never = m.invalid.filter((s) => s.always).map((s) => s.signal)
  if (never.length) result.push({ ...all, ...whole, kind: 'invalid', text: `Never valid: ${never.join(', ')}` })
  return result
}

/** Everything unusual on the bus, in the order of time. */
export function findingsOf(bus: BusHealth, limit: number): Finding[] {
  const { channels, messages, duration_ns } = bus
  const result = contents(bus).flatMap(([about, m]) => contentFindings(about, m))
  const awake = new Map(channels.map((c) => [c.channel, c.silences.reduce((rest, s) => rest - (s.end_ns - s.start_ns), duration_ns)]))
  for (const c of channels) {
    const about = { kind: 'timing' as const, channel: c.channel, id: '', name: 'Whole channel', messages: null }
    for (const s of c.silences) result.push({ ...about, ...s, text: s.end_ns === duration_ns ? 'No more frames until the end' : 'No frames from any message' })
    for (const { start_ns, end_ns, ...burst } of c.errors.list) result.push({ ...about, start_ns, end_ns, kind: 'error', text: errorText(c.channel, burst) })
    for (const s of c.states.list) result.push({ ...about, start_ns: s.start_ns, end_ns: s.end_ns, kind: 'state', text: stateText(s) })
    if (!c.never_sent) continue
    // Without a cycle, nobody knows whether a message should have been sent. Those are only in the list of messages.
    const never = c.never_sent.filter((x) => x.fixed)
    if (never.length) result.push({ ...about, start_ns: 0, end_ns: duration_ns, kind: 'dbc', messages: [], text: `Never sent: ${some(never.map((x) => `${x.name} (every ${formatLength(x.cycle_ns!)})`))}` })
    const unknown = messages.filter((m) => m.channel === c.channel && m.name === null)
    if (unknown.length) {
      result.push({
        ...about, start_ns: Math.min(...unknown.map((m) => m.first_ns)), end_ns: Math.max(...unknown.map((m) => m.last_ns)), kind: 'dbc',
        messages: unknown.map((m) => keyOf({ ...m, error: false })!), text: `Not in the database: ${some(unknown.map(idText))}`,
      })
    }
  }
  for (const m of messages) {
    const about = { ...aboutMessage(m), kind: 'timing' as const }
    for (const x of unlikeDbc(m, awake.get(m.channel) ?? duration_ns)) result.push({ ...about, ...x, kind: 'dbc' })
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

export const UNKNOWN_COUNTER: Record<BusMessage['unknown_counters'][number]['reason'], string> = {
  type: 'a counter is a whole number without a sign, with 2 to 32 bits',
  short: 'the frames are too short for it',
  few: 'there are too few frames with it',
}
export const UNKNOWN_CHECKSUM = 'no known checksum matches at the position defined in the database, or the data changes too little for a detection. You can select or define the algorithm'

export interface Check {
  channel: number
  id: string
  message: string
  pdu?: boolean // message is that of a PDU in containers
  signal: string
  kind: 'counter' | 'checksum'
  how: string // what it is compared with
  state: 'wrong' | 'lost' | 'unknown' | 'ok' // lost: only wrong where frames are missing
  result: string
  first: TimeRange | null // where it is wrong for the first time
  messages: string[] // for the trace
  checksum: ChecksumOf | null // null: a counter
}
/** Which checksum it is, and how it is calculated as far as this is known. pdu: message is that of a PDU, and can_id one of its containers. */
export interface ChecksumOf extends Protected { channel: number; can_id: number; extended: boolean; pdu: boolean; message: string; signal: string; algorithm: string; formula: string | null; given: boolean; from_file: boolean }

const places = (count: number) => `${formatCount(count)} place${count > 1 ? 's' : ''}`
const each = (multiplexer: string | null) => (multiplexer ? `, per ${multiplexer}` : '')
const STATES: Check['state'][] = ['wrong', 'lost', 'unknown', 'ok']

/** Every counter and checksum with its result, also when nothing is wrong: the findings only list faults. */
export function checksOf(bus: BusHealth): Check[] {
  const result: Check[] = []
  for (const [{ name: message, ...rest }, m] of contents(bus)) {
    const about = { ...rest, message, checksum: null }
    const place = 'containers' in m ? { ...m.containers[0]!, pdu: true } : { can_id: m.can_id, extended: m.extended, pdu: false }
    const judged = (count: number, lists: TimeRange[], { per, unchecked, lost, gaps }: { per: string | null; unchecked: number; lost?: Faults; gaps?: Faults }) => ({
      state: count ? 'wrong' as const : lost?.frames || gaps?.frames ? 'lost' as const : 'ok' as const,
      result: `${[
        count && `Wrong in ${frames(count)}`, lost?.frames && `${rest.pdu ? 'PDUs' : 'Frames'} lost at ${places(lost.frames)}`, gaps?.frames && `Another value after a gap at ${places(gaps.frames)}`,
      ].filter(Boolean).join(', ') || 'OK'}${unchecked ? `, not checked for ${formatCount(unchecked)} value${unchecked > 1 ? 's' : ''} of ${per}` : ''}`,
      first: lists.reduce<TimeRange | null>((a, b) => (a && a.start_ns <= b.start_ns ? a : b), null),
    })
    const checksum = (signal: string, given = false, c?: Checked['checksums'][number]) => ({ checksum: { channel: m.channel, ...place, message, signal, given, from_file: c?.from_file ?? false, algorithm: c?.name ?? '', formula: c?.formula ?? null, values: c?.values ?? {}, first: c?.first ?? null, last: c?.last ?? null } })
    const unknown = (reason: string) => ({ how: '', state: 'unknown' as const, result: `Cannot be checked: ${reason}`, first: null })
    for (const c of m.counters) result.push({ ...about, signal: c.signal, kind: 'counter', how: `${c.low} to ${c.high}${each(c.per)}`, ...judged(c.stuck.frames + c.jumps.frames, [...c.stuck.list, ...c.jumps.list, ...c.lost.list, ...c.gaps.list], c) })
    for (const signal of m.dead_counters) result.push({ ...about, signal, kind: 'counter', how: '', state: 'wrong', result: 'Never changes', first: { start_ns: m.first_ns, end_ns: m.last_ns } })
    for (const { signal, reason } of m.unknown_counters) result.push({ ...about, signal, kind: 'counter', ...unknown(UNKNOWN_COUNTER[reason]) })
    for (const c of m.checksums) {
      const row = { ...about, ...checksum(c.signal, c.given, c), signal: c.signal, kind: 'checksum' as const, how: `${c.name}${each(c.per)}${c.from_file ? ' (ARXML)' : ''}`, ...judged(c.wrong.frames, c.wrong.list, c) }
      const other = m.misfits.find((x) => x.signal === c.signal)
      if (other) row.result += `. The ARXML file specifies ${settingText(other)}, which does not fit`
      result.push(c.wrong.frames > 1 && c.wrong.frames === c.checked ? { ...row, result: `Wrong in all ${frames(c.checked)}: ${c.from_file ? 'the protection in the ARXML file does not fit' : 'check the algorithm and its Data ID'}` } : row)
    }
    for (const signal of m.unknown_checksums) result.push({ ...about, ...checksum(signal), signal, kind: 'checksum', ...unknown(UNKNOWN_CHECKSUM) })
    for (const { signal, reason, from_file } of m.bad_formulas) result.push({ ...about, ...checksum(signal, !from_file), signal, kind: 'checksum', ...unknown(reason), how: from_file ? 'ARXML file' : 'Own choice' })
  }
  return result.sort((a, b) => STATES.indexOf(a.state) - STATES.indexOf(b.state)) // otherwise in the order of the messages
}

/** The signal in the list on the left, if it can be drawn. */
export function signalOf(channel: number, message: string, signal: string, groups: Group[], pdu = false): { signal: SignalInfo; group: Group } | null {
  // Two DBC files on one channel can both have a message of this name, but maybe not this signal.
  for (const group of groups) {
    if (group.kind !== 'decoded' || group.name !== message || group.source !== (pdu ? `${channelName(channel)} container` : channelName(channel))) continue
    const found = group.signals.find((s) => s.name === signal)
    if (found && usable(found, group)) return { signal: found, group }
  }
  return null
}

/** Whether only the longest gaps, silences or bursts are listed. */
export const isShortened = (bus: BusHealth, limit: number) =>
  bus.messages.some((m) => gapCount(m, bus, limit) > m.gaps.filter((g) => g.missing >= limit).length) ||
  [...bus.messages, ...bus.pdus].some((m) => [...m.counters.flatMap((c) => [c.stuck, c.jumps, c.lost, c.gaps]), ...m.checksums.map((c) => c.wrong), ...m.invalid].some((f) => !('always' in f && f.always) && f.count > f.list.length)) ||
  bus.channels.some((c) => c.silence_count > c.silences.length || c.errors.count > c.errors.list.length || c.states.count > c.states.list.length)

export function matches(row: Pick<BusMessage, 'channel'> & { id: string; name: string | null }, { search, channel }: Pick<BusState, 'search' | 'channel'>): boolean {
  if (channel !== null && row.channel !== channel) return false
  const text = `${row.id} ${row.name ?? ''}`.toLowerCase()
  return search.toLowerCase().split(/\s+/).every((word) => text.includes(word))
}

/** A message in the list, or one that is only in the DBC. */
export interface MessageRow {
  channel: number
  id: string
  name: string | null
  m: BusMessage | null // null: never sent, or a PDU
  pdu: BusPdu | null // in containers
  cycle_ns: number | null // what the DBC says
  findings: number // that are listed
  messages: string[] // for the trace
}

export function messagesOf({ channels, messages, pdus }: BusHealth, findings: Finding[]): MessageRow[] {
  const counts = new Map<string, number>()
  const key = ({ channel, id, name, pdu }: Omit<About, 'messages'>) => `${channel} ${id} ${pdu ? name : ''}` // a PDU has the ID of its container
  for (const f of findings) if (f.id) counts.set(key(f), (counts.get(key(f)) ?? 0) + 1)
  return [
    ...messages.map((m) => {
      const about = aboutMessage(m)
      return { ...about, name: m.name, m, pdu: null, cycle_ns: m.expected?.cycle_ns ?? null, findings: counts.get(key(about)) ?? 0 }
    }),
    ...pdus.map((p) => {
      const about = aboutPdu(p)
      return { ...about, m: null, pdu: p, cycle_ns: null, findings: counts.get(key(about)) ?? 0 }
    }),
    ...channels.flatMap((c) => (c.never_sent ?? []).map((x) => ({ channel: c.channel, id: idText({ channel: c.channel, ...x }), name: x.name, m: null, pdu: null, cycle_ns: x.cycle_ns, findings: 0, messages: [] }))),
  ]
}

export interface Load { percent: number[]; average: number; peak: number; peakAt: number }

/** Bus load of every window in percent. */
export function loadOf(c: BusChannel, { window_ns, duration_ns }: Pick<BusHealth, 'window_ns' | 'duration_ns'>, nominal: number, data: number): Load {
  // Bits divided by kbit/s are milliseconds on the bus.
  const busy = c.slow_bits.map((bits, i) => (c.busy_ns?.[i] ?? 0) / 1e6 + bits / nominal + (c.fast_bits?.[i] ?? 0) / data)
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

export const rateText = (rate: number) => (rate >= 1000 ? `${Number((rate / 1000).toFixed(2))} Mbit/s` : `${Number(rate.toFixed(1))} kbit/s`)

/** Where the rate is from, with everything that the log says about it. */
export function timingText({ sample_point, clock_mhz, prescaler, quanta }: BitTiming): string {
  if (clock_mhz === null) return 'Calculated from the length of the frames, which the logger measured in time and in bits'
  return [`From the log. Clock ${clock_mhz} MHz, prescaler ${prescaler}, ${quanta} time quanta per bit`, sample_point !== null && `sample point ${sample_point}%`].filter(Boolean).join(', ')
}

/** How the lengths of the frames of all channels are known. */
export function lengthText(channels: BusChannel[]): string {
  const all = channels.reduce((n, c) => n + c.frames, 0)
  const measured = channels.reduce((n, c) => n + c.measured, 0)
  if (measured && measured === all) return 'The logger has measured the length of every frame.'
  const estimated = 'estimated, which can change a value by about a tenth.'
  return measured ? `The logger has measured the length of ${formatCount(measured)} of ${formatCount(all)} frames. The others are ${estimated}` : `The length of the frames is ${estimated}`
}

/** At most `most` values, each the highest of its part, so that no peak is lost. */
export function highest(values: number[], most: number): number[] {
  const size = Math.ceil(values.length / most)
  if (size <= 1) return values
  return Array.from({ length: Math.ceil(values.length / size) }, (_, i) => Math.max(...values.slice(i * size, (i + 1) * size)))
}
