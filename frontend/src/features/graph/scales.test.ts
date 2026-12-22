import { beforeEach, expect, it } from 'vitest'
import { useWorkspace } from '../workspace/store'
import { neighbours, rangeFor } from './scales'

const slow = { t_ns: [0, 1000, 2000], values: [30, 31, 35] }
const auto = (min: number | null, max: number | null) =>
  rangeFor('p', 'unit:degC', () => [slow])(undefined as never, min as number, max as number, 'unit:degC')

beforeEach(() => {
  useWorkspace.getState().reset()
  useWorkspace.getState().setDuration(2000)
})

it('finds the samples around the view', () => {
  expect(neighbours(slow, { start: 1200, end: 1400 })).toEqual([31, 35])
  expect(neighbours(slow, { start: 0, end: 2000 })).toEqual([30, 35])
  expect(neighbours({ t_ns: [], values: [] }, { start: 0, end: 1 })).toEqual([null, null])
})

it('keeps the line of a slow signal visible between two of its samples', () => {
  useWorkspace.getState().setView({ start: 1200, end: 1400 })
  const [min, max] = auto(null, null)
  expect(min).toBeLessThan(31)
  expect(max).toBeGreaterThan(35)
  expect(max! - min!).toBeLessThan(6)
})

it('uses the range set by hand', () => {
  useWorkspace.getState().setY('p|unit:degC', [1, 2])
  expect(auto(30, 35)).toEqual([1, 2])
})
