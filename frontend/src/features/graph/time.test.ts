import { expect, it } from 'vitest'
import { digitsFor, timeTicks, toTime, toX } from './time'

it('chooses round steps that leave room for the labels', () => {
  expect(timeTicks({ start: 0, end: 120e9 }, 1000, 100)).toEqual({
    step: 20e9, ticks: [0, 20e9, 40e9, 60e9, 80e9, 100e9, 120e9],
  })
  for (const span of [100, 12_345, 7e6, 3.3e9, 86_400e9]) {
    const view = { start: 5_000_000_123, end: 5_000_000_123 + span }
    const { step, ticks } = timeTicks(view, 900)
    expect((step / span) * 900).toBeGreaterThanOrEqual(Math.min(84, 900 / span))
    expect(ticks.every((t) => Number.isInteger(t) && t >= view.start && t <= view.end)).toBe(true)
  }
})

it('shows as many decimals as the step needs', () => {
  expect([20e9, 1e9, 5e8, 1e6, 2e3, 1].map(digitsFor)).toEqual([0, 0, 1, 3, 6, 9])
})

it('converts between pixels and time', () => {
  const view = { start: 1000, end: 3000 }
  expect(toX(1500, view, 400)).toBe(100)
  expect(toTime(100, view, 400)).toBe(1500)
})
