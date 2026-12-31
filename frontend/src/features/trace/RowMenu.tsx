import { type KeyboardEvent, useEffect, useLayoutEffect, useRef } from 'react'
import type { Frame, Group, MessageChoice } from '../../api/types'
import { copyText } from '../../shared/clipboard'
import { busOf, CAN, channelName, idText } from '../../shared/buses'
import { formatCount } from '../../shared/format'
import { windowOf } from '../../shared/windows'
import { changeMessage } from '../changes/open'
import { usable } from '../workspace/compare'
import { useLayout } from '../workspace/shortcuts'
import { MOST_SIGNALS, useWorkspace } from '../workspace/store'
import { choose, keyOf } from './messages'
import { newComment } from './marks'
import { rowText, split, useColumns } from './columns'
import { moveFocus, placeMenu } from './menu'
import { isPinned, pinOf, togglePin } from './pins'
import { groupsOf } from './row'

export interface MenuAt { row: Frame; x: number; y: number }

interface Props {
  at: MenuAt
  groups: Group[]
  choice: MessageChoice
  onChoice: (choice: MessageChoice) => void
  onStep: (row: Frame, back: boolean) => void
  other: Frame | null // the selected row, when the menu is on another one
  onCompare: (a: Frame, b: Frame) => void
  fixed: boolean
  start: string | null // when the recording began
  several: { count: number; copy: () => void; save: () => void } | null // this row is one of those that are selected
  onClose: () => void
}

/** What can be done with a row of the trace, with the right mouse button. */
export function RowMenu({ at: { row, x, y }, groups, choice, onChoice, onStep, other, onCompare, fixed, start, several, onClose }: Props) {
  const menu = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => placeMenu(menu.current!, x, y), [x, y, row])
  useEffect(() => { // the row stays, but the trace below would move away
    const win = windowOf(menu.current!)
    win.addEventListener('wheel', onClose, { passive: true })
    return () => win.removeEventListener('wheel', onClose)
  }, [onClose])

  const key = keyOf(row)
  const pinCount = useLayout((s) => s.pins.length)
  const pinned = useLayout((s) => isPinned(s.pins, row))
  const plotted = useWorkspace((s) => s.signals)
  const signals = groupsOf(row, groups).flatMap((group) => group.signals.filter((s) => usable(s, group)).map((signal) => ({ signal, group })))
  const missing = signals.filter(({ signal }) => !plotted[signal.id])
  const hidden = key && choose(choice, [key], false)

  function onKey(e: KeyboardEvent) {
    e.stopPropagation() // Escape only closes this menu
    if (e.key === 'Tab') { e.preventDefault(); onClose() }
    moveFocus(menu.current!, e)
  }
  const item = (label: string, action: () => void, { off = false, keys = '' } = {}) => (
    <button type="button" role="menuitem" disabled={off} onClick={() => { onClose(); action() }}>{label}{keys && <kbd>{keys}</kbd>}</button>
  )
  return (
    <div ref={menu} popover="auto" className="row-menu" role="menu" aria-label="Frame" onKeyDown={onKey} onContextMenu={(e) => e.preventDefault()}
      onToggle={(e) => { if (e.newState === 'closed') onClose() }}>
      <p>{key ? [row.name, row.pdu && `in ${row.pdu.container}`, row.multiplexer, idText(row), channelName(row.channel)].filter(Boolean).join(' · ') : row.error_type ?? 'Error frame'}</p>
      {item('Show only this message', () => onChoice({ hide: false, keys: [key!] }), { off: !key })}
      {item('Hide this message', () => onChoice(hidden || null), { off: !hidden || (!hidden.hide && !hidden.keys.length) })}
      {choice && item('Show all messages', () => onChoice(null))}
      {fixed && item(pinned ? 'Unpin this row' : 'Pin this row at the top', () => togglePin(row), { off: !pinOf(row) })}
      {fixed && pinCount > 1 && item('Unpin all rows', () => useLayout.setState({ pins: [] }))}
      <hr />
      {item('Next frame of this message', () => onStep(row, false), { off: !key, keys: 'Alt ↓' })}
      {item('Previous frame of this message', () => onStep(row, true), { off: !key, keys: 'Alt ↑' })}
      <hr />
      {item(signals.length && !missing.length ? 'Its signals are drawn' : missing.length > 1 ? `Draw its ${formatCount(missing.length)} signals` : 'Draw its signal',
        () => useWorkspace.getState().addMany(missing),
        { off: !missing.length || missing.length > MOST_SIGNALS - Object.keys(plotted).length })}
      {item('Compare with the selected frame', () => onCompare(other!, row), { off: !other })}
      {item('Change this message', () => changeMessage(row), { off: !key || row.error || row.remote || busOf(row.channel) !== CAN })}
      {item('Write a comment here', () => newComment(row))}
      {several && item(`Copy ${formatCount(several.count)} rows`, several.copy, { keys: 'Ctrl C' })}
      {several && item(`Export ${formatCount(several.count)} rows`, several.save)}
      {!several && item('Copy row', () => { void copyText(rowText(row, split(useColumns.getState().shown, fixed).flat(), start)).then((done) => useLayout.setState({ toast: done ? 'Row copied' : 'The browser did not allow to copy' })) }, { keys: fixed ? '' : 'Ctrl C' })}
    </div>
  )
}
