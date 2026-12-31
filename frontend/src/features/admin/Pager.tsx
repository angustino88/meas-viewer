import { useState } from 'react'
import { formatCount } from '../../shared/format'
import { IconButton } from '../../shared/ui'

const SIZES = [25, 50, 100]

/** A part of a long list. Another `key`, which is how the list is filtered and sorted, begins with the first page. */
export function usePages<T>(rows: T[], key: string) {
  const [size, setSize] = useState(SIZES[0]!)
  const [at, setAt] = useState({ key, page: 0 })
  // The list can get shorter while somebody is on the last page.
  const page = Math.min(at.key === key ? at.page : 0, Math.max(Math.ceil(rows.length / size) - 1, 0))
  const go = (page: number) => setAt({ key, page })
  // The first row that is shown stays on the page.
  const resize = (next: number) => { setSize(next); go(Math.floor((page * size) / next)) }
  return { shown: rows.slice(page * size, (page + 1) * size), total: rows.length, page, size, go, resize }
}

/** Not there for a list that fits on the smallest page. */
export function Pager({ total, page, size, go, resize, what }: Omit<ReturnType<typeof usePages>, 'shown'> & { what: string }) {
  if (total <= SIZES[0]!) return null
  return (
    <nav className="pager" aria-label={`Pages of ${what}`}>
      <label className="inline">Rows
        <select value={size} onChange={(e) => resize(Number(e.target.value))}>{SIZES.map((n) => <option key={n} value={n}>{n}</option>)}</select>
      </label>
      <span role="status">{formatCount(page * size + 1)}–{formatCount(Math.min((page + 1) * size, total))} of {formatCount(total)} {what}</span>
      <IconButton icon="back" label={`Previous ${what}`} disabled={!page} onClick={() => go(page - 1)} />
      <IconButton icon="right" label={`Next ${what}`} disabled={(page + 1) * size >= total} onClick={() => go(page + 1)} />
    </nav>
  )
}
