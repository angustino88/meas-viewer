import { create } from 'zustand'
import type { DiagnosticRow, Diagnostics, Dtc, DtcEntry, NamesFile, NamesLayer, NamesSource } from '../../api/types'
import { busOf, CAN, channelCell, channelName, DOIP, doipFrames, ecuNumber, ecuNumberText, idText, isLogical } from '../../shared/buses'
import { formatCount } from '../../shared/format'
import { keyOf } from '../trace/messages'
import type { Cell } from './busTable'
import { listTable } from './listTable'

export const RESULTS = { negative: 'Negative', none: 'No answer', problem: 'Damaged' }
export const ABOUT_RESULTS: Record<DiagnosticResult, string> = {
  negative: 'The ECU has refused the request', none: 'No final response was recorded', problem: 'Lost frames, wrong lengths, and responses without a request',
}
export type DiagnosticResult = keyof typeof RESULTS
export const VIEWS = { messages: 'Messages', dtcs: 'DTCs' }
export type DiagnosticView = keyof typeof VIEWS
export const DTCS = { fault: 'With a fault', failed: 'Failed at the end', confirmed: 'Confirmed at the end', changed: 'Status changed', cleared: 'Cleared', back: 'Back after clearing' }
export type DtcFilter = keyof typeof DTCS
export interface DiagnosticsState {
  view: DiagnosticView
  search: string
  service: number | null
  ecu: string | null // the key of its identifier, as in the trace
  result: DiagnosticResult | null
  dtcs: DtcFilter | null
  present: boolean // also "tester present", which is sent all the time
  links: string // identifiers of the user, as in the address of the API. Empty: found automatically
}
const initial: DiagnosticsState = { view: 'messages', search: '', service: null, ecu: null, result: null, dtcs: null, present: false, links: '' }
export const useDiagnostics = create<DiagnosticsState>()(() => initial)
export const resetDiagnostics = () => useDiagnostics.setState(initial)

const TESTER_PRESENT = 0x3e
const KEY = String.raw`\d{1,3}-[0-9A-F]{1,8}x?`
export const LINKS = new RegExp(`^(${KEY})?\\.(${KEY})?(,(${KEY})?\\.(${KEY})?)*$`)

type Id = Diagnostics['ids'][number]
const keyFor = (id: Id) => keyOf({ ...id, error: false })!
/** The one that is asked. A request of DoIP says it. */
const targetOf = (id: Id): Id => (busOf(id.channel) === DOIP && id.can_id & 0xffff ? { ...id, can_id: (id.can_id & 0xffff) * 0x10000 } : id)
export const sidText = (sid: number) => `0x${sid.toString(16).toUpperCase().padStart(2, '0')}`

/** A row with what the list shows of it. */
export interface Exchange extends DiagnosticRow {
  row: number // in the whole list
  channel: number
  ecu: Id // that answers, or should have
  sides: [request: string, response: string] // from whom each message is
  ids: string // "0x7E0 → 0x7E8"
  messages: string[] // for the trace
}

export function exchangesOf({ ids, links, rows }: Diagnostics): Exchange[] {
  const partners = new Map<number, number[]>()
  for (const [request, response] of links) if (request !== null && response !== null) partners.set(request, [...(partners.get(request) ?? []), response])
  return rows.map((r, row) => {
    // Without an answer: the one ECU that is asked with this identifier, but not if there are several.
    const all = partners.get(r.request_id ?? -1) ?? []
    const answering = r.response_id ?? (all.length === 1 ? all[0]! : null)
    const asked = r.request_id === null ? null : ids[r.request_id]!
    const packed = busOf((asked ?? ids[answering!]!).channel) === DOIP
    const ecu = packed && r.response_id === null ? targetOf(asked!) : ids[answering ?? r.request_id!]!
    const sides: Exchange['sides'] = [asked ? idText(asked) : '–', r.response_id === null ? '–' : idText(ids[r.response_id]!)]
    return {
      ...r, row, ecu, channel: ecu.channel, sides, ids: packed ? addressesOf(asked, ecu) : sides.join(' → '),
      messages: packed ? [keyFor(doipFrames(ecu.channel))] : [...new Set([r.request_id, answering].filter((i) => i !== null).map((i) => keyFor(ids[i]!)))],
    }
  })
}

/** "0x0E80 → 0x1001". One that answers to a request to several ECUs comes after their address. */
function addressesOf(asked: Id | null, ecu: Id): string {
  if (!asked) return `– → ${idText(ecu)}`
  const [tester, target] = idText(asked).split(' to ')
  return `${tester} → ${target}${target === idText(ecu) ? '' : `, ${idText(ecu)}`}`
}

