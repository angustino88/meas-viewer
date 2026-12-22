import { beforeEach, expect, it } from 'vitest'
import { useWorkspace } from '../workspace/store'
import { extremes, rangeFor, shownAxes } from './scales'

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
