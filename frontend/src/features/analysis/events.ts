import { create } from 'zustand'
import type { CheckedSignal, EventList, EventQuery, Group, Operator, SignalInfo, TimeRange } from '../../api/types'
import { parseSeconds } from '../../shared/format'
import { signalsOf } from '../workspace/compare'
import { type Range, useWorkspace } from '../workspace/store'

export interface Condition {
  key: number
  signal: SignalInfo | null
  pattern: string | null // instead of one signal: any signal with such a name
  operator: Operator
  value: string // as typed
}
/** The search as it stands in the form. */
export interface Draft { conditions: Condition[]; match: EventQuery['match']; least: string }

export const OPERATORS: Record<Operator, string> = { '>': '>', '>=': '≥', '<': '<', '<=': '≤', '=': '=', '!=': '≠', invalid: 'is invalid' }

let nextKey = 1
export const newCondition = (signal: SignalInfo | null = null): Condition => ({ key: nextKey++, signal, pattern: null, operator: '>', value: '' })

interface EventState {
  draft: Draft
  query: EventQuery | null // the last search
  result: EventList | null
  current: number | null // the event that P1 and P2 stand on
}
const initial = (): EventState => ({ draft: { conditions: [newCondition()], match: 'all', least: '' }, query: null, result: null, current: null })

export const useEvents = create<EventState>()(initial)
export const resetEvents = () => useEvents.setState(initial())

export const changeDraft = (change: Partial<Draft>) => useEvents.setState((s) => ({ draft: { ...s.draft, ...change } }))
export const changeCondition = (key: number, change: Partial<Condition>) =>
  useEvents.setState((s) => ({ draft: { ...s.draft, conditions: s.draft.conditions.map((c) => (c.key === key ? { ...c, ...change } : c)) } }))

/** Searches at once for every time at which a signal that says 1 or 0 is 1. */
export function searchFor(signal: SignalInfo) {
  findValues(signal, [['=', 1]])
}

/** Searches at once for every time at which a signal has such values. */
export function findValues(signal: SignalInfo, wanted: [Operator, number][], match: Draft['match'] = 'all') {
  const draft: Draft = { conditions: wanted.map(([operator, value]) => ({ ...newCondition(signal), operator, value: String(value) })), match, least: '' }
  useEvents.setState({ draft, query: toQuery(draft) as EventQuery, result: null, current: null })
}

/** Signals disappear when their DBC file is detached. */
export function forgetMissing(groups: Group[]) {
  const ids = signalsOf(groups)
  const { draft, query } = useEvents.getState()
  const gone = (id?: string) => id !== undefined && !ids.has(id)
  if (draft.conditions.some((c) => gone(c.signal?.id))) changeDraft({ conditions: draft.conditions.map((c) => (gone(c.signal?.id) ? { ...c, signal: null } : c)) })
  if (query?.conditions.some((c) => gone(c.signal_id))) useEvents.setState({ query: null, result: null, current: null })
}

export const takesText = (operator: Operator) => operator === '=' || operator === '!='

/** What was typed for a pattern. Its signals can have different numbers for one state, so a text stays a text. */
function compare(operator: Operator, typed: string): Pick<EventQuery['conditions'][number], 'operator' | 'value' | 'text'> | null {
  if (operator === 'invalid') return { operator, value: 0 }
  const value = typed.trim()
  if (!value) return null
  const number = Number(value.replace(',', '.'))
  if (Number.isFinite(number)) return { operator, value: number }
  return takesText(operator) ? { operator, value: 0, text: value } : null
}

/** What stands in the form for a condition of a search. */
export const typedValue = ({ operator, value, text }: Pick<EventQuery['conditions'][number], 'operator' | 'value' | 'text'>) => (operator === 'invalid' ? '' : text ?? String(value))

/** Searches for one of the signals that a pattern has found, instead of all of them. */
export function searchOnly(checked: CheckedSignal, signal: SignalInfo) {
  const { draft } = useEvents.getState()
  const conditions = draft.conditions.map((c, i) => (i === checked.condition ? { ...c, signal, pattern: null, value: c.operator === 'invalid' ? '' : String(checked.value) } : c))
  const next = { ...draft, conditions }
  const query = toQuery(next)
  if (typeof query !== 'string') useEvents.setState({ draft: next, query, result: null, current: null })
}

