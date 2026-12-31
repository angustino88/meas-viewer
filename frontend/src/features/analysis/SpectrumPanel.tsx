import { useQuery } from '@tanstack/react-query'
import { type PointerEvent, useEffect, useRef, useState } from 'react'
import { api } from '../../api/client'
import type { Group, SignalInfo, SpectrumData } from '../../api/types'
import { formatCount, formatLength, formatValue } from '../../shared/format'
import { Empty, Icon, Notice, Spinner } from '../../shared/ui'
import { compact, ticksBetween } from '../graph/scales'
import { useDebounced } from '../workspace/data'
import { useWorkspace } from '../workspace/store'
import { colorOf } from '../workspace/style'
import { RangeChoice, useRange, useSize } from './range'
import { SignalPicker } from './SignalPicker'
import { closest, formatHz, shownSignal, useSpectrum } from './values'

const EDGE = { left: 64, right: 16, top: 14, bottom: 38 }
const DECADES = 4 // below the highest amplitude, on a logarithmic axis
type Band = [number, number]

/** Which frequencies are in a signal, for example of a vibration or an oscillation. */
export function SpectrumPanel({ measurementId, groups }: { measurementId: string; groups: Group[] }) {
  const chosen = useSpectrum()
  const { smooth, log } = chosen
  const active = useWorkspace((s) => s.active)
  const panes = useWorkspace((s) => s.panes)
  const signal = shownSignal(chosen, active, panes.flatMap((p) => p.signals), groups)
  const { range, between } = useRange(chosen.range)
  const [band, setBand] = useState<Band | null>(null) // null: all frequencies
  useEffect(() => setBand(null), [signal?.id])
  const settled = useDebounced(band, 200)
  const query = useQuery({
    queryKey: ['spectrum', measurementId, signal?.id, range?.start, range?.end, smooth, settled],
    // A part of the frequencies is asked for again, because it can be shown in more detail.
    queryFn: ({ signal: abort }) => api.spectrum(measurementId, signal!.id, { start_ns: range!.start, end_ns: range!.end, smooth, ...(settled && { low_hz: settled[0], high_hz: settled[1] }) }, abort),
    enabled: !!signal && !!range,
    placeholderData: (old, last) => (last?.queryKey[2] === signal?.id ? old : undefined),
    staleTime: Infinity,
    gcTime: 60_000,
    retry: false,
    refetchInterval: (q) => (q.state.data?.status === 'pending' ? 600 : false),
  })
  const data = query.data?.status === 'ready' ? query.data : null
  return (
    <div className="xy">
      <div className="xy-tools">
        <SignalPicker groups={groups} value={signal} onPick={(s) => useSpectrum.setState({ signal: s.id, during: active })} />
        <RangeChoice between={between} set={(range) => useSpectrum.setState({ range })} />
        <div className="segmented" role="group" aria-label="Detail">
          <button type="button" aria-pressed={!smooth} title="The whole time at once: frequencies are as exact as possible" onClick={() => useSpectrum.setState({ smooth: false })}>Fine</button>
          <button type="button" aria-pressed={smooth} title="Mean of several shorter parts: less noise, but frequencies are less exact" onClick={() => useSpectrum.setState({ smooth: true })}>Averaged</button>
        </div>
        <label className="check" title="Shows small amplitudes next to large ones"><input type="checkbox" checked={log} onChange={(e) => useSpectrum.setState({ log: e.target.checked })} />Logarithmic</label>
        {band && <button type="button" onClick={() => setBand(null)}>All frequencies</button>}
        {data && (
          <span className="muted small spectrum-facts" title={`Calculated from ${formatCount(data.samples)} samples, about every ${formatLength(data.interval_ns)}${data.parts > 1 ? `, as the mean of ${data.parts} parts` : ''}`}>
            {formatHz(data.resolution_hz)} apart, up to {formatHz(data.highest_hz)}
          </span>
        )}
      </div>
      {data && data.bridged > 0.05 && <Notice tone="warning">For {Math.round(data.bridged * 100)}% of this time there are no samples. Straight lines are used there, so be careful with the result. Signals that are only sent when they change are not suitable.</Notice>}
      {query.error ? <Notice tone="error">{query.error.message}</Notice>
        : !signal ? <Empty icon="spectrum">Choose a signal, or select one in the graph, to see its frequencies.</Empty>
        : !data ? <div className="empty"><Spinner label="Calculating the frequencies" /></div>
        : <Plot data={data} signal={signal} log={log} band={band ?? [0, data.highest_hz]} setBand={setBand} />}
    </div>
  )
}

