import { beforeEach, expect, it, vi } from 'vitest'
import type { CheckItem, Group, SearchCheck, SignalInfo } from '../../api/types'
import { newCondition, resetEvents, toQuery, useEvents } from '../analysis/events'
import { applyPanels } from '../workspace/panels'
import { useLayout } from '../workspace/shortcuts'
import { describeSearch, foundSomething, outcome, searchPanels, summary, toCheck } from './checks'

vi.mock('../../api/client', () => ({ api: {}, ApiError: Error }))

const signal = (id: string, name: string, more = {}) => ({ id, name, unit: '', kind: 'numeric', formula: null, inputs: null, value_table: null, ...more }) as unknown as SignalInfo
const recording = (n: string): Group[] => [
  { id: `${n}g`, name: 'Engine', kind: 'decoded', source: 'CAN 1', sample_count: 9, state: 'READY', signals: [signal(`${n}a`, 'Speed'), signal(`${n}b`, 'Torque')] },
  { id: `${n}h`, name: 'Power', kind: 'computed', source: '', sample_count: 9, state: 'READY', signals: [signal(`${n}p`, 'Power', { formula: 'n * m', unit: 'W', inputs: { n: `${n}a`, m: `${n}b` } })] },
] as unknown as Group[]
const speed = { name: 'Speed', group: 'Engine', source: 'CAN 1' }
const search: SearchCheck = { name: 'x', conditions: [{ signal: speed, operator: '>=', value: 4.5 }, { signal: { ...speed, name: 'Torque' }, operator: 'invalid', value: 0 }], match: 'any', min_duration_ns: 5e8, computed: [] }

beforeEach(resetEvents)

it('saves the search of the form with names, and opens it in another recording', () => {
  const [, power] = recording('1')
  const draft = { conditions: [{ ...newCondition(power!.signals[0]), value: '2,5' }], match: 'all' as const, least: '0.5' }
  const check = toCheck(draft, recording('1'))
  expect(check).toEqual({
    conditions: [{ signal: { name: 'Power', group: 'Power', source: '' }, operator: '>', value: 2.5 }], match: 'all', min_duration_ns: 5e8,
    computed: [{ name: 'Power', unit: 'W', formula: 'n * m', inputs: { n: speed, m: { ...speed, name: 'Torque' } } }],
  })
  expect(toCheck({ ...draft, conditions: [newCondition()] }, recording('1'))).toBe('Choose a signal for every condition.')

  expect(applyPanels(searchPanels(check as SearchCheck), recording('2'))).toEqual([])
  expect(useEvents.getState().query).toEqual({ conditions: [{ signal_id: '2p', operator: '>', value: 2.5 }], match: 'all', min_duration_ns: 5e8 })
  expect(useLayout.getState().bottom).toBe('events')

  applyPanels(searchPanels(search), recording('2'))
  expect(toQuery(useEvents.getState().draft)).toEqual({ conditions: [{ signal_id: '2a', operator: '>=', value: 4.5 }, { signal_id: '2b', operator: 'invalid', value: 0 }], match: 'any', min_duration_ns: 5e8 })
  expect(applyPanels(searchPanels(search), recording('2').slice(1))).toEqual(['Speed', 'Torque'])
})

it('saves a name pattern as it is, and names the signals that were found', () => {
  const draft = { conditions: [{ ...newCondition(), pattern: '*_Status', operator: '=' as const, value: 'Failed' }], match: 'all' as const, least: '' }
  const check = toCheck(draft, recording('1')) as SearchCheck
  expect(check).toEqual({ conditions: [{ pattern: '*_Status', operator: '=', value: 0, text: 'Failed' }], match: 'all', min_duration_ns: 0, computed: [] })
  expect(describeSearch(check)).toBe('any *_Status = Failed')
  applyPanels(searchPanels({ ...check, conditions: [{ ...check.conditions[0]!, signal: null }] }), recording('2'))
  expect(useEvents.getState().query).toEqual(toQuery(draft))
  const item = (more: object) => ({ kind: 'search', id: '1', name: 'x', total_ns: 0, first_ns: 1e9, checked: 14, more: 0, ...more }) as CheckItem
  expect(outcome(item({ total: 2, signals: ['ABS_Status', 'EPS_Status'], more: 3, unchecked: 0 }))).toBe('Happens 2 times, first at 1.000 s: ABS_Status, EPS_Status and 3 more')
  expect(outcome(item({ total: 0, signals: [], unchecked: 2 }))).toBe('Never happens. 2 of 14 signals could not be checked')
})

it('says what was checked and found', () => {
  expect(describeSearch(search)).toBe('Speed ≥ 4.5 or Torque is invalid for at least 500 ms')
  const item = (more: object) => ({ kind: 'search', id: '1', name: 'x', ...more }) as CheckItem
  expect(outcome(item({ total: 0 }))).toBe('Never happens')
  expect(outcome(item({ total: 3, total_ns: 2e9, first_ns: 5.34e9 }))).toBe('Happens 3 times, 2 s in total, first at 5.340 s')
  expect(outcome(item({ problem: 'This recording has no signal Speed.' }))).toBe('This recording has no signal Speed.')
  const bus = { kind: 'bus', name: 'Bus health', counts: { timing: 2, state: 1 }, limit: 2 } as CheckItem
  expect(outcome(bus)).toBe('Timing: 2, Controller: 1')
  expect([[bus], [item({ total: 3 })], [item({ total: 0 })], [item({ problem: 'x' })], []].map((items) => foundSomething({ items }))).toEqual([true, true, false, false, false])
})

it('says in the list how much was found, without a verdict', () => {
  const search = (more: object) => ({ kind: 'search', id: '1', name: 'x', ...more }) as CheckItem
  const bus = (counts: object) => ({ kind: 'bus', name: 'Bus health', counts, limit: 2 }) as CheckItem
  const missing = search({ problem: 'This recording has no signal Speed.' })
  expect(summary({ items: [bus({ timing: 2, state: 1 }), search({ total: 1 }), search({ total: 3 }), missing] })).toBe('3 findings, 4 events')
  expect(summary({ items: [bus({ timing: 1 }), search({ total: 0 })] })).toBe('1 finding')
  expect(summary({ items: [bus({}), missing] })).toBe('Nothing found')
  expect(summary({ items: [missing] })).toBe('Not checked')
})

it('counts the known problems first', () => {
  const found = [{ id: '1', name: 'Battery', total: 2, total_ns: 1e9, first_ns: 5e9 }]
  const cases = (more: object) => ({ kind: 'cases', name: 'Known problems', found: [], checked: 3, unchecked: 0, ...more }) as CheckItem
  const bus = { kind: 'bus', name: 'Bus health', counts: { timing: 2 }, limit: 2 } as CheckItem
  expect(summary({ items: [bus, cases({ found })] })).toBe('1 known problem, 2 findings')
  expect(foundSomething({ items: [cases({ found })] })).toBe(true)
  expect(summary({ items: [cases({ unchecked: 1 })] })).toBe('Nothing found')
  expect(outcome(cases({ unchecked: 1 }))).toBe('No pattern of a solved case is here. 1 case could not be searched, because signals are missing')
})
