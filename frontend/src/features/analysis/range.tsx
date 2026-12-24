import { useEffect, useRef, useState } from 'react'
import { useShallow } from 'zustand/react/shallow'
import { useDebounced, useSettledView } from '../workspace/data'
import { type Range, useWorkspace } from '../workspace/store'
import type { RangeKind } from './values'

/** The time that a panel shows, once it stands still: that of the graph, or from P1 to P2. */
export function useRange(kind: RangeKind): { range: Range | null; between: boolean } {
  const { probes, dragging, two } = useWorkspace(useShallow((s) => ({ probes: s.probes, dragging: s.dragging, two: s.probeCount === 2 })))
  const between = two && kind === 'probes'
  const view = useSettledView()
  const settled = useDebounced(dragging ? null : probes, 150)
  const last = useRef<Range | null>(null) // while a probe moves
  if (settled) last.current = { start: Math.min(settled.p1, settled.p2), end: Math.max(settled.p1, settled.p2) }
  return { range: between ? last.current : view, between }
}

export function RangeChoice({ between, set }: { between: boolean; set: (range: RangeKind) => void }) {
  return (
    <div className="segmented" role="group" aria-label="Time range">
      <button type="button" aria-pressed={!between} onClick={() => set('view')}>Visible time</button>
      <button type="button" aria-pressed={between} onClick={() => { useWorkspace.getState().setProbeCount(2); set('probes') }}>P1 to P2</button>
    </div>
  )
}

/** The size of an element, for what is drawn in it. */
export function useSize<T extends HTMLElement>() {
  const box = useRef<T>(null)
  const [size, setSize] = useState({ width: 0, height: 0 })
  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setSize({ width: Math.floor(entry!.contentRect.width), height: Math.floor(entry!.contentRect.height) }))
    observer.observe(box.current!)
    return () => observer.disconnect()
  }, [])
  return [box, size] as const
}