const NAME = 64 // pixels that the name of a peak needs
/** The strongest peaks whose names do not cover each other. They are sorted by their amplitude. */
function apart<T>(peaks: T[], x: (peak: T) => number): T[] {
  return peaks.reduce<T[]>((shown, p) => (shown.some((s) => Math.abs(x(s) - x(p)) < NAME) ? shown : [...shown, p]), [])
}

function Plot({ data, signal, log, band, setBand }: { data: SpectrumData; signal: SignalInfo; log: boolean; band: Band; setBand: (band: Band | null) => void }) {
  const [box, size] = useSize<HTMLDivElement>()
  const [at, setAt] = useState<number | null>(null)
  const [drawn, setDrawn] = useState<[number, number] | null>(null) // while a range is drawn, in pixels
  const plotted = useWorkspace((s) => s.signals[signal.id])
  const color = plotted ? colorOf(plotted) : 'var(--series-1)'
  const [w, h] = [Math.max(size.width - EDGE.left - EDGE.right, 1), Math.max(size.height - EDGE.top - EDGE.bottom, 1)]
  const [low, high] = band
  const highest = Math.max(...data.amplitude, ...data.peaks.map((p) => p.amplitude), 0) || 1
  const top = log ? Math.log10(highest) + 0.1 : highest * 1.06
  const bottom = log ? top - DECADES : 0
  const x = (hz: number) => EDGE.left + ((hz - low) / (high - low)) * w
  const y = (a: number) => EDGE.top + h - ((Math.max(log ? Math.log10(a || Number.MIN_VALUE) : a, bottom) - bottom) / (top - bottom)) * h
  const hzAt = (left: number) => low + (Math.min(Math.max(left - EDGE.left, 0), w) / w) * (high - low)
  const inside = (hz: number) => hz >= low && hz <= high
  const labels = apart(data.peaks.filter((p) => inside(p.hz)), (p) => x(p.hz))
  const line = data.hz.map((hz, i) => `${i ? 'L' : 'M'}${x(hz).toFixed(1)} ${y(data.amplitude[i]!).toFixed(1)}`).join('')
  const unit = signal.unit && ` ${signal.unit}`

  // The wheel zooms at the pointer, as in the graph.
  const latest = useRef({ band, hzAt, highest: data.highest_hz, least: data.resolution_hz * 8 })
  latest.current = { band, hzAt, highest: data.highest_hz, least: data.resolution_hz * 8 }
  useEffect(() => {
    const element = box.current!
    const wheel = (e: WheelEvent) => {
      e.preventDefault()
      const { band: [a, b], hzAt, highest, least } = latest.current
      const center = hzAt(e.clientX - element.getBoundingClientRect().left)
      const factor = Math.max(Math.exp(Math.max(-100, Math.min(100, e.deltaY)) / 400), least / (b - a))
      const next: Band = [Math.max(center - (center - a) * factor, 0), Math.min(center + (b - center) * factor, highest)]
      setBand(next[0] <= 0 && next[1] >= highest ? null : next)
    }
    element.addEventListener('wheel', wheel, { passive: false })
    return () => element.removeEventListener('wheel', wheel)
  }, [setBand])

  const place = (e: PointerEvent) => e.clientX - box.current!.getBoundingClientRect().left
  function move(e: PointerEvent) {
    const left = place(e)
    if (drawn) setDrawn([drawn[0], left])
    const { hz } = data
    setAt(hz.length ? closest(hz, hzAt(left)) : null)
  }
  function up() {
    if (drawn && Math.abs(drawn[1] - drawn[0]) > 5) {
      const [a, b] = [hzAt(Math.min(...drawn)), hzAt(Math.max(...drawn))]
      if (b - a >= data.resolution_hz * 4) setBand([a, b])
    }
    setDrawn(null)
  }
  const here = at !== null && at < data.hz.length && inside(data.hz[at]!) ? { hz: data.hz[at]!, amplitude: data.amplitude[at]! } : null
  const ticks = log ? Array.from({ length: DECADES + 1 }, (_, i) => 10 ** (Math.floor(top) - i)).filter((v) => Math.log10(v) >= bottom) : ticksBetween(0, top, h, 32)
  return (
    <div className="spectrum">
      <div className="xy-plot value-plot" ref={box} onPointerDown={(e) => { if (e.button === 0) { e.currentTarget.setPointerCapture(e.pointerId); setDrawn([place(e), place(e)]) } }} onPointerMove={move} onPointerUp={up} onPointerCancel={() => setDrawn(null)} onPointerLeave={() => setAt(null)} onDoubleClick={() => setBand(null)}>
        {size.height > 0 && (
          <svg width={size.width} height={size.height} role="img" aria-label={`Frequencies of ${signal.name}`}>
            <clipPath id="spectrum-area"><rect x={EDGE.left} y={0} width={w} height={EDGE.top + h + 1} /></clipPath>
            {ticks.map((v) => (
              <g key={v}>
                <line className="grid" x1={EDGE.left} x2={EDGE.left + w} y1={y(v)} y2={y(v)} />
                <text x={EDGE.left - 8} y={y(v) + 4} textAnchor="end">{compact(v)}</text>
              </g>
            ))}
            {ticksBetween(low, high, w, 70).map((v) => (
              <g key={v}>
                <line className="grid" x1={x(v)} x2={x(v)} y1={EDGE.top} y2={EDGE.top + h} />
                <text x={x(v)} y={EDGE.top + h + 16} textAnchor="middle">{compact(v)}</text>
              </g>
            ))}
            <line className="base" x1={EDGE.left} x2={EDGE.left + w} y1={EDGE.top + h + 0.5} y2={EDGE.top + h + 0.5} />
            <g clipPath="url(#spectrum-area)">
              <path d={line} fill="none" stroke={color} strokeWidth="1.5" strokeLinejoin="round" />
              {data.peaks.filter((p) => inside(p.hz)).map((p) => <circle key={p.hz} className="peak" cx={x(p.hz)} cy={y(p.amplitude)} r="4" fill={color} />)}
              {labels.map((p) => <text key={p.hz} className="peak-name" x={Math.min(Math.max(x(p.hz), EDGE.left + 24), EDGE.left + w - 24)} y={Math.max(y(p.amplitude) - 9, 12)} textAnchor="middle">{formatHz(p.hz)}</text>)}
              {here && !drawn && <line className="cross" x1={x(here.hz)} x2={x(here.hz)} y1={EDGE.top} y2={EDGE.top + h} />}
            </g>
            {drawn && <rect className="zoom" x={Math.max(Math.min(...drawn), EDGE.left)} y={EDGE.top} width={Math.abs(drawn[1] - drawn[0])} height={h} />}
          </svg>
        )}
        <span className="xy-title x">Frequency (Hz)</span>
        <span className="xy-title y">Amplitude{signal.unit && ` (${signal.unit})`}</span>
        {here && !drawn && (
          <dl className="xy-tip" style={{ top: EDGE.top + 4, ...(x(here.hz) > size.width / 2 ? { right: size.width - x(here.hz) + 10 } : { left: x(here.hz) + 10 }) }}>
            <dt>{formatHz(here.hz)}</dt><dd><b>{formatValue(here.amplitude, 4)}{unit}</b></dd>
            <dt>Period</dt><dd>{formatLength(1e9 / here.hz)}</dd>
          </dl>
        )}
      </div>
      <aside className="peaks" aria-label="Strongest frequencies">
        <h3>Strongest</h3>
        {data.peaks.length ? (
          <ol>
            {data.peaks.map((p) => (
              <li key={p.hz}>
                <button type="button" title={`Period ${formatLength(1e9 / p.hz)}. Click to look closer`} onClick={() => { const half = Math.max(data.resolution_hz * 30, p.hz * 0.02); setBand([Math.max(p.hz - half, 0), Math.min(p.hz + half, data.highest_hz)]) }}>
                  <b>{formatHz(p.hz)}</b><span>{formatValue(p.amplitude, 4)}{unit}</span>
                  <i style={{ width: `${(p.amplitude / data.peaks[0]!.amplitude) * 100}%`, background: color }} />
                </button>
              </li>
            ))}
          </ol>
        ) : <p className="muted small">No frequency stands out.</p>}
        <p className="muted small"><Icon name="zoomIn" size={13} /> Wheel or drag to zoom, double-click for all</p>
      </aside>
    </div>
  )
}
