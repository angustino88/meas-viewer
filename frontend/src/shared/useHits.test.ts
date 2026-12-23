import { expect, it } from 'vitest'
import { createSearch, openEnds } from './search'
import { collect, inSlices } from './useHits'

const search = (text: string) => createSearch(text, { mode: 'words', matchCase: false, comments: false })
const names = ['Speed_FL', 'EngineSpeed', 'Speed_FR', 'Torque', 'VehicleSpeed']

it('counts all hits, keeps as many as needed, and puts some first', () => {
  const found = collect<string>({ search: search('speed'), read: (name) => ({ name }), first: (name) => name === 'VehicleSpeed', most: 2 })
  names.forEach(found.add)
  expect(found.result()).toMatchObject({ hits: ['VehicleSpeed', 'Speed_FL'], count: 4 })
})

it('finds wildcards anywhere when no name fits exactly', () => {
  const list = ['_Dem_AllEventsState', '_Dem_AllEventsState._0_', '_Dem_Other', 'EngineSpeed']
  const states = list.slice(0, 2)
  for (const mode of ['words', 'wildcards', 'regex'] as const) {
    const find = (text: string) => {
      const query = { search: createSearch(text, { mode, matchCase: false, comments: false }), read: (name: string) => ({ name }) }
      const found = collect<string>(query)
      list.forEach(found.add)
      const { hits, count, search, more } = found.result()
      expect(count).toBe(hits.length)
      return { hits, loose: search === query.search.anywhere, more }
    }
    // Every step of typing finds something, also without a "*" at the end.
    for (const text of ['*dem*a', '*dem*all', '*dem*all*', '*dem*all*ev', '*dem*all*ev*']) expect(find(text).hits, `${mode} ${text}`).toEqual(states)
    expect(find('*dem*all*ev'), mode).toEqual({ hits: states, loose: true })
    expect(find('*state'), mode).toEqual({ hits: states.slice(0, 1), loose: false, more: 1 }) // one ends with it, another one goes on
    expect(find(openEnds('*state', mode)).hits, mode).toEqual(states)
    expect(find('*nothing'), mode).toEqual({ hits: [], loose: false })
    if (mode !== 'regex') expect(find('dem*all'), mode).toEqual({ hits: states, loose: true })
  }
})

it('goes through long lists without blocking, and stops when it is no longer needed', async () => {
  const items = Array.from({ length: 400_000 }, (_, i) => `Signal_${i}`)
  const { test } = search('9999')
  let hits = 0
  let longest = 0
  let last = performance.now()
  const timer = setInterval(() => { longest = Math.max(longest, performance.now() - last); last = performance.now() })
  expect(await inSlices(items, (name) => { if (test({ name })) hits++ }, () => false)).toBe(true)
  clearInterval(timer)
  expect(hits).toBe(items.filter((name) => name.includes('9999')).length)
  expect(longest).toBeLessThan(100)

  let seen = 0
  expect(await inSlices(items, (name) => { seen++; test({ name }) }, () => true)).toBe(false)
  expect(seen).toBeLessThan(items.length)
})
