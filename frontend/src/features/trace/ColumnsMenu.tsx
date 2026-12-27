import { type KeyboardEvent, useLayoutEffect, useRef } from 'react'
import type { ChoosableColumn } from '../../shared/columnChoice'
import { Icon } from '../../shared/ui'
import { moveFocus, placeMenu } from './menu'

export interface MenuColumn extends ChoosableColumn { key: string; shown: boolean }

/** Which columns a table has. It stays open, because often more than one is chosen. */
export function ColumnsMenu({ columns, at: { x, y }, onClose, onToggle, onUsual }: { columns: MenuColumn[]; at: { x: number; y: number }; onClose: () => void; onToggle: (key: string) => void; onUsual: () => void }) {
  const menu = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => placeMenu(menu.current!, x, y), [x, y])

  function onKey(e: KeyboardEvent) {
    e.stopPropagation() // Escape only closes this menu
    if (e.key === 'Tab') { e.preventDefault(); onClose() }
    moveFocus(menu.current!, e)
  }
  return (
    <div ref={menu} popover="auto" className="row-menu columns-menu" role="menu" aria-label="Columns" onKeyDown={onKey} onClick={(e) => e.stopPropagation() /* it keeps the focus, for the next choice */} onContextMenu={(e) => e.preventDefault()}
      onToggle={(e) => { if (e.newState === 'closed') onClose() }}>
      <p>Columns</p>
      {columns.map(({ key, name, about, always, shown }) => (
        <button key={key} type="button" role="menuitemcheckbox" aria-checked={shown} disabled={always} title={about} onClick={() => onToggle(key)}>
          <i>{shown && <Icon name="check" size={14} />}</i>{name}
        </button>
      ))}
      <hr />
      <button type="button" role="menuitem" onClick={onUsual}><i />Usual columns and widths</button>
    </div>
  )
}
