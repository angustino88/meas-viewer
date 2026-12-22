import { useRef } from 'react'
import { formatDelta } from '../../shared/format'
import { type ProbeName, type Range, useWorkspace } from '../workspace/store'
import { toTime, toX } from './time'

/**
 * Both probes over all lanes, like the jaws of a caliper: the span between them is
 * marked, and the time difference stands on a dimension line above it.
 */
export function ProbeLayer({ left, width }: { left: number; width: number }) {
  const layer = useRef<HTMLDivElement>(null)
  const { view, probes, activeProbe } = useWorkspace()
  const { setProbe, setActiveProbe, setView } = useWorkspace.getState()
  if (!view || !probes || width <= 0) return null

  const x = { p1: toX(probes.p1, view, width), p2: toX(probes.p2, view, width) }
  const from = Math.min(Math.max(Math.min(x.p1, x.p2), 0), width)
  const to = Math.min(Math.max(x.p1, x.p2, 0), width)
  const label = formatDelta(probes.p2 - probes.p1)

  function start(name: ProbeName, e: React.PointerEvent<HTMLElement>) {
    if (e.button !== 0) return
    e.preventDefault()
    const target = e.currentTarget
    target.setPointerCapture(e.pointerId)
    const offset = e.clientX - layer.current!.getBoundingClientRect().left - x[name]
    let moved = false // a click selects the probe but keeps its exact time
    const set = (m: PointerEvent, dragging: boolean) => {
      const now = useWorkspace.getState().view!
      setProbe(name, toTime(m.clientX - layer.current!.getBoundingClientRect().left - offset, now, width), dragging)
    }
    const move = (m: PointerEvent) => {
      moved ||= Math.abs(m.clientX - e.clientX) > 2
      if (moved) set(m, true)
    }
    const end = (m: PointerEvent) => {
      target.removeEventListener('pointermove', move)
      if (moved) set(m, false)
      else setActiveProbe(name)
    }
    target.addEventListener('pointermove', move)
    target.addEventListener('pointerup', end, { once: true })
    target.addEventListener('pointercancel', end, { once: true })
  }

  function reveal(name: ProbeName, v: Range) {
    const half = (v.end - v.start) / 2
    setView({ start: probes![name] - half, end: probes![name] + half })
    setActiveProbe(name)
  }

  return (
    <div className="probe-layer" ref={layer} style={{ left, width }}>
      <div className="probe-span" style={{ left: from, width: to - from }} />
      {to - from > 12 && (
        <div className={`dimension ${Math.min(x.p1, x.p2) < 0 ? 'open-start' : ''} ${Math.max(x.p1, x.p2) > width ? 'open-end' : ''}`} style={{ left: from, width: to - from }}>
          {to - from > label.length * 7 + 60 && <span>{label}</span>}
        </div>
      )}
      {(['p1', 'p2'] as const).map((name) => {
        const outside = x[name] < 0 ? 'before' : x[name] > width ? 'after' : null
        if (outside) {
          return (
            <button key={name} type="button" className={`probe-away ${outside} ${name}`} onClick={() => reveal(name, view)} title={`${name.toUpperCase()} is outside the view. Click to go there.`}>
              {outside === 'before' ? '‹ ' : ''}{name.toUpperCase()}{outside === 'after' ? ' ›' : ''}
            </button>
          )
        }
        return (
          <div key={name} className={`probe ${name} ${activeProbe === name ? 'active' : ''}`} style={{ transform: `translateX(${x[name]}px)` }} onPointerDown={(e) => start(name, e)}>
            <b>{name.toUpperCase()}</b>
          </div>
        )
      })}
    </div>
  )
}
