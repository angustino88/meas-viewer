import { beforeEach, expect, it, vi } from 'vitest'
import type { Analysis, Group, SignalInfo } from '../../api/types'
import { changeDraft, newCondition, resetEvents } from '../analysis/events'
import { describeSearch } from '../checks/checks'
import { patternOfEvents, patternsOf } from './pattern'

vi.mock('../../api/client', () => ({ api: {}, ApiError: Error }))

const signal = (id: string, name: string) => ({ id, name, unit: '', kind: 'numeric', formula: null, inputs: null, value_table: null }) as unknown as SignalInfo
const groups = [{ id: 'g', name: 'Power', kind: 'decoded', source: 'CAN 1', sample_count: 9, state: 'READY', signals: [signal('u', 'Voltage'), signal('r', 'Radar')] }] as unknown as Group[]
const low = { conditions: [{ signal: 'u', operator: '<' as const, value: 7 }, { signal: 'r', operator: '=' as const, value: 0 }], match: 'all' as const, least_ns: 5e8 }
const step = (id: string, search: object | null) => ({ id, search })
const analysis = (steps: object[], offers: object[] = []) => ({ steps, result: { causes: [{ title: 'Battery', evidence: ['E2', 'E3', 'E4'] }], offers } }) as unknown as Analysis

beforeEach(resetEvents)

it('takes the searches that prove the cause, with the names of the signals', () => {
  const other = { ...low, conditions: [{ signal: 'u', operator: '<' as const, value: 9 }] }
  const steps = [step('E1', { ...other, total: 5 }), step('E2', { ...low, total: 2 }), step('E3', { ...other, total: 0 }), step('E4', null)]
  const found = patternsOf(analysis(steps, [{ kind: 'events', title: 'x', ...low }, { kind: 'events', title: 'x', ...other }]), 0, groups)
  expect(found.map((x) => [x.from, describeSearch(x.pattern)])).toEqual([
    ['Step E2 of the assistant, found 2 times', 'Voltage < 7 and Radar = 0 for at least 500 ms'],
    ['A search that the assistant proposes', 'Voltage < 9 for at least 500 ms'],
  ])
  expect(found[0]!.pattern.conditions[0]!.signal).toEqual({ name: 'Voltage', group: 'Power', source: 'CAN 1' })
})

it('leaves out what is gone, and works with analyses from before', () => {
  const gone = { ...low, conditions: [{ signal: 'x', operator: '<' as const, value: 7 }], total: 1 }
  expect(patternsOf(analysis([step('E2', gone), { id: 'E3' }]), 0, groups)).toEqual([])
})

it('takes the search in the panel Events when it is complete', () => {
  expect(patternOfEvents(groups)).toEqual([])
  changeDraft({ conditions: [{ ...newCondition(groups[0]!.signals[0]), operator: '<', value: '7' }] })
  expect(patternOfEvents(groups).map((x) => describeSearch(x.pattern))).toEqual(['Voltage < 7'])
})
