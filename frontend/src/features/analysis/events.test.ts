import { beforeEach, expect, it } from 'vitest'
import type { CheckedSignal, EventList, Group, SignalInfo } from '../../api/types'
import { run } from '../workspace/shortcuts'
import { useWorkspace } from '../workspace/store'
import { changeCondition, changeDraft, forgetMissing, namesOf, newCondition, resetEvents, searchFor, searchOnly, showEvent, showRange, stepEvent, toBars, toQuery, useEvents, viewFor } from './events'

const signal = (id: string) => ({ id, name: id.toUpperCase(), unit: '', value_table: null }) as unknown as SignalInfo
const S = 1e9
const found = (...ranges: [number, number][]) =>
  ({ status: 'ready', total: ranges.length, total_ns: 0, duration_ns: 100 * S, events: ranges.map(([a, b]) => ({ start_ns: a * S, end_ns: b * S })) }) as EventList

beforeEach(() => {
  resetEvents()
  useWorkspace.getState().reset()
  useWorkspace.getState().setDuration(100 * S)
})

it('searches at once for the times at which a signal is 1', () => {
  searchFor(signal('fault'))
  const { draft, query } = useEvents.getState()
  expect(query).toEqual({ conditions: [{ signal_id: 'fault', operator: '=', value: 1 }], match: 'all', min_duration_ns: 0 })
  expect(toQuery(draft)).toEqual(query) // the form shows the same
})

it('builds a search from the form, or says what is missing', () => {
  const draft = () => useEvents.getState().draft
  expect(toQuery(draft())).toMatch('Choose a signal')
  const [first] = draft().conditions
  changeCondition(first!.key, { signal: signal('a') })
  expect(toQuery(draft())).toMatch('Enter a number to compare A')
  changeCondition(first!.key, { value: '-12,5', operator: '<=' })
  changeDraft({ conditions: [...draft().conditions, { ...newCondition(signal('b')), operator: 'invalid' }], least: 'x' })
  expect(toQuery(draft())).toMatch('shortest duration')
  changeDraft({ least: '0.5', match: 'any' })
  expect(toQuery(draft())).toEqual({
    conditions: [{ signal_id: 'a', operator: '<=', value: -12.5 }, { signal_id: 'b', operator: 'invalid', value: 0 }],
    match: 'any', min_duration_ns: 0.5 * S,
  })
})

it('compares any signal with a name pattern with a state or a number', () => {
  const ask = (operator: '=' | '>' | 'invalid', value: string) => toQuery({ conditions: [{ ...newCondition(), pattern: '*_Status', operator, value }], match: 'all', least: '' })
  const query = (more: object) => ({ conditions: [{ pattern: '*_Status', value: 0, ...more }], match: 'all', min_duration_ns: 0 })
  expect(ask('=', ' Failed ')).toEqual(query({ operator: '=', text: 'Failed' }))
  expect(ask('=', '2,5')).toEqual(query({ operator: '=', value: 2.5 }))
  expect(ask('invalid', 'Failed')).toEqual(query({ operator: 'invalid' }))
  expect(ask('=', '')).toBe('Enter a state or a number to compare *_Status with.')
  expect(ask('>', 'Failed')).toBe('Enter a number to compare *_Status with.')
})

it('goes on with one of the signals that a pattern has found', () => {
  changeDraft({ conditions: [newCondition(signal('a')), { ...newCondition(), pattern: '*_Status', operator: '=', value: 'Failed' }], least: '1' })
  changeCondition(useEvents.getState().draft.conditions[0]!.key, { value: '5' })
  searchOnly({ condition: 1, value: 3 } as CheckedSignal, signal('abs'))
  expect(useEvents.getState().query).toEqual({
    conditions: [{ signal_id: 'a', operator: '>', value: 5 }, { signal_id: 'abs', operator: '=', value: 3 }], match: 'all', min_duration_ns: S,
  })
})

it('names the signals of an event', () => {
  const checked = ['ABS', 'EPS', 'ABS'].map((name) => ({ name }) as CheckedSignal)
  expect(namesOf({ start_ns: 0, end_ns: 1, signals: [0, 2, 1], more: 4 }, checked)).toEqual(['ABS', 'EPS', '4 more'])
})

it('forgets signals whose DBC file was detached', () => {
  changeDraft({ conditions: [newCondition(signal('a')), newCondition(signal('b'))] })
  useEvents.setState({ query: { conditions: [{ signal_id: 'a', operator: '>', value: 1 }], match: 'all', min_duration_ns: 0 }, result: found([1, 2]) })
  forgetMissing([{ signals: [signal('a'), signal('b')] } as unknown as Group])
  expect(useEvents.getState().result).not.toBeNull()
  forgetMissing([{ signals: [signal('b')] } as unknown as Group])
  expect(useEvents.getState().draft.conditions.map((c) => c.signal?.id)).toEqual([undefined, 'b'])
  expect(useEvents.getState().result).toBeNull()
})

it('leaves P2 off for those who work with one probe', () => {
  useWorkspace.getState().setDuration(100 * S)
  showRange({ start_ns: 50 * S, end_ns: 51 * S })
  expect(useWorkspace.getState()).toMatchObject({ probeCount: 1, probes: { p1: 50 * S, p2: 75 * S } })
})

it('puts the probes on an event, and undoes it in one step', () => {
  useWorkspace.getState().setProbeCount(2)
  useEvents.setState({ result: found([10, 12], [50, 51]) })
  showEvent(1)
  const { probes, view, activeProbe } = useWorkspace.getState()
  expect(probes).toEqual({ p1: 50 * S, p2: 51 * S })
  expect(activeProbe).toBe('p1')
  expect(view).toEqual({ start: 49 * S, end: 52 * S })
  run('undo')
  expect(useWorkspace.getState().view).toEqual({ start: 0, end: 100 * S })
})

it('keeps the length of the view while the event can be seen in it', () => {
  const span = (r: { start: number; end: number }) => r.end - r.start
  expect(span(viewFor({ start: 50, end: 60 }, { start: 0, end: 1e9 }))).toBe(1e9)
  expect(span(viewFor({ start: 0, end: 2 * S }, { start: 0, end: 4 * S }))).toBe(4 * S)
  expect(span(viewFor({ start: 0, end: 2 * S }, { start: 0, end: 1 * S }))).toBe(6 * S) // it would not fit
  expect(span(viewFor({ start: 0, end: 2 * S }, { start: 0, end: 90 * S }))).toBe(6 * S) // it would be too small
})

it('steps through the events, starting at P1', () => {
  stepEvent(1) // nothing found yet
  const events = found([10, 12], [30, 31], [50, 51])
  const current = () => useEvents.getState().current
  useEvents.setState({ result: events })
  useWorkspace.getState().setProbe('p1', 20 * S)
  run('nextEvent')
  expect(current()).toBe(1)
  run('nextEvent'); run('nextEvent')
  expect(current()).toBe(2)
  useEvents.setState({ current: null })
  useWorkspace.getState().setProbe('p1', 20 * S)
  run('lastEvent')
  expect(current()).toBe(0)
})

it('draws events in the view, and merges those too close to tell apart', () => {
  const { events } = found([0, 1], [10, 20], [30, 30], [30.1, 30.2], [90, 95])
  expect(toBars(events, { start: 15 * S, end: 65 * S }, 500)).toEqual([[0, 50], [150, 153]])
})
