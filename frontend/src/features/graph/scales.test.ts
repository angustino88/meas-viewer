import { beforeEach, expect, it } from 'vitest'
import { useWorkspace } from '../workspace/store'
import { extremes, rangeFor, scaleKey, shownAxes, ticksBetween } from './scales'

const slow = { t_ns: [0, 1000, 2000], values: [30, 31, 35] }
const auto = () => rangeFor('p', 'unit:degC', () => [slow])(undefined as never, 0, 0, 'unit:degC')

beforeEach(() => {
  useWorkspace.getState().reset()
  useWorkspace.getState().setDuration(2000)
})

it('includes the samples around the view', () => {
  expect(extremes(slow, { start: 1200, end: 1400 })).toEqual([31, 35])
  expect(extremes({ t_ns: [0, 1], values: [null, null] }, { start: 0, end: 1 })).toEqual([])
})

it('keeps the line of a slow signal visible between two of its samples', () => {
  useWorkspace.getState().setView({ start: 1200, end: 1400 })
  const [min, max] = auto()
  expect(min).toBeLessThan(31)
  expect(max).toBeGreaterThan(35)
  expect(max! - min!).toBeLessThan(6)
})

it('uses the range set by hand', () => {
  useWorkspace.getState().setY('p|unit:degC', [1, 2])
  expect(auto()).toEqual([1, 2])
})

it('always shows the axis of the selected signal', () => {
  const keys = ['a', 'b', 'c', 'd', 'e', 'f']
  expect(shownAxes(['a', 'b'], 'b')).toEqual(['a', 'b'])
  expect(shownAxes(keys, 'b')).toEqual(['a', 'b', 'c', 'd'])
  expect(shownAxes(keys, 'f')).toEqual(['a', 'b', 'c', 'f'])
  expect(shownAxes(keys, undefined)).toEqual(['a', 'b', 'c', 'd'])
})

it('stacks signals without overlap, the first one on top', () => {
  const range = (index: number) => rangeFor('p', 'band:x', () => [slow], { index, count: 4, state: false })(undefined as never, 0, 0, '')
  const [low, high] = auto() as [number, number]
  range(0) // each one fills a quarter
  for (const index of [0, 1, 2, 3]) {
    const [min, max] = range(index) as [number, number]
    expect((max - high) / (max - min)).toBeCloseTo(index / 4)
    expect((low - min) / (max - min)).toBeCloseTo((3 - index) / 4)
  }
})

it('gives stacked signals their own axis', () => {
  const s = { id: 'a', unit: 'V', discrete: false, value_table: null }
  expect(scaleKey(s)).toBe('unit:V')
  expect(scaleKey(s, ['b'])).toBe('unit:V')
  expect(scaleKey(s, ['b', 'a'])).toBe('band:a')
})

it('finds round axis values', () => {
  expect(ticksBetween(0.3, 4.2, 100, 24)).toEqual([1, 2, 3, 4])
  expect(ticksBetween(0, 0.4, 100, 24, true)).toEqual([0])
  expect(ticksBetween(1, 1, 100, 24)).toEqual([])
  expect(ticksBetween(3, 70, 100, 20, true, [1, 2, 4, 8, 16, 32])).toEqual([16, 32, 48, 64])
  expect(ticksBetween(0, 100, 100, 20, true, [1, 2])).toEqual([])
})
