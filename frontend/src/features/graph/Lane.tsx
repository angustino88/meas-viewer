import { type DragEvent, useEffect, useMemo, useRef } from 'react'
import uPlot from 'uplot'
import { api } from '../../api/client'
import type { ProbeResult, SeriesData } from '../../api/types'
import { formatValue } from '../../shared/format'
import { cssVar, useTheme } from '../../shared/theme'
import { IconButton, Spinner } from '../../shared/ui'
import { drawn, useSeries } from '../workspace/data'
import { type Pane, type PlottedSignal, useWorkspace, yKey } from '../workspace/store'
import { align } from './align'
import { useHover } from './hover'
import { LegendRow } from './LegendRow'
import { compact, rangeFor, scaleKey } from './scales'
import { timeTicks } from './time'

export const AXIS = 58
export const RIGHT = 14

interface Props {
  measurementId: string
  pane: Pane
  height: number
  legend: number // width
  plot: number // width of the drawing area without axes
  axes: number // axes to reserve, the same for all lanes
  first: boolean
  last: boolean
  values: Map<string, ProbeResult>
  current: boolean
  dropping: boolean
  drop: { onDragOver: (e: DragEvent) => void; onDragLeave: () => void; onDrop: (e: DragEvent) => void }
}

export function Lane({ measurementId, pane, height, legend, plot, axes, first, last, values, current, dropping, drop }: Props) {
  const all = useWorkspace((s) => s.signals)
  const active = useWorkspace((s) => s.active)
  const { movePane, resizePane } = useWorkspace.getState()
  const signals = pane.signals.map((id) => all[id]!)
  const visible = signals.filter((s) => s.visible)
  const query = useSeries(measurementId, visible.map((s) => s.id), plot)
  const results = new Map(query.data?.signals.map((r) => [r.id, r]))
  const ready = visible.flatMap((s) => {
    const r = results.get(s.id)
    return r?.status === 'ready' ? [{ signal: { ...s, discrete: r.discrete, value_table: r.value_table }, data: r }] : []
  })
  const waiting = visible.some((s) => !results.has(s.id) || results.get(s.id)?.status === 'pending')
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
    <div className={`lane ${dropping ? 'dropping' : ''}`} style={{ height }} {...drop}>
      <div className="lane-legend" style={{ width: legend }}>
        {signals.map((s) => <LegendRow key={s.id} signal={s} active={s.id === active} result={values.get(s.id)} current={current} />)}
        <div className="lane-tools">
          {!first && <IconButton icon="up" label="Move lane up" onClick={() => movePane(pane.id, -1)} />}
          {!last && <IconButton icon="down" label="Move lane down" onClick={() => movePane(pane.id, 1)} />}
        </div>
      </div>
      <div className="lane-plot">
        {ready.length > 0 && plot > 0 && (
          <Chart paneId={pane.id} signals={ready.map((r) => r.signal)} data={ready.map((r) => r.data)} source={query.data} plot={plot} height={height - 1} axes={axes} active={active} />
        )}
        <div className="lane-state">
          {waiting && <Spinner label={ready.length ? 'Loading more signals' : 'Reading signal from the file'} />}
          {query.error && <span className="error-text">{query.error.message}</span>}
          {failed.map((f) => (
            <span key={f.signal.id} className="error-text">
              {f.signal.name} could not be read: {f.error}{' '}
              <button type="button" onClick={() => api.retryGroup(measurementId, f.signal.groupId).then(() => query.refetch())}>Try again</button>
            </span>
          ))}
          {!visible.length && <span className="muted">Hidden. Use the eye in the legend to show it.</span>}
        </div>
      </div>
      <div className="lane-resize" onPointerDown={startResize} title="Drag to change the height" />
    </div>
  )
}

interface ChartProps {
  paneId: string
  signals: PlottedSignal[]
  data: SeriesData[]
  source: unknown
  plot: number
  height: number
  axes: number
  active: string | null
}

