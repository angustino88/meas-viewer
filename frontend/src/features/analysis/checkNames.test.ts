import { expect, it } from 'vitest'
import type { Group } from '../../api/types'
import { namedSignals, readNames } from './checkNames'

const group = (kind: string, ...names: string[]) => ({ kind, signals: names.map((name) => ({ name })) }) as Group
const groups = [group('decoded', 'ACC_HeartBeat', 'HeartBeat_2', 'E2E_Check', 'Speed'), group('decoded', 'E2E_Check'), group('computed', 'HeartBeat_wrong')]
const find = (counters: string[], checksums: string[] = []) => namedSignals({ counters, checksums }, groups)

it('reads one name per line', () => {
  expect(readNames(' HeartBeat \n\nE2E*Cnt, Toggle\nHeartBeat')).toEqual(['HeartBeat', 'E2E*Cnt', 'Toggle'])
})

it('finds the signals of the DBC like the signal search', () => {
  expect(find(['heartbeat']).counters).toEqual(['ACC_HeartBeat', 'HeartBeat_2'])
  expect(find(['HeartBeat*']).counters).toEqual(['HeartBeat_2'])
  expect(find(['*HeartBeat']).counters).toEqual(['ACC_HeartBeat'])
  expect(find([], ['e2e_c']).checksums).toEqual(['E2E_Check'])
  expect(find(['E2E'], ['Check', 'Speed'])).toEqual({ counters: ['E2E_Check'], checksums: ['Speed'] })
})
