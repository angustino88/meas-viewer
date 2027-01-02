import { create } from 'zustand'
import { api, ApiError } from '../../api/client'
import type { By, Compared, EventList, EventQuery, Group, HitList, Match, MatchedSignal, Measurement, Operator, SignalInfo, SignalLink, TimeRange, WantedSignal } from '../../api/types'
import { isCanLog, signalsOf } from '../workspace/compare'
import { drawn } from '../workspace/data'
import { useLayout } from '../workspace/shortcuts'
import { useWorkspace } from '../workspace/store'
import { csvText } from './busTable'
import { type Draft, namesOf, newCondition, showRange, toQuery, typedValue, useEvents } from './events'

/** The same search in many recordings, one after the other. It goes on when its window is closed. */

/** A signal by its name, because IDs are different in every recording. */
export interface Wanted { name: string; group: string; source: string; unit: string; texts: Record<string, string> | null }
export interface Question {
  signals: Wanted[] // each one once
  conditions: (Compared & { signal: number | null })[] // `signal` is a position in `signals`, as below. null: a pattern, which needs no name
  match: EventQuery['match']
  least_ns: number
  also: number[] // signals to show with each hit
  most: number // hits to list of each recording
}
/** What a signal did in one recording, in the unit of the wanted signal. */
export interface Measured {
  as: string | null // name and unit in this recording, if they are others
  problem?: string
  states: boolean
  min: number | null
  max: number | null
  mean: number | null
  at: (number | string | null)[] // in each hit
  lows: (number | null)[]
  highs: (number | null)[]
}
export interface Row {
  id: string
  filename: string
  start_time_ns: string | null
  canLog: boolean
  state: 'waiting' | 'reading' | 'asking' | 'done' | 'problem'
  problem?: string
  total: number
  total_ns: number
  longest_ns: number
  duration_ns: number | null
  hits: TimeRange[]
  named?: string[][] // with a pattern: the signals that made each hit true
  failing?: string[] // and those of the whole recording
  unchecked?: string // that some of them could not be checked
  values: (Measured | null)[] // by the position in `signals`
  query?: EventQuery // the same search with the signals of this recording
  matches?: (Match | null)[] // null: the user has left this signal out
}
export type View = 'setup' | 'questions' | 'results'

interface SearchState {
  open: boolean
  view: View
  question: Question | null // of the results
  rows: Row[]
  busy: boolean
  at: string | null // when the results are from
  name: string // under which they are saved
  selected: string | null // recording whose hits are listed
}
export const nothing: SearchState = { open: false, view: 'setup', question: null, rows: [], busy: false, at: null, name: '', selected: null }
export const useSearch = create<SearchState>()(() => nothing)

const PARALLEL = 4
const PAUSE = 600 // ms

/** Names the signals of the form, or says what is missing there. */
export function questionFrom(draft: Draft, groups: Group[], also: Wanted[], most: number): Question | string {
  const query = toQuery(draft)
  if (typeof query === 'string') return query
  const signals: Wanted[] = []
  const place = (w: Wanted) => {
    const at = signals.findIndex((x) => x.name === w.name && x.group === w.group && x.source === w.source)
    return at < 0 ? signals.push(w) - 1 : at
  }
  const conditions = query.conditions.map(({ signal_id: _, ...compared }, i) => ({ ...compared, signal: compared.pattern ? null : place(wantedOf(draft.conditions[i]!.signal!, groups)) }))
  return { signals, conditions, match: query.match, least_ns: query.min_duration_ns, also: [...new Set(also.map(place))], most }
}

export function wantedOf(signal: SignalInfo, groups: Group[]): Wanted {
  const group = signalsOf(groups).get(signal.id)?.group
  return { name: signal.name, group: group?.name ?? '', source: group?.source ?? '', unit: signal.unit, texts: signal.value_table ?? drawn.get(signal.id)?.value_table ?? null }
}

const isState = (operator: Operator) => operator === '=' || operator === '!='
const textOf = (q: Question, c: Question['conditions'][number]) => (c.signal !== null && isState(c.operator) ? q.signals[c.signal]!.texts?.[String(c.value)] : undefined)

