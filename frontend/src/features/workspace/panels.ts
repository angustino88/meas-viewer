import type { Group, Operator, TraceSort } from '../../api/types'
import { type BusState, type BusView, KINDS, type Kind, LIMITS, MESSAGE_FILTERS, type MessageFilter, RESULTS as BUS_RESULTS, setLimit, useBus } from '../analysis/bus'
import { type DiagnosticResult, type DiagnosticsState, type DiagnosticView, DTCS, type DtcFilter, LINKS, RESULTS, useDiagnostics, VIEWS as DIAGNOSTIC_VIEWS } from '../analysis/diagnostics'
import { type Condition, newCondition, toQuery, useEvents } from '../analysis/events'
import { type RangeKind, useHistogram, useSpectrum, useTable } from '../analysis/values'
import { useXy } from '../analysis/xy'
import { useColumns } from '../trace/columns'
import { isPins, KEY, type Pin } from '../trace/pins'
import { canSort } from '../trace/sort'
import { changeSorting, NO_FILTER, type TraceState, useTrace } from '../trace/state'
import { findSignal, type SignalRef, signalsOf } from './compare'
import { isObject, isRef } from './display'
import { type BottomPanel, useLayout } from './shortcuts'
import { useWorkspace } from './store'

/**
 * What the user has chosen in the panels below the graph, as a part of a display and of the last state of a
 * recording. Signals are described by their names, as in the graph. What is missing here was not used:
 * it stays as it is.
 */
export interface Panels {
  bottom?: BottomPanel | null
  together?: boolean // the vehicle and the video
  trace?: TraceState & { pins: Pin[] }
  events?: { conditions: { signal: SignalRef | null; pattern?: string | null; operator: Operator; value: string }[]; match: 'all' | 'any'; least: string; searched: boolean }
  bus?: { view: BusView; search: string; kind: Kind | null; result?: BusState['result']; only?: MessageFilter | null; channel: number | null; rates: Record<number, { nominal?: number; data?: number }>; limit?: number }
  diagnostics?: DiagnosticsState
  xy?: { x: SignalRef | null; y: SignalRef | null; range: RangeKind; timed?: boolean }
  histogram?: { signal: SignalRef | null; range: RangeKind; measure: 'time' | 'samples' }
  spectrum?: { signal: SignalRef | null; range: RangeKind; smooth: boolean; log: boolean }
  table?: { rowsOf: SignalRef | null; changes: boolean; follow: boolean }
}

/** The signals that the panels use. */
export function panelSignals(): string[] {
  const { x, y } = useXy.getState()
  return [...useEvents.getState().draft.conditions.map((c) => c.signal?.id), x, y, useHistogram.getState().signal, useSpectrum.getState().signal].filter((id) => typeof id === 'string')
}
export const refsOf = ({ events, xy, histogram, spectrum }: Panels) => [...(events?.conditions.map((c) => c.signal) ?? []), xy?.x, xy?.y, histogram?.signal, spectrum?.signal].filter((ref) => !!ref)

export function capturePanels(groups: Group[]): Panels {
  const byId = signalsOf(groups)
  const ref = (id: string | null | undefined): SignalRef | null => {
    const found = byId.get(id ?? '')
    return found ? { name: found.signal.name, group: found.group.name, source: found.group.source } : null
  }
  const { bottom, together, pins, canLog } = useLayout.getState()
  const panels: Panels = { bottom, together }
  if (canLog) {
    const { view, search, kind, result, only, channel, rates, limit } = useBus.getState()
    panels.trace = { ...useTrace.getState(), pins }
    panels.bus = { view, search, kind, result, only, channel, rates, limit }
    panels.diagnostics = useDiagnostics.getState()
  }
  const { draft, query } = useEvents.getState()
  const { conditions, match, least } = draft
  if (conditions.some((c) => c.signal || c.pattern)) {
    panels.events = { conditions: conditions.map(({ signal, pattern, operator, value }) => ({ signal: ref(signal?.id), pattern, operator, value })), match, least, searched: !!query && JSON.stringify(toQuery(draft)) === JSON.stringify(query) }
  }
  const { x, y, range, timed } = useXy.getState()
  if (x || y) panels.xy = { x: ref(x), y: ref(y), range, timed }
  // Those that are not open are saved only with something chosen in them.
  const { signal, range: counted, measure } = useHistogram.getState()
  if (signal || bottom === 'histogram') panels.histogram = { signal: ref(signal), range: counted, measure }
  const spectrum = useSpectrum.getState()
  if (spectrum.signal || bottom === 'spectrum') panels.spectrum = { signal: ref(spectrum.signal), range: spectrum.range, smooth: spectrum.smooth, log: spectrum.log }
  const { rowsOf, changes, follow } = useTable.getState()
  if (rowsOf || bottom === 'table') panels.table = { rowsOf: ref(rowsOf), changes, follow }
  return panels
}

