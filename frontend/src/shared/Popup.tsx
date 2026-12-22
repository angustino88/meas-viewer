import { type ReactNode, useEffect, useRef } from 'react'

/** A panel below its button. A click outside or Esc closes it. */
export function Popup({ open, onClose, button, children, width }: { open: boolean; onClose: () => void; button: ReactNode; children: ReactNode; width: number }) {
  const box = useRef<HTMLDivElement>(null)
  const close = useRef(onClose)
  close.current = onClose
  useEffect(() => {
    if (!open) return
    const outside = (e: PointerEvent) => { if (!box.current!.contains(e.target as Node)) close.current() }
    // Before the shortcuts of the graph, for which Esc also has a meaning.
    const key = (e: KeyboardEvent) => { if (e.key === 'Escape') { e.stopPropagation(); close.current() } }
    addEventListener('pointerdown', outside)
    addEventListener('keydown', key, true)
    return () => { removeEventListener('pointerdown', outside); removeEventListener('keydown', key, true) }
  }, [open])
  return (
    <div className="popup-anchor" ref={box}>
      {button}
      {open && <div className="popup" style={{ width }}>{children}</div>}
    </div>
  )
}
