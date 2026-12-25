import { describe, expect, it } from 'vitest'
import type { Database, DatabaseMessageHead, MessageDifference } from '../../api/types'
import { busesOf } from '../trace/databases'
import { differencesTable, linesOf, messageId, partner, summary, valueText, withoutMinor } from './compare'

const head = (more: Partial<DatabaseMessageHead> = {}): DatabaseMessageHead => ({ number: 0, name: 'Motion', id: 0x100, extended: false, containers: [], ...more })
const difference = (more: Partial<MessageDifference>): MessageDifference => ({ status: 'changed', before: head(), after: head(), changes: [], signals: [], ...more })

const moved = difference({
  after: head({ id: 0x101 }),
  changes: [{ what: 'id', before: 0x100, after: 0x101 }, { what: 'comment', before: null, after: 'New' }],
  signals: [
    { status: 'changed', before: 'Yaw', after: 'YawRate', changes: [{ what: 'name', before: 'Yaw', after: 'YawRate' }, { what: 'byte_order', before: 'little_endian', after: 'big_endian' }] },
    { status: 'changed', before: 'Speed', after: 'Speed', changes: [{ what: 'maximum', before: 250, after: null }] },
    { status: 'added', before: null, after: 'State', changes: [] },
  ],
})

describe('differences of two files', () => {
  it('are lines with the words of the user', () => {
    expect(linesOf(moved, 0).map((x) => [x.signal, x.what, x.before, x.after])).toEqual([
      [null, 'ID', '0x100', '0x101'], [null, 'Comment', '–', 'New'],
      ['YawRate', 'Name', 'Yaw', 'YawRate'], ['YawRate', 'Byte order', 'Intel', 'Motorola'],
      ['Speed', 'Maximum', '250', '–'], ['State', 'Added signal', '–', 'State'],
    ])
    expect(summary(moved)).toBe('ID, Comment, 3 signals')
  })

  it('can leave out what does not change the values', () => {
    const [left] = withoutMinor([moved])
    expect(left!.changes.map((c) => c.what)).toEqual(['id'])
    expect(left!.signals.map((s) => s.after)).toEqual(['YawRate', 'State'])
    expect(withoutMinor([difference({ changes: [{ what: 'senders', before: 'A', after: 'B' }] })])).toEqual([])
    expect(withoutMinor([difference({ status: 'added', before: null })])).toHaveLength(1)
  })

  it('can be saved as a table', () => {
    const rows = differencesTable([moved, difference({ status: 'removed', after: null })], 0)
    expect(rows[1]).toEqual(['0x101', 'Motion', 'Changed', null, 'ID', '0x100', '0x101'])
    expect(rows.at(-1)).toEqual(['0x100', 'Motion', 'Removed', null, 'Removed message', 'Motion', '–'])
    expect(new Set(rows.map((r) => r.length))).toEqual(new Set([7]))
  })
})

it('shows IDs as the trace does', () => {
  expect(messageId(0, head({ extended: true }))).toBe('0x00000100')
  expect(messageId(1, head({ id: 0x2d }))).toBe('0x2D')
  expect(messageId(2, head({ id: (23 << 9) | (3 << 7) | 1 }))).toBe('23 A+B [1]')
  expect(messageId(0, head({ id: 0xa01, containers: ['Frame'] }))).toBe('0xA01')
  expect(messageId(0, head({ id: null, containers: ['Frame'] }))).toBe('–')
})

it('keeps all digits of a number', () => {
  expect(valueText('factor', 0.123456789012)).toBe('0.123456789012')
  expect(valueText('fd', false)).toBe('No')
})

it('finds the bus that belongs to the one of the other file', () => {
  const file = (id: string, ...clusters: [string, number][]) => ({ id, filename: id, message_count: 1, clusters: clusters.map(([name, bus]) => ({ name, bus, messages: 1 })) }) as unknown as Database
  const old = file('old', ['Body', 0], ['Motor', 0], ['Doors', 1]), next = file('new', ['Doors', 1], ['Chassis', 0], ['Motor', 0]), dbc = file('dbc')
  const [body, motor, doors] = busesOf([old])
  expect(partner(next, motor!)).toMatchObject({ id: 'new', cluster: 'Motor' })
  expect(partner(next, body!)).toMatchObject({ cluster: 'Chassis' })
  expect(partner(dbc, body!)).toMatchObject({ id: 'dbc', cluster: '' })
  expect(partner(dbc, doors!)).toBeNull()
  expect(partner(old, body!)).toMatchObject({ cluster: 'Motor' }) // another bus of the same file
  expect(partner(old, null)).toMatchObject({ cluster: 'Body' })
})
