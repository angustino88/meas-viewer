import { type KeyboardEvent, useLayoutEffect, useRef } from 'react'
import type { ColumnChoice } from '../../shared/columnChoice'
import { Icon } from '../../shared/ui'
import { moveFocus, placeMenu } from './menu'

/** Which columns a table has. It stays open, because often more than one is chosen. */
export function ColumnsMenu<K extends string>({ of: { columns, usual, use, set }, at: { x, y }, onClose, onUsual }: { of: ColumnChoice<K>; at: { x: number; y: number }; onClose: () => void; onUsual?: () => void }) {
  const menu = useRef<HTMLDivElement>(null)
  const shown = use((s) => s.shown)
  useLayoutEffect(() => placeMenu(menu.current!, x, y), [x, y])

  function onKey(e: KeyboardEvent) {
    e.stopPropagation() // Escape only closes this menu
    if (e.key === 'Tab') { e.preventDefault(); onClose() }
    moveFocus(menu.current!, e)
  }
  const toggle = (key: K) => set(shown.includes(key) ? shown.filter((k) => k !== key) : [...shown, key])
  return (
    <div ref={menu} popover="auto" className="row-menu columns-menu" role="menu" aria-label="Columns" onKeyDown={onKey} onClick={(e) => e.stopPropagation() /* it keeps the focus, for the next choice */} onContextMenu={(e) => e.preventDefault()}
      onToggle={(e) => { if (e.newState === 'closed') onClose() }}>
      <p>Columns</p>
      {(Object.keys(columns) as K[]).map((key) => (
        <button key={key} type="button" role="menuitemcheckbox" aria-checked={shown.includes(key)} disabled={columns[key].always} title={columns[key].about} onClick={() => toggle(key)}>
          <i>{shown.includes(key) && <Icon name="check" size={14} />}</i>{columns[key].name}
        </button>
      ))}
      <hr />
      <button type="button" role="menuitem" onClick={() => { set(usual); onUsual?.() }}><i />{onUsual ? 'Usual columns and widths' : 'Usual columns'}</button>
    </div>
  )
}