/** The signals as the server wants them, with the texts that the conditions compare with. */
export const askedSignals = (q: Question): WantedSignal[] => q.signals.map(({ name, group, source, unit }, i) => ({
  name, group, source, unit,
  states: Object.fromEntries(q.conditions.flatMap((c) => (c.signal === i && textOf(q, c) !== undefined ? [[textOf(q, c)!, c.value]] : []))),
}))

export const showNumber = (value: number, digits = 6) => String(Number(value.toPrecision(digits)))
const SIGNS: Record<Operator, string> = { '>': '>', '>=': '≥', '<': '<', '<=': '≤', '=': '=', '!=': '≠', invalid: 'is invalid' }
export const describe = (q: Question) => q.conditions.map((c) => {
  const { name, unit } = c.signal === null ? { name: `any ${c.pattern}`, unit: '' } : q.signals[c.signal]!
  return [name, SIGNS[c.operator], c.operator !== 'invalid' && (c.text ?? textOf(q, c) ?? `${showNumber(c.value)} ${unit}`.trim())].filter(Boolean).join(' ')
}).join(q.match === 'all' ? ' and ' : ' or ') + (q.least_ns ? `, for at least ${q.least_ns / 1e9} s` : '')

const found = (m: Match | null | undefined): MatchedSignal | null => (m?.status === 'found' ? m.signal : null)

/** The conditions in the units and numbers of another recording, or why that is not possible. */
export function translate(q: Question, matches: (Match | null)[]): EventQuery | string {
  const conditions: EventQuery['conditions'] = []
  for (const { signal: at, ...c } of q.conditions) {
    if (at === null) {
      conditions.push(c)
      continue
    }
    const match = matches[at]
    const signal = found(match)
    if (!signal) return match?.status === 'none' ? match.reason : `No signal was chosen for ${q.signals[at]!.name}.`
    const text = textOf(q, { ...c, signal: at })
    const value = text === undefined ? (c.value - signal.offset) / signal.factor : signal.states[text]?.value
    if (value == null) return `${signal.name} has no value with the meaning “${text}”.`
    conditions.push({ signal_id: signal.id, operator: c.operator, value })
  }
  return { conditions, match: q.match, min_duration_ns: q.least_ns }
}

/** The answer of the server, in the units of the question. */
export function readHits(q: Question, matches: (Match | null)[], r: HitList): Partial<Row> {
  const values = q.signals.map((wanted, i): Measured | null => {
    const match = matches[i]
    const signal = found(match)
    const v = r.values.find((x) => x.id === signal?.id)
    const none = { as: null, states: false, min: null, max: null, mean: null, at: [], lows: [], highs: [] }
    if (!signal || !v) return { ...none, problem: match?.status === 'none' ? match.reason : `No signal was chosen for ${wanted.name}.` }
    const other = signal.name !== wanted.name || signal.unit !== wanted.unit
    const as = [other && `${wanted.name} is ${signal.name}${signal.unit && ` (${signal.unit})`}`, signal.note].filter(Boolean).join('. ') || null
    if (v.problem !== undefined) return { ...none, as, problem: v.problem }
    const number = (x: number | null) => (x === null ? null : x * signal.factor + signal.offset)
    const table = v.value_table
    const text = (x: number | null) => (x === null ? undefined : table?.[String(x)])
    const read = (x: number | null) => text(x) ?? number(x)
    // A speed can have a text too, for the number that means "not available".
    return { as, states: text(v.min) !== undefined && text(v.max) !== undefined, min: number(v.min), max: number(v.max), mean: number(v.mean), at: v.at.map(read), lows: v.lows.map(number), highs: v.highs.map(number) }
  })
  return { state: 'done', total: r.total, total_ns: r.total_ns, longest_ns: r.longest_ns, duration_ns: r.duration_ns, hits: r.events.map(({ start_ns, end_ns }) => ({ start_ns, end_ns })), ...namesIn(r), values }
}

export const hasPattern = (q: Question) => q.conditions.some((c) => c.pattern)

