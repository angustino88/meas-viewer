import { expect, it } from 'vitest'
import type { Group } from '../../api/types'
import { listingOf, readItem } from '../workspace/rows'
import { curvesOf } from './didSignals'

const group = (name: string, source = 'CAN 1, 0x7E8', kind = 'uds') => ({ id: name + source, name, source, kind, sample_count: 3, signals: [{ id: name + source, name: name.slice(7), unit: '' }] }) as unknown as Group
const groups = [group('EngineStatus', 'CAN 1', 'decoded'), group('0xF40C Engine speed'), group('0xF40D Vehicle speed'), group('0xF40C Engine speed', 'CAN 2, 0x18DAF110')]
const answer = { sid: 0x22, state: 'positive', ecu: { channel: 1, can_id: 0x7e8, extended: false }, numbers: '0xF40C 0xF190' } as const

it('finds the signals of the identifiers in a response', () => {
  const names = (x: Parameters<typeof curvesOf>[0]) => curvesOf(x, groups).map((g) => `${g.source} ${g.name}`)
  expect(names(answer)).toEqual(['CAN 1, 0x7E8 0xF40C Engine speed'])
  expect(names({ ...answer, ecu: { channel: 2, can_id: 0x18daf110, extended: true } })).toEqual(['CAN 2, 0x18DAF110 0xF40C Engine speed'])
  expect(names({ ...answer, state: 'negative' })).toEqual([])
  expect(names({ ...answer, sid: 0x2e })).toEqual([])
})

it('lists them below their ECU, where they are found by number too', () => {
  const { sections, all } = listingOf(groups)
  expect(sections.map((s) => [s.name, s.source, s.items.length])).toEqual([['EngineStatus', 'CAN 1', 1], ['Diagnostics', 'CAN 1, 0x7E8', 2], ['Diagnostics', 'CAN 2, 0x18DAF110', 1]])
  expect(all.filter((x) => readItem(x).context?.includes('0xF40D')).map((x) => x.signal.name)).toEqual(['Vehicle speed'])
})
