import { expect, it } from 'vitest'
import { goodSpeed, lengthOf, speedsFor } from './videoOptions'

const range = (seconds: number) => ({ start: 5e9, end: 5e9 + seconds * 1e9 })

it('is as fast as recorded, unless the video would be very short or long', () => {
  expect([3, 20, 60].map((s) => goodSpeed(range(s)))).toEqual([1, 1, 1])
  expect(lengthOf(range(goodSpeed(range(3600)) * 20), goodSpeed(range(3600)))).toBeCloseTo(20)
  for (const s of [0.00002, 0.01, 1, 120, 3600, 36_000]) {
    const length = lengthOf(range(s), goodSpeed(range(s)))
    expect(length).toBeGreaterThan(5)
    expect(length).toBeLessThan(80)
  }
})

it('offers only speeds that give a video of a useful length', () => {
  expect(speedsFor(range(10))).toEqual([0.01, 0.1, 0.25, 0.5, 1, 2, 5, 10, 20])
  expect(speedsFor(range(0))).toEqual([])
  expect(goodSpeed(range(0))).toBe(1)
})
