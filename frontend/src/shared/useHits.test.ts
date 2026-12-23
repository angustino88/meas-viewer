import { expect, it } from 'vitest'
import { createSearch } from './search'
import { collect, inSlices } from './useHits'

const search = (text: string) => createSearch(text, { mode: 'words', matchCase: false, comments: false })
const names = ['Speed_FL', 'EngineSpeed', 'Speed_FR', 'Torque', 'VehicleSpeed']

it('counts all hits, keeps as many as needed, and puts some first', () => {
  const found = collect<string>({ search: search('speed'), read: (name) => ({ name }), first: (name) => name === 'VehicleSpeed', most: 2 })
  names.forEach(found.add)
  expect(found.result()).toMatchObject({ hits: ['VehicleSpeed', 'Speed_FL'], count: 4 })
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
