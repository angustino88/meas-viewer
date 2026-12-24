import { expect, it } from 'vitest'
import { BRAKING, curve, DRIVE, LENGTH, momentAt } from './drive'

it('is a drive that could have been recorded', () => {
  expect(DRIVE.at(-1)!.t).toBeCloseTo(LENGTH)
  for (const [i, m] of DRIVE.entries()) {
    expect(m.speed).toBeGreaterThanOrEqual(0)
    expect(m.rpm).toBeGreaterThanOrEqual(800)
    expect(m.rpm).toBeLessThan(3000)
    expect(m.gap).toBeGreaterThan(5)
    if (i) expect(Math.abs(m.gear - DRIVE[i - 1]!.gear)).toBeLessThanOrEqual(1)
  }
  expect(momentAt(BRAKING.start)).toMatchObject({ gear: 5, braking: true })
  expect(momentAt(BRAKING.end).speed).toBeLessThan(momentAt(BRAKING.start).speed / 2)
  expect(momentAt(BRAKING.end).speed).toBeGreaterThan(10)
  expect([momentAt(-5), momentAt(1e6)]).toEqual([DRIVE[0], DRIVE.at(-1)])
})

it('draws states as steps', () => {
  const gears = curve((m) => m.gear, (t) => t, (v) => v, true)
  expect(gears).toMatch(/^M0\.0 1\.0H[\d.]+V2\.0H/)
  expect(gears).not.toMatch('L')
  expect(gears).toMatch(/H54\.0V\d\.0$/)
})
