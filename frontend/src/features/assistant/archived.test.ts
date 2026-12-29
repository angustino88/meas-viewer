import { expect, it, vi } from 'vitest'
import type { KeptSignal, Offer } from '../../api/types'
import { groupsOf } from './archived'
import { offerText } from './assistant'

vi.mock('../../api/client', () => ({ api: {}, ApiError: Error }))

const signals: KeptSignal[] = [
  { id: 'a', short: 'S1', name: 'EngineSpeed', unit: 'rpm', group: 'Engine', source: 'CAN 1', value_table: null },
  { id: 'b', short: 'S2', name: 'State', unit: '', group: 'Engine', source: 'CAN 1', value_table: { 2: 'Running' } },
  { id: 'c', short: '', name: 'EngineSpeed', unit: 'rpm', group: 'Engine', source: 'CAN 2', value_table: null },
]
const offer: Offer = { kind: 'events', title: 'Slow', conditions: [{ signal: 'b', operator: '=', value: 2 }, { signal: 'a', operator: '<', value: 700 }], match: 'all', least_ns: 0 }

it('reads the answers of a deleted recording with the names of its signals', () => {
  const groups = groupsOf(signals)
  expect(groups.map((g) => [g.name, g.source, g.signals.length])).toEqual([['Engine', 'CAN 1', 2], ['Engine', 'CAN 2', 1]])
  expect(offerText(offer, groups)).toBe('State = Running and EngineSpeed < 700')
})
