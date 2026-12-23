import { expect, it } from 'vitest'
import type { Bookmark, Frame } from '../../api/types'
import { marksOf, markText } from './marks'

const mark = (start_ns: number, end_ns = start_ns): Bookmark => ({ id: String(start_ns), start_ns, end_ns, text: 'Door opens', updated_at: '' })
const row = (t_ns: number, gap_ns?: number | null) => ({ t_ns, gap_ns }) as Frame
const at = (r: Frame, ...marks: Bookmark[]) => { const m = marksOf(r, marks); return [m.here.map((b) => b.start_ns), m.during] }

it('puts a bookmark at the first frame that is not before it', () => {
  const rows = [row(10, null), row(20, 10), row(20, 0), row(35, 15)]
  expect(rows.map((r) => at(r, mark(5), mark(15), mark(20), mark(21)))).toEqual([[[5], false], [[15, 20], false], [[], false], [[21], false]])
  expect(at(row(10, null))).toEqual([[], false])
})

it('shows how long a time range is', () => {
  const rows = [row(10, null), row(20, 10), row(30, 10), row(40, 10)]
  expect(rows.map((r) => at(r, mark(12, 30)))).toEqual([[[], false], [[12], false], [[], true], [[], false]])
})

it('needs the exact time in fixed position', () => {
  expect(at(row(20), mark(20), mark(19))).toEqual([[20], false])
})

it('tells what a double click does', () => {
  expect(markText([mark(2e9, 3e9)], true)).toBe('2.000000 s to 3.000000 s  Door opens\nDouble-click to change it')
  expect(markText([], true)).toMatch('write a comment')
  expect(markText([], false)).toBe('')
})
