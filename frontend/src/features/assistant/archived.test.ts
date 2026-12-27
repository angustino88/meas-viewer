import { expect, it, vi } from 'vitest'
import type { Analysis, KeptSignal, Offer } from '../../api/types'
import { groupsOf } from './archived'
import { offerText } from './assistant'
import { patternsOf } from './pattern'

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

it('makes the pattern of a case from them, which finds the signals in another recording', () => {
  const result = { causes: [{ title: '', why: '', likelihood: 'high', evidence: [] }], offers: [offer] } as unknown as Analysis['result']
  const [found] = patternsOf({ steps: [], result }, 0, groupsOf(signals))
  expect(found!.pattern.conditions.map((c) => [c.signal, c.value])).toEqual([[{ name: 'State', group: 'Engine', source: 'CAN 1' }, 2], [{ name: 'EngineSpeed', group: 'Engine', source: 'CAN 1' }, 700]])
})