/** The signals of patterns, by their names, because the results are kept longer than the recording is open. */
function namesIn({ checked, events }: EventList): Pick<Row, 'named' | 'failing' | 'unchecked'> {
  if (!checked) return {}
  const lost = checked.filter((x) => x.problem).length
  return {
    named: events.map((e) => namesOf(e, checked)),
    failing: [...new Set(checked.filter((x) => x.times).map((x) => x.name))],
    unchecked: lost ? `${lost} of ${checked.length} signals could not be checked` : undefined,
  }
}

let run = 0 // an older search stops as soon as there is a newer one
let abort: AbortController | null = null

const change = (id: string, to: Partial<Row>) => useSearch.setState((s) => ({ rows: s.rows.map((r) => (r.id === id ? { ...r, ...to } : r)) }))

async function untilReady<T extends { status: string }>(ask: () => Promise<T | { status: 'pending' }>, signal: AbortSignal): Promise<T> {
  for (;;) {
    const answer = await ask()
    if (answer.status !== 'pending') return answer as T
    await new Promise((resolve) => setTimeout(resolve, PAUSE))
    signal.throwIfAborted()
  }
}

async function searchOne(row: Row, q: Question, signal: AbortSignal) {
  change(row.id, { state: 'reading' })
  const answer = await untilReady(() => api.match(row.id, askedSignals(q), signal), signal)
  // What the user has left out stays out.
  const matches = answer.signals.map((m, i) => (row.matches?.[i] === null ? null : m))
  // Nothing has to be asked for a recording in which a condition cannot be searched at all.
  const lost = q.conditions.some(({ signal: at }) => at !== null && (!matches[at] || matches[at]!.status === 'none')) ? translate(q, matches) : null
  if (typeof lost === 'string') return change(row.id, { matches, state: 'problem', problem: lost })
  if (matches.some((m) => m?.status === 'question')) return change(row.id, { matches, state: 'asking' })
  const query = translate(q, matches)
  if (typeof query === 'string') return change(row.id, { matches, state: 'problem', problem: query })
  const values = [...new Set(matches.flatMap((m) => found(m)?.id ?? []))]
  const result = await untilReady(() => api.hits(row.id, { ...query, values, most: q.most }, signal), signal)
  change(row.id, { matches, query, ...readHits(q, matches, result) })
}

/** Searches all recordings that wait. Questions are collected, so that the user is asked once for many. */
async function work() {
  const mine = ++run
  abort?.abort()
  const { signal } = (abort = new AbortController())
  const question = useSearch.getState().question!
  useSearch.setState({ busy: true })
  const next = () => useSearch.getState().rows.find((r) => r.state === 'waiting')
  await Promise.all(Array.from({ length: PARALLEL }, async () => {
    for (let row = next(); row && mine === run; row = next()) {
      await searchOne(row, question, signal).catch((error: unknown) => {
        if (mine !== run) return
        change(row!.id, { state: 'problem', problem: error instanceof ApiError ? error.message : 'An error occurred on this page.' })
      })
    }
  }))
  if (mine !== run) return
  const { rows, selected } = useSearch.getState()
  useSearch.setState({
    busy: false, at: new Date().toISOString(), view: rows.some((r) => r.state === 'asking') ? 'questions' : 'results',
    selected: selected ?? rows.find((r) => r.total)?.id ?? null,
  })
}

const emptyRow = ({ id, filename, start_time_ns, canLog }: Pick<Row, 'id' | 'filename' | 'start_time_ns' | 'canLog'>): Row =>
  ({ id, filename, start_time_ns, canLog, state: 'waiting', total: 0, total_ns: 0, longest_ns: 0, duration_ns: null, hits: [], values: [] })

export function startSearch(question: Question, recordings: Measurement[]) {
  useSearch.setState({ question, rows: recordings.map((m) => emptyRow({ ...m, canLog: isCanLog(m) })), view: 'results', selected: null, at: null })
  return work()
}

/** What is already found stays. */
export function stopSearch() {
  run++
  abort?.abort()
  useSearch.setState((s) => ({ busy: false, at: new Date().toISOString(), rows: s.rows.map((r) => (r.state === 'waiting' || r.state === 'reading' ? { ...r, state: 'problem', problem: 'Not searched, because you stopped.' } : r)) }))
}

