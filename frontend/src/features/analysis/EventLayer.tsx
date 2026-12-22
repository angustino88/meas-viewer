import { useMemo } from 'react'
import { type Range, useWorkspace } from '../workspace/store'
import { barPath, toBars, useEvents } from './events'

const CAP = 4

/** Marks the events over all lanes. */
export function EventLayer({ left, width }: { left: number; width: number }) {
  const view = useWorkspace((s) => s.view)
  const events = useEvents((s) => s.result?.events)
  const bars = useMemo(() => (events && view && width > 0 ? toBars(events, view, width) : []), [events, view, width])
  if (!bars.length) return null
  return (
    <svg className="event-layer" style={{ left, width }} viewBox={`0 0 ${width} 100`} preserveAspectRatio="none" aria-hidden="true">
      <path d={barPath(bars, 0, 100)} />
    </svg>
  )
}

/** The same events under the curve of the whole recording. */
export function EventStrip({ full, width }: { full: Range; width: number }) {
  const events = useEvents((s) => s.result?.events)
  const path = useMemo(() => (events ? barPath(toBars(events, full, width), 0, CAP) : ''), [events, full, width])
  return path && <svg className="event-strip" width={width} height={CAP} aria-hidden="true"><path d={path} /></svg>
}