const isResult = (r: Exchange, result: DiagnosticResult) =>
  (result === 'problem' ? !!r.problem || r.state === 'alone' : result === 'none' ? r.state === 'none' || r.state === 'pending' || r.state === 'refused' : r.state === 'negative')

/** Several words, each of which has to be there. */
export function chosenExchanges(all: Exchange[], { search, service, ecu, result, present }: Omit<DiagnosticsState, 'links' | 'view' | 'dtcs'>): Exchange[] {
  const words = search.toLowerCase().split(/\s+/).filter(Boolean)
  return all.filter((r) => {
    if (r.sid === TESTER_PRESENT && !present && service !== TESTER_PRESENT) return false
    if ((service !== null && r.sid !== service) || (ecu && keyFor(r.ecu) !== ecu) || (result && !isResult(r, result))) return false
    const text = words.length ? `${r.ids} ${sidText(r.sid)} ${r.service} ${r.asked} ${r.answered} ${r.numbers} ${r.problem ?? ''}`.toLowerCase() : ''
    return words.every((w) => text.includes(w))
  })
}

/** How many rows each result has, with all other filters. */
export function resultCounts(all: Exchange[], state: Omit<DiagnosticsState, 'links' | 'view' | 'dtcs'>): Record<DiagnosticResult | 'all', number> {
  const rows = chosenExchanges(all, { ...state, result: null })
  const count = (result: DiagnosticResult) => rows.filter((r) => isResult(r, result)).length
  return { all: rows.length, negative: count('negative'), none: count('none'), problem: count('problem') }
}

/** What can be chosen in the lists above the table. */
export function choicesOf(all: Exchange[]): { services: { sid: number; name: string }[]; ecus: { key: string; name: string }[] } {
  const services = new Map(all.map((r) => [r.sid, r.service]))
  const ecus = new Map(all.map((r) => [keyFor(r.ecu), r.ecu]))
  const several = new Set(all.map((r) => r.channel)).size > 1
  return {
    services: [...services].sort(([a], [b]) => a - b).map(([sid, name]) => ({ sid, name: `${sidText(sid)} ${name}` })),
    ecus: [...ecus].sort(([, a], [, b]) => a.channel - b.channel || a.can_id - b.can_id).map(([key, id]) => ({ key, name: `${several ? `${channelName(id.channel)}, ` : ''}${idText(id)}` })),
  }
}

export function resultText({ state, answered, sid, pending, refused }: Pick<DiagnosticRow, 'state' | 'answered' | 'sid' | 'pending' | 'refused'>): string {
  if (state === 'silent') return 'No answer wanted'
  if (state === 'none') return 'No answer'
  if (state === 'refused') return `Not delivered: ${refused}`
  if (state === 'pending') return `Only “pending”${pending > 1 ? `, ${pending} times` : ''}`
  return answered || (state === 'negative' ? `Negative response to ${sidText(sid)}` : 'OK')
}

// Columns of the list

export const MESSAGE_LIST = listTable('messages', {
  trace: { title: 'Trace', name: 'Show in the trace', width: '30px', hint: 'Only the frames of this ECU and the tester in the trace, at this time. On Ethernet: all frames of DoIP', always: true },
  start: { title: 'Start (s)', width: '64px', right: true, about: 'Time since the start of the recording', always: true },
  channel: { title: 'Ch', name: 'Channel', width: '16px', right: true },
  ids: { title: 'Request → response', width: '172px', hint: 'CAN identifiers of the request and of the ECU that answers. On Ethernet, the addresses of the tester and the ECU' },
  service: { title: 'Service', width: 'minmax(110px, 1.1fr)' },
  request: { title: 'Request', width: 'minmax(100px, 1.3fr)', about: 'What was asked for, in words' },
  'request-data': { title: 'Request data', width: 'minmax(116px, 0.7fr)', hint: 'The bytes of the request, without those of the transport protocol. At most the first 64' },
  'request-length': { title: 'Req. len', name: 'Request length', width: '56px', right: true, hint: 'Number of bytes of the request', hidden: true },
  response: { title: 'Response', width: 'minmax(120px, 2fr)', about: 'The answer, in words' },
  'response-data': { title: 'Response data', width: 'minmax(150px, 1.4fr)', hint: 'The bytes of the response, without those of the transport protocol. At most the first 64' },
  'response-length': { title: 'Resp. len', name: 'Response length', width: '62px', right: true, hint: 'Number of bytes of the response', hidden: true },
  after: { title: 'After', width: '72px', right: true, hint: 'From the end of the request to the beginning of the final response. +1: the ECU has asked for more time once (NRC 0x78)' },
})
export type ExchangeColumn = keyof typeof MESSAGE_LIST.columns

