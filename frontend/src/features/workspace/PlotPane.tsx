import { useEffect, useMemo, useRef } from 'react'
import uPlot from 'uplot'
import type { SeriesData } from '../../api/types'
import { api } from '../../api/client'
import { formatSeconds } from '../../shared/format'
import { cssVar, useTheme } from '../../shared/theme'
import { IconButton, Spinner } from '../../shared/ui'
import { align } from './align'
import { drawn, useSeries } from './data'
import { DRAG_TYPE, scaleKey } from './PlotArea'
import { type Pane, type PlottedSignal, useWorkspace } from './store'

const AXIS_WIDTH = 62
const AXIS_LABEL = 16
const HEADER = 24

interface Props {
  measurementId: string
  pane: Pane
  width: number
  height: number
  axes: number
  first: boolean
  last: boolean
}

export function PlotPane({ measurementId, pane, width, height, axes, first, last }: Props) {
  const all = useWorkspace((s) => s.signals)
  const { toggle, remove, movePane, fit } = useWorkspace.getState()
  const signals = pane.signals.map((id) => all[id]!)
  const visible = signals.filter((s) => s.visible)
  const query = useSeries(measurementId, visible.map((s) => s.id), width)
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

  return (
    <div className="pane" style={{ height }}>
      <div className="pane-header" style={{ height: HEADER }}>
        {signals.map((s) => (
          <span key={s.id} className={`chip ${s.visible ? '' : 'off'}`} draggable title={`${s.group}: ${s.name}\nDrag to another chart`}
            onDragStart={(e) => { e.dataTransfer.setData(DRAG_TYPE, s.id); e.dataTransfer.effectAllowed = 'move' }}>
            <i className={`line ${s.dashed ? 'dashed' : ''}`} style={{ color: `var(--series-${s.color + 1})` }} />
            <button type="button" className="chip-name" onClick={() => toggle(s.id)} title={s.visible ? 'Click to hide' : 'Click to show'}>{s.name}</button>
            {s.unit && <span className="muted">{s.unit}</span>}
            <button type="button" className="chip-close" aria-label={`Remove ${s.name}`} onClick={() => remove(s.id)}>×</button>
          </span>
        ))}
        <span className="spacer" />
        {!first && <IconButton icon="up" label="Move chart up" onClick={() => movePane(pane.id, -1)} />}
        {!last && <IconButton icon="down" label="Move chart down" onClick={() => movePane(pane.id, 1)} />}
      </div>
      {ready.length > 0 && (
        <Chart signals={ready.map((r) => r.signal)} data={ready.map((r) => r.data)} source={query.data} width={width} height={height - HEADER} axes={axes} first={first} onFit={fit} />
      )}
      <div className="pane-state">
        {waiting && <Spinner label={ready.length ? 'Loading more signals' : 'Reading signal from the file'} />}
        {query.error && <span className="error-text">{query.error.message}</span>}
        {failed.map((f) => (
          <span key={f.signal.id} className="error-text">
            {f.signal.name} could not be read: {f.error}{' '}
            <button type="button" onClick={() => api.retryGroup(measurementId, f.signal.groupId).then(() => query.refetch())}>Try again</button>
          </span>
        ))}
        {!signals.some((s) => s.visible) && <span className="muted">All signals in this chart are hidden</span>}
      </div>
    </div>
  )
}

interface ChartProps {
  signals: PlottedSignal[]
  data: SeriesData[]
  source: unknown
  width: number
  height: number
  axes: number
  first: boolean
  onFit: () => void
}

