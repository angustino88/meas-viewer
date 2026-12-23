import { expect, it } from 'vitest'
import { createSearch } from './search'

const names = ['EngineSpeed', 'VehicleSpeed', 'Engine_Torque', 'ABS_Wheel1', 'ABS_Wheel12']
const found = (text: string, regex: boolean) => { const { test } = createSearch(text, regex); return names.filter((n) => test(n, 'Chassis 10ms')) }

it('finds words in any order, also in the group', () => {
  expect(found('speed eng', false)).toEqual(['EngineSpeed'])
  expect(found('chassis torque', false)).toEqual(['Engine_Torque'])
  expect(found('^engine', false)).toEqual([])
  expect(found('  ', false)).toEqual(names)
})

it('finds names by a regular expression', () => {
  expect(found('^engine', true)).toEqual(['EngineSpeed', 'Engine_Torque'])
  expect(found('speed$', true)).toEqual(['EngineSpeed', 'VehicleSpeed'])
  expect(found('wheel\\d$', true)).toEqual(['ABS_Wheel1'])
  expect(found('^(vehicle|abs).*(speed|2)$', true)).toEqual(['VehicleSpeed', 'ABS_Wheel12'])
  expect(found('chassis', true)).toEqual([]) // the name only
})

it('says why a regular expression is not valid, and finds nothing', () => {
  const search = createSearch('wheel(', true)
  expect(search.error).toBe('Not a valid regular expression: Unterminated group')
  expect(names.some((n) => search.test(n))).toBe(false)
  expect(createSearch('wheel(', false).error).toBeNull()
})
