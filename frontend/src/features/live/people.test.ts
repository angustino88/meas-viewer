import { expect, it } from 'vitest'
import { initials, personColors } from './people'

it('gives everyone a color of their own, the same in every window', () => {
  const names = ['Ann', 'Bob', 'Cem', 'Dana', 'Eve', 'Finn', 'Gus', 'Hoa']
  const colors = personColors(names)
  expect(new Set(colors.values()).size).toBe(8)
  expect(personColors([...names])).toEqual(colors)
  for (const name of names) expect(personColors([name]).get(name)).toMatch(/^var\(--person-[1-8]\)$/)
  expect(colors.get('Ann')).toBe(personColors(['Ann']).get('Ann')) // also alone, or in another session
})

it('has one color for two windows of a person, and goes on when there are more people than colors', () => {
  expect(personColors(['Ann', 'Ann']).size).toBe(1)
  const many = personColors(Array.from({ length: 50 }, (_, i) => `Person ${i}`))
  expect(many.size).toBe(50)
  expect(new Set(many.values()).size).toBe(8)
})

it('shortens a name to its initials', () => {
  expect(['Ann Example', 'Ann', 'Ann von Example (AB/CDE)', 'émile zola', ' ', ''].map(initials)).toEqual(['AE', 'A', 'AE', 'ÉZ', '?', '?'])
})
