import { expect, test } from 'vitest'
import { kept, type Point, saidBy } from './experience'

const point = (text: string, ...cases: string[]): Point => ({ about: 'common', text, cases })

test('a point names the cases that can be opened', () => {
  expect(saidBy(point('', 'a', 'gone', 'b'), new Map([['a', 'One'], ['b', 'Two']]))).toBe('“One”, “Two”')
})

test('an empty point is not saved', () => {
  expect(kept([point(' '), point(' The plug was loose ', 'a')])).toEqual([point('The plug was loose', 'a')])
})
