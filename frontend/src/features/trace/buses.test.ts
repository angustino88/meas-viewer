import { describe, expect, it } from 'vitest'
import type { Database, Frame, Group } from '../../api/types'
import { rowData } from './bytes'
import { cellText } from './columns'
import { choicesFor } from './databases'
import { keyOf } from './messages'
import { rowOf } from './pins'
import { messageOf } from './place'
import { frameType, groupOf, nameText } from './row'
import { sortRows } from './sort'

const row = (channel: number, can_id: number, more: Partial<Frame> = {}) => ({
  frame: 0, t_ns: 0, channel, can_id, extended: false, fd: false, brs: false, esi: false, remote: false, error: false, error_type: null, rx: true, dlc: 2, data: '01 02', page: null, name: null, route: null, j1939: null, multiplexer: null, pdus: null, pdu: null, ...more,
}) as Frame
const slot = (n: number, cycle: number, more = {}) => row(2001, (n << 9) | (3 << 7) | cycle, more)

describe('frames of other buses', () => {
  it('have their own types', () => {
    expect([row(1, 1), row(1001, 1), slot(1, 0), slot(1, 0, { remote: true }), row(3001, 1), row(4001, 1)].map(frameType)).toEqual(['CAN', 'LIN', 'FlexRay', 'Null frame', 'Ethernet', 'PDU'])
    expect(frameType(row(1001, 1, { error: true, error_type: 'No response' }))).toBe('No response')
  })

  it('have cells that fit', () => {
    const cells = (r: Frame) => (['channel', 'id', 'dlc', 'length', 'name'] as const).map((key) => cellText(r, key, null))
    expect(cells(slot(23, 5, { name: 'Brake' }))).toEqual(['F1', '23 A+B [5]', '', '2', 'Brake'])
    expect(cells(row(3001, 0x0806, { route: 'a → b' }))).toEqual(['E1', 'ARP', '', '2', 'a → b'])
    expect(cells(row(1001, 0x2d))).toEqual(['L1', '0x2D', '2', '2', ''])
    expect(nameText(row(1, 1))).toBe('')
  })

  it('are one message in all cycles of a slot', () => {
    for (const of of [keyOf, rowOf, messageOf]) {
      expect(of(slot(23, 5))).toBe(of(slot(23, 63)))
      expect(of(slot(23, 5))).not.toBe(of(slot(24, 5)))
      expect(of(row(1, 5))).not.toBe(of(row(1, 63)))
    }
    expect(keyOf(slot(23, 5))).toBe('2001-2FC0') // as in the tests of the server
    expect(messageOf(slot(23, 5, { page: 'A' }))).not.toBe(messageOf(slot(23, 6, { page: 'B' })))
    expect(sortRows([slot(23, 5, { frame: 1 }), slot(23, 1, { frame: 2 })], { by: 'id', down: false }).map((r) => r.frame)).toEqual([1, 2])
  })

  it('belong to the signals of their channel', () => {
    const groups = [{ name: 'Window', source: 'CAN 1' }, { name: 'Window', source: 'LIN 1' }] as Group[]
    expect(groupOf(row(1001, 1, { name: 'Window' }), groups)).toBe(groups[1])
  })

  it('do not make the row endless', () => {
    const bytes = (n: number) => Array<string>(n).fill('AB').join(' ')
    expect(rowData(bytes(64))).toBe(bytes(64))
    expect(rowData(bytes(1514))).toBe(bytes(64))
  })
})

it('offers what can describe the channel', () => {
  const files = [
    { id: 'a', filename: 'a.dbc', message_count: 3, clusters: [] },
    { id: 'b', filename: 'car.arxml', message_count: 9, clusters: [{ name: 'Body', bus: 0, messages: 4 }, { name: 'Doors', bus: 1, messages: 2 }, { name: 'Seats', bus: 1, messages: 1 }] },
  ] as unknown as Database[]
  const labels = (channel: number) => choicesFor(channel, files).map((c) => c.label)
  expect(labels(2)).toEqual(['a.dbc (3 messages)', 'car.arxml: Body (4 messages)'])
  expect(labels(1001)).toEqual(['car.arxml: Doors (2 messages)', 'car.arxml: Seats (1 message)'])
  expect(labels(2001)).toEqual([])
})
