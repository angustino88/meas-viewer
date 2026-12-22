import { useQuery } from '@tanstack/react-query'
import { useMemo, useRef } from 'react'
import { api } from '../../api/client'
import { formatSeconds } from '../../shared/format'
import { EventStrip } from '../analysis/EventLayer'
import { useWorkspace } from '../workspace/store'
import { colorOf } from '../workspace/style'
import { toX } from './time'

const HEIGHT = 38

/** The whole recording with the visible part marked. Shows the selected signal. */
export function Overview({ measurementId, left, width }: { measurementId: string; left: number; width: number }) {
  const { full, view, signals, panes, active, probes } = useWorkspace()
  const { setView, fit } = useWorkspace.getState()
  const strip = useRef<HTMLDivElement>(null)
  const id = active ?? panes[0]?.signals[0]
  const signal = id ? signals[id] : undefined

  const query = useQuery({
    queryKey: ['overview', measurementId, id, full?.end],
    queryFn: ({ signal: abort }) => api.signals(measurementId, { signal_ids: [id!], start_ns: null, end_ns: null, max_points: 1000 }, abort),
    enabled: !!id && !!full,
    staleTime: Infinity,
    refetchInterval: (q) => (q.state.data?.signals.some((s) => s.status === 'pending') ? 800 : false),
  })
  const data = query.data?.signals[0]
  const path = useMemo(() => (data?.status === 'ready' && full ? draw(data.t_ns, data.values, data.discrete, full.end) : ''), [data, full])
  if (!full || !view || width <= 0) return <div className="overview" />

  const from = toX(view.start, full, width)
  const to = Math.max(toX(view.end, full, width), from + 4)

  function start(e: React.PointerEvent, part: 'move' | 'start' | 'end') {
    e.preventDefault()
    e.stopPropagation()
    const target = e.currentTarget as HTMLElement
    target.setPointerCapture(e.pointerId)
    const perPixel = (full!.end - full!.start) / width
    const origin = view!
    const move = (m: PointerEvent) => {
      const shift = (m.clientX - e.clientX) * perPixel
      if (part === 'move') setView({ start: origin.start + shift, end: origin.end + shift })
      else if (part === 'start') setView({ start: Math.min(Math.max(origin.start + shift, 0), origin.end - 1000), end: origin.end })
      else setView({ start: origin.start, end: Math.max(Math.min(origin.end + shift, full!.end), origin.start + 1000) })
    }
    const end = () => target.removeEventListener('pointermove', move)
    target.addEventListener('pointermove', move)
    target.addEventListener('pointerup', end, { once: true })
    target.addEventListener('pointercancel', end, { once: true })
  }
  function jump(e: React.PointerEvent) {
    const at = ((e.clientX - strip.current!.getBoundingClientRect().left) / width) * full!.end
    const half = (view!.end - view!.start) / 2
    setView({ start: at - half, end: at + half })
  }

  return (
    <div className="overview">
      <span className="overview-label" style={{ width: left - 12 }}>
        <b>{signal?.name ?? 'Overview'}</b>
        <span className="muted">{formatSeconds(full.end, 1)} s in total</span>
      </span>
      <div className="overview-strip" ref={strip} style={{ left, width }} onPointerDown={jump} onDoubleClick={fit} title="Click to jump, drag the window to move, double-click to show everything">
        <svg viewBox={`0 0 1000 ${HEIGHT}`} preserveAspectRatio="none" aria-hidden="true">
          <path d={path} style={{ stroke: signal && colorOf(signal) }} />
        </svg>
        <EventStrip full={full} width={width} />
        <i className="shade" style={{ left: 0, width: from }} />
        <i className="shade" style={{ left: to, right: 0 }} />
        {probes && (['p1', 'p2'] as const).map((p) => <i key={p} className={`overview-probe ${p}`} style={{ left: toX(probes[p], full, width) }} />)}
        <div className="overview-window" style={{ left: from, width: to - from }} onPointerDown={(e) => start(e, 'move')}>
          <i className="edge start" onPointerDown={(e) => start(e, 'start')} />
          <i className="edge end" onPointerDown={(e) => start(e, 'end')} />
        </div>
      </div>
    </div>
  )
}

function draw(t: number[], values: (number | null)[], stepped: boolean, end: number): string {
  let min = Infinity
  let max = -Infinity
  for (const v of values) if (v !== null) { min = Math.min(min, v); max = Math.max(max, v) }
  if (min === Infinity) return ''
  const y = (v: number) => (max === min ? HEIGHT / 2 : HEIGHT - 4 - ((v - min) / (max - min)) * (HEIGHT - 8)).toFixed(1)
  let path = ''
  let pen = false
  values.forEach((v, i) => {
    if (v === null) { pen = false; return }
    const x = ((t[i]! / end) * 1000).toFixed(1)
    path += pen ? (stepped ? `H${x}V${y(v)}` : `L${x} ${y(v)}`) : `M${x} ${y(v)}`
    pen = true
  })
  return path
}
