import { expect, test } from 'vitest'
import { inLine, shortLine } from './authors'

test('names the people who made the tool', () => {
  expect(shortLine(['Ann'])).toBe('Ann')
  expect(shortLine(['Ann, Testing', 'Bob'])).toBe('Ann, Testing · Bob')
  expect(shortLine(['A', 'B', 'C', 'D'])).toBe('A · B · C · D') // "and 1 more" would not be shorter
  expect(shortLine(['A', 'B', 'C', 'D', 'E'])).toBe('A · B · C and 2 more')
  expect(inLine(['A', 'B', 'C', 'D', 'E'])).toBe('A · B · C · D · E')
})
