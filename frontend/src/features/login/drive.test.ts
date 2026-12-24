import { expect, it } from 'vitest'
import { BRAKING, curve, DRIVE, framesAt, LENGTH, momentAt, phases } from './drive'

it('is a drive that could have been recorded', () => {
  expect(DRIVE.at(-1)!.t).toBeCloseTo(LENGTH)
  for (const m of DRIVE) {
    expect(Object.values(m).every((v) => typeof v === 'boolean' || Number.isFinite(v))).toBe(true)
    expect(Math.min(m.speed, m.left, m.right, m.pressure)).toBeGreaterThanOrEqual(0)
    expect(m.rpm).toBeGreaterThan(650)
    expect(m.rpm).toBeLessThan(3000)
    expect(Math.abs(m.accel)).toBeLessThan(9)
    expect(m.gap).toBeGreaterThan(5)
  }
  expect(phases((m) => m.gear).map((p) => p.value).slice(0, 9)).toEqual([1, 2, 3, 4, 5, 4, 3, 2, 3])
  expect(momentAt(BRAKING.end).speed).toBeLessThan(momentAt(BRAKING.start).speed / 2)
  expect(momentAt(BRAKING.end).speed).toBeGreaterThan(10)
  expect([momentAt(-5), momentAt(1e6)]).toEqual([DRIVE[0], DRIVE.at(-1)])
})

it('has the phases of a state one after the other', () => {
  const brake = phases((m) => m.braking)
  expect(brake.map((p) => p.value)).toEqual([false, true, false])
  expect(brake[1]!.from).toBeCloseTo(BRAKING.start)
  expect(brake[1]!.to).toBe(brake[2]!.from)
})

it('writes the values into frames', () => {
  const [, motion] = framesAt(20)
  expect(motion!.bytes).toHaveLength(8)
  expect(parseInt(motion!.bytes[0]!.hex + motion!.bytes[1]!.hex, 16) / 100).toBeCloseTo(momentAt(20).speed, 1)
  expect(curve((m) => m.speed, (t) => t, (v) => v)).not.toMatch('NaN')
})
