import { beforeEach, expect, it, vi } from 'vitest'
import type { CheckItem, Group, SearchCheck, SignalInfo } from '../../api/types'
import { newCondition, resetEvents, toQuery, useEvents } from '../analysis/events'
import { applyPanels } from '../workspace/panels'
import { useLayout } from '../workspace/shortcuts'
import { describeSearch, outcome, searchPanels, summary, toCheck } from './checks'

vi.mock('../../api/client', () => ({ api: {}, ApiError: Error }))

const signal = (id: string, name: string, more = {}) => ({ id, name, unit: '', kind: 'numeric', formula: null, inputs: null, value_table: null, ...more }) as unknown as SignalInfo
const recording = (n: string): Group[] => [
  { id: `${n}g`, name: 'Engine', kind: 'decoded', source: 'CAN 1', sample_count: 9, state: 'READY', signals: [signal(`${n}a`, 'Speed'), signal(`${n}b`, 'Torque')] },
  { id: `${n}h`, name: 'Power', kind: 'computed', source: '', sample_count: 9, state: 'READY', signals: [signal(`${n}p`, 'Power', { formula: 'n * m', unit: 'W', inputs: { n: `${n}a`, m: `${n}b` } })] },
] as unknown as Group[]
const speed = { name: 'Speed', group: 'Engine', source: 'CAN 1' }
const search: SearchCheck = { name: 'x', must_happen: false, conditions: [{ signal: speed, operator: '>=', value: 4.5 }, { signal: { ...speed, name: 'Torque' }, operator: 'invalid', value: 0 }], match: 'any', min_duration_ns: 5e8, computed: [] }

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

it('says what was checked and found', () => {
  expect(describeSearch(search)).toBe('Speed ≥ 4.5 or Torque is invalid for at least 500 ms')
  const item = (more: object) => ({ kind: 'search', id: '1', name: 'x', must_happen: false, state: 'PASSED', ...more }) as CheckItem
  expect(outcome(item({ total: 0 }))).toBe('Never happens')
  expect(outcome(item({ total: 0, must_happen: true, state: 'FAILED' }))).toBe('Never happens, but it must')
  expect(outcome(item({ total: 3, total_ns: 2e9, first_ns: 5.34e9 }))).toBe('Happens 3 times, 2 s in total, first at 5.340 s')
  expect(outcome(item({ problem: 'This recording has no signal Speed.' }))).toBe('This recording has no signal Speed.')
  const bus = { kind: 'bus', name: 'Bus health', state: 'FAILED', counts: { timing: 2, state: 1 }, limit: 2 } as CheckItem
  expect(outcome(bus)).toBe('Timing: 2, Controller: 1')
  const result = (state: CheckItem['state'], items: CheckItem[]) => summary({ state, items, stale: false, checked_at: null }).text
  expect([result('PASSED', [item({})]), result('FAILED', [bus]), result('FAILED', [bus, item({})])]).toEqual(['Passed', 'Failed', 'Failed 1 of 2'])
})
