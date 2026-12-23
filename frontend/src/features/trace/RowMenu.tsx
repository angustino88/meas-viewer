import { type KeyboardEvent, useEffect, useLayoutEffect, useRef } from 'react'
import type { Frame, Group, MessageChoice } from '../../api/types'
import { copyText } from '../../shared/clipboard'
import { formatCanId, formatCount } from '../../shared/format'
import { usable } from '../workspace/compare'
import { useLayout } from '../workspace/shortcuts'
import { MOST_SIGNALS, useWorkspace } from '../workspace/store'
import { choose, keyOf } from './messages'
import { groupOf, rowText } from './row'

export interface MenuAt { row: Frame; x: number; y: number }

interface Props {
  at: MenuAt
  groups: Group[]
  choice: MessageChoice
  onChoice: (choice: MessageChoice) => void
  onStep: (row: Frame, back: boolean) => void
  other: Frame | null // the selected row, when the menu is on another one
  onCompare: (a: Frame, b: Frame) => void
  onClose: () => void
}

/** What can be done with a row of the trace, with the right mouse button. */
export function RowMenu({ at: { row, x, y }, groups, choice, onChoice, onStep, other, onCompare, onClose }: Props) {
  const menu = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    const el = menu.current!
    el.showPopover()
    const { width, height } = el.getBoundingClientRect()
    Object.assign(el.style, { left: `${Math.max(Math.min(x, innerWidth - width - 8), 8)}px`, top: `${Math.max(Math.min(y, innerHeight - height - 8), 8)}px` })
    el.querySelector<HTMLElement>('button:enabled')?.focus()
  }, [x, y, row])
  useEffect(() => { // the row stays, but the trace below would move away
    addEventListener('wheel', onClose, { passive: true })
    return () => removeEventListener('wheel', onClose)
  }, [onClose])

  const key = keyOf(row)
  const plotted = useWorkspace((s) => s.signals)
  const group = groupOf(row, groups)
  const signals = group?.signals.filter((s) => usable(s, group)) ?? []
  const missing = signals.filter((s) => !plotted[s.id])
  const hidden = key && choose(choice, [key], false)

  function onKey(e: KeyboardEvent) {
    e.stopPropagation() // Escape only closes this menu
    if (e.key === 'Tab') { e.preventDefault(); onClose() }
    if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return
    e.preventDefault()
    const all = [...menu.current!.querySelectorAll<HTMLElement>('button:enabled')]
    all.at((all.indexOf(document.activeElement as HTMLElement) + (e.key === 'ArrowDown' ? 1 : -1)) % all.length)?.focus()
  }
  function comment() {
    useWorkspace.getState().setProbe('p1', row.t_ns)
    useLayout.setState({ marking: { bookmark: null } })
  }
  const item = (label: string, action: () => void, { off = false, keys = '' } = {}) => (
    <button type="button" role="menuitem" disabled={off} onClick={() => { onClose(); action() }}>{label}{keys && <kbd>{keys}</kbd>}</button>
  )
  return (
    <div ref={menu} popover="auto" className="row-menu" role="menu" aria-label="Frame" onKeyDown={onKey} onContextMenu={(e) => e.preventDefault()}
      onToggle={(e) => { if (e.newState === 'closed') onClose() }}>
      <p>{key ? [row.name, formatCanId(row.can_id, row.extended), `CAN ${row.channel}`].filter(Boolean).join(' · ') : row.error_type ?? 'Error frame'}</p>
      {item('Show only this message', () => onChoice({ hide: false, keys: [key!] }), { off: !key })}
      {item('Hide this message', () => onChoice(hidden || null), { off: !hidden || (!hidden.hide && !hidden.keys.length) })}
      {choice && item('Show all messages', () => onChoice(null))}
      <hr />
      {item('Next frame of this message', () => onStep(row, false), { off: !key, keys: 'Alt ↓' })}
      {item('Previous frame of this message', () => onStep(row, true), { off: !key, keys: 'Alt ↑' })}
      <hr />
      {item(signals.length && !missing.length ? 'Its signals are drawn' : missing.length > 1 ? `Draw its ${formatCount(missing.length)} signals` : 'Draw its signal',
        () => useWorkspace.getState().addMany(missing.map((signal) => ({ signal, group: group! }))),
        { off: !missing.length || missing.length > MOST_SIGNALS - Object.keys(plotted).length })}
      {item('Compare with the selected frame', () => onCompare(other!, row), { off: !other })}
      {item('Write a comment here', comment)}
      {item('Copy row', () => { void copyText(rowText(row)).then((done) => useLayout.setState({ toast: done ? 'Row copied' : 'The browser did not allow to copy' })) })}
    </div>
  )
}
