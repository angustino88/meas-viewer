import { expect, it } from 'vitest'
import { BRAKING, DRIVE, isBraking, LAP, LAP_LENGTH, momentAt, sampleAt } from './drive'

it('is a drive that could have been recorded', () => {
  for (const m of DRIVE) {
    expect(Object.values(m).every(Number.isFinite)).toBe(true)
    expect(m.speed).toBeGreaterThan(10)
    expect(m.speed).toBeLessThan(115)
    expect(m.rpm).toBeGreaterThan(650)
    expect(m.rpm).toBeLessThan(3000)
    expect(Math.min(m.wheel, m.pressure)).toBeGreaterThanOrEqual(0)
  }
  expect(momentAt(BRAKING.end).speed).toBeLessThan(momentAt(BRAKING.start).speed / 2)
  expect([isBraking(BRAKING.start + 1), isBraking(BRAKING.start - 1), isBraking(BRAKING.start + 1 - LAP)]).toEqual([true, false, true])
})

it('goes on without a jump after a lap', () => {
  const [last, next] = [sampleAt(DRIVE.length - 1), sampleAt(DRIVE.length)]
  expect(Math.abs(next.speed - last.speed)).toBeLessThan(1)
  expect(Math.abs(next.rpm - last.rpm)).toBeLessThan(150)
  expect(next.way).toBeCloseTo(LAP_LENGTH)
  for (let i = -DRIVE.length; i < DRIVE.length; i++) expect(sampleAt(i + 1).way).toBeGreaterThan(sampleAt(i).way)
})
