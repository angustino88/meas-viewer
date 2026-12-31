import { type KeyboardEvent, useLayoutEffect, useRef, useState } from 'react'
import { Icon } from '../../shared/ui'
import { moveFocus, placeMenu } from '../trace/menu'
import { useWorkspace } from '../workspace/store'
import { writeValue } from '../workspace/style'
import { type Base, BASES, commonBase, setBase } from './numbers'

const EXAMPLE = 250
const SIGN: Record<Base, string> = { dec: '123', hex: '0x', bin: '0b' }

/** Chooses how the numbers of the signals are written, in the legend, on the Y axes and at the curves. */
export function BaseMenu({ disabled }: { disabled: boolean }) {
  const [at, setAt] = useState<{ x: number; y: number } | null>(null)
  const now = useWorkspace(commonBase)
  const some = useWorkspace((s) => s.selected.length > 0)
  return (
    <>
      <button type="button" className={`icon-button base-button ${now === 'dec' || disabled ? '' : 'on'}`} disabled={disabled} aria-haspopup="menu" aria-expanded={!!at}
        aria-label="Decimal, hexadecimal or binary numbers" title={`Decimal, hexadecimal or binary numbers for ${some ? 'the selected signals' : 'all signals'} (Shift X)`}
        onClick={(e) => { const box = e.currentTarget.getBoundingClientRect(); setAt({ x: box.left, y: box.bottom + 6 }) }}>{SIGN[now ?? (disabled ? 'dec' : 'hex')]}</button>
      {at && <Menu at={at} now={now} title={some ? 'Selected signals' : 'All signals'} onClose={() => setAt(null)} />}
    </>
  )
}

function Menu({ at: { x, y }, now, title, onClose }: { at: { x: number; y: number }; now: Base | null; title: string; onClose: () => void }) {
  const menu = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => placeMenu(menu.current!, x, y), [x, y])
  function onKey(e: KeyboardEvent) {
    e.stopPropagation() // Escape only closes this menu
    if (e.key === 'Tab') { e.preventDefault(); onClose() }
    moveFocus(menu.current!, e)
  }
  return (
    <div ref={menu} popover="auto" className="row-menu columns-menu base-menu" role="menu" aria-label="Numbers" onKeyDown={onKey} onToggle={(e) => { if (e.newState === 'closed') onClose() }}>
      <p className="muted small">{title}</p>
      {(Object.keys(BASES) as Base[]).map((base) => (
        <button key={base} type="button" role="menuitemradio" aria-checked={now === base} onClick={() => { setBase(useWorkspace.getState(), base); onClose() }}>
          <i>{now === base && <Icon name="check" size={14} />}</i>{BASES[base]}<span className="muted">{writeValue(EXAMPLE, base === 'dec' ? 'auto' : base)}</span>
        </button>
      ))}
    </div>
  )
}
