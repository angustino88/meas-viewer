import { expect, it } from 'vitest'
import { numbersOf, statisticsTable } from './statistics'

const result = { id: 'a', status: 'ready', min: 0, max: 1, mean: 0.5, rms: 0.7, deviation: 0.5, count: 4, invalid: 0 } as never
const signal = { name: 'Lamp', unit: 'V' } as never

it('has no mean of states, and writes their names', () => {
  expect(numbersOf({ result, states: null })).toEqual([0, 1, 0.5, 0.7, 0.5])
  expect(numbersOf({ result: null, states: null })).toEqual([null, null, null, null, null])
  expect(statisticsTable([{ signal, result, states: { 0: 'Off', 1: 'On' } }])[1]).toEqual(['Lamp', 'V', 'Off', 'On', null, null, null, 4, 0])
  expect(statisticsTable([{ signal, result, states: null }])[1]).toEqual(['Lamp', 'V', 0, 1, 0.5, 0.7, 0.5, 4, 0])
})