/** Returns the names of signals that the recording does not have. */
export function applyPanels({ bottom, together, trace, events, bus, diagnostics, xy, histogram, spectrum, table }: Panels, groups: Group[]): string[] {
  const missing: string[] = []
  const find = (ref: SignalRef | null) => {
    const found = ref && findSignal(ref, groups)
    if (ref && !found) missing.push(ref.name)
    return found?.signal ?? null
  }
  const { canLog } = useLayout.getState()
  if (canLog && trace) {
    const { pins, sorting, ...rest } = trace
    const { shown } = useColumns.getState()
    const visible = (sort: TraceSort) => (sort && shown.includes(sort.by) ? sort : null)
    useTrace.setState(rest)
    changeSorting({ all: visible(sorting.all), fixed: visible(sorting.fixed) })
    useLayout.setState({ pins })
  }
  if (canLog && bus) {
    const { limit, ...rest } = bus
    useBus.setState(rest)
    if (limit) setLimit(limit)
  }
  if (canLog && diagnostics) useDiagnostics.setState(diagnostics)
  if (events) {
    const conditions = events.conditions.map(({ signal, pattern, operator, value }): Condition => ({ ...newCondition(find(signal)), pattern: pattern ?? null, operator, value }))
    const draft = { conditions, match: events.match, least: events.least }
    const query = events.searched ? toQuery(draft) : null
    useEvents.setState({ draft, query: typeof query === 'string' ? null : query, result: null, current: null })
  }
  if (xy) useXy.setState({ x: find(xy.x)?.id ?? null, y: find(xy.y)?.id ?? null, range: xy.range, timed: xy.timed ?? false })
  // What was chosen by hand counts until another signal is selected.
  const during = useWorkspace.getState().active
  if (histogram) useHistogram.setState({ ...histogram, signal: find(histogram.signal)?.id ?? null, during })
  if (spectrum) useSpectrum.setState({ ...spectrum, signal: find(spectrum.signal)?.id ?? null, during })
  if (table) useTable.setState({ ...table, rowsOf: find(table.rowsOf)?.id ?? null })
  if (together !== undefined) useLayout.setState({ together })
  if (bottom !== undefined && (canLog || !bottom || !OF_LOGS.includes(bottom))) useLayout.setState({ bottom })
  return missing
}

const OF_LOGS: BottomPanel[] = ['trace', 'bus', 'diagnostics']
const PANELS: BottomPanel[] = [...OF_LOGS, 'statistics', 'events', 'table', 'bookmarks', 'histogram', 'spectrum', 'xy', 'vehicle', 'video', 'assistant']
const OPERATORS: Operator[] = ['<', '<=', '=', '!=', '>=', '>', 'invalid']
const VIEWS: BusView[] = ['findings', 'checks', 'messages', 'load']

const text = (v: unknown) => (typeof v === 'string' ? v.slice(0, 2000) : '')
const oneOf = <T, U>(v: unknown, all: readonly T[], usual: U): T | U => (all.includes(v as T) ? (v as T) : usual)
const channelOf = (v: unknown) => (Number.isInteger(v) && (v as number) > 0 ? (v as number) : null)
const refOf = (v: unknown) => (isRef(v) ? (v as SignalRef) : null)
const rangeOf = (v: unknown): RangeKind => oneOf(v, ['probes'] as const, 'view')
const sortOf = (v: unknown): TraceSort => (isObject(v) && canSort(v.by) ? { by: v.by, down: v.down === true } : null)

