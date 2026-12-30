import { expect, it } from 'vitest'
import { filtersSet, NO_FILTER } from './state'

it('counts the filters of its menu only', () => {
  expect(filtersSet(NO_FILTER, false)).toBe(0)
  expect(filtersSet({ ...NO_FILTER, search: 'Vehicle*', channel: 1 }, false)).toBe(0) // these have fields of their own
  const all = { ...NO_FILTER, direction: 'rx', errorsOnly: true, changed: 'data' } as const
  expect(filtersSet(all, false)).toBe(3)
  expect(filtersSet(all, true)).toBe(2) // what changes does not count in fixed position
})
