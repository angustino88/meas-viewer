import { beforeEach, expect, it, vi } from 'vitest'
import type { Group, SignalInfo } from '../../api/types'
import { changeDraft, newCondition, resetEvents } from '../analysis/events'
import { describeSearch } from '../checks/checks'
import { patternOfEvents } from './pattern'

vi.mock('../../api/client', () => ({ api: {}, ApiError: Error }))

const signal = (id: string, name: string) => ({ id, name, unit: '', kind: 'numeric', formula: null, inputs: null, value_table: null }) as unknown as SignalInfo
const groups = [{ id: 'g', name: 'Power', kind: 'decoded', source: 'CAN 1', sample_count: 9, state: 'READY', signals: [signal('u', 'Voltage'), signal('r', 'Radar')] }] as unknown as Group[]

beforeEach(resetEvents)

it('takes the search in the panel Events when it is complete', () => {
  expect(patternOfEvents(groups)).toEqual([])
  changeDraft({ conditions: [{ ...newCondition(groups[0]!.signals[0]), operator: '<', value: '7' }] })
  expect(patternOfEvents(groups).map((x) => describeSearch(x.pattern))).toEqual(['Voltage < 7'])
})
