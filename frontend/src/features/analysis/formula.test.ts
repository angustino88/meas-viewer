import { expect, it } from 'vitest'
import type { Group, SignalInfo } from '../../api/types'
import { aliasOf, nameFor, namesIn, resolveInputs } from './formula'

const signal = (id: string, name: string, kind = 'numeric') => ({ id, name, kind }) as SignalInfo
const group = (...signals: SignalInfo[]) => ({ sample_count: 5, signals }) as unknown as Group

it('makes names that a formula can use', () => {
  expect(['EngineSpeed', 'XCP: n[rpm]', '2ndGear', 'max', 'lambda', '°C', 'Öl'].map(aliasOf)).toEqual(['EngineSpeed', 'XCP_n_rpm', '_2ndGear', 'max_', 'lambda_', 'C', 'l'])
  expect(aliasOf('°')).toBe('signal')
})

it('gives signals with the same name different names', () => {
  expect(nameFor(signal('b', 'n'), { n: 'a' })).toBe('n_2')
  expect(nameFor(signal('c', 'n'), { n: 'a', n_2: 'b' })).toBe('n_3')
  expect(nameFor(signal('a', 'n'), { speed: 'a' })).toBe('speed')
})

it('finds the names of signals, not functions or numbers', () => {
  expect(namesIn('where(n > 1e3 and not Brake, mean(M, 0.5) * n, 2e-3 * pi)')).toEqual(['n', 'Brake', 'M'])
})

it('looks up typed names, and asks when a name is not unique', () => {
  const groups = [group(signal('a', 'Speed'), signal('b', 'Torque')), group(signal('c', 'Speed'), signal('t', 'Text', 'text'))]
  expect(resolveInputs('Torque * 2', {}, groups)).toEqual({ inputs: { Torque: 'b' }, problem: null })
  expect(resolveInputs('Speed * 2', {}, groups).problem).toContain('2 signals Speed')
  expect(resolveInputs('Speed * 2', { Speed: 'c', unused: 'a' }, groups)).toEqual({ inputs: { Speed: 'c' }, problem: null })
  expect(resolveInputs('Text + Nothing', {}, groups).problem).toBe('There is no signal Text.')
  expect(resolveInputs('Torque + 1', {}, groups, 'b').problem).toBe('There is no signal Torque.') // not from itself
})
