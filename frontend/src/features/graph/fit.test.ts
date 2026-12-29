import { expect, it } from 'vitest'
import { AXIS, axisWidth, legendLayout } from './fit'

it('leaves the legend as it is when all values are short', () => {
  for (const probes of [0, 1, 2] as const) expect(legendLayout(30, probes, null, 900)).toEqual({ legend: 400, value: 64 })
})

it('gives long texts the room that is there', () => {
  expect(legendLayout(150, 1, null, 900)).toEqual({ legend: 400, value: 166 }) // fits without a wider legend
  const two = legendLayout(120, 2, null, 900)
  expect(two.value).toBe(136)
  expect(two.legend).toBeGreaterThan(400)
  expect(legendLayout(900, 2, null, 900).legend).toBe(580) // but not all of it
  expect(legendLayout(900, 2, null, 450).legend).toBe(450) // in a narrow window
})

it('keeps the width that the user has chosen, and uses all of it', () => {
  expect(legendLayout(300, 1, 700, 900)).toEqual({ legend: 700, value: 316 })
  expect(legendLayout(300, 2, 700, 900).value).toBeGreaterThan(legendLayout(300, 2, 500, 900).value)
  expect(legendLayout(300, 2, 200, 900)).toEqual({ legend: 200, value: 64 })
})

it('makes Y axes wider for texts, unless there are many', () => {
  expect(axisWidth(0, 1)).toBe(AXIS)
  expect(axisWidth(140, 1)).toBe(133)
  expect(axisWidth(900, 1)).toBe(170)
  expect(axisWidth(900, 2)).toBe(110)
  expect(axisWidth(900, 4)).toBe(AXIS)
})

it('does not cut the names of signals while there is room', () => {
  const [short, long] = [legendLayout(30, 2, null, 900, 90), legendLayout(30, 2, null, 900, 200)]
  expect(short.legend).toBe(400)
  expect(long.legend - short.legend).toBeGreaterThan(20)
  expect(legendLayout(30, 2, null, 900, 5000).legend).toBeLessThanOrEqual(580)
  expect(legendLayout(30, 2, null, 380, 200).legend).toBe(400) // as before in a small window
})

it('leaves more for the curves when the source code is next to them', () => {
  const { legend } = legendLayout(60, 1, null, 270, 90, 200)
  expect(legend).toBeGreaterThanOrEqual(200)
  expect(legend).toBeLessThanOrEqual(270)
  expect(legendLayout(60, 1, 500, 270, 90, 200).legend).toBe(500) // what the user has dragged counts
})
