import { expect, it, vi } from 'vitest'
import { aim } from './watch'

vi.mock('../../api/client', () => ({ api: {}, ApiError: Error }))

const video = { start_ns: 0, duration_ns: 60e9 }

it('shows the time of the probe while nothing plays', () => {
  expect(aim(12.5e9, video, 3, null)).toEqual({ place: 'inside', seek: 12.5, rate: null })
  expect(aim(12.5e9, video, 12.5004, null).seek).toBeNull() // is there already
})

it('counts from the time at which the video starts', () => {
  expect(aim(12e9, { ...video, start_ns: 2e9 }, 0, null).seek).toBe(10)
  expect(aim(12e9, { ...video, start_ns: -2e9 }, 0, null).seek).toBe(14)
})

it('stands on the first or last picture outside of the video', () => {
  expect(aim(1e9, { ...video, start_ns: 2e9 }, 5, 1)).toEqual({ place: 'before', seek: 0, rate: null })
  const after = aim(80e9, video, 5, 1)
  expect(after).toMatchObject({ place: 'after', rate: null })
  expect(after.seek).toBeCloseTo(59.999, 6)
  expect(aim(60e9, video, 59.999, null)).toEqual({ place: 'inside', seek: null, rate: null })
})

it('lets a playing video run, and corrects small differences by its speed', () => {
  expect(aim(10e9, video, 10, 2)).toEqual({ place: 'inside', seek: null, rate: 2 })
  const late = aim(10.05e9, video, 10, 1)
  expect(late.seek).toBeNull()
  expect(late.rate).toBeCloseTo(1.05, 6)
  expect(aim(9.8e9, video, 10, 1).rate).toBeCloseTo(0.9, 6)
  expect(aim(11e9, video, 10, 1)).toEqual({ place: 'inside', seek: 11, rate: 1 })
  expect(aim(11e9, video, 10, 10).seek).toBeNull() // at ten times the speed that is a tenth of a second
})
