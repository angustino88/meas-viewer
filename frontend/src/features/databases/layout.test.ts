import { expect, it } from 'vitest'
import type { Database } from '../../api/types'
import { addressOf, findBus, readAddress } from './address'
import { bitsOf, onPage, pagesOf, rowsOf } from './layout'
import { withReviewed } from './reviewed'

const signal = (name: string, start: number, length: number, more: { byte_order?: string; multiplexer?: string | null } = {}) => ({ name, start, length, byte_order: 'little_endian', multiplexer: null, ...more })

it('knows the bits of both byte orders', () => {
  expect(bitsOf(signal('a', 6, 4))).toEqual([6, 7, 8, 9])
  // As in the backend: from the most significant bit of byte 0 into byte 1
  expect(bitsOf(signal('a', 2, 5, { byte_order: 'big_endian' }))).toEqual([2, 1, 0, 15, 14])
  expect(bitsOf(signal('a', 7, 16, { byte_order: 'big_endian' }))).toHaveLength(16)
})

it('draws a row for each byte, with every name once at its widest place', () => {
  const rows = rowsOf([signal('Speed', 4, 12), signal('Flag', 0, 1)], 2)
  expect(rows).toEqual([
    { byte: 0, parts: [{ from: 0, bits: 4, signals: ['Speed'], named: false }, { from: 4, bits: 3, signals: [], named: false }, { from: 7, bits: 1, signals: ['Flag'], named: true }] },
    { byte: 1, parts: [{ from: 0, bits: 8, signals: ['Speed'], named: true }] },
  ])
})

it('shortens unused bytes, and shows signals behind the end and at the same bits', () => {
  expect(rowsOf([signal('a', 0, 8), signal('b', 40, 8)], 6).map((r) => ('to' in r ? [r.byte, r.to] : r.byte))).toEqual([0, [1, 4], 5])
  expect(rowsOf([signal('a', 0, 8)], 3).map((r) => r.byte)).toEqual([0, 1, 2]) // two are not worth it
  expect(rowsOf([signal('a', 16, 8)], 1)).toHaveLength(3) // the file says that the message is shorter
  const [first] = rowsOf([signal('a', 0, 8), signal('b', 0, 4)], 1)
  expect(first).toMatchObject({ parts: [{ signals: ['a'] }, { signals: ['a', 'b'] }] })
})

it('shows what is sent together with a multiplexer', () => {
  const all = [signal('Page', 0, 4, { multiplexer: 'multiplexer' }), signal('Sub', 4, 4, { multiplexer: 'Page = 1, multiplexer' }), signal('x', 8, 8, { multiplexer: 'Page = 0' }), signal('y', 8, 8, { multiplexer: 'Sub = 2–3' }), signal('always', 16, 8)]
  expect(pagesOf(all)).toEqual(['Page = 1', 'Page = 0', 'Sub = 2–3'])
  expect(onPage(all, 'Page = 0').map((s) => s.name)).toEqual(['Page', 'x', 'always'])
  expect(onPage(all, 'Sub = 2–3').map((s) => s.name)).toEqual(['Page', 'Sub', 'y', 'always'])
  expect(onPage(all, null).map((s) => s.name)).toEqual(['Page', 'always'])
})

it('keeps the comparison in the address', () => {
  const shown = { space: 's1', first: { id: 'a', cluster: 'Bus 1&2' }, second: { id: 'b', cluster: '' }, overview: true, node: { name: 'ESP & Co', role: 'receives' as const }, pairs: { joined: '3-5.8-9', apart: '1-1' } }
  expect(readAddress(addressOf(shown).split('?')[1]!)).toEqual(shown)
  expect(addressOf({ ...shown, first: null })).toBe('#/databases')
  expect(readAddress('')).toEqual({ space: null, first: null, second: null, overview: false, node: null, pairs: null })
  expect(readAddress('with=b').second).toBeNull() // nothing to compare it with
})

it('finds the bus of an address, or one that fits', () => {
  const file = (id: string, ...clusters: Database['clusters']): Database => ({ id, filename: `${id}.arxml`, message_count: 1, has_j1939: false, clusters, created_at: '2026-01-01T00:00:00Z' })
  const files = [file('a', { name: 'Can', bus: 0, messages: 1 }, { name: 'Lin', bus: 1, messages: 1 }), file('b', { name: 'Other', bus: 1, messages: 1 })]
  const lin = findBus(files, { id: 'a', cluster: 'Lin' })!
  expect(lin.cluster).toBe('Lin')
  expect(findBus(files, { id: 'a', cluster: 'gone' })?.cluster).toBe('Can')
  expect(findBus(files, { id: 'a', cluster: 'Can' }, lin)).toBeNull() // another kind of bus, and the only other one is itself
  expect(findBus(files, { id: 'b', cluster: '' }, lin)?.cluster).toBe('Other')
  expect(findBus(files, { id: 'c', cluster: '' })).toBeNull()
})

it('remembers what was reviewed, the last comparison first', () => {
  expect(withReviewed([['x', ['1']], ['y', ['2']]], 'y', new Set(['2', '3']))).toEqual([['y', ['2', '3']], ['x', ['1']]])
  expect(withReviewed([['x', ['1']]], 'x', new Set())).toEqual([])
  expect(withReviewed(Array.from({ length: 60 }, (_, i) => [String(i), ['1']]), 'new', new Set(['1']))).toHaveLength(40)
})
