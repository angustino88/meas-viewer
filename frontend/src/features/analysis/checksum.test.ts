import { expect, it } from 'vitest'
import type { Group } from '../../api/types'
import { chosenBy, isNamed, useFor, withAlgorithm, withoutAlgorithm, withUse } from './checksum'

const use = (message: string, signal: string, algorithm = 'A') => ({ message, signal, algorithm, values: {}, first: null, last: null })
const groups = [['Engine', 'CRC'], ['EngineStatus', 'CRC', 'CRC_2', 'Speed'], ['Brake', 'Brake_Chk']].map(([name, ...signals]) => ({ kind: 'decoded', name, signals: signals.map((s) => ({ name: s })) })) as Group[]

it('takes a name without a wildcard as the whole name', () => {
  expect([isNamed('crc', 'CRC'), isNamed('CRC', 'CRC_2'), isNamed('CRC*', 'CRC_2'), isNamed('*_Chk', 'Brake_Chk')]).toEqual([true, false, true, true])
})

it('finds the signals and what is chosen for them as the backend does', () => {
  expect(chosenBy(use('', 'CRC'), groups)).toEqual(['Engine.CRC', 'EngineStatus.CRC'])
  expect(chosenBy(use('Engine', 'CRC*'), groups)).toEqual(['Engine.CRC'])
  const uses = [use('Engine*', 'CRC', '1'), use('', 'CRC', '2')]
  expect(useFor(uses, 'EngineStatus', 'CRC')?.algorithm).toBe('1')
  expect(useFor(uses, 'Brake', 'CRC')?.algorithm).toBe('2')
  expect(useFor(uses, 'Brake', 'Speed')).toBeNull()
})

it('replaces the algorithm of a signal, and puts a new one first', () => {
  const [a, b] = [use('Engine', 'CRC', '1'), use('', 'CRC', '2')]
  expect(withUse([a, b], b, use('', 'CRC', '3')).map((u) => u.algorithm)).toEqual(['3', '1'])
  expect(withUse([a, b], null, use('engine', 'crc', '3')).map((u) => u.algorithm)).toEqual(['3', '2'])
  expect(withUse([a, b], a, null)).toEqual([b])
})

it('adds, renames and removes algorithms together with their uses', () => {
  const empty = { algorithms: [], uses: [use('', 'CRC', 'E2E P01')] }
  const one = withAlgorithm(empty, null, { name: 'A', formula: '1' })
  expect(one.algorithms).toEqual([{ name: 'A', formula: '1' }])
  const used = { ...one, uses: [use('Engine', 'CRC', 'A'), ...one.uses] }
  const renamed = withAlgorithm(used, 'A', { name: 'B', formula: '2' })
  expect(renamed.algorithms).toEqual([{ name: 'B', formula: '2' }])
  expect(renamed.uses.map((u) => u.algorithm)).toEqual(['B', 'E2E P01'])
  expect(withoutAlgorithm(renamed, 'B')).toEqual(empty)
})
