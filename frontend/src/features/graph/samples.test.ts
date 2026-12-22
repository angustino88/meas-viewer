import { expect, it } from 'vitest'
import { nearestSample, showsSamples } from './samples'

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

it('shows sample points only when all of them are there and fit', () => {
  expect(showsSamples({ reduced: false, samples: 100 }, 1000)).toBe(true)
  expect(showsSamples({ reduced: false, samples: 500 }, 1000)).toBe(false)
  expect(showsSamples({ reduced: true, samples: 100 }, 1000)).toBe(false)
})
