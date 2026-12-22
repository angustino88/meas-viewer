import { expect, it } from 'vitest'
import { distance, span, trace } from './curve'

// One pixel is one nanosecond, and one value step is one pixel from the bottom.
const frame = { view: { start: 0, end: 100 }, min: 0, max: 100, width: 100, height: 100 }
const record = (data: Parameters<typeof trace>[1], stepped: boolean, view = frame.view) => {
  const calls: string[] = []
  trace({ moveTo: (x, y) => calls.push(`M${x},${y}`), lineTo: (x, y) => calls.push(`L${x},${y}`) }, data, stepped, { ...frame, view })
  return calls.join(' ')
}

it('draws lines, steps and gaps', () => {
  const data = { t_ns: [0, 10, 20, 30, 40], values: [0, 50, null, 20, 30] }
  expect(record(data, false)).toBe('M0,100 L10,50 M30,80 L40,70')
  expect(record(data, true)).toBe('M0,100 L10,100 L10,50 M30,80 L40,80 L40,70')
})

it('only uses the samples around the view', () => {
  const t_ns = Array.from({ length: 1000 }, (_, i) => i * 10)
  expect(span({ t_ns, values: [] }, { start: 505, end: 525 })).toEqual([50, 53])
  expect(span({ t_ns: [], values: [] }, { start: 0, end: 1 })).toEqual([0, -1])
})

it('measures the distance to the curve, not to its samples', () => {
  const slow = { t_ns: [0, 100], values: [0, 100] } // a diagonal, with samples only at the ends
  expect(distance(slow, false, frame, 50, 50, 5)).toBeCloseTo(0)
  expect(distance(slow, false, frame, 50, 40, 5)).toBeCloseTo(Math.SQRT1_2 * 10)
  expect(distance(slow, true, frame, 50, 100, 5)).toBeCloseTo(0) // as a state it stays at 0
  expect(distance(slow, true, frame, 100, 50, 5)).toBeCloseTo(0) // until the vertical step
})

it('does not count the line across a gap, only the samples beside it', () => {
  const gap = { t_ns: [0, 10, 50, 90, 100], values: [50, 50, null, 50, 50] }
  expect(distance(gap, false, frame, 50, 50, 5)).toBe(40)
})
