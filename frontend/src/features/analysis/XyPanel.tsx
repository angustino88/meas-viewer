import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { type PointerEvent, useEffect, useRef, useState } from 'react'
import { useShallow } from 'zustand/react/shallow'
import { api } from '../../api/client'
import type { Group, SignalInfo, XyData } from '../../api/types'
import { formatCount, formatSeconds, formatValue } from '../../shared/format'
import { cssVar, useTheme } from '../../shared/theme'
import { Empty, Icon, Notice, Spinner } from '../../shared/ui'
import { compact, ticksBetween } from '../graph/scales'
import { previewValue, useDebounced, useProbeValues, useSettledView } from '../workspace/data'
import { PROBES, type Range, useWorkspace } from '../workspace/store'
import { SignalPicker } from './SignalPicker'
import { closestPoint, colorAt, limits, pairOf, type Plot, stepOf, TIME_STEPS, toX, toY, useXy } from './xy'

const EDGE = { left: 62, right: 16, top: 12, bottom: 40 }
const TIP = 96 // height of the text next to a point
const LINE_UP_TO = 20_000 // more points are a cloud, in which a line only hides the shape

/** One signal over another one, for example torque over engine speed. */
export function XyPanel({ measurementId, groups }: { measurementId: string; groups: Group[] }) {
  const chosen = useXy()
  const { selected, plotted, probes, dragging } = useWorkspace(useShallow((s) => ({ selected: s.selected, plotted: s.panes, probes: s.probes, dragging: s.dragging })))
  const { x, y } = pairOf(chosen, selected, plotted.flatMap((p) => p.signals), groups)
  const two = useWorkspace((s) => s.probeCount === 2)
  const between = two && chosen.range === 'probes'
  const view = useSettledView()
  const settled = useDebounced(dragging ? null : probes, 150)
  const range: Range | null = !between ? view : settled && { start: Math.min(settled.p1, settled.p2), end: Math.max(settled.p1, settled.p2) }
  const query = useQuery({
    queryKey: ['xy', measurementId, x?.id, y?.id, range?.start, range?.end],
    queryFn: ({ signal }) => api.xy(measurementId, { x_id: x!.id, y_id: y!.id, start_ns: range!.start, end_ns: range!.end }, signal),
    enabled: !!x && !!y && !!range,
    // While moving in time the old points stay, but never those of other signals.
    placeholderData: (old, last) => (last?.queryKey[2] === x?.id && last?.queryKey[3] === y?.id ? keepPreviousData(old) : undefined),
    staleTime: Infinity,
    retry: false,
    refetchInterval: (q) => (q.state.data?.status === 'pending' ? 600 : false),
  })
  const data = query.data?.status === 'ready' ? query.data : null

  return (
    <div className="xy">
      <div className="xy-tools">
        <span>Y</span><SignalPicker groups={groups} value={y} onPick={(s) => useXy.setState({ x: x?.id ?? null, y: s.id })} />
        <button type="button" title="Swap the axes" disabled={!x || !y} onClick={() => useXy.setState({ x: y!.id, y: x!.id })}><Icon name="swap" /> over</button>
        <span>X</span><SignalPicker groups={groups} value={x} onPick={(s) => useXy.setState({ x: s.id, y: y?.id ?? null })} />
        <div className="segmented" role="group" aria-label="Time range">
          <button type="button" aria-pressed={!between} onClick={() => useXy.setState({ range: 'view' })}>Visible time</button>
          <button type="button" aria-pressed={between} onClick={() => { useWorkspace.getState().setProbeCount(2); useXy.setState({ range: 'probes' }) }}>P1 to P2</button>
        </div>
        <label className="check" title="Faint at the start of the time range and strong at its end, so that you see which way the values went"><input type="checkbox" checked={chosen.timed} onChange={(e) => useXy.setState({ timed: e.target.checked })} />Color by time</label>
        <span className="muted small">{data && `${formatCount(data.samples)} points`}</span>
      </div>
      {query.error ? <Notice tone="error">{query.error.message}</Notice>
        : !x || !y ? <Empty icon="scatter">Choose two signals. With two signals selected in the graph, they are taken from there.</Empty>
        : !data ? <div className="empty"><Spinner label="Reading the samples" /></div>
        : !data.samples ? <Empty icon="scatter">The two signals have no common samples in this time range.</Empty>
        : <Scatter measurementId={measurementId} data={data} x={x} y={y} range={range!} timed={chosen.timed} />}
    </div>
  )
}

