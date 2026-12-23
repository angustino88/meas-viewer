import { type KeyboardEvent, useLayoutEffect, useRef } from 'react'
import { Icon } from '../../shared/ui'
import { type ColumnKey, COLUMNS, setColumns, USUAL, useColumns } from './columns'
import { moveFocus, placeMenu } from './menu'

/** Which columns the trace has. It stays open, because often more than one is chosen. */
export function ColumnsMenu({ at: { x, y }, onClose }: { at: { x: number; y: number }; onClose: () => void }) {
  const menu = useRef<HTMLDivElement>(null)
  const shown = useColumns((s) => s.shown)
  useLayoutEffect(() => placeMenu(menu.current!, x, y), [x, y])

  function onKey(e: KeyboardEvent) {
    e.stopPropagation() // Escape only closes this menu
    if (e.key === 'Tab') { e.preventDefault(); onClose() }
    moveFocus(menu.current!, e)
  }
  const toggle = (key: ColumnKey) => setColumns(shown.includes(key) ? shown.filter((k) => k !== key) : [...shown, key])
  return (
    <div ref={menu} popover="auto" className="row-menu columns-menu" role="menu" aria-label="Columns" onKeyDown={onKey} onClick={(e) => e.stopPropagation() /* it keeps the focus, for the next choice */} onContextMenu={(e) => e.preventDefault()}
      onToggle={(e) => { if (e.newState === 'closed') onClose() }}>
      <p>Columns</p>
      {(Object.keys(COLUMNS) as ColumnKey[]).map((key) => (
        <button key={key} type="button" role="menuitemcheckbox" aria-checked={shown.includes(key)} disabled={COLUMNS[key].always} title={COLUMNS[key].about} onClick={() => toggle(key)}>
          <i>{shown.includes(key) && <Icon name="check" size={14} />}</i>{COLUMNS[key].name}
        </button>
      ))}
      <hr />
      <button type="button" role="menuitem" onClick={() => setColumns(USUAL)}><i />Usual columns</button>
    </div>
  )
}
