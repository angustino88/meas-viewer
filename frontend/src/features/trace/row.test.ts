import { describe, expect, it } from 'vitest'
import type { DecodedValue, Frame, Group } from '../../api/types'
import { differences } from './differences'
import { keyOf } from './messages'
import { COLUMNS, gridText, readColumns, rowText, split, USUAL, widths } from './columns'
import { isPins, pinOf, withPins } from './pins'
import { digitsOf, messageOf, placeIn, placeText } from './place'
import { besideName, groupOf, groupsOf } from './row'

const frame = (f: Partial<Frame>) => ({ frame: 1, t_ns: 1_500_000_000, channel: 1, can_id: 0x200, extended: false, rx: true, fd: false, brs: false, esi: false, remote: false, error: false, error_type: null, dlc: 2, data: '01 FF', name: 'Motion', j1939: null, ...f }) as Frame
const value = (name: string, value: number, text: string | null = null): DecodedValue => ({ name, value, raw: String(value), unit: 'V', text, place: [], pdu: null })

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

  it('knows the PDUs of a container', () => {
    const pdus = [{ name: 'Motor', header: 1, first: 4, length: 8 }, { name: null, header: 0xa07, first: 16, length: 2 }, { name: 'Motor', header: 1, first: 22, length: 8 }]
    const container = frame({ name: 'Powertrain', pdus })
    const part = frame({ name: 'Motor', pdu: { container: 'Powertrain', first: 22, length: 8 } })
    const groups = [{ name: 'Motor', source: 'CAN 1' }, { name: 'Motor', source: 'CAN 1 container' }, { name: 'Motor', source: 'CAN 2 container' }, { name: 'Powertrain', source: 'CAN 1' }] as Group[]
    expect(besideName(container)).toBe('Motor, 0xA07')
    expect(besideName(frame({ pdus: [] }))).toBe('empty')
    expect(besideName(part)).toBe('in Powertrain')
    expect(groupOf(part, groups)).toBe(groups[1])
    expect(groupsOf(container, groups)).toEqual([groups[3], groups[1]])
    expect(groupsOf(part, groups)).toEqual([groups[1]])
    expect(groupsOf(frame({}), groups)).toEqual([])

    // Pins of a container and of its PDUs are not the same, and a signal moves when other PDUs come first.
    expect(pinOf(part)).not.toEqual(pinOf(container))
    expect(messageOf(part)).not.toBe(messageOf(container))
    expect(messageOf(container)).not.toBe(messageOf({ ...container, pdus: pdus.slice(1) }))
    expect(messageOf(container)).toBe(messageOf({ ...container, frame: 7 }))
  })

  it('can be pasted into a table', () => {
    const row = frame({ fd: true, brs: true, cycle_ns: 20e6, data: '41 FF', sender: 'BCM', comment: 'Speed\nof the car' })
    expect(rowText(row, split(USUAL, true).flat(), null).split('\t')).toEqual(['1.500000000', '20.000', '1', '0x200', 'Motion', 'Rx', 'FD BRS', '2', '2', '41 FF'])
    expect(rowText(row, ['clock', 'sender', 'text', 'comment'], '1797926400000000000').split('\t')).toEqual(['2026-12-22 08:00:01.500000', 'BCM', 'A.', 'Speed of the car'])
  })
})

describe('differences between two frames', () => {
  it('compares signals with the same name', () => {
    const rows = differences([value('U', 1), value('I', 2), value('Gear', 3, 'Third'), value('PageA', 1)], [value('U', 1.5), value('I', 2), value('Gear', 4, 'Fourth'), value('PageB', 1)])
    expect(rows.map((r) => [r.name, r.same, r.difference])).toEqual([['U', false, 0.5], ['I', true, null], ['Gear', false, null], ['PageA', false, null], ['PageB', false, null]])
    expect(rows[3]!.second).toBeNull()
  })

  it('compares the PDUs of containers, also when they are at other places', () => {
    const [a, b] = [{ name: 'A', header: 1, first: 4, length: 1 }, { name: 'B', header: 2, first: 9, length: 1 }]
    const inside = (pdu: number, x: number) => ({ ...value('U', x), pdu })
    const rows = differences([inside(0, 1), inside(1, 2), inside(2, 3)], [inside(0, 2), inside(1, 5)], [a, b, a], [b, a])
    expect(rows.map((r) => [r.name, r.first?.value, r.second?.value])).toEqual([['A: U', 1, 5], ['B: U', 2, 2], ['A (2): U', 3, undefined]])
  })
})