export const DTC_LIST = listTable('dtcs', {
  ecu: { title: 'ECU', width: '126px', hint: 'CAN identifier of the ECU that has the DTC. On Ethernet its address' },
  dtc: { title: 'DTC', width: 'minmax(100px, 2fr)', always: true },
  first: { title: 'First status', width: 'minmax(110px, 1.5fr)', hint: 'When the DTC was read for the first time' },
  last: { title: 'Last status', width: 'minmax(110px, 1.5fr)', hint: 'What the recording says at its end' },
  changes: { title: 'Changes', width: '56px', right: true, hint: 'How often the status was another one than before' },
  cleared: { title: 'Cleared (s)', width: '76px', right: true, hint: 'The last time that the ECU has cleared the DTC' },
  back: { title: 'Back (s)', width: '64px', right: true, hint: 'When it had a fault again after that' },
})
export type DtcColumn = keyof typeof DTC_LIST.columns

/** "22 F1 90", with … when the message has more bytes than these. */
export function bytesText(data: string | null, length: number | null): string {
  if (data === null) return ''
  const text = data.replace(/..(?=.)/g, '$& ')
  return length! > data.length / 2 ? `${text} …` : text
}

/** As a table for another program. Times are plain numbers there. */
export const diagnosticsTable = (rows: Exchange[], ids: Id[]): Cell[][] => {
  const name = (i: number | null) => (i === null ? null : idText(ids[i]!))
  return [
    ['Start (s)', 'Channel', 'Request ID', 'Response ID', 'Service', 'Name', 'Request', 'Result', 'Response', 'Response time (ms)', 'Pending', 'Problem', 'Request data', 'Request length', 'Response data', 'Response length'],
    ...rows.map((r) => [
      (r.start_ns / 1e9).toFixed(6), channelCell(r.channel), name(r.request_id), name(r.response_id), sidText(r.sid), r.service, r.asked,
      r.state === 'alone' ? 'without a request' : r.state === 'none' ? 'no answer' : r.state === 'silent' ? 'no answer wanted' : r.state === 'refused' ? `not delivered: ${r.refused}` : r.state,
      r.answered, r.after_ns === null ? null : r.after_ns / 1e6, r.pending, r.problem,
      bytesText(r.asked_data, r.asked_length), r.asked_length, bytesText(r.answered_data, r.answered_length), r.answered_length,
    ]),
  ]
}

// Trouble codes

/** A DTC with what the list shows of it. */
export interface DtcRow extends Dtc { index: number; id: Id; ecuText: string; last: DtcEntry }

export function dtcRows({ ids, dtcs }: Diagnostics): DtcRow[] {
  const several = new Set(dtcs.map((d) => ids[d.ecu]!.channel)).size > 1
  return dtcs.map((d, index) => {
    const id = ids[d.ecu]!
    const memory = d.memory === null ? '' : d.memory === 'mirror' ? ', mirror memory' : `, memory ${d.memory}`
    // A cleared group says nothing certain about it.
    const last = d.history.filter((e) => e.kind !== 'group').at(-1)!
    return { ...d, index, id, last, ecuText: `${several ? `${channelName(id.channel)}, ` : ''}${idText(id)}${memory}` }
  })
}

const FAILED = 0x01, PENDING = 0x04, CONFIRMED = 0x08
const isDtc = (d: DtcRow, filter: DtcFilter): boolean => {
  if (filter === 'fault') return d.fault
  if (filter === 'changed') return d.changes > 0
  if (filter === 'cleared') return d.clears > 0
  if (filter === 'back') return d.back_ns !== null
  return d.last.kind === 'read' && !!(d.last.status! & (filter === 'failed' ? FAILED : CONFIRMED))
}

export function chosenDtcs(all: DtcRow[], { search, ecu, dtcs }: Pick<DiagnosticsState, 'search' | 'ecu' | 'dtcs'>): DtcRow[] {
  const words = search.toLowerCase().split(/\s+/).filter(Boolean)
  return all.filter((d) => (!ecu || keyFor(d.id) === ecu) && (!dtcs || isDtc(d, dtcs)) && words.every((w) => `${d.text} ${d.name} ${hexText(d.number, 6)} ${d.ecuText}`.toLowerCase().includes(w)))
}

