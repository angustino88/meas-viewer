import { expect, it } from 'vitest'
import type { Group, SignalInfo } from '../../api/types'
import { createSearch } from '../../shared/search'
import { toRows } from './rows'

const group = (id: string, names: string[], kind = 'raw') =>
  ({ id, name: id, source: '', kind, sample_count: 1, signals: names.map((name) => ({ id: `${id}.${name}`, name, unit: '' }) as SignalInfo) }) as unknown as Group
const list = (groups: Group[], text = '', regex = false, toggled: string[] = []) =>
  toRows(groups, null, createSearch(text, regex), new Set(toggled)).map((r) => (r.type === 'section' ? `[${r.section.name}]` : r.signal.name))

it('lists the signals below their groups, and only what a search finds', () => {
  const groups = [group('Engine', ['Speed', 'Torque']), group('Wheels', ['Speed_FL', 'Slip'])]
  expect(list(groups)).toEqual(['[Engine]', 'Speed', 'Torque', '[Wheels]', 'Speed_FL', 'Slip'])
  expect(list(groups, '', false, ['Engine'])).toEqual(['[Engine]', '[Wheels]', 'Speed_FL', 'Slip'])
  expect(list(groups, 'slip', false, ['Wheels'])).toEqual(['[Wheels]', 'Slip'])
  expect(list(groups, '^speed$', true)).toEqual(['[Engine]', 'Speed'])
})

it('searches a group with more signals than a function can take arguments', () => {
  const many = Array.from({ length: 300_000 }, (_, i) => `Signal_${i}`)
  expect(list([group('Big', many)], 's')).toHaveLength(300_001)
  expect(list([group('Big', many)], '_29999\\d$', true)).toHaveLength(11)
})
