import { expect, it } from 'vitest'
import { isPicked, pickedCount, type Rows, span, tableText, togglePicked } from './picked'

it('selects rows one by one', () => {
  let rows: Rows = span(7, 4)
  expect(rows).toEqual([[4, 7]])
  rows = togglePicked(rows, 5)
  expect(rows).toEqual([[4, 4], [6, 7]])
  expect([4, 5, 6, 8].map((x) => isPicked(rows, x))).toEqual([true, false, true, false])
  expect(togglePicked(rows, 5)).toEqual([[4, 7]])
  rows = togglePicked(togglePicked(rows, 1), 8)
  expect(rows).toEqual([[1, 1], [4, 4], [6, 8]])
  expect(pickedCount(rows)).toBe(5)
  expect(togglePicked([[1, 1]], 1)).toEqual([])
})

it('copies several rows with the names of their columns', () => {
  expect(tableText(['Time', 'ID'], ['1\t0x1'])).toBe('1\t0x1')
  expect(tableText(['Time', 'ID'], ['1\t0x1', '2\t0x2'])).toBe('Time\tID\n1\t0x1\n2\t0x2')
})