function Chart({ paneId, signals, data, source, plot, height, axes, active }: ChartProps) {
  const host = useRef<HTMLDivElement>(null)
  const chart = useRef<uPlot | null>(null)
  const theme = useTheme((s) => s.theme)
  const samples = useWorkspace((s) => s.samples)
  const yRanges = useWorkspace((s) => s.yRanges)
  const width = axes * AXIS + plot + RIGHT
  // `source` changes with every server answer, the IDs when a signal is hidden.
  const aligned = useMemo(() => align(data), [source, data.map((d) => d.id).join()])
  const keys = [...new Set(signals.map(scaleKey))]
  // uPlot asks for ticks before the browser has laid out the element, so it cannot be measured.
  const area = useRef({ plot, height })
  area.current = { plot, height }
  // Rebuild the chart only when its structure changes, never for new data or a new range.
  const structure = JSON.stringify([theme, axes, paneId, samples, signals.map((s) => [s.id, s.color, s.dashed, s.discrete, s.unit, s.value_table])])

  useEffect(() => {
    const grid = { stroke: cssVar('--grid'), width: 1 }
    const font = `500 12px ${cssVar('--font')}`
    const options: uPlot.Options = {
      width, height,
      padding: [0, RIGHT, 0, (axes - keys.length) * AXIS],
      legend: { show: false },
      focus: { alpha: 1 },
      cursor: {
        sync: { key: 'measurement', setSeries: false },
        y: false,
        drag: { x: true, y: false, setScale: false, dist: 4 },
        points: { size: 7, width: 2 },
        bind: {
          mousedown: (_u, _t, handler) => (e) => {
            if (e.button === 0 && !e.shiftKey) handler(e)
            return null
          },
          dblclick: () => () => { useWorkspace.getState().fit(); return null },
        },
      },
      scales: {
        x: { time: false, auto: false },
        ...Object.fromEntries(keys.map((key) => [key, { range: rangeFor(paneId, key) }])),
      },
      axes: [
        {
          // Labels are drawn once for all lanes, by TimeAxis. Here only the grid lines.
          grid, size: 0, gap: 0, ticks: { show: false }, font,
          splits: (_u, _i, min, max) => timeTicks({ start: min * 1e9, end: max * 1e9 }, area.current.plot).ticks.map((t) => t / 1e9),
          values: (_u, splits) => splits.map(() => ''),
        },
        ...keys.map((key, i): uPlot.Axis => {
          const members = signals.filter((s) => scaleKey(s) === key)
          const table = members[0]!.value_table
          const slot = members[0]!.color + 1
          const own = members.length === 1
          return {
            scale: key, side: 3, size: AXIS, gap: 4, font,
            stroke: cssVar(own ? `--series-${slot}-text` : '--text-2'),
            border: { show: true, stroke: cssVar(own ? `--series-${slot}` : '--text-2'), width: own ? 2 : 1 },
            ticks: { stroke: cssVar(own ? `--series-${slot}` : '--text-2'), width: 1, size: 4 },
            grid: { ...grid, show: i === 0 },
            space: table ? 15 : 26,
            // A label at the edge of a lane would be cut in half.
            filter: (u, splits) => splits.map((v) => {
              const y = u.valToPos(v, key)
              return y > 7 && y < area.current.height - 7 ? v : null
            }),
            incrs: key.startsWith('state:') ? [1, 2, 5, 10, 20, 50, 100, 1000, 10000, 1e5, 1e6, 1e7, 1e8, 1e9] : undefined,
            values: (_u, ticks) => ticks.map((t) => (t === null ? '' : table ? (table[t] ?? '').slice(0, 9) : compact(t))),
          }
        }),
      ],
      series: [
        {},
        ...signals.map((s): uPlot.Series => ({
          scale: scaleKey(s),
          stroke: cssVar(`--series-${s.color + 1}`),
          width: 1.5,
          dash: s.dashed ? [6, 4] : undefined,
          spanGaps: false,
          points: {
            show: (u, _i, i0, i1) => (i1 - i0) < (u.bbox.width / devicePixelRatio) / (samples ? 4 : 14),
            size: 5, stroke: cssVar(`--series-${s.color + 1}`), fill: cssVar('--plot'),
          },
          paths: s.discrete ? uPlot.paths.stepped!({ align: 1 }) : uPlot.paths.linear!(),
        })),
      ],
      hooks: {
        setSelect: [(u) => {
          if (u.select.width < 4) return
          const start = u.posToVal(u.select.left, 'x') * 1e9
          const end = u.posToVal(u.select.left + u.select.width, 'x') * 1e9
          u.setSelect({ left: 0, width: 0, top: 0, height: 0 }, false)
          useWorkspace.getState().setView({ start, end })
        }],
      },
      plugins: [readout(signals)],
    }
    const u = new uPlot(options, aligned, host.current!)
    chart.current = u
    showView(u)
    return () => { u.destroy(); chart.current = null }
  }, [structure])

  useEffect(() => {
    data.forEach((d) => drawn.set(d.id, d))
    const u = chart.current
    u?.batch(() => { u.setData(aligned, false); showView(u) })
  }, [aligned, structure])

  useEffect(() => {
    chart.current?.setSize({ width, height })
    chart.current?.redraw(true, true) // the Y axes need other steps for another height
  }, [width, height, structure])
  useEffect(() => { if (chart.current) showView(chart.current) }, [yRanges, structure])

  // The selected curve is stronger, so it can be followed between others.
  useEffect(() => {
    const u = chart.current
    if (!u) return
    signals.forEach((s, i) => { u.series[i + 1]!.width = s.id === active ? 2.5 : 1.5 })
    u.redraw(true, true) // without the second `true` it would cancel a resize that is still waiting
  }, [active, structure])

  // Follow the shared time range directly, without rendering React for every step.
  useEffect(() => {
    let frame = 0
    const stop = useWorkspace.subscribe((s, old) => {
      if (s.view === old.view) return
      cancelAnimationFrame(frame)
      frame = requestAnimationFrame(() => chart.current && showView(chart.current))
    })
    return () => { stop(); cancelAnimationFrame(frame) }
  }, [])

  return (
    <>
      <div ref={host} />
      {keys.map((key, i) => (
        <AxisGrip key={key} left={(axes - keys.length + i) * AXIS} name={yKey(paneId, key)}
          range={() => { const { min, max } = chart.current!.scales[key]!; return [min!, max!] }} />
      ))}
    </>
  )
}

