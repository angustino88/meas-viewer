import { useId, useRef, useState } from 'react'
import type { TraceFilter } from '../../api/types'
import { Icon } from '../../shared/ui'
import { windowOf } from '../../shared/windows'
import { changeFilter, filtersSet } from './state'

const WIDTH = 300
const DIRECTIONS: [TraceFilter['direction'], string][] = [[null, 'Rx and Tx'], ['rx', 'Only Rx'], ['tx', 'Only Tx']]
const CHANGES: [TraceFilter['changed'], string, string?][] = [
  ['', 'All frames'], ['data', 'Changed only', 'Not the same data as in the frame before of the same message'],
  ['values', 'Changed, except counters and CRCs', 'Signals that Bus health recognizes by name, see Counter and CRC names there'],
]

/** The filters that are needed less often. Above everything, because the panel would cut them off, also in the window of the trace. */
export function FilterMenu({ filter, fixed }: { filter: TraceFilter; fixed: boolean }) {
  const id = useId()
  const [open, setOpen] = useState(false)
  const menu = useRef<HTMLDivElement>(null)
  const button = useRef<HTMLButtonElement>(null)
  const count = filtersSet(filter, fixed)
  function place() {
    const box = button.current!.getBoundingClientRect()
    const { innerWidth, innerHeight } = windowOf(button.current!)
    const below = innerHeight - box.bottom > 300 // there is often only room above the panel
    Object.assign(menu.current!.style, {
      left: `${Math.max(Math.min(box.left, innerWidth - WIDTH - 8), 8)}px`,
      top: below ? `${box.bottom + 4}px` : 'auto', bottom: below ? 'auto' : `${innerHeight - box.top + 4}px`,
    })
  }
  return (
    <>
      <button ref={button} type="button" className={`filter-button ${count ? 'on' : ''}`} popoverTarget={id} aria-expanded={open} title="Direction, errors and changes">
        <Icon name="filter" /> Filter{count > 0 && <span className="count" aria-label={`${count} set`}>{count}</span>}
      </button>
      <div ref={menu} id={id} popover="auto" className="search-menu filter-menu" role="group" aria-label="Filter" style={{ width: WIDTH }}
        onBeforeToggle={(e) => { if (e.newState === 'open') place() }}
        onToggle={(e) => { setOpen(e.newState === 'open'); if (e.newState === 'open') menu.current!.querySelector<HTMLElement>('input:checked')?.focus() }}
        onKeyDown={(e) => { if (e.key === 'Escape') e.stopPropagation() /* only closes this menu */ }}>
        <label><input type="checkbox" checked={filter.errorsOnly} onChange={(e) => changeFilter({ errorsOnly: e.target.checked })} /><span>Errors only</span></label>
        <hr />
        <div role="radiogroup" aria-label="Direction">
          {DIRECTIONS.map(([direction, label]) => <label key={label}><input type="radio" name={`${id}-direction`} checked={filter.direction === direction} onChange={() => changeFilter({ direction })} /><span>{label}</span></label>)}
        </div>
        {!fixed && (
          <>
            <hr />
            <div role="radiogroup" aria-label="Changes">
              {CHANGES.map(([changed, label, about]) => <label key={label}><input type="radio" name={`${id}-changed`} checked={filter.changed === changed} onChange={() => changeFilter({ changed })} /><span>{label}{about && <small>{about}</small>}</span></label>)}
            </div>
          </>
        )}
        {count > 0 && <><hr /><button type="button" className="link" onClick={() => changeFilter({ direction: null, errorsOnly: false, changed: '' })}>Clear these filters</button></>}
      </div>
    </>
  )
}
