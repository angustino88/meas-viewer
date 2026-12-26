import { beforeEach, expect, it } from 'vitest'
import type { Bookmark } from '../../api/types'
import { useWorkspace } from '../workspace/store'
import { showBookmark, spread, toFlags } from './bookmarks'

const mark = (start_ns: number, end_ns = start_ns): Bookmark => ({ id: String(start_ns), start_ns, end_ns, text: 'x', updated_at: '' })
const s = () => useWorkspace.getState()
const S = 1e9

beforeEach(() => { s().reset(); s().setDuration(100 * S) })

it('gives every bookmark a flag, and one to those that are too close', () => {
  const flags = toFlags([mark(0, 15), mark(5), mark(30), mark(31), mark(95)], { start: 10, end: 90 }, 800)
  expect(flags.map((f) => [f.bookmarks.map((b) => b.start_ns), f.x, f.room])).toEqual([[[0], 0, 200], [[30, 31], 200, 600]])
})

it('moves the view to a bookmark only when it is needed', () => {
  s().rescale({ view: { start: 10 * S, end: 20 * S } })
  showBookmark(mark(12 * S))
  expect(s()).toMatchObject({ view: { start: 10 * S, end: 20 * S }, probes: { p1: 12 * S, p2: 75 * S } })
  showBookmark(mark(50 * S))
  expect(s().view).toEqual({ start: 45 * S, end: 55 * S })
  s().setProbeCount(2)
  showBookmark(mark(60 * S, 64 * S))
  expect(s().probes).toEqual({ p1: 60 * S, p2: 64 * S })
})

it('zooms in on several bookmarks, also when all are at the same time', () => {
  spread([mark(40 * S), mark(42 * S)])
  expect(s().view).toEqual({ start: 39.5 * S, end: 42.5 * S })
  spread([mark(80 * S), mark(80 * S)])
  expect(s().probes!.p1).toBe(80 * S)
})
