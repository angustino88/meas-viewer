import type { Change, ChangeKind, ChangeableSignal, Identifier } from '../../api/types'
import { busOf, CAN, channelName } from '../../shared/buses'
import { formatCanId, formatDelta, formatSeconds, formatValue, parseSeconds } from '../../shared/format'

/** What can be changed, as the user chooses it. */
export const KINDS: Record<string, Partial<Record<ChangeKind, string>>> = {
  'Values of a signal': {
    set: 'Set to a value',
    ramp: 'Ramp from one value to another',
    add: 'Add an offset',
    multiply: 'Multiply by a factor',
    freeze: 'Hold the last value',
  },
  'A whole message': {
    remove: 'Remove the message',
    delay: 'Delay the message',
    insert: 'Add a message',
  },
  'A fault on purpose': { invert: 'Make the checksum incorrect' },
}
const EVERY = Object.values(KINDS).flatMap((x) => Object.keys(x)) as ChangeKind[]
export const isOfSignal = (kind: ChangeKind) => !['remove', 'delay', 'insert'].includes(kind)

/** Seconds without zeros at the end */
export const shortSeconds = (ns: number) => formatSeconds(ns).replace(/\.?0+$/, '')

export const messageName = (c: Pick<Change, 'message' | 'can_id' | 'extended'>) => c.message || formatCanId(c.can_id, c.extended)

/** What a change does, in a few words. */
export function describe(c: Change): string {
  const value = (x: number | null | undefined) => formatValue(x ?? 0)
  const signal = c.signal ?? ''
  switch (c.kind) {
    case 'set': return `${signal} = ${value(c.value)}`
    case 'ramp': return `${signal} from ${value(c.value)} to ${value(c.end_value)}`
    case 'add': return `${signal} ${(c.value ?? 0) < 0 ? '−' : '+'} ${value(Math.abs(c.value ?? 0))}`
    case 'multiply': return `${signal} × ${value(c.value)}`
    case 'freeze': return `${signal} holds its last value`
    case 'invert': return `${signal} is incorrect`
    case 'remove': return `${messageName(c)} is removed`
    case 'delay': return `${messageName(c)} comes ${formatDelta(c.delay_ns ?? 0)} later`
    case 'insert': return `${messageName(c)} is added${c.cycle_ns ? ` every ${formatDelta(c.cycle_ns)}` : ' once'}`
  }
}

export function timeText({ kind, start_ns: start, end_ns: end, cycle_ns: cycle }: Change): string {
  if (kind === 'insert' && !cycle) return `at ${shortSeconds(start ?? 0)} s`
  if (start == null && end == null) return 'Whole recording'
  return `${shortSeconds(start ?? 0)} s to ${end == null ? 'the end' : `${shortSeconds(end)} s`}`
}

export const placeText = (c: Change) => [c.message && formatCanId(c.can_id, c.extended), channelName(c.channel)].filter(Boolean).join(' · ')

// The form

/** As the user types it. All numbers are texts, so that nothing jumps while typing. */
export interface Form {
  kind: ChangeKind
  message: string // the key of an identifier. Empty: none yet, or a new one
  signal: string
  value: string
  end_value: string
  start: string // in seconds. Empty: from the start
  end: string // Empty: until the end
  delay: string // in ms
  cycle: string // in ms. Empty: only once
  data: string
  // Of a message that is not in the recording
  isNew: boolean
  channel: string
  id: string
  extended: boolean
}

export const EMPTY: Form = {
  kind: 'set', message: '', signal: '', value: '', end_value: '', start: '', end: '', delay: '', cycle: '', data: '', isNew: false, channel: '1', id: '', extended: false,
}

const number = (text: string) => (text.trim() ? Number(text.trim().replace(',', '.').replace('−', '-')) : NaN)
const ms = (text: string) => { const x = number(text); return Number.isFinite(x) && x >= 0 ? Math.round(x * 1e6) : null }

