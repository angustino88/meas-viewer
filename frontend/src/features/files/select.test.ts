import { expect, it } from 'vitest'
import { toggle } from './select'

const ids = ['a', 'b', 'c', 'd']
it('selects one file, or all up to it with Shift', () => {
  expect([...toggle(new Set(), ids, 'b', true, null, true)]).toEqual(['b'])
  expect([...toggle(new Set(['b']), ids, 'd', true, 'b', false)]).toEqual(['b', 'd'])
  expect([...toggle(new Set(['d']), ids, 'a', true, 'c', true)].sort()).toEqual(['a', 'b', 'c', 'd'])
  expect([...toggle(new Set(ids), ids, 'c', false, 'b', true)]).toEqual(['a', 'd'])
  expect([...toggle(new Set(), ids, 'c', true, 'gone', true)]).toEqual(['c']) // the last one is filtered out
})
