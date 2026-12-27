import { expect, it, vi } from 'vitest'
import { readSetting } from '../../shared/settings'
import { listTable } from './listTable'

const store = vi.hoisted(() => new Map<string, string>())
vi.hoisted(() => vi.stubGlobal('localStorage', { getItem: (key: string) => store.get(key) ?? null, setItem: (key: string, text: string) => store.set(key, text), removeItem: (key: string) => store.delete(key) }))
vi.mock('../../api/client', () => ({ api: {}, ApiError: Error }))

const columns = { start: { title: 'Start (s)', width: '64px', always: true }, name: { title: 'Name', width: '1px', hint: 'What it is' }, length: { title: 'Len', name: 'Length', width: '1px', hidden: true } } as const

it('has the texts of the menu from the header', () => {
  const { choice } = listTable('texts', columns)
  expect(Object.values(choice.columns).map((c) => [c.name, c.about])).toEqual([['Start', undefined], ['Name', 'What it is'], ['Length', undefined]])
  expect(choice.use.getState().shown).toEqual(['start', 'name'])
})

it('keeps the choice of each table on its own', () => {
  const [one, two] = [listTable('one', columns), listTable('two', columns)]
  one.choice.set(['length'])
  two.choice.set([])
  expect(readSetting('table-columns')).toEqual({ one: ['start', 'length'], two: ['start'] })
  expect(listTable('one', columns).choice.use.getState().shown).toEqual(['start', 'length'])
})

it('is as usual when what was saved is damaged', () => {
  for (const damaged of ['[1]', '5', '{"three":7}', 'x']) {
    store.set('table-columns', damaged)
    expect(listTable('three', columns).choice.use.getState().shown).toEqual(['start', 'name'])
  }
})
