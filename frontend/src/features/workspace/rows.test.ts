import { expect, it } from 'vitest'
import type { Group, SignalInfo } from '../../api/types'
import { createSearch, type SearchMode } from '../../shared/search'
import { listingOf, longest, readItem, toRows } from './rows'

const group = (id: string, names: string[], kind = 'raw') =>
  ({ id, name: id, source: '', kind, sample_count: 1, signals: names.map((name) => ({ id: `${id}.${name}`, name, unit: '' }) as SignalInfo) }) as unknown as Group
const list = (groups: Group[], text = '', mode: SearchMode = 'words', toggled: string[] = []) =>
  toRows(listingOf(groups).sections, text ? listingOf(groups).all.filter((x) => createSearch(text, { mode, matchCase: false, comments: false }).test(readItem(x))) : null, new Set(toggled)).map((r) => (r.type === 'section' ? `[${r.section.name}]` : r.signal.name))

it('lists the signals below their groups, and only what a search finds', () => {
  const groups = [group('Engine', ['Speed', 'Torque']), group('Wheels', ['Speed_FL', 'Slip'])]
  expect(list(groups)).toEqual(['[Engine]', 'Speed', 'Torque', '[Wheels]', 'Speed_FL', 'Slip'])
  expect(list(groups, '', 'words', ['Engine'])).toEqual(['[Engine]', '[Wheels]', 'Speed_FL', 'Slip'])
  expect(list(groups, 'slip', 'words', ['Wheels'])).toEqual(['[Wheels]', 'Slip'])
  expect(list(groups, '^speed$', 'regex')).toEqual(['[Engine]', 'Speed'])
})

it('knows the longest names, for the width of the list', () => {
  const rows = (names: string[], group_ = 'G') => toRows(listingOf([group(group_, names)]).sections, null, new Set())
  expect(longest(rows(['short', 'iiiiiiiiii', 'WWWWWWWWW']))).toEqual(['iiiiiiiiii ', 'WWWWWWWWW '])
  expect(longest(rows(['a'], 'A long name of a group'))).toEqual(['A long name of a group '])
  expect(longest(rows(Array.from({ length: 1000 }, (_, i) => `Signal_${i + 1000}`)))).toHaveLength(20)
  expect(longest([])).toEqual([])
})

it('searches a group with more signals than a function can take arguments', () => {
  const many = Array.from({ length: 500_000 }, (_, i) => `Signal_${i}`)
  expect(list([group('Big', many)], 's')).toHaveLength(500_001)
  expect(list([group('Big', many)], '_49999\\d$', 'regex')).toHaveLength(11)
})