/** With the search and the ECU, as the numbers of the results */
export function dtcCounts(all: DtcRow[], state: Pick<DiagnosticsState, 'search' | 'ecu'>): Record<DtcFilter | 'all', number> {
  const rows = chosenDtcs(all, { ...state, dtcs: null })
  const counts = Object.fromEntries((Object.keys(DTCS) as DtcFilter[]).map((key) => [key, rows.filter((d) => isDtc(d, key)).length])) as Record<DtcFilter, number>
  return { ...counts, all: rows.length }
}

const hexText = (n: number, digits: number) => `0x${n.toString(16).toUpperCase().padStart(digits, '0')}`
export const bitsOf = (status: number, names: string[]): string[] => names.filter((_, i) => status & (1 << i))
export const statusText = (status: number, names: string[]) => `${hexText(status, 2)} ${bitsOf(status, names).join(', ') || 'no bit set'}`

/** For a narrow column: the bits that matter most, if there are any. One that is confirmed is pending too. */
export function shortStatus(status: number, names: string[]): string {
  const bits = status & (status & CONFIRMED ? FAILED | CONFIRMED : FAILED | PENDING)
  return bits ? `${hexText(status, 2)} ${bitsOf(bits, names).join(', ')}` : statusText(status, names)
}

/** What is known about it at the end. */
export function lastText({ last, unasked }: DtcRow, names: string[], short = false): string {
  const text = last.kind === 'cleared' ? 'cleared' : last.kind === 'missing' ? 'not reported any more' : (short ? shortStatus : statusText)(last.status!, names)
  return unasked ? `${text}, later not asked for` : text
}

/** One line of the history. `before`: the last status that was read, if nothing else has come since. */
export function entryText({ kind, status, group }: DtcEntry, before: number | null, names: string[]): string {
  if (kind === 'cleared') return 'Cleared (service 0x14)'
  if (kind === 'group') return `${group ? `The group “${group}” was cleared` : 'DTCs were cleared, but the request was not recorded'}. It is not known whether this DTC was one of them.`
  if (kind === 'missing') return status === 0xff ? 'Not reported any more, although all DTCs were asked for' : `Not reported any more, when asked for: ${bitsOf(status!, names).join(', ')}`
  if (before === null || before === status) return statusText(status!, names)
  const now = bitsOf(status! & ~before, names), gone = bitsOf(before & ~status!, names)
  return `${hexText(status!, 2)} ${[now.length && `now set: ${now.join(', ')}`, gone.length && `not set any more: ${gone.join(', ')}`].filter(Boolean).join('; ')}`
}

/** The history with the text of each line. */
export function historyOf({ history, left_out }: Dtc, names: string[]): (DtcEntry & { text: string })[] {
  let before: number | null = null
  return history.map((e, i) => {
    if (i === 1 && left_out) before = null // the one before it is not here
    const text = entryText(e, before, names)
    if (e.kind !== 'group') before = e.kind === 'read' ? e.status : null
    return { ...e, text }
  })
}

const seconds = (ns: number | null) => (ns === null ? null : (ns / 1e9).toFixed(6))
export const dtcsTable = (rows: DtcRow[], names: string[]): Cell[][] => [
  ['Channel', 'ECU', 'Memory', 'DTC', 'Number', 'Name', 'First read (s)', 'First status', 'First status bits', 'Last change (s)', 'Last status', 'Last status bits', 'Changes', 'Cleared (times)', 'Last cleared (s)', 'Back after clearing (s)'],
  ...rows.map((d) => [
    channelCell(d.id.channel), idText(d.id), d.memory, d.text, hexText(d.number, 6), d.name, seconds(d.history[0]!.at_ns), hexText(d.first_status, 2), bitsOf(d.first_status, names).join(' '),
    seconds(d.last.at_ns), d.last.kind === 'read' ? hexText(d.last.status!, 2) : d.last.kind === 'cleared' ? 'cleared' : 'not reported any more', d.last.kind === 'read' ? bitsOf(d.last.status!, names).join(' ') : null,
    d.changes, d.clears, seconds(d.cleared_ns), seconds(d.back_ns),
  ]),
]

// Files with names

/** What a file with names is about, for the list of files. */
export function namesText({ dids, dtcs, ecus, layers }: Pick<NamesFile, 'dids' | 'dtcs' | 'ecus' | 'layers'>): string {
  const count = (n: number, one: string) => (n ? `${formatCount(n)} ${n === 1 ? one : `${one}s`}` : '')
  const variants = layers.filter((x) => x.base).length
  const what = [count(dids, 'DID'), count(dtcs, 'DTC'), count(layers.length - variants, 'ECU'), count(variants, 'variant')].filter(Boolean).join(', ')
  if (!ecus.length || layers.length) return what
  const some = ecus.slice(0, 3).map(ecuNumberText).join(', ')
  return `${what}, with some only for ${some}${ecus.length > 3 ? ` and ${formatCount(ecus.length - 3)} more` : ''}`
}

