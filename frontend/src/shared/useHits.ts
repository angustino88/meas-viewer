import { useEffect, useMemo, useState } from 'react'
import type { Search, Searched } from './search'

const QUICK = 5000 // so many are searched at once, without anyone noticing
const SLICE = 6 // ms

/** What to look for. A new object starts a new search, so keep it with useMemo. */
export interface Query<T> {
  search: Search
  read: (item: T) => Searched
  first?: (item: T) => boolean // these come before the others
  most?: number // that are needed. All are counted.
}
/** `search` is the one that found them: `search.anywhere` of the query when nothing fitted exactly. */
export interface Hits<T> { hits: T[]; count: number; search: Search; more?: number /* that have it anywhere in the name */ }

export function collect<T>(query: Query<T>) {
  const exact = collectWith(query, query.search)
  // Someone who types "*dem*all*ev" is not at the end yet, so an empty list would not help.
  const loose = query.search.anywhere && collectWith(query, query.search.anywhere)
  return {
    add(item: T) { exact.add(item); loose?.add(item) },
    result(): Hits<T> {
      const fits = exact.result()
      const others = loose?.result()
      if (!others || others.count === fits.count) return fits
      return fits.count ? { ...fits, more: others.count - fits.count } : others
    },
  }
}

function collectWith<T>({ read, first, most = Infinity }: Query<T>, search: Search) {
  const front: T[] = []
  const rest: T[] = []
  let count = 0
  return {
    add(item: T) {
      if (!search.test(read(item))) return
      count++
      const list = first?.(item) ? front : rest
      if (list.length < most) list.push(item)
    },
    result: (): Hits<T> => ({ hits: front.length ? front.concat(rest).slice(0, most) : rest, count, search }),
  }
}

const pause = (): Promise<void> => {
  const { scheduler } = globalThis as { scheduler?: { yield?: () => Promise<void> } }
  return scheduler?.yield?.() ?? new Promise((done) => setTimeout(done))
}

/** Goes through a long list in short slices, so that the page can answer to keys in between. false: it was stopped. */
export async function inSlices<T>(items: T[], each: (item: T) => void, stopped: () => boolean): Promise<boolean> {
  let until = performance.now() + SLICE
  for (let i = 0; i < items.length; i++) {
    each(items[i]!)
    if (i % 128 || performance.now() < until) continue
    await pause()
    if (stopped()) return false
    until = performance.now() + SLICE
  }
  return !stopped()
}

/**
 * Finds items, also in a recording with 500,000 signals. Then the hits come a moment later: until they do, `busy` is
 * set and the hits are those of the search before.
 */
export function useHits<T>(items: T[], query: Query<T>): Hits<T> & { busy: boolean } {
  const now = useMemo((): Hits<T> | null => {
    const { search, first, most } = query
    if (search.error) return { hits: [], count: 0, search }
    if (search.empty && !first) return { hits: most ? items.slice(0, most) : items, count: items.length, search }
    if (items.length > QUICK) return null
    const found = collect(query)
    items.forEach(found.add)
    return found.result()
  }, [items, query])
  const [late, setLate] = useState<{ items: T[]; query: Query<T>; found: Hits<T> } | null>(null)
  // What is shown until the first late result.
  const before = useMemo((): Hits<T> => ({ hits: query.most ? [] : items, count: 0, search: { empty: true, error: null, test: () => true } }), [items, query.most])

  useEffect(() => {
    if (now) return setLate(null)
    let stopped = false
    const found = collect(query)
    inSlices(items, found.add, () => stopped).then((done) => { if (done) setLate({ items, query, found: found.result() }) })
    return () => { stopped = true }
  }, [now, items, query])

  if (now) return { ...now, busy: false }
  return late?.items === items ? { ...late.found, busy: late.query !== query } : { ...before, busy: true }
}