function Chart({ signals, data, source, width, height, axes, first, onFit }: ChartProps) {
  const host = useRef<HTMLDivElement>(null)
  const plot = useRef<uPlot | null>(null)
  const theme = useTheme((s) => s.theme)
  // `source` changes with every server answer, the IDs when a signal is hidden.
  const aligned = useMemo(() => align(data), [source, data.map((d) => d.id).join()])
  // Rebuild the chart only when its structure changes, never for new data or a new range.
  const structure = JSON.stringify([theme, axes, first, signals.map((s) => [s.id, s.color, s.dashed, s.discrete, s.unit, s.value_table])])

  useEffect(() => {
    const ink = cssVar('--text-secondary')
    const grid = { stroke: cssVar('--grid'), width: 1 }
    const font = `11px ${cssVar('--font-ui')}`
    const keys = [...new Set(signals.map(scaleKey))]
    // With several axes, each one says what it belongs to.
    const label = axes > 1 ? AXIS_LABEL : 0
    const options: uPlot.Options = {
      width, height,
      padding: [6, 14, 0, (axes - keys.length) * (AXIS_WIDTH + label)],
      legend: { show: false },
      focus: { alpha: 1 },
      cursor: {
        sync: { key: 'measurement', setSeries: false },
        drag: { x: true, y: false, setScale: false, dist: 4 },
        points: { size: 6 },
        bind: {
          mousedown: (_u, _t, handler) => (e) => {
            if (e.button === 0 && !e.shiftKey) handler(e)
            return null
          },
          dblclick: () => () => { onFit(); return null },
        },
      },
      scales: {
        x: { time: false, auto: false },
        ...Object.fromEntries(keys.map((key) => [key, { range: rangeFor(key) }])),
      },
      axes: [
        { stroke: ink, grid, ticks: grid, font, size: 26, gap: 3, values: (_u, ticks, _i, _s, step) => ticks.map((t) => formatSeconds(t * 1e9, digitsFor(step))) },
        ...keys.map((key, i): uPlot.Axis => {
          const members = signals.filter((s) => scaleKey(s) === key)
          const table = members[0]!.value_table
          return {
            scale: key, side: 3, size: AXIS_WIDTH, label: label ? axisLabel(members) : undefined, labelSize: label, labelFont: font, stroke: ink, font, ticks: grid,
            grid: { ...grid, show: i === 0 }, space: table ? 14 : 28,
            incrs: key.startsWith('state:') ? [1, 2, 5, 10, 20, 50, 100, 1000, 10000, 1e5, 1e6, 1e7, 1e8, 1e9] : undefined,
            values: (_u, ticks) => ticks.map((t) => (table ? (table[t] ?? '').slice(0, 9) : compact(t))),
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
          points: { show: (u, _i, i0, i1) => (i1 - i0) < u.bbox.width / devicePixelRatio / 12, size: 5 },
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
      plugins: [navigation(), probes(first)],
    }
    const view = useWorkspace.getState().view
    const u = new uPlot(options, aligned, host.current!)
    if (view) u.setScale('x', { min: view.start / 1e9, max: view.end / 1e9 })
    plot.current = u
    return () => { u.destroy(); plot.current = null }
  }, [structure])

  useEffect(() => {
    data.forEach((d) => drawn.set(d.id, d))
    plot.current?.batch(() => {
      plot.current!.setData(aligned, false)
      showView(plot.current!)
    })
  }, [aligned, structure])

  useEffect(() => { plot.current?.setSize({ width, height }) }, [width, height, structure])

  // Follow the shared time range directly, without rendering React for every step.
  useEffect(() => {
    let frame = 0
    const stop = useWorkspace.subscribe((s, old) => {
      if (s.view === old.view) return
      cancelAnimationFrame(frame)
      frame = requestAnimationFrame(() => plot.current && showView(plot.current))
    })
    return () => { stop(); cancelAnimationFrame(frame) }
  }, [])

  return <div ref={host} />
}

function showView(u: uPlot) {
  const view = useWorkspace.getState().view
  if (view) u.setScale('x', { min: view.start / 1e9, max: view.end / 1e9 })
}

const axisLabel = (members: PlottedSignal[]) =>
  members.length === 1 ? `${members[0]!.name}${members[0]!.unit && ` (${members[0]!.unit})`}` : members[0]!.unit || 'No unit'

const digitsFor = (step: number) => Math.min(9, Math.max(0, Math.ceil(-Math.log10(step))))

function compact(v: number): string {
  const abs = Math.abs(v)
  if (abs >= 1e6 || (abs > 0 && abs < 1e-3)) return v.toExponential(1)
  return String(Number(v.toPrecision(6)))
}

function rangeFor(key: string): uPlot.Range.Function {
  return (_u, min, max) => {
    if (min == null || max == null) return [0, 1]
    if (key.startsWith('state:')) return [min - 0.25, max + 0.25]
    if (min === max) return [min - 1, max + 1]
    const space = (max - min) * 0.06
    return [min - space, max + space]
  }
}

/** Wheel zooms around the pointer; Shift+drag or the middle button moves the view. */
function navigation(): uPlot.Plugin {
  return {
    hooks: {
      ready: (u) => {
        const { over } = u
        const time = (e: MouseEvent) => u.posToVal(e.clientX - over.getBoundingClientRect().left, 'x') * 1e9
        over.addEventListener('wheel', (e) => {
          e.preventDefault()
          const s = useWorkspace.getState()
          if (e.shiftKey || Math.abs(e.deltaX) > Math.abs(e.deltaY)) {
            if (!s.view) return
            const shift = ((s.view.end - s.view.start) * (e.deltaX || e.deltaY)) / 1000
            s.setView({ start: s.view.start + shift, end: s.view.end + shift })
          } else {
            s.zoom(Math.exp(Math.max(-100, Math.min(100, e.deltaY)) / 400), time(e))
          }
        }, { passive: false })
        over.addEventListener('pointerdown', (e) => {
          if (!(e.button === 1 || (e.button === 0 && e.shiftKey))) return
          const view = useWorkspace.getState().view
          if (!view) return
          e.preventDefault()
          const from = e.clientX
          const perPixel = (view.end - view.start) / over.clientWidth
          const move = (m: PointerEvent) => {
            const shift = (from - m.clientX) * perPixel
            useWorkspace.getState().setView({ start: view.start + shift, end: view.end + shift })
          }
          over.setPointerCapture(e.pointerId)
          over.addEventListener('pointermove', move)
          const end = () => over.removeEventListener('pointermove', move)
          over.addEventListener('pointerup', end, { once: true })
          over.addEventListener('pointercancel', end, { once: true })
        })
      },
    },
  }
}

/** The two probe lines. They are HTML elements, so moving one never redraws the chart. */
function probes(labels: boolean): uPlot.Plugin {
  let stop = () => {}
  let frame = 0
  const lines = {} as Record<'p1' | 'p2', HTMLDivElement>

  function place(u: uPlot) {
    const { probes, activeProbe } = useWorkspace.getState()
    for (const name of ['p1', 'p2'] as const) {
      const line = lines[name]
      const x = probes ? u.valToPos(probes[name] / 1e9, 'x') : -1
      const shown = x >= 0 && x <= u.over.clientWidth
      line.style.display = shown ? '' : 'none'
      if (shown) line.style.transform = `translateX(${x}px)`
      line.classList.toggle('active', activeProbe === name)
    }
  }

  return {
    hooks: {
      init: (u) => {
        for (const name of ['p1', 'p2'] as const) {
          const line = document.createElement('div')
          line.className = `probe ${name}`
          if (labels) line.innerHTML = `<b>${name.toUpperCase()}</b>`
          line.addEventListener('mousedown', (e) => e.stopPropagation()) // no zoom selection
          line.addEventListener('pointerdown', (e) => {
            if (e.button !== 0 || e.shiftKey) return
            e.stopPropagation()
            line.setPointerCapture(e.pointerId)
            const set = (m: PointerEvent, dragging: boolean) => {
              const x = m.clientX - u.over.getBoundingClientRect().left
              useWorkspace.getState().setProbe(name, u.posToVal(x, 'x') * 1e9, dragging)
            }
            // A click without movement selects the probe but keeps its exact time.
            let moved = false
            const move = (m: PointerEvent) => {
              moved ||= Math.abs(m.clientX - e.clientX) > 2
              if (moved) set(m, true)
            }
            const end = (m: PointerEvent) => {
              line.removeEventListener('pointermove', move)
              if (moved) set(m, false)
              else useWorkspace.getState().setActiveProbe(name)
            }
            line.addEventListener('pointermove', move)
            line.addEventListener('pointerup', end, { once: true })
            line.addEventListener('pointercancel', end, { once: true })
          })
          u.over.append(line)
          lines[name] = line
        }
        stop = useWorkspace.subscribe((s, old) => {
          if (s.probes === old.probes && s.activeProbe === old.activeProbe) return
          cancelAnimationFrame(frame)
          frame = requestAnimationFrame(() => place(u))
        })
      },
      draw: place,
      destroy: () => { stop(); cancelAnimationFrame(frame) },
    },
  }
}
