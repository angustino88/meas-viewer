import { expect, it } from 'vitest'
import type { SignalInfo } from '../../api/types'
import { namesIn } from './formula'
import { arrange, fill, freeName, QUICK } from './quick'

const signal = (name: string, unit = '') => ({ id: `id-${name}-${unit}`, name, unit }) as SignalInfo
const quick = (id: string) => QUICK.find((q) => q.id === id)!

it('writes the formula of a counter from its range', () => {
  const alive = signal('Alive[1]')
  expect(fill(quick('counter'), [alive], { low: '0', high: '14' })).toEqual({ name: 'Alive_1_wrong', unit: '', formula: 'delta(Alive_1) % 15 != 1', inputs: { Alive_1: alive.id } })
  expect(fill(quick('counter'), [alive], { low: '1', high: '15' })).toMatchObject({ formula: 'delta(Alive_1) % 15 != 1' })
})

it('says what is missing', () => {
  expect(fill(quick('timeout'), [null], { time: '0.1' })).toBe('Choose a signal.')
  expect(fill(quick('power'), [signal('n')], {})).toBe('Choose a signal for “Torque in Nm”.')
  expect(fill(quick('timeout'), [signal('n')], { time: '' })).toBe('Enter a number for “Longer than”.')
  expect(fill(quick('timeout'), [signal('n')], { time: '0' })).toBe('Enter a number for “Longer than”.')
  expect(fill(quick('limits'), [signal('n')], { low: '5', high: '5' })).toContain('must be lower')
})

it('takes numbers with a comma, and negative ones', () => {
  expect(fill(quick('limits'), [signal('T')], { low: '-40', high: '1,5' })).toMatchObject({ formula: 'T < -40 or T > 1.5' })
})

it('knows the unit of a speed', () => {
  const formula = (id: string, unit: string) => (fill(quick(id), [signal('v', unit)], {}) as { formula: string }).formula
  expect(['km/h', 'm/s', 'mph', ''].map((u) => formula('distance', u))).toEqual(['integral(v) / 3600', 'integral(v) / 1000', 'integral(v) * 1.609344 / 3600', 'integral(v) / 3600'])
  expect(formula('acceleration', 'm/s')).toBe('derivative(v)')
})

it('tells signals with the same name apart', () => {
  expect(fill(quick('differ'), [signal('v', 'a'), signal('v', 'b')], { step: '2' })).toMatchObject({ formula: 'abs(v - v_2) > 2', inputs: { v: 'id-v-a', v_2: 'id-v-b' } })
})

it('only uses the signals that were chosen', () => {
  for (const q of QUICK) {
    const filled = fill(q, q.signals.map((_, i) => signal(`s${i}`)), Object.fromEntries(q.numbers.map((n, i) => [n.key, String(i + 1)])))
    expect(typeof filled, q.id).toBe('object')
    if (typeof filled === 'object') expect(namesIn(filled.formula).sort(), q.id).toEqual(q.signals.map((_, i) => `s${i}`))
  }
})

it('puts signals where their unit belongs', () => {
  const [n, m, other] = [signal('n', 'rpm'), signal('M', 'Nm'), signal('x', '%')]
  expect(arrange(quick('power'), [m, n])).toEqual([n, m])
  expect(arrange(quick('power'), [m])).toEqual([null, m])
  expect(arrange(quick('power'), [other, n])).toEqual([n, other])
  expect(arrange(quick('differ'), [m, n])).toEqual([m, n])
})

it('finds a free name', () => {
  expect(freeName('a', new Set(['a', 'a_2']))).toBe('a_3')
})