/** One question for all recordings in which it is the same. */
export interface Ask { key: string; signal: number; suggestions: MatchedSignal[]; likely: boolean; rows: Row[] }
export function asksOf(rows: Row[]): Ask[] {
  const asks = new Map<string, Ask>()
  for (const row of rows) {
    if (row.state !== 'asking') continue
    row.matches!.forEach((m, signal) => {
      if (m?.status !== 'question') return
      const key = JSON.stringify([signal, m.suggestions.map((x) => [x.name, x.group, x.source, x.unit, x.value_table])])
      const known = asks.get(key)
      if (known) known.rows.push(row)
      else asks.set(key, { key, signal, suggestions: m.suggestions, likely: !!m.likely, rows: [row] })
    })
  }
  return [...asks.values()].sort((a, b) => a.signal - b.signal)
}

/** null: these recordings do without the signal. */
export type Answer = { name: string; group: string; source: string; states: Record<string, string>; by?: By | null } | null

export const linkFor = (wanted: Wanted, a: NonNullable<Answer>): Omit<SignalLink, 'id'> =>
  ({ name: wanted.name, group: wanted.group, source: wanted.source, other_name: a.name, other_group: a.group, other_source: a.source, states: a.states })

/** Remembers the names that the user has chosen, and goes on with the recordings that waited for them. */
export async function answerAll(answers: { ask: Ask; answer: Answer }[]) {
  const { question } = useSearch.getState()
  for (const { ask, answer } of answers) if (answer) {
    const wanted = question!.signals[ask.signal]!
    await api.saveSignalLink({ ...linkFor(wanted, answer), measurement_id: ask.rows[0]!.id, unit: wanted.unit, by: answer.by ?? null })
  }
  const left = new Map<string, Set<number>>()
  for (const { ask, answer } of answers) if (!answer) for (const r of ask.rows) left.set(r.id, (left.get(r.id) ?? new Set()).add(ask.signal))
  useSearch.setState((s) => ({
    view: 'results',
    rows: s.rows.map((r) => (r.state === 'asking' ? { ...r, state: 'waiting', matches: r.matches!.map((m, i) => (left.get(r.id)?.has(i) ? null : m)) } : r)),
  }))
  return work()
}

/** A hit to show as soon as its recording is open. */
interface Target { id: string; hit: TimeRange; row: Row; question: Question }
let target: Target | null = null

export function openHit(row: Row, index: number) {
  target = { id: row.id, hit: row.hits[index]!, row, question: useSearch.getState().question! }
  useSearch.setState({ open: false })
  const groups = opened?.id === row.id ? opened.groups() : undefined
  if (groups) arrive(row.id, groups)
  else location.hash = `#/m/${row.id}`
}

let opened: { id: string; groups: () => Group[] } | null = null
/** The page says which recording it shows, once everything of it was restored. */
export function setOpened(id: string | null, groups: () => Group[] = () => []) {
  opened = id === null ? null : { id, groups }
  if (id !== null) arrive(id, groups())
}

/** Shows a hit: its signals in the graph, P1 and P2 on it, and the same search in Events. */
export function arrive(id: string, groups: Group[]) {
  const t = target
  if (t?.id !== id) { target = null; return }
  setTimeout(() => { if (target === t) target = null }) // React starts effects twice in development
  const signals = signalsOf(groups)
  const { setDuration, addMany } = useWorkspace.getState()
  if (t.row.duration_ns) setDuration(t.row.duration_ns)
  for (const m of t.row.matches ?? []) {
    const there = signals.get(found(m)?.id ?? '')
    if (there) addMany([there])
  }
  const { query } = t.row
  if (query) {
    const conditions = query.conditions.map((c) => ({ ...newCondition(signals.get(c.signal_id ?? '')?.signal ?? null), pattern: c.pattern ?? null, operator: c.operator, value: typedValue({ ...c, value: Number(c.value.toPrecision(12)) }) }))
    if (conditions.every((c) => c.signal || c.pattern)) {
      const draft: Draft = { conditions, match: query.match, least: query.min_duration_ns ? String(query.min_duration_ns / 1e9) : '' }
      const same = toQuery(draft)
      if (typeof same !== 'string') useEvents.setState({ draft, query: same, result: null, current: null })
    }
  }
  useLayout.setState({ bottom: 'events' })
  showRange(t.hit)
}