describe('columns', () => {
  it('are those that were chosen, in their order', () => {
    expect(readColumns(null)).toEqual(USUAL)
    expect(readColumns({ damaged: 1 })).toEqual(USUAL)
    expect(readColumns(['comment', 'data', 'unknown'])).toEqual(['time', 'id', 'data', 'comment']) // two are always there
  })
  it('have their widths, and the last one the rest', () => {
    const [naming, rest] = split(['time', 'gap', 'id', 'data', 'comment'], true)
    expect(naming).toEqual(['time', 'id'])
    expect(gridText(widths(naming))).toBe(`104px ${COLUMNS.id.width}`)
    expect(gridText(widths(rest, true))).toBe(`${COLUMNS.data.width} minmax(320px, 1fr)`)
  })
})

describe('the place of a signal', () => {
  it('is written with bytes and bits', () => {
    expect(placeText([[1, 0, 8], [0, 0, 8]])).toBe('byte 0–1')
    expect(placeText([[4, 0, 8]])).toBe('byte 4')
    expect(placeText([[4, 3, 1]])).toBe('byte 4 bit 3')
    expect(placeText([[3, 0, 8], [4, 0, 4]])).toBe('byte 3, byte 4 bit 0–3')
    expect(placeText([[0, 6, 2], [1, 0, 8], [2, 0, 8], [3, 0, 1]])).toBe('byte 0 bit 6–7, byte 1–2, byte 3 bit 0')
  })
  it('marks the digits that have a bit of it', () => {
    expect(digitsOf([[0, 0, 4], [1, 4, 4], [2, 3, 2]])).toEqual({ 0: [false, true], 1: [true, false], 2: [true, true] })
  })
  it('is only in frames of its message, with the same multiplexer value', () => {
    const place = { message: messageOf(frame({ page: '0' })), signal: 'X', bits: [[0, 0, 8]] as [number, number, number][] }
    expect(placeIn(frame({ frame: 9, page: '0', rx: false }), place)).toBe(place.bits)
    expect(placeIn(frame({ page: '1' }), place)).toBeUndefined()
    expect(placeIn(frame({ can_id: 0x201, page: '0' }), place)).toBeUndefined()
  })
})

describe('pinned rows', () => {
  const [a, b, c] = [1, 2, 3].map((can_id) => frame({ can_id })) as [Frame, Frame, Frame]
  it('are above the others, as they were pinned, also when the filter hides them', () => {
    const pins = [pinOf(c)!, pinOf(a)!]
    expect(pins[0]).toMatchObject({ message: '1-3' })
    expect(withPins([a, b, c], [a, b, c], pins)).toEqual({ top: [c, a], rest: [b] })
    expect(withPins([b], [a, c], pins)).toEqual({ top: [c, a], rest: [b] })
    expect(withPins([b], [], pins)).toEqual({ top: [], rest: [b] }) // not sent yet at this time
  })
  it('need an identifier', () => expect(pinOf(frame({ error: true, can_id: 0 }))).toBeNull())
  it('are only read when they are whole', () => {
    expect(isPins([{ message: '1-CF00400x', row: 'x' }])).toBe(true)
    for (const damaged of [undefined, 'x', [null], [{ message: '1-200' }], [{ message: '1.2', row: '' }]]) expect(isPins(damaged)).toBe(false)
  })
})
