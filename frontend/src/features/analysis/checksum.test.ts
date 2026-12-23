import { expect, it } from 'vitest'
import type { Group } from '../../api/types'
import { chosenBy, formulaFor, isNamed, withFormula } from './checksum'

const rule = (message: string, signal: string, formula = 'sum(data)') => ({ message, signal, formula })
const groups = [['Engine', 'CRC'], ['EngineStatus', 'CRC', 'CRC_2', 'Speed'], ['Brake', 'Brake_Chk']].map(([name, ...signals]) => ({ kind: 'decoded', name, signals: signals.map((s) => ({ name: s })) })) as Group[]

it('takes a name without a wildcard as the whole name', () => {
  expect([isNamed('crc', 'CRC'), isNamed('CRC', 'CRC_2'), isNamed('CRC*', 'CRC_2'), isNamed('*_Chk', 'Brake_Chk')]).toEqual([true, false, true, true])
})

it('finds the signals and the formula as the backend does', () => {
  expect(chosenBy(rule('', 'CRC'), groups)).toEqual(['Engine.CRC', 'EngineStatus.CRC'])
  expect(chosenBy(rule('Engine', 'CRC*'), groups)).toEqual(['Engine.CRC'])
  const rules = [rule('Engine*', 'CRC', '1'), rule('', 'CRC', '2')]
  expect(formulaFor(rules, 'EngineStatus', 'CRC')?.formula).toBe('1')
  expect(formulaFor(rules, 'Brake', 'CRC')?.formula).toBe('2')
  expect(formulaFor(rules, 'Brake', 'Speed')).toBeNull()
})

it('replaces the formula of a signal, and puts a new one first', () => {
  const [a, b] = [rule('Engine', 'CRC', '1'), rule('', 'CRC', '2')]
  expect(withFormula([a, b], b, rule('', 'CRC', '3')).map((f) => f.formula)).toEqual(['3', '1'])
  expect(withFormula([a, b], null, rule('engine', 'crc', '3')).map((f) => f.formula)).toEqual(['3', '2'])
  expect(withFormula([a, b], a, null)).toEqual([b])
})
