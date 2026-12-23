import { useEffect, useRef } from 'react'
import { formatDelta } from '../../shared/format'
import { type ProbeName, PROBES, type Range, useWorkspace } from '../workspace/store'
import { touchProbe, useHover } from './hover'
import { toTime, toX } from './time'

/**
 * The probes over all lanes. With two of them, like the jaws of a caliper: the span between
 * them is marked, and the time difference stands on a dimension line above it. While the
 * pointer is on a probe or holds it, the curve at its height shows its value at the probe.
 * This follows the measurement cursor and the difference cursor of CANape (help.vector.com/CANape/24).
 */
export function ProbeLayer({ left, width }: { left: number; width: number }) {
  const layer = useRef<HTMLDivElement>(null)
  const { view, probes, probeCount, activeProbe } = useWorkspace()
  const held = useRef(false)
  const { setProbe, setActiveProbe, setView } = useWorkspace.getState()
  useEffect(() => () => touchProbe(null), [probeCount]) // the pointer cannot leave a probe that is gone
  useEffect(() => { // a key can move the probe while the pointer is on it
    const { at } = useHover.getState()
    if (at?.probe) touch(at.probe, at.y)
  }, [probes])
  if (!view || !probes || !probeCount || width <= 0) return null

  const x = { p1: toX(probes.p1, view, width), p2: toX(probes.p2, view, width) }
  const from = Math.min(Math.max(Math.min(x.p1, x.p2), 0), width)
  const to = Math.min(Math.max(x.p1, x.p2, 0), width)
  const label = formatDelta(probes.p2 - probes.p1)

  const edge = () => layer.current!.getBoundingClientRect().left
  function touch(name: ProbeName, clientY: number) {
    const now = useWorkspace.getState()
    touchProbe({ name, x: edge() + toX(now.probes![name], now.view!, width), y: clientY, held: held.current })
  }

  function start(name: ProbeName, e: React.PointerEvent<HTMLElement>) {
    if (e.button !== 0) return
    e.preventDefault()
    const target = e.currentTarget
    target.setPointerCapture(e.pointerId)
    const offset = e.clientX - edge() - x[name]
    let moved = false // a click selects the probe but keeps its exact time
    const set = (m: PointerEvent, dragging: boolean) => {
      const { view, probes, probeCount } = useWorkspace.getState()
      const at = Math.min(Math.max(m.clientX - edge() - offset, 0), width) // a probe that is held stays in the view
      const t = toTime(at, view!, width)
      const other = name === 'p1' ? 'p2' : 'p1'
      // With the middle button pressed too, both move and keep their distance.
      if (probeCount === 2 && m.buttons & 4) setProbe(other, probes![other] + t - probes![name], dragging)
      setProbe(name, t, dragging)
    }
    const move = (m: PointerEvent) => {
      moved ||= Math.abs(m.clientX - e.clientX) > 2
      if (moved) set(m, true)
      touch(name, m.clientY)
    }
    const end = (m: PointerEvent) => {
      target.removeEventListener('pointermove', move)
      held.current = false
      if (moved) set(m, false)
      else setActiveProbe(name)
    }
    held.current = true
    touch(name, e.clientY)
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
      {probeCount === 2 && <div className="probe-span" style={{ left: from, width: to - from }} />}
      {probeCount === 2 && to - from > 12 && (
        <div className={`dimension ${Math.min(x.p1, x.p2) < 0 ? 'open-start' : ''} ${Math.max(x.p1, x.p2) > width ? 'open-end' : ''}`} style={{ left: from, width: to - from }}>
          {to - from > label.length * 7 + 60 && <span>{label}</span>}
        </div>
      )}
      {PROBES.slice(0, probeCount).map((name) => {
        const outside = x[name] < 0 ? 'before' : x[name] > width ? 'after' : null
        if (outside) {
          return (
            <button key={name} type="button" className={`probe-away ${outside} ${name}`} onClick={() => reveal(name, view)} title={`${name.toUpperCase()} is outside the view. Click to go there.`}>
              {outside === 'before' ? '‹ ' : ''}{name.toUpperCase()}{outside === 'after' ? ' ›' : ''}
            </button>
          )
        }
        return (
          <div key={name} className={`probe ${name} ${activeProbe === name ? 'active' : ''}`} style={{ transform: `translateX(${x[name]}px)` }}
            onPointerDown={(e) => start(name, e)} onMouseMove={(e) => { if (!e.buttons) touch(name, e.clientY) }} onMouseLeave={() => touchProbe(null)}>
            <b>{name.toUpperCase()}</b>
          </div>
        )
      })}
    </div>
  )
}
