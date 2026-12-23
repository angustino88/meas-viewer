import { expect, it } from 'vitest'
import type { Frame, TraceSort } from '../../api/types'
import { nextSort, sortRows } from './sort'

const row = (frame: number, more: Partial<Frame>) => ({ frame, channel: 1, can_id: 1, extended: false, error: false, name: null, cycle_ns: null, data: '', rx: true, ...more }) as Frame

it('goes through both ways and back to the usual order', () => {
  const clicks = (by: 'id' | 'cycle') => { const seen: TraceSort[] = []; let s: TraceSort = null; do { s = nextSort(s, by); seen.push(s) } while (s); return seen }
  expect(clicks('id')).toEqual([{ by: 'id', down: false }, { by: 'id', down: true }, null])
  expect(clicks('cycle')).toEqual([{ by: 'cycle', down: true }, { by: 'cycle', down: false }, null]) // the longest first
  expect(nextSort({ by: 'id', down: true }, 'name')).toEqual({ by: 'name', down: false })
})

it('sorts the rows in fixed position, those without a value last', () => {
  const rows = [row(1, { name: 'b', cycle_ns: 5 }), row(2, { name: null }), row(3, { name: 'A', cycle_ns: 9 }), row(4, { name: 'b', cycle_ns: 7 })]
  const order = (sort: TraceSort) => sortRows(rows, sort).map((r) => r.frame)
  expect(order(null)).toEqual([1, 2, 3, 4])
  expect(order({ by: 'name', down: false })).toEqual([3, 1, 4, 2])
  expect(order({ by: 'name', down: true })).toEqual([1, 4, 3, 2])
  expect(order({ by: 'cycle', down: true })).toEqual([3, 4, 1, 2])
  expect(rows.map((r) => r.frame)).toEqual([1, 2, 3, 4])
})