const VERSION = 1
/** What is saved: the question, and the results without what is only needed to go on. */
export function toSaved({ question, rows, at }: Pick<SearchState, 'question' | 'rows' | 'at'>) {
  return { version: VERSION, question, at, rows: rows.map((r) => (r.state === 'done' || r.state === 'problem' ? r : { ...emptyRow(r), state: 'problem', problem: 'Not searched.' })) }
}

/** null: from a newer version, or damaged */
export function parseSaved(content: unknown): Pick<SearchState, 'question' | 'rows' | 'at'> | null {
  const c = content as ReturnType<typeof toSaved> | null
  if (c?.version !== VERSION || !c.question || !Array.isArray(c.question.signals) || !Array.isArray(c.question.conditions) || !Array.isArray(c.question.also) || !Array.isArray(c.rows)) return null
  return { question: c.question, rows: c.rows as Row[], at: c.at }
}

const seconds = (ns: number) => (ns / 1e9).toFixed(6)
/** Without the last digits, which only come from the conversion. */
const plain = (x: number | string | null | undefined) => (typeof x === 'number' ? Number(x.toPrecision(10)) : x ?? null)
const titleOf = ({ name, unit }: Wanted) => (unit ? `${name} (${unit})` : name)
const recorded = (r: Row) => r.start_time_ns && new Date(Number(BigInt(r.start_time_ns) / 1_000_000n)).toISOString().slice(0, 19).replace('T', ' ')
/** Everything that a reader has to know about the values of a recording. */
export const notesOf = (r: Row) => [r.problem, r.unchecked, ...r.values.flatMap((v) => (v ? [v.problem, v.as] : []))].filter(Boolean).map((x) => String(x).replace(/\.$/, '')).join('. ')

/** A row for each recording. Also those that could not be searched. */
export function recordingsCsv(q: Question, rows: Row[]): string {
  const numbers = q.signals.map((_, i) => i).filter((i) => !rows.some((r) => r.values[i]?.states))
  const named = hasPattern(q)
  return csvText([
    ['Recording', 'Recorded', 'Length (s)', 'Hits', 'In total (s)', 'Longest (s)', ...(named ? ['Signals'] : []), ...numbers.flatMap((i) => ['min', 'mean', 'max'].map((x) => `${titleOf(q.signals[i]!)} ${x}`)), 'Note'],
    ...rows.map((r) => {
      const done = r.state === 'done'
      return [r.filename, recorded(r), r.duration_ns === null ? null : seconds(r.duration_ns), done ? r.total : null, done ? seconds(r.total_ns) : null, done ? seconds(r.longest_ns) : null, ...(named ? [r.failing?.join(', ') ?? null] : []),
        ...numbers.flatMap((i) => { const v = r.values[i]; return [v?.min, v?.mean, v?.max].map(plain) }), notesOf(r)]
    }),
  ])
}

/** A row for each listed hit. */
export function hitsCsv(q: Question, rows: Row[]): string {
  const named = hasPattern(q)
  return csvText([
    ['Recording', 'Hit', 'Start (s)', 'End (s)', 'Duration (s)', ...(named ? ['Signals'] : []), ...q.signals.flatMap((w) => [`${titleOf(w)} at the start`, `${titleOf(w)} min`, `${titleOf(w)} max`])],
    ...rows.flatMap((r) => r.hits.map((h, k) => [r.filename, k + 1, seconds(h.start_ns), seconds(h.end_ns), seconds(h.end_ns - h.start_ns), ...(named ? [r.named?.[k]?.join(', ') ?? null] : []),
      ...q.signals.flatMap((_, i) => { const v = r.values[i]; return [v?.at[k], v?.states ? null : v?.lows[k], v?.states ? null : v?.highs[k]].map(plain) })])),
  ])
}
