import { type DragEvent, useEffect, useMemo, useRef, useState } from 'react'
import { api } from '../../api/client'
import type { ProbeResult } from '../../api/types'
import { formatSeconds } from '../../shared/format'
import { IconButton, Spinner } from '../../shared/ui'
import { moveSeries, useSeries, useSettledView } from '../workspace/data'
import { LanePointers } from '../live/PointerLayer'
import { lockedIn, type Pane, useWorkspace } from '../workspace/store'
import { around, isOutOfSight, spanOf } from '../workspace/where'
import { Chart } from './Chart'
import { LegendRow } from './LegendRow'
import { useByHand } from './moveByHand'
import { hasPoints, pointRadius } from './samples'
import { drawnIn } from './scaling'

interface Props {
  measurementId: string
  pane: Pane
  height: number
  legend: number // width
  plot: number // width of the drawing area without axes
  axes: number // axes to reserve, the same for all lanes
  axis: number // width of each of them, 0 when they are switched off
  above?: string // the lanes next to it, to change places with
  below?: string
  resting: boolean // nothing is ticked: only its rows in the legend
  note: boolean // nothing at all is shown: says how to show a signal again
  values: Map<string, ProbeResult>
  current: boolean
  dropping: boolean
  drop: { onDragOver: (e: DragEvent) => void; onDragLeave: () => void; onDrop: (e: DragEvent) => void }
}