/** Y axis: drag moves the curve, the wheel scales it, a double click fits it again. */
function AxisGrip({ left, name, range }: { left: number; name: string; range: () => [number, number] }) {
  const element = useRef<HTMLDivElement>(null)
  const read = useRef(range)
  read.current = range
  const { setY } = useWorkspace.getState()

  useEffect(() => {
    const e = element.current!
    const wheel = (w: WheelEvent) => {
      w.preventDefault()
      w.stopPropagation()
      const [min, max] = read.current()
      const box = e.getBoundingClientRect()
      const at = max - ((w.clientY - box.top) / box.height) * (max - min)
      const factor = Math.exp(Math.max(-100, Math.min(100, w.deltaY)) / 400)
      setY(name, [at - (at - min) * factor, at + (max - at) * factor])
    }
    e.addEventListener('wheel', wheel, { passive: false })
    return () => e.removeEventListener('wheel', wheel)
  }, [name, setY])

  function start(e: React.PointerEvent<HTMLDivElement>) {
    const target = e.currentTarget
    const [min, max] = read.current()
    const from = e.clientY
    target.setPointerCapture(e.pointerId)
    const move = (m: PointerEvent) => {
      const shift = ((m.clientY - from) / target.clientHeight) * (max - min)
      setY(name, [min + shift, max + shift])
    }
    const end = () => target.removeEventListener('pointermove', move)
    target.addEventListener('pointermove', move)
    target.addEventListener('pointerup', end, { once: true })
    target.addEventListener('pointercancel', end, { once: true })
  }
  return (
    <div ref={element} className="axis-grip" style={{ left, width: AXIS }} onPointerDown={start} onDoubleClick={() => setY(name, null)}
      title="Drag to move, wheel to scale, double-click to fit" />
  )
}

function showView(u: uPlot) {
  const view = useWorkspace.getState().view
  if (view) u.setScale('x', { min: view.start / 1e9, max: view.end / 1e9 })
}

/** Values under the pointer, for the lane it is in. */
function readout(signals: PlottedSignal[]): uPlot.Plugin {
  let inside = false
  const box = document.createElement('div')
  box.className = 'hover-values'
  const rows = signals.map((s) => {
    const row = document.createElement('div')
    const mark = document.createElement('i')
    mark.style.background = cssVar(`--series-${s.color + 1}`)
    const value = document.createElement('b')
    row.append(mark, value)
    if (signals.length > 1) row.append(s.name)
    box.append(row)
    return value
  })
  function update(u: uPlot) {
    const { left, idx } = u.cursor
    const shown = inside && left != null && left >= 0 && idx != null
    box.style.display = shown ? '' : 'none'
    if (!shown) return
    useHover.setState({ t: u.posToVal(left, 'x') * 1e9 })
    signals.forEach((s, i) => {
      const values = u.data[i + 1]!
      let k = idx
      while (k > 0 && values[k] === undefined) k--
      const v = values[k]
      rows[i]!.textContent = v == null ? 'no value' : `${s.value_table?.[v] ?? formatValue(v, 6)} ${s.unit}`
    })
    const flip = left > u.over.clientWidth - 190
    box.style.transform = `translateX(${flip ? left - 12 : left + 12}px) ${flip ? 'translateX(-100%)' : ''}`
  }
  return {
    hooks: {
      init: (u) => {
        box.style.display = 'none'
        u.over.append(box)
        u.over.addEventListener('mouseenter', () => { inside = true })
        u.over.addEventListener('mouseleave', () => { inside = false; box.style.display = 'none'; useHover.setState({ t: null }) })
      },
      setCursor: update,
    },
  }
}