/** The change that the form says, or a text with what is missing. The server checks the rest. */
export function read(form: Form, identifiers: Identifier[], signals: ChangeableSignal[] = []): Change | string {
  const { kind } = form
  const change: Change = { kind, channel: 0, can_id: 0, extended: false, message: '' }
  if (kind === 'insert' && form.isNew) {
    const id = /^(0x)?([0-9a-f]{1,8})(x?)$/i.exec(form.id.trim())
    if (!id) return 'Enter the ID of the message in hex, such as 0x123.'
    if (!/^\d+$/.test(form.channel.trim())) return 'Enter the number of the channel.'
    Object.assign(change, { channel: Number(form.channel), can_id: parseInt(id[2]!, 16), extended: form.extended || !!id[3] })
  } else {
    const found = identifiers.find((i) => i.key === form.message)
    if (!found) return 'Choose a message.'
    Object.assign(change, { channel: found.channel, can_id: found.can_id, extended: found.extended, message: found.name ?? '' })
  }
  if (isOfSignal(kind)) {
    if (!form.signal) return kind === 'invert' ? 'Choose the checksum.' : 'Choose a signal.'
    change.signal = form.signal
  }
  const start = form.start.trim() ? parseSeconds(form.start) : undefined
  const end = form.end.trim() ? parseSeconds(form.end) : undefined
  if (start === null || end === null) return 'Enter the time in seconds, such as 12.5.'
  const once = kind === 'insert' && !form.cycle.trim()
  if (start) change.start_ns = start
  if (end !== undefined && !once) change.end_ns = end
  if (change.end_ns != null && change.end_ns < (start ?? 0)) return 'The end is before the start.'

  if (['set', 'ramp', 'add', 'multiply'].includes(kind)) {
    const [value, last] = [number(form.value), number(form.end_value)]
    if (!Number.isFinite(value)) return kind === 'add' ? 'Enter the offset.' : kind === 'multiply' ? 'Enter the factor.' : 'Enter a value.'
    change.value = value
    if (kind === 'ramp') {
      if (!Number.isFinite(last)) return 'Enter the last value of the ramp.'
      change.end_value = last
    }
    const signal = signals.find((s) => s.name === form.signal)
    const outside = (x: number | undefined) => x !== undefined && signal?.min != null && signal.max != null && (x < signal.min - 1e-9 || x > signal.max + 1e-9)
    if (signal && (kind === 'set' || kind === 'ramp') && (outside(value) || outside(change.end_value ?? undefined))) {
      return `${signal.name} can only have values from ${formatValue(signal.min)} to ${formatValue(signal.max)}${signal.unit && ` ${signal.unit}`}.`
    }
  }
  if (kind === 'delay') {
    const delay = ms(form.delay)
    if (!delay) return 'Enter the delay in ms.'
    change.delay_ns = delay
  }
  if (kind === 'insert') {
    const data = form.data.replace(/0x/gi, ' ').replace(/[\s,;]+/g, '').toUpperCase()
    if (!/^([0-9A-F]{2})*$/.test(data)) return 'Write the data as hex bytes, such as 01 A0 FF.'
    change.data = data.replace(/(..)(?=.)/g, '$1 ')
    if (!once) {
      const cycle = ms(form.cycle)
      if (!cycle) return 'Enter the time between two frames in ms, or leave the field empty for one frame.'
      change.cycle_ns = cycle
    }
  }
  return change
}

const text = (x: number | null | undefined, divide = 1) => (x == null ? '' : String(x / divide))

/** The form for a change that is there already. */
export function formOf(c: Change, identifiers: Identifier[]): Form {
  const found = identifiers.find((i) => sameMessage(i, c))
  return {
    ...EMPTY,
    kind: c.kind,
    message: found?.key ?? '',
    signal: c.signal ?? '',
    value: text(c.value),
    end_value: text(c.end_value),
    start: c.start_ns == null ? '' : shortSeconds(c.start_ns),
    end: c.end_ns == null ? '' : shortSeconds(c.end_ns),
    delay: text(c.delay_ns, 1e6),
    cycle: text(c.cycle_ns, 1e6),
    data: c.data ?? '',
    isNew: c.kind === 'insert' && !found,
    channel: String(c.channel),
    id: formatCanId(c.can_id, c.extended),
    extended: c.extended,
  }
}

// Messages

type Place = Pick<Change, 'channel' | 'can_id' | 'extended'>
export const sameMessage = (a: Place, b: Place) => a.channel === b.channel && a.can_id === b.can_id && a.extended === b.extended

/** Only frames of CAN can be written. */
export const changeable = (identifiers: Identifier[]) => identifiers.filter((i) => busOf(i.channel) === CAN)

/** Whether the recording has what this change needs. */
export const isPossible = (c: Change, identifiers: Identifier[]) => c.kind === 'insert' || identifiers.some((i) => sameMessage(i, c))

/** The changes for another recording. The same bus can be on another channel there. */
export function fit(changes: Change[], identifiers: Identifier[]): Change[] {
  return changes.map((c) => {
    if (isPossible(c, identifiers)) return c
    const others = identifiers.filter((i) => sameMessage({ ...i, channel: c.channel }, c))
    return others.length === 1 ? { ...c, channel: others[0]!.channel } : c
  })
}

// The list as a file

const KIND = 'meas-viewer changes'
export const listFileName = (recording: string) => `${recording.replace(/\.[^.]+$/, '')}_changes.json`
export const writeList = (changes: Change[]) => JSON.stringify({ kind: KIND, changes }, null, 1)

/** The changes in a file. Null: it is another file, or damaged. */
export function readList(content: string): Change[] | null {
  let file: { kind?: unknown; changes?: unknown }
  try { file = JSON.parse(content.replace(/^\uFEFF/, '')) } catch { return null }
  if (file?.kind !== KIND || !Array.isArray(file.changes)) return null
  const changes = file.changes.map(readChange)
  return changes.every((x) => x !== null) ? changes : null
}

function readChange(x: Record<string, unknown> | null): Change | null {
  if (!x || !EVERY.includes(x.kind as ChangeKind)) return null
  if (!Number.isInteger(x.channel) || !Number.isInteger(x.can_id)) return null
  const change = { kind: x.kind, channel: x.channel, can_id: x.can_id, extended: x.extended === true, message: typeof x.message === 'string' ? x.message : '' } as Change
  for (const name of ['start_ns', 'end_ns', 'value', 'end_value', 'delay_ns', 'cycle_ns'] as const) {
    if (typeof x[name] === 'number') change[name] = x[name]
  }
  for (const name of ['signal', 'data'] as const) if (typeof x[name] === 'string') change[name] = x[name]
  return change
}

/** A name that no other recording has: drive_changed, drive_changed_2, … */
export function newName(filename: string, others: string[] = []): string {
  const stem = (name: string) => name.replace(/\.[^.]+$/, '')
  const name = `${stem(filename).replace(/_changed(_\d+)?$/, '')}_changed`
  const taken = new Set(others.map(stem))
  if (!taken.has(name)) return name
  let n = 2
  while (taken.has(`${name}_${n}`)) n++
  return `${name}_${n}`
}