export function Lane({ measurementId, pane, height, legend, plot, axes, axis, above, below, resting, note, values, current, dropping, drop }: Props) {
  const all = useWorkspace((s) => s.signals)
  const active = useWorkspace((s) => s.active)
  const selected = useWorkspace((s) => s.selected)
  const show = useWorkspace((s) => s.show)
  const stacked = useWorkspace((s) => s.bands[pane.id])
  const { swapPanes, resizePane } = useWorkspace.getState()
  const signals = pane.signals.map((id) => all[id]!)
  const panes = useWorkspace((s) => s.panes)
  const most = useWorkspace((s) => s.most)
  const locked = lockedIn({ panes, most })
  const visible = drawnIn({ signals: all, selected, show, panes, most }, pane.signals).map((id) => all[id]!)
  const element = useRef<HTMLDivElement>(null)
  const near = useNear(element)
  const query = useSeries(measurementId, visible.map((s) => s.id), plot, near)
  const compared = useWorkspace((s) => s.compared)
  const hand = useByHand()
  // While a recording is moved, its curves go along at once. The answer of the server comes later.
  const moves = JSON.stringify(compared.map((c) => [c.id, c.offset + (c.id === hand.recording ? hand.by : 0) - (query.data?.offsets[c.id] ?? c.offset)]))
  const results = useMemo(() => {
    const by = new Map<string, number>(JSON.parse(moves))
    return new Map(query.data?.signals.map((r) => [r.id, r.status === 'ready' ? moveSeries(r, by.get(all[r.id]?.recording ?? '') ?? 0) : r]))
  }, [query.data, moves])
  const ready = visible.flatMap((s) => {
    const r = results.get(s.id)
    return r?.status === 'ready' ? [{ signal: { ...s, discrete: r.discrete, value_table: r.value_table }, data: r }] : []
  })
  const samples = useWorkspace((s) => s.samples)
  const chosen = ready.filter((r) => selected.includes(r.signal.id) && r.data.samples > 0)
  const dense = samples && chosen.length > 0 && chosen.every((r) => r.signal.style.connect !== 'points' && hasPoints(r.signal, selected) && !pointRadius(r.data, plot))
  const waiting = near && visible.some((s) => !results.has(s.id) || results.get(s.id)?.status === 'pending')
  // Where the data is, when nothing of it can be seen: the selected signal, or the first one.
  const view = useSettledView()
  const spans = ready.flatMap(({ signal: { id }, data }) => { const span = spanOf(data); return span ? [{ id, span }] : [] })
  const { setSpans, rescale } = useWorkspace.getState()
  useEffect(() => setSpans(Object.fromEntries(spans.map(({ id, span }) => [id, span]))), [query.data]) // after the length of the recording, which `useSeries` sets
  const away = view && spans.length > 0 && spans.every(({ span }) => isOutOfSight(span, view)) ? (spans.find(({ id }) => id === active) ?? spans[0]!).span : null
  const failed = visible.flatMap((s) => {
    const r = results.get(s.id)
    return r?.status === 'failed' ? [{ signal: s, error: r.error }] : []
  })

  function startResize(e: React.PointerEvent<HTMLDivElement>) {
    const { clientY, currentTarget, pointerId } = e
    currentTarget.setPointerCapture(pointerId)
    const move = (m: PointerEvent) => resizePane(pane.id, (pane.weight * Math.max(height + m.clientY - clientY, 20)) / height)
    currentTarget.addEventListener('pointermove', move)
    const end = () => currentTarget.removeEventListener('pointermove', move)
    currentTarget.addEventListener('pointerup', end, { once: true })
    currentTarget.addEventListener('pointercancel', end, { once: true })
  }

  return (
    <div ref={element} data-pane={pane.id} className={`lane ${resting ? 'rest' : ''} ${dropping ? 'dropping' : ''}`} style={{ height }} {...drop}>
      <div className="lane-legend" style={{ width: legend }}>
        {signals.map((s) => <LegendRow key={s.id} signal={s} locked={locked.has(s.id)} active={s.id === active} selected={selected.includes(s.id)} result={values.get(s.id)} current={current} />)}
      </div>
      <div className="lane-tools">
        {above && <IconButton icon="up" label="Move lane up" onClick={() => swapPanes(pane.id, above)} />}
        {below && <IconButton icon="down" label="Move lane down" onClick={() => swapPanes(pane.id, below)} />}
      </div>
      <div className="lane-plot">
        {near && ready.length > 0 && plot > 0 && (
          <Chart paneId={pane.id} signals={ready.map((r) => r.signal)} bands={ready.map((r) => r.signal.id).filter((id) => stacked?.includes(id))} data={ready.map((r) => r.data)} source={results} plot={plot} height={height - 1} axes={axes} axis={axis} active={active} selected={selected} />
        )}
        <LanePointers pane={pane} left={axes * axis} width={plot} />
        {dense && <span className="dense">Zoom in to see the sample points</span>}
        <div className="lane-state">
          {waiting && <Spinner label={ready.length ? 'Loading more signals' : 'Reading signal from the file'} />}
          {query.error && <span className="error-text">{query.error.message}</span>}
          {failed.map((f) => (
            <span key={f.signal.id} className="error-text">
              {f.signal.name} could not be read: {f.error}{' '}
              <button type="button" onClick={() => api.retryGroup(f.signal.recording ?? measurementId, f.signal.groupId).catch(() => {}).then(() => query.refetch())}>Try again</button>
            </span>
          ))}
          {ready.filter((r) => !r.data.t_ns.length).map((r) => <span key={r.signal.id} className="muted">{r.signal.name} has no samples in this recording</span>)}
          {away && <button type="button" title={`${formatSeconds(away.start)} s to ${formatSeconds(away.end)} s`} onClick={() => rescale({ view: around(away) })}>Go to the data at {formatSeconds(away.start, 1)} s</button>}
          {note && !locked.size && <span className="muted">Not shown. Tick a signal in the legend to show it.</span>}
        </div>
      </div>
      <div className="lane-resize" onPointerDown={startResize} title="Drag to change the height" />
    </div>
  )
}

/** Whether a lane is in the visible part of the graph, or close to it. Others load nothing. */
function useNear(element: React.RefObject<HTMLDivElement | null>): boolean {
  const [near, setNear] = useState(false)
  useEffect(() => {
    const lane = element.current!
    const observer = new IntersectionObserver((entries) => setNear(entries.at(-1)!.isIntersecting), { root: lane.parentElement, rootMargin: '250px' })
    observer.observe(lane)
    return () => observer.disconnect()
  }, [element])
  return near
}
