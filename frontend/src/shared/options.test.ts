import { expect, it } from 'vitest'
import { groupsIn, type Option, optionsWith } from './options'

const all: Option[] = [
  { id: '1', title: 'The assistant chooses' },
  { id: '2', title: '2.4.1', about: '30 Dec 2026, 14:05', group: 'Driver assistance' },
  { id: '3', title: '2.4.0', about: '12 Nov 2026, 09:30', group: 'Driver assistance' },
  { id: '4', title: '1.8', tag: 'Draft', group: 'Radar control' },
]
const ids = (some: Option[]) => some.map((x) => x.id)

it('finds options by all words, also those of the heading', () => {
  expect(ids(optionsWith(all, ''))).toEqual(['1', '2', '3', '4'])
  expect(ids(optionsWith(all, ' 2.4 DRIVER '))).toEqual(['2', '3'])
  expect(ids(optionsWith(all, 'nov assistance'))).toEqual(['3'])
  expect(ids(optionsWith(all, 'draft'))).toEqual(['4'])
  expect(optionsWith(all, 'driver 1.8')).toEqual([])
})

it('puts a heading above those that belong together, and goes on counting', () => {
  expect(groupsIn(all).map((g) => [g.name, g.first, ids(g.some)])).toEqual([['', 0, ['1']], ['Driver assistance', 1, ['2', '3']], ['Radar control', 3, ['4']]])
  expect(groupsIn([])).toEqual([])
})