/** What this version understands. It may be damaged or from another version. */
export function parsePanels(value: unknown): Panels {
  if (!isObject(value)) return {}
  const panels: Panels = {}
  const { bottom, trace, events, bus, diagnostics, xy, histogram, spectrum, table } = value
  if (bottom === null || PANELS.includes(bottom as BottomPanel)) panels.bottom = bottom as BottomPanel | null
  if (typeof value.together === 'boolean') panels.together = value.together
  if (isObject(trace)) {
    const filter = isObject(trace.filter) ? trace.filter : {}
    const sorting = isObject(trace.sorting) ? trace.sorting : {}
    const messages = isObject(filter.messages) && Array.isArray(filter.messages.keys) ? filter.messages : null
    panels.trace = {
      fixed: trace.fixed === true,
      filter: {
        ...NO_FILTER,
        channel: channelOf(filter.channel),
        direction: oneOf(filter.direction, ['rx', 'tx'] as const, null),
        errorsOnly: filter.errorsOnly === true,
        search: text(filter.search),
        messages: messages && { hide: messages.hide === true, keys: (messages.keys as unknown[]).filter((k): k is string => typeof k === 'string' && KEY.test(k)) },
        changed: oneOf(filter.changed, ['data', 'values'] as const, ''),
      },
      typed: text(trace.typed),
      onlyFound: trace.onlyFound === true,
      sorting: { all: sortOf(sorting.all), fixed: sortOf(sorting.fixed) },
      follow: trace.follow !== false,
      pins: isPins(trace.pins) ? trace.pins : [],
    }
  }
  if (isObject(events) && Array.isArray(events.conditions) && events.conditions.length && events.conditions.every(isObject)) {
    panels.events = {
      conditions: events.conditions.slice(0, 10).map((c) => ({ signal: refOf(c.signal), pattern: text(c.pattern).slice(0, 200) || undefined, operator: oneOf(c.operator, OPERATORS, '>'), value: text(c.value) })),
      match: oneOf(events.match, ['any'] as const, 'all'),
      least: text(events.least),
      searched: events.searched === true,
    }
  }
  if (isObject(bus)) {
    const rates = Object.entries(isObject(bus.rates) ? bus.rates : {}).flatMap(([channel, r]) => {
      if (!channelOf(Number(channel)) || !isObject(r)) return []
      const known = Object.entries(r).filter(([key, rate]) => (key === 'nominal' || key === 'data') && Number.isFinite(rate) && (rate as number) > 0)
      return [[channel, Object.fromEntries(known)]]
    })
    panels.bus = {
      view: oneOf(bus.view, VIEWS, 'findings'), search: text(bus.search), kind: oneOf(bus.kind, Object.keys(KINDS) as Kind[], null),
      result: oneOf(bus.result, Object.keys(BUS_RESULTS) as (keyof typeof BUS_RESULTS)[], null), only: oneOf(bus.only, Object.keys(MESSAGE_FILTERS) as MessageFilter[], null), channel: channelOf(bus.channel),
      rates: Object.fromEntries(rates), limit: oneOf(bus.limit, LIMITS, undefined),
    }
  }
  if (isObject(diagnostics)) {
    const { service, ecu, links } = diagnostics
    panels.diagnostics = {
      view: oneOf(diagnostics.view, Object.keys(DIAGNOSTIC_VIEWS) as DiagnosticView[], 'messages'), dtcs: oneOf(diagnostics.dtcs, Object.keys(DTCS) as DtcFilter[], null),
      search: text(diagnostics.search), service: Number.isInteger(service) ? (service as number) : null, ecu: typeof ecu === 'string' && KEY.test(ecu) ? ecu : null,
      result: oneOf(diagnostics.result, Object.keys(RESULTS) as DiagnosticResult[], null), present: diagnostics.present === true, links: typeof links === 'string' && LINKS.test(links) ? links : '',
    }
  }
  if (isObject(xy)) panels.xy = { x: refOf(xy.x), y: refOf(xy.y), range: rangeOf(xy.range), timed: xy.timed === true }
  if (isObject(histogram)) panels.histogram = { signal: refOf(histogram.signal), range: rangeOf(histogram.range), measure: oneOf(histogram.measure, ['samples'] as const, 'time') }
  if (isObject(spectrum)) panels.spectrum = { signal: refOf(spectrum.signal), range: rangeOf(spectrum.range), smooth: spectrum.smooth === true, log: spectrum.log === true }
  if (isObject(table)) panels.table = { rowsOf: refOf(table.rowsOf), changes: table.changes === true, follow: table.follow !== false }
  return panels
}
