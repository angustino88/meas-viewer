import { describe, expect, it } from 'vitest'
import type { DecodedValue, Frame, Group } from '../../api/types'
import { differences } from './differences'
import { keyOf } from './messages'
import { groupOf, rowText } from './row'

const frame = (f: Partial<Frame>) => ({ frame: 1, t_ns: 1_500_000_000, channel: 1, can_id: 0x200, extended: false, rx: true, fd: false, brs: false, esi: false, remote: false, error: false, error_type: null, dlc: 2, data: '01 FF', name: 'Motion', j1939: null, ...f }) as Frame
const value = (name: string, value: number, text: string | null = null): DecodedValue => ({ name, value, raw: String(value), unit: 'V', text })

describe('a row of the trace', () => {
  it('has the key that the server reads', () => {
    expect(keyOf(frame({}))).toBe('1-200')
    expect(keyOf(frame({ channel: 2, can_id: 0xcf00400, extended: true }))).toBe('2-CF00400x')
    expect(keyOf(frame({ error: true, can_id: 0 }))).toBeNull()
  })

  it('finds the signals of its message', () => {
    const groups = [{ name: 'Motion', source: 'CAN 2' }, { name: 'Motion', source: 'CAN 1' }, { name: 'EEC1 (SA 0x03)', source: 'CAN 1' }] as Group[]
    expect(groupOf(frame({}), groups)).toBe(groups[1])
    expect(groupOf(frame({ name: 'EEC1', j1939: { pgn: 1, source: 3, destination: null } }), groups)).toBe(groups[2])
    expect(groupOf(frame({ name: null }), groups)).toBeUndefined()
  })

  it('can be pasted into a table', () => {
    expect(rowText(frame({ fd: true, brs: true })).split('\t')).toEqual(['1.500000000', '1', '0x200', 'Motion', 'Rx', 'FD BRS', '2', '01 FF'])
  })
})

describe('differences between two frames', () => {
  it('compares signals with the same name', () => {
    const rows = differences([value('U', 1), value('I', 2), value('Gear', 3, 'Third'), value('PageA', 1)], [value('U', 1.5), value('I', 2), value('Gear', 4, 'Fourth'), value('PageB', 1)])
    expect(rows.map((r) => [r.name, r.same, r.difference])).toEqual([['U', false, 0.5], ['I', true, null], ['Gear', false, null], ['PageA', false, null], ['PageB', false, null]])
    expect(rows[3]!.second).toBeNull()
  })
})
