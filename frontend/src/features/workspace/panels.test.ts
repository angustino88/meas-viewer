import { beforeEach, expect, it, vi } from 'vitest'
import type { Group, SignalInfo } from '../../api/types'
import { resetBus, setLimit, useBus } from '../analysis/bus'
import { resetDiagnostics, useDiagnostics } from '../analysis/diagnostics'
import { newCondition, resetEvents, toQuery, useEvents } from '../analysis/events'
import { resetXy, useXy } from '../analysis/xy'
import { USUAL, useColumns } from '../trace/columns'
import { NO_FILTER, resetTrace, useTrace } from '../trace/state'
import { applyPanels, capturePanels, panelSignals, parsePanels, refsOf } from './panels'
import { readSession, restoreSession, saveSession } from './session'
import { openRecording, run, useLayout } from './shortcuts'

vi.mock('../../api/client', () => ({ api: {}, ApiError: Error }))

const signal = (id: string, name: string) => ({ id, name, unit: '', kind: 'numeric', formula: null, inputs: null, value_table: null }) as unknown as SignalInfo
/** The same signals in two recordings. The IDs are always different. */
const recording = (n: string, names = ['Speed', 'Torque']) => [{ id: `${n}g`, name: 'Engine', kind: 'decoded', source: 'CAN 1', sample_count: 10, state: 'READY', signals: names.map((x) => signal(n + x, x)) }] as unknown as Group[]

function clear(canLog = true) {
  resetTrace(); resetEvents(); resetBus(); resetDiagnostics(); resetXy()
  openRecording('m', canLog)
}
beforeEach(() => {
  const saved = new Map<string, string>()
  vi.stubGlobal('localStorage', { getItem: (k: string) => saved.get(k) ?? null, setItem: (k: string, v: string) => saved.set(k, v), removeItem: (k: string) => saved.delete(k) })
  clear()
})
const stored = <T,>(value: T) => JSON.parse(JSON.stringify(value)) as unknown

const filter = { ...NO_FILTER, channel: 1, search: '0x100', messages: { hide: false, keys: ['1-100', '2-CF00400x'] }, changed: 'values' as const }
const pins = [{ message: '1-100', row: '1/256/false/true/false/' }]
function choose(groups: Group[]) {
  useTrace.setState({ fixed: true, filter, typed: '8B ??', onlyFound: true, sorting: { all: { by: 'cycle', down: true }, fixed: null }, follow: false })
  useBus.setState({ view: 'messages', search: 'Eng', kind: 'timing', only: 'findings', channel: 1, rates: { 1: { nominal: 250 } }, limit: 5 })
  useXy.setState({ x: groups[0]!.signals[0]!.id, y: groups[0]!.signals[1]!.id, range: 'probes', timed: true })
  const draft = { conditions: [{ ...newCondition(groups[0]!.signals[0]!), operator: '>=' as const, value: '1,5' }], match: 'any' as const, least: '0.5' }
  useEvents.setState({ draft, query: toQuery(draft) as never })
  useLayout.setState({ bottom: 'events', pins })
}

it('opens the panels with another recording', () => {
  choose(recording('a'))
  expect(panelSignals()).toEqual(['aSpeed', 'aSpeed', 'aTorque'])
  const saved = parsePanels(stored(capturePanels(recording('a'))))
  expect(refsOf(saved).map((r) => r.name)).toEqual(['Speed', 'Speed', 'Torque'])

  clear()
  useBus.setState({ limit: 2 })
  expect(applyPanels(saved, recording('b'))).toEqual([])
  expect(useTrace.getState()).toEqual({ fixed: true, filter, typed: '8B ??', onlyFound: true, sorting: { all: { by: 'cycle', down: true }, fixed: null }, follow: false })
  expect(useBus.getState()).toEqual({ view: 'messages', search: 'Eng', kind: 'timing', result: null, only: 'findings', channel: 1, rates: { 1: { nominal: 250 } }, limit: 5 })
  expect(useXy.getState()).toEqual({ x: 'bSpeed', y: 'bTorque', range: 'probes', timed: true })
  expect(useEvents.getState().query).toEqual({ conditions: [{ signal_id: 'bSpeed', operator: '>=', value: 1.5 }], match: 'any', min_duration_ns: 5e8 })
  expect(useLayout.getState()).toMatchObject({ bottom: 'events', pins })
})

it('keeps a name pattern, which fits other recordings too', () => {
  const draft = { conditions: [{ ...newCondition(), pattern: '*_Status', operator: '=' as const, value: 'Failed' }], match: 'all' as const, least: '' }
  useEvents.setState({ draft, query: toQuery(draft) as never })
  const saved = parsePanels(stored(capturePanels(recording('a'))))
  clear()
  expect(applyPanels(saved, recording('b'))).toEqual([])
  expect(useEvents.getState().query?.conditions).toEqual([{ pattern: '*_Status', operator: '=', value: 0, text: 'Failed' }])
})

it('keeps the vehicle and the video side by side', () => {
  run('together')
  expect(useLayout.getState()).toMatchObject({ bottom: 'vehicle', together: true })
  const saved = parsePanels(stored(capturePanels([])))
  clear()
  expect(useLayout.getState().together).toBe(false)
  applyPanels(saved, [])
  expect(useLayout.getState()).toMatchObject({ bottom: 'vehicle', together: true })
  applyPanels(parsePanels({ bottom: 'video' }), []) // nothing is said about it, so it stays
  expect(useLayout.getState()).toMatchObject({ bottom: 'video', together: true })
  run('together')
  expect(useLayout.getState()).toMatchObject({ bottom: 'video', together: false })
})

