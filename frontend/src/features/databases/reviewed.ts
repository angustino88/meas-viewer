import { useState } from 'react'

const KEY = 'databases-reviewed'
const MOST = 40 // comparisons that are remembered

type Saved = [comparison: string, rows: string[]][]

function read(): Saved {
  try {
    const found: unknown = JSON.parse(localStorage.getItem(KEY) ?? '[]')
    return Array.isArray(found) ? found.filter((x): x is Saved[number] => Array.isArray(x) && typeof x[0] === 'string' && Array.isArray(x[1])) : []
  } catch { return [] /* storage not available, or damaged */ }
}

/** The comparison that was used last comes first, and very old ones are forgotten. */
export const withReviewed = (saved: Saved, comparison: string, rows: ReadonlySet<string>): Saved =>
  [...(rows.size ? [[comparison, [...rows]] as Saved[number]] : []), ...saved.filter(([x]) => x !== comparison)].slice(0, MOST)

/** Which differences somebody has already looked at. This browser remembers it. */
export function useReviewed(comparison: string) {
  const load = (): { of: string; rows: ReadonlySet<string> } => ({ of: comparison, rows: new Set(read().find(([x]) => x === comparison)?.[1]) })
  const [state, setState] = useState(load)
  const now = state.of === comparison ? state : load()
  if (now !== state) setState(now) // another node was chosen, which has marks of its own
  const { rows } = now
  const set = (row: string, done: boolean) => {
    const next = new Set(rows)
    if (done) next.add(row); else next.delete(row)
    setState({ of: comparison, rows: next })
    try { localStorage.setItem(KEY, JSON.stringify(withReviewed(read(), comparison, next))) } catch { /* storage full or not available */ }
  }
  return { reviewed: rows, setReviewed: set }
}