/** An ECU of the recording: `id` is the number of its responses, by which a choice is kept. */
export interface Ecu { id: number; ids: number[]; name: string }

export function ecusOf({ ids, links }: Diagnostics): Ecu[] {
  const found = new Map<number, Set<number>>()
  for (const [request, response] of links) {
    // Without a response, it is not known whether there is an ECU at all.
    if (response === null) continue
    const [id, asked] = [response, request ?? response].map((i) => ecuNumber(ids[i]!.channel, ids[i]!.can_id)) as [number, number]
    found.set(id, (found.get(id) ?? new Set([id])).add(asked))
  }
  return [...found].sort(([a], [b]) => a - b).map(([id, all]) => ({ id, ids: [...all], name: ecuNumberText(id) }))
}

/** The ECU in the file with these identifiers, but not if there are several. The same rule is in uds_catalog.py. */
export function layerOf(layers: NamesLayer[], ecu: Ecu): NamesLayer | null {
  for (const variants of [false, true]) {
    const fitting = layers.filter((x) => !!x.base === variants && x.ids.some((id) => ecu.ids.includes(id)))
    if (fitting.length) return fitting.length === 1 ? fitting[0]! : null
  }
  return null
}

/** What the user has to know about the choice for an ECU. */
export function layerNotice(layers: NamesLayer[], ecu: Ecu, choice: string | undefined): string {
  if (choice !== undefined) return ''
  const found = layerOf(layers, ecu)
  if (found) {
    const variants = layers.filter((x) => x.base === found.name).length
    return variants ? `The file has ${variants === 1 ? 'a variant' : `${variants} variants`} of this ECU. Choose the one in your vehicle.` : ''
  }
  if (layers.some((x) => x.ids.some((id) => ecu.ids.includes(id)))) return 'Several ECUs in the file have these identifiers. Choose one.'
  const kind = isLogical(ecu.id)
  return layers.some((x) => !x.ids.some((id) => isLogical(id) === kind)) ? 'The file does not say all identifiers. If this ECU is in it, choose it.' : ''
}

export const sourcesText = (sources: NamesSource[]) =>
  sources.map(({ file, layer }) => (layer ? `${file} (${layer})` : file)).join(', ')

// The dialog in which the user enters the identifiers

export interface Pair { channel: string; request: string; response: string }

/** Only those of CAN: a message of DoIP says itself from whom it is. */
export const pairsOf = ({ ids, links }: Diagnostics): Pair[] => links.filter((pair) => busOf(ids[pair[0] ?? pair[1]!]!.channel) === CAN).map((pair) => {
  const [request, response] = pair.map((i) => (i === null ? '' : idText(ids[i]!)))
  return { channel: String(ids[pair[0] ?? pair[1]!]!.channel), request: request!, response: response! }
})

/** "7E0", "0x7E0" or "18DA10F1". One with more than three digits is extended, as in the trace. */
function readId(text: string, channel: string): string | null {
  const found = /^(?:0x)?([0-9a-f]{1,8})(x?)$/i.exec(text.trim())
  if (!found) return null
  const digits = found[1]!
  const extended = digits.length > 3 || !!found[2]
  const id = parseInt(digits, 16)
  if (id > (extended ? 0x1fffffff : 0x7ff)) return null
  return `${channel}-${id.toString(16).toUpperCase()}${extended ? 'x' : ''}`
}

/** The text for the API, or what is wrong. */
export function linksOf(pairs: Pair[]): { links: string } | { error: string } {
  const used = pairs.filter((p) => p.request.trim() || p.response.trim())
  if (!used.length) return { error: 'Enter at least one identifier.' }
  const parts: string[] = []
  for (const p of used) {
    const sides = [p.request, p.response].map((x) => (x.trim() ? readId(x, p.channel) : ''))
    const wrong = [p.request, p.response].find((_, i) => sides[i] === null)
    if (wrong !== undefined) return { error: `“${wrong.trim()}” is not an identifier. Enter hexadecimal digits, such as 7E0 or 18DA10F1.` }
    if (sides[0] === sides[1]) return { error: `Requests and responses cannot both have ${p.request.trim()}.` }
    parts.push(sides.join('.'))
  }
  return { links: [...new Set(parts)].join(',') }
}