it('names missing signals, and does not search without them', () => {
  choose(recording('a'))
  const saved = capturePanels(recording('a'))
  expect(applyPanels(saved, recording('b', ['Torque']))).toEqual(['Speed', 'Speed'])
  expect(useEvents.getState()).toMatchObject({ query: null, draft: { conditions: [{ signal: null, value: '1,5' }] } })
  expect(useXy.getState()).toMatchObject({ x: null, y: 'bTorque' })
})

it('does not start a search that was only typed', () => {
  choose(recording('a'))
  useEvents.setState((s) => ({ draft: { ...s.draft, least: '2' } }))
  applyPanels(capturePanels(recording('a')), recording('b'))
  expect(useEvents.getState().query).toBeNull()
  expect(useEvents.getState().draft.least).toBe('2')
})

it('leaves what was not used as it is', () => {
  const blank = capturePanels(recording('a'))
  expect([blank.events, blank.xy]).toEqual([undefined, undefined])
  choose(recording('b'))
  applyPanels(blank, recording('b'))
  expect(useTrace.getState().filter).toEqual(NO_FILTER) // the trace always has a state
  expect(useEvents.getState().query).not.toBeNull()
  expect(useXy.getState().x).toBe('bSpeed')

  choose(recording('b'))
  applyPanels(parsePanels(undefined), recording('b')) // a display without panels
  expect(useTrace.getState().filter).toEqual(filter)
  expect(useLayout.getState().bottom).toBe('events')
})

it('opens a display of a CAN log with a file that has no frames', () => {
  choose(recording('a'))
  useLayout.setState({ bottom: 'bus' })
  const saved = capturePanels(recording('a'))
  clear(false)
  applyPanels(saved, recording('b'))
  expect(useLayout.getState()).toMatchObject({ bottom: 'statistics', pins: [] })
  expect(useTrace.getState().filter).toEqual(NO_FILTER)
  expect(useXy.getState().x).toBe('bSpeed')
  expect(capturePanels(recording('b'))).not.toHaveProperty('trace')
})

it('does not sort by a column that is not shown', () => {
  applyPanels(parsePanels({ trace: { sorting: { all: { by: 'date', down: true }, fixed: { by: 'id' } } } }), [])
  useColumns.setState({ shown: ['time', 'name'] })
  expect(useTrace.getState().sorting).toEqual({ all: null, fixed: { by: 'id', down: false } })
  applyPanels(parsePanels({ trace: { sorting: { all: { by: 'name' }, fixed: { by: 'id' } } } }), [])
  expect(useTrace.getState().sorting).toEqual({ all: { by: 'name', down: false }, fixed: null })
  useColumns.setState({ shown: USUAL })
})

it('does not trust what was saved', () => {
  for (const bad of [null, 1, [], 'x', { bottom: 'x', trace: 1, events: { conditions: [] }, bus: [], xy: null }, { events: { conditions: [1] } }]) expect(parsePanels(bad)).toEqual({})
  const odd = parsePanels({
    trace: { filter: { channel: 'x', direction: 'up', messages: { keys: ['1-100', 'x', 3] }, search: 5, changed: 'no' }, sorting: { all: { by: 'toString' } }, pins: [{ message: 'x' }] },
    events: { conditions: [{ signal: { name: 'x' }, operator: 'like', value: 4 }] },
    bus: { view: 'x', kind: 'x', limit: 4, rates: { 1: { nominal: -1, data: 2000 }, x: { data: 1 }, 2: 5 } },
    xy: { x: 1 },
  })
  expect(odd).toEqual({
    trace: { fixed: false, filter: { ...NO_FILTER, messages: { hide: false, keys: ['1-100'] } }, typed: '', onlyFound: false, sorting: { all: null, fixed: null }, follow: true, pins: [] },
    events: { conditions: [{ signal: null, operator: '>', value: '' }], match: 'all', least: '', searched: false },
    bus: { view: 'findings', search: '', kind: null, result: null, only: null, channel: null, rates: { 1: { data: 2000 } }, limit: undefined },
    xy: { x: null, y: null, range: 'view', timed: false },
  })
})

it('opens a recording with the panels as they were left', () => {
  const groups = recording('a')
  choose(groups)
  saveSession('m', groups)
  clear()
  setLimit(3)
  restoreSession(readSession('m'), groups)
  expect(useTrace.getState().filter).toEqual(filter)
  expect(useBus.getState()).toMatchObject({ view: 'messages', limit: 3 }) // the limit is the same for all recordings
  expect(useLayout.getState()).toMatchObject({ bottom: 'events', pins })
})

it('keeps the choice in the diagnostics, but nothing that is damaged', () => {
  const chosen = { view: 'dtcs' as const, dtcs: 'back' as const, search: 'P0301', service: 0x19, ecu: '1-7E8', result: 'negative' as const, present: true, links: '1-7E0.1-7E8,1-712.' }
  useDiagnostics.setState(chosen)
  useLayout.setState({ bottom: 'diagnostics' })
  const saved = parsePanels(stored(capturePanels(recording('a'))))
  clear()
  applyPanels(saved, recording('b'))
  expect(useDiagnostics.getState()).toEqual(chosen)
  expect(useLayout.getState().bottom).toBe('diagnostics')
  expect(parsePanels({ diagnostics: { view: 'z', dtcs: 3, search: 5, service: 'x', ecu: '?', result: 'y', links: '1-7E0' } }).diagnostics)
    .toEqual({ view: 'messages', dtcs: null, search: '', service: null, ecu: null, result: null, present: false, links: '' })
  // A measurement file has no frames.
  clear(false)
  applyPanels(saved, recording('b'))
  expect(useLayout.getState().bottom).toBe('statistics')
})
