import { type KeyboardEvent, useLayoutEffect, useRef, useState } from 'react'
import { Icon, IconButton } from '../../shared/ui'
import { moveFocus, placeMenu } from '../trace/menu'
import { type Grid, GRIDS, setGrid, useGrid } from './grid'

/** Chooses what is behind the curves. */
export function GridMenu() {
  const [at, setAt] = useState<{ x: number; y: number } | null>(null)
  const grid = useGrid((s) => s.grid)
  return (
    <>
      <IconButton icon="grid" label="Grid behind the curves (G switches it on or off)" aria-haspopup="menu" aria-expanded={!!at}
        onClick={(e) => { const box = e.currentTarget.getBoundingClientRect(); setAt({ x: box.left, y: box.bottom + 6 }) }} />
      {at && <Menu at={at} grid={grid} onClose={() => setAt(null)} />}
    </>
  )
}

function Menu({ at: { x, y }, grid, onClose }: { at: { x: number; y: number }; grid: Grid; onClose: () => void }) {
  const menu = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => placeMenu(menu.current!, x, y), [x, y])
  function onKey(e: KeyboardEvent) {
    e.stopPropagation() // Escape only closes this menu
    if (e.key === 'Tab') { e.preventDefault(); onClose() }
    moveFocus(menu.current!, e)
  }
  return (
    <div ref={menu} popover="auto" className="row-menu columns-menu grid-menu" role="menu" aria-label="Grid" onKeyDown={onKey} onToggle={(e) => { if (e.newState === 'closed') onClose() }}>
      {(Object.keys(GRIDS) as Grid[]).map((key) => (
        <button key={key} type="button" role="menuitemradio" aria-checked={grid === key} onClick={() => { setGrid(key); onClose() }}>
          <i>{grid === key && <Icon name="check" size={14} />}</i>
          <svg className={`grid-sample ${key}`} width="42" height="19" aria-hidden="true">
            {key === 'dots' ? [4, 14, 24, 34].flatMap((cx) => [4, 14].map((cy) => <circle key={`${cx}/${cy}`} cx={cx + 2} cy={cy + .5} r="1" />)) : key !== 'none' && <path d="M0 5.500h42M0 14.500h42M10.500 0v19M31.500 0v19" />}
          </svg>
          {GRIDS[key]}
        </button>
      ))}
    </div>
  )
}