/** The search for the server, or what is still missing in the form. */
export function toQuery({ conditions, match, least }: Draft): EventQuery | string {
  const min_duration_ns = least.trim() ? parseSeconds(least) : 0
  const list: EventQuery['conditions'] = []
  for (const { signal, pattern, operator, value } of conditions) {
    if (pattern) {
      const compared = compare(operator, value)
      if (!compared) return `Enter a ${takesText(operator) ? 'state or a number' : 'number'} to compare ${pattern} with.`
      list.push({ pattern, ...compared })
      continue
    }
    if (!signal) return 'Choose a signal for every condition.'
    const number = operator === 'invalid' ? 0 : value.trim() ? Number(value.replace(',', '.')) : NaN
    if (!Number.isFinite(number)) return `Enter a number to compare ${signal.name} with.`
    list.push({ signal_id: signal.id, operator, value: number })
  }
  if (min_duration_ns === null) return 'Enter the shortest duration in seconds, for example 0.5'
  return { conditions: list, match, min_duration_ns }
}

/** The signals that made an event true. The last one can say how many more there are. */
export function namesOf({ signals = [], more = 0 }: EventList['events'][number], checked: CheckedSignal[]): string[] {
  const names = [...new Set(signals.map((i) => checked[i]!.name))]
  return more ? [...names, `${more} more`] : names
}

const ROOM = 1e9 // ns shown around an event without a length

/** The view for an event. It keeps its length as long as the event can be seen in it. */
export function viewFor({ start, end }: Range, view: Range): Range {
  const length = end - start
  const wanted = Math.max(length * 3, ROOM)
  const now = view.end - view.start
  const span = now >= length * 1.25 && now <= wanted * 5 ? now : wanted
  const center = (start + end) / 2
  return { start: center - span / 2, end: center + span / 2 }
}

/** Puts P1 and P2 on the ends of a time range and brings it into the view. */
export function showRange({ start_ns: start, end_ns: end }: TimeRange) {
  const { view, probeCount, setProbe, rescale } = useWorkspace.getState()
  if (!view) return
  if (probeCount === 2) setProbe('p2', end) // who works with one probe keeps one
  setProbe('p1', start) // the last one is active, and the trace follows it
  rescale({ view: viewFor({ start, end }, view) })
}

export function showEvent(index: number) {
  const event = useEvents.getState().result?.events[index]
  if (!event) return
  useEvents.setState({ current: index })
  showRange(event)
}

/** The next or previous event. The first time, seen from P1. */
export function stepEvent(by: -1 | 1) {
  const { result, current } = useEvents.getState()
  if (!result?.events.length) return
  if (current !== null) return showEvent(Math.min(Math.max(current + by, 0), result.events.length - 1))
  const p1 = useWorkspace.getState().probes?.p1 ?? 0
  const after = result.events.findIndex((e) => e.start_ns >= p1)
  if (by > 0) showEvent(after < 0 ? result.events.length - 1 : after)
  else showEvent(Math.max((after < 0 ? result.events.length : after) - 1, 0))
}

/** Events in the view as bars in pixels. Those too close to tell apart become one bar. */
export function toBars(events: TimeRange[], view: Range, width: number): [number, number][] {
  const scale = width / (view.end - view.start)
  const bars: [number, number][] = []
  for (const e of events) {
    if (e.end_ns < view.start) continue
    if (e.start_ns > view.end) break
    const from = Math.max((e.start_ns - view.start) * scale, 0)
    const to = Math.min(Math.max((e.end_ns - view.start) * scale, from + 2), width)
    const last = bars.at(-1)
    if (last && from <= last[1] + 1) last[1] = Math.max(last[1], to)
    else bars.push([from, to])
  }
  return bars
}

/** All bars as one SVG path. */
export const barPath = (bars: [number, number][], top: number, height: number) =>
  bars.map(([from, to]) => `M${from.toFixed(1)} ${top}H${to.toFixed(1)}V${top + height}H${from.toFixed(1)}Z`).join('')
