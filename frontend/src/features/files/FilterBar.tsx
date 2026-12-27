import { create } from 'zustand'
import type { Measurement } from '../../api/types'
import { formatName, Icon } from '../../shared/ui'
import { type FileFilter, isFiltered, NO_FILTER, PERIODS } from './filter'
import { type Sorting, SORTINGS, USUAL } from './sort'

const KEY = 'file-sorting' // of this browser
function stored(): Sorting {
  try {
    const { by, down } = JSON.parse(localStorage.getItem(KEY) ?? 'null') as Sorting
    return Object.hasOwn(SORTINGS, by) ? { by, down: down === true } : USUAL
  } catch { return USUAL /* damaged, or no storage */ }
}
/** Of the page with all files. It stays while a recording is open, and the order also after that. */
export const useFileList = create<{ filter: FileFilter; sorting: Sorting; space: string | undefined }>()(() => ({ filter: NO_FILTER, sorting: stored(), space: undefined }))
export function sortBy(sorting: Sorting) {
  useFileList.setState({ sorting })
  try { localStorage.setItem(KEY, JSON.stringify(sorting)) } catch { /* only until the page is loaded again */ }
}

interface Props {
  files: Measurement[] // without the filter
  found: number
  filter: FileFilter
  setFilter: (filter: FileFilter) => void
  sorting: Sorting
  setSorting: (sorting: Sorting) => void
}
/** Which files are listed, and in which order. */
export function FilterBar({ files, found, filter, setFilter, sorting, setSorting }: Props) {
  const set = (x: Partial<FileFilter>) => setFilter({ ...filter, ...x })
  const formats = [...new Set([...files.map((m) => m.format), ...(filter.format ? [filter.format] : [])])].sort()
  const checked = !!filter.checks || files.some((m) => m.checks)
  const { down, up } = SORTINGS[sorting.by]
  return (
    <div className="file-filter" role="group" aria-label="Filter and sort">
      <label>Type
        <select className={filter.format ? 'on' : ''} value={filter.format} onChange={(e) => set({ format: e.target.value })}><option value="">All</option>{formats.map((x) => <option key={x} value={x}>{formatName(x)}</option>)}</select>
      </label>
      <span>
        <select aria-label="Which date" value={filter.date} onChange={(e) => set({ date: e.target.value as FileFilter['date'] })}><option value="created">Uploaded</option><option value="recorded">Recorded</option></select>
        <select aria-label="When" className={filter.period ? 'on' : ''} value={filter.period} onChange={(e) => set({ period: e.target.value as FileFilter['period'] })}><option value="">Any time</option>{Object.entries(PERIODS).map(([key, name]) => <option key={key} value={key}>{name}</option>)}</select>
        {filter.period === 'range' && <>
          <input type="date" aria-label="From" max="9999-12-31" value={filter.from} onChange={(e) => set({ from: e.target.value })} /> to <input type="date" aria-label="To" max="9999-12-31" value={filter.to} onChange={(e) => set({ to: e.target.value })} />
        </>}
      </span>
      {checked && <label>Checks
        <select className={filter.checks ? 'on' : ''} value={filter.checks} onChange={(e) => set({ checks: e.target.value as FileFilter['checks'] })}><option value="">All</option><option value="some">Something found</option><option value="none">Nothing found</option></select>
      </label>}
      {isFiltered(filter) && <span><span className="muted" role="status">{found} of {files.length}</span><button type="button" className="link" onClick={() => setFilter(NO_FILTER)}>Clear filters</button></span>}
      <span className="sorting">
        <label>Sort by
          <select value={sorting.by} onChange={(e) => { const by = e.target.value as Sorting['by']; setSorting({ by, down: SORTINGS[by].first === 'down' }) }}>{Object.entries(SORTINGS).map(([key, x]) => <option key={key} value={key}>{x.name}</option>)}</select>
        </label>
        <button type="button" title="Click for the other way" onClick={() => setSorting({ ...sorting, down: !sorting.down })}><Icon name={sorting.down ? 'down' : 'up'} size={14} /> {sorting.down ? down : up}</button>
      </span>
    </div>
  )
}
