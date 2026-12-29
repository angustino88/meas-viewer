import { type KeyboardEvent, type PointerEvent, useRef } from 'react'
import { saveWidths, setPaneWidth } from './widths'

/** `side`: where the pane is in the box around both. `gap`: between it and the other one, with this border in the middle. */
interface Props { pane: string; side: 'left' | 'right'; least: number; gap?: number; className: string; label: string }

/** The border between two panes, which changes the width of one of them with the mouse or the arrow keys. */
export function PaneBorder({ pane, side, least, gap = 0, className, label }: Props) {
  const dragging = useRef(false)
  const set = (border: HTMLElement, x: number) => {
    const box = border.parentElement!.getBoundingClientRect()
    setPaneWidth(pane, (side === 'left' ? x - box.left : box.right - x) - gap / 2, least)
  }
  const move = (e: PointerEvent<HTMLElement>) => { if (dragging.current) set(e.currentTarget, e.clientX) }
  const end = () => { if (dragging.current) saveWidths(); dragging.current = false }
  function onKey(e: KeyboardEvent<HTMLElement>) {
    const step = { ArrowLeft: -20, ArrowRight: 20 }[e.key]
    if (!step) return
    e.preventDefault()
    e.stopPropagation() // the arrows also move the probe
    const { left, width } = e.currentTarget.getBoundingClientRect()
    set(e.currentTarget, left + width / 2 + step)
    saveWidths()
  }
  return (
    <i className={`pane-border ${className}`} role="separator" aria-orientation="vertical" aria-label={label} tabIndex={0} title="Drag to change the width. Double-click for the usual width"
      onPointerDown={(e) => { if (e.button) return; e.preventDefault(); e.currentTarget.setPointerCapture(e.pointerId); dragging.current = true }}
      onPointerMove={move} onPointerUp={end} onPointerCancel={end} onDoubleClick={() => { setPaneWidth(pane, null); saveWidths() }} onKeyDown={onKey} />
  )
}