function Scatter({ measurementId, data, x, y, range, timed }: { measurementId: string; data: XyData; x: SignalInfo; y: SignalInfo; range: Range; timed: boolean }) {
  const box = useRef<HTMLDivElement>(null)
  const canvas = useRef<HTMLCanvasElement>(null)
  const [size, setSize] = useState({ width: 0, height: 0 })
  const [hovered, setHovered] = useState<number | null>(null)
  const theme = useTheme((s) => s.theme)
  const { probes, probeCount, dragging } = useWorkspace(useShallow(({ probes, probeCount, dragging }) => ({ probes, probeCount, dragging })))
  const { values } = useProbeValues(measurementId, [x.id, y.id])
  const plotted = useWorkspace((s) => s.signals[y.id])
  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setSize({ width: Math.floor(entry!.contentRect.width), height: Math.floor(entry!.contentRect.height) }))
    observer.observe(box.current!)
    return () => observer.disconnect()
  }, [])
  useEffect(() => setHovered(null), [data])

  const plot: Plot = {
    left: EDGE.left, top: EDGE.top, width: Math.max(size.width - EDGE.left - EDGE.right, 1), height: Math.max(size.height - EDGE.top - EDGE.bottom, 1),
    x: limits(data.x), y: limits(data.y),
  }
  const color = plotted ? plotted.style.custom ?? `var(--series-${plotted.color + 1})` : 'var(--series-1)'

  useEffect(() => {
    if (!size.width || !size.height) return
    const ratio = devicePixelRatio
    Object.assign(canvas.current!, { width: size.width * ratio, height: size.height * ratio })
    const ctx = canvas.current!.getContext('2d')!
    ctx.scale(ratio, ratio)
    ctx.font = `500 12px ${cssVar('--font')}`
    ctx.fillStyle = cssVar('--text-2')
    ctx.strokeStyle = cssVar('--grid')
    ctx.beginPath()
    ctx.textAlign = 'center'
    for (const v of ticksBetween(...plot.x, plot.width, 80)) {
      const at = Math.round(toX(plot, v)) + 0.5
      ctx.moveTo(at, plot.top); ctx.lineTo(at, plot.top + plot.height)
      ctx.fillText(compact(v), at, plot.top + plot.height + 15)
    }
    ctx.textAlign = 'right'
    ctx.textBaseline = 'middle'
    for (const v of ticksBetween(...plot.y, plot.height, 32)) {
      const at = Math.round(toY(plot, v)) + 0.5
      ctx.moveTo(plot.left, at); ctx.lineTo(plot.left + plot.width, at)
      ctx.fillText(compact(v), plot.left - 6, at)
    }
    ctx.stroke()
    ctx.strokeStyle = cssVar('--line')
    ctx.strokeRect(plot.left + 0.5, plot.top + 0.5, plot.width, plot.height)

    const paint = plotted ? plotted.style.custom ?? cssVar(`--series-${plotted.color + 1}`) : cssVar('--series-1')
    ctx.strokeStyle = ctx.fillStyle = paint
    // Without the points that cover each other, a line would connect the wrong ones.
    if (data.x.length === data.samples && data.x.length <= LINE_UP_TO) {
      ctx.globalAlpha = 0.25
      ctx.beginPath()
      data.x.forEach((v, i) => ctx.lineTo(toX(plot, v), toY(plot, data.y[i]!)))
      ctx.stroke()
    }
    ctx.globalAlpha = data.x.length > 5000 ? 0.6 : 0.85
    const r = data.x.length > 5000 ? 1 : 1.75
    const steps = timed ? Array.from({ length: TIME_STEPS }, (_, i) => colorAt(i, paint, cssVar('--plot'), cssVar('--text'))) : null
    if (steps) ctx.globalAlpha = 1 // two light points would look like a dark one
    let step = -1
    data.x.forEach((v, i) => {
      const now = steps ? stepOf(data.t_ns[i]!, range) : -1
      if (now !== step) ctx.fillStyle = steps![step = now]!
      ctx.fillRect(toX(plot, v) - r, toY(plot, data.y[i]!) - r, r * 2, r * 2)
    })
  }, [data, size, theme, plotted?.color, plotted?.style.custom, timed])

  function move(e: PointerEvent) {
    const at = box.current!.getBoundingClientRect()
    setHovered(closestPoint(data, plot, e.clientX - at.left, e.clientY - at.top))
  }
  function setP1() {
    if (hovered === null) return
    const s = useWorkspace.getState()
    s.setProbe('p1', data.t_ns[hovered]!)
    s.showProbe()
  }
  const marks = PROBES.slice(0, probeCount).flatMap((name) => {
    const t = probes?.[name]
    if (t === undefined || t < range.start || t > range.end) return []
    // Not from the points, because those that cover each other are missing there.
    const [a, b] = [x.id, y.id].map((id) => {
      const known = values.get(id)
      return dragging ? previewValue(id, t) : known?.status === 'ready' ? known[name].value : null
    })
    return a === null || a === undefined || b === null || b === undefined ? [] : [{ name, left: toX(plot, Number(a)), top: toY(plot, Number(b)) }]
  })
  const point = hovered !== null && hovered < data.x.length ? { left: toX(plot, data.x[hovered]!), top: toY(plot, data.y[hovered]!), i: hovered } : null
  const title = (s: SignalInfo) => `${s.name}${s.unit && ` (${s.unit})`}`
  return (
    <div className="xy-plot" ref={box} onPointerMove={move} onPointerLeave={() => setHovered(null)} onClick={setP1}>
      <canvas ref={canvas} style={size} role="img" aria-label={`${y.name} over ${x.name}`} />
      <span className="xy-title x">{title(x)}</span>
      {timed && (
        <span className="xy-times">
          {formatSeconds(range.start, 1)} s <i style={{ background: `linear-gradient(to right, ${Array.from({ length: TIME_STEPS }, (_, i) => colorAt(i, color, 'var(--plot)', 'var(--text)')).join()})` }} /> {formatSeconds(range.end, 1)} s
        </span>
      )}
      <span className="xy-title y">{title(y)}</span>
      {marks.map((m) => <b key={m.name} className={`xy-probe ${m.name}`} style={{ left: m.left, top: m.top }}><span>{m.name.toUpperCase()}</span></b>)}
      {point && (
        <>
          <i className="xy-ring" style={{ left: point.left, top: point.top, borderColor: color }} />
          <dl className="xy-tip" style={{ top: Math.max(Math.min(point.top - 30, size.height - TIP), 4), ...(point.left > size.width / 2 ? { right: size.width - point.left + 12 } : { left: point.left + 12 }) }}>
            <dt>{y.name}</dt><dd>{formatValue(data.y[point.i]!)} {y.unit}</dd>
            <dt>{x.name}</dt><dd>{formatValue(data.x[point.i]!)} {x.unit}</dd>
            <dt>Time</dt><dd>{formatSeconds(data.t_ns[point.i]!, 6)} s</dd>
            <dd className="muted small">Click to move P1 here</dd>
          </dl>
        </>
      )}
    </div>
  )
}
