import { expect, it } from 'vitest'
import { hasPoints, nearestSample, pointRadius } from './samples'

const data = { t_ns: [100, 200, 300, 900], values: [1, null, 3, 4], index: [50, 51, 52, 80], reduced: true }

it('finds the closest sample', () => {
  const at = (t: number) => nearestSample(data, t)!.index
  expect([0, 100, 149, 150, 151, 299, 601, 5000].map(at)).toEqual([50, 50, 50, 50, 51, 52, 80, 80])
  expect(nearestSample({ ...data, t_ns: [] }, 5)).toBeNull()
})

it('reports invalid samples and only real sample distances', () => {
  expect(nearestSample(data, 210)).toEqual({ t: 200, value: null, index: 51, gap: 100 })
  expect(nearestSample(data, 900)!.gap).toBeNull() // samples 53 to 79 are not drawn
  expect(nearestSample(data, 100)!.gap).toBeNull()
})

it('draws sample points only when all of them are there and fit', () => {
  const radius = (samples: number, reduced = false) => pointRadius({ reduced, samples }, 1000)
  expect(radius(100)).toBe(3.5)
  expect(radius(300)).toBe(2) // smaller, so that they stay apart
  expect(radius(500)).toBe(0)
  expect(radius(100, true)).toBe(0)
  expect(radius(0)).toBe(0)
})

it('gives the points to the selected signals, unless a signal says otherwise', () => {
  const signal = (id: string, marks: 'selected' | 'always' | 'never' = 'selected') => ({ id, style: { marks } })
  expect(hasPoints(signal('a'), ['a', 'b'])).toBe(true)
  expect(hasPoints(signal('c'), ['a', 'b'])).toBe(false)
  expect(hasPoints(signal('c'), [])).toBe(true)
  expect(hasPoints(signal('c', 'always'), ['a'])).toBe(true)
  expect(hasPoints(signal('a', 'never'), ['a'])).toBe(false)
})
