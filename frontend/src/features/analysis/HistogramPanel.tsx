import { useQuery } from '@tanstack/react-query'
import { type KeyboardEvent, type MouseEvent, useState } from 'react'
import { api } from '../../api/client'
import type { Group, HistogramBar, HistogramData, SignalInfo } from '../../api/types'
import { formatCount, formatLength, formatValue } from '../../shared/format'
import { Empty, Notice, Spinner } from '../../shared/ui'
import { compact, ticksBetween } from '../graph/scales'
import { useLayout } from '../workspace/shortcuts'
import { useProbeValues } from '../workspace/data'
import { type ProbeName, PROBES, useWorkspace } from '../workspace/store'
import { colorOf } from '../workspace/style'
import { ChosenList, ColumnsButton } from './ChosenList'
import { listTable } from './listTable'
import { findValues } from './events'
import { RangeChoice, useRange, useSize } from './range'
import { SignalPicker } from './SignalPicker'
import { barName, formatShare, shareOf, shownSignal, useHistogram } from './values'

const EDGE = { left: 56, right: 16, top: 18, bottom: 38 }
const TAGS = 18 // px above the names of the mean and the median, for the probes

/** How long a signal had which values, or was in which state. */
export function HistogramPanel({ measurementId, groups }: { measurementId: string; groups: Group[] }) {
  const chosen = useHistogram()
  const active = useWorkspace((s) => s.active)
  const panes = useWorkspace((s) => s.panes)
  const signal = shownSignal(chosen, active, panes.flatMap((p) => p.signals), groups)
  const { range, between } = useRange(chosen.range)
  const query = useQuery({
    queryKey: ['histogram', measurementId, signal?.id, range?.start, range?.end],
    queryFn: ({ signal: abort }) => api.histogram(measurementId, signal!.id, { start_ns: range!.start, end_ns: range!.end, bars: 40 }, abort),
    enabled: !!signal && !!range,
    placeholderData: (old, last) => (last?.queryKey[2] === signal?.id ? old : undefined),
    staleTime: Infinity,
    retry: false,
    refetchInterval: (q) => (q.state.data?.status === 'pending' ? 600 : false),
  })
  const data = query.data?.status === 'ready' ? query.data : null
  const { measure } = chosen
  return (
    <div className="xy">
      <div className="xy-tools">
        <SignalPicker groups={groups} value={signal} onPick={(s) => useHistogram.setState({ signal: s.id, during: active })} />
        <RangeChoice between={between} set={(range) => useHistogram.setState({ range })} />
        <div className="segmented" role="group" aria-label="What is counted">
          <button type="button" aria-pressed={measure === 'time'} title="How long the signal had these values. Each one counts until the next sample" onClick={() => useHistogram.setState({ measure: 'time' })}>Time</button>
          <button type="button" aria-pressed={measure === 'samples'} title="How many samples have these values" onClick={() => useHistogram.setState({ measure: 'samples' })}>Samples</button>
        </div>
        {data && <Facts data={data} unit={signal!.unit} />}
        {data?.kind === 'states' && data.bars.length > 0 && <div className="tools-end"><ColumnsButton of={STATES} /></div>}
      </div>
      {query.error ? <Notice tone="error">{query.error.message}</Notice>
        : !signal ? <Empty icon="bars">Choose a signal, or select one in the graph, to see how long it had which values.</Empty>
        : !data ? <div className="empty"><Spinner label="Reading the samples" /></div>
        : !data.bars.length ? <Empty icon="bars">{signal.name} has no valid values in this time range.</Empty>
        : data.kind === 'states' ? <States measurementId={measurementId} data={data} signal={signal} measure={measure} />
        : <Bars measurementId={measurementId} data={data} signal={signal} measure={measure} />}
    </div>
  )
}

function Facts({ data, unit }: { data: HistogramData; unit: string }) {
  const value = (v: number | null) => `${formatValue(v, 5)}${unit && ` ${unit}`}`
  return (
    <dl className="value-facts">
      {data.kind === 'values' && data.median !== null && (
        <>
          <div title="Half of the time the signal was below this value"><dt>Median</dt><dd>{value(data.median)}</dd></div>
          <div title="Mean over the time, so it does not matter how often the signal was sent"><dt>Mean</dt><dd>{value(data.mean)}</dd></div>
          <div title="90% of the time the signal was between these values"><dt>5 to 95%</dt><dd>{formatValue(data.p5, 5)} to {value(data.p95)}</dd></div>
        </>
      )}
      {data.invalid > 0 && <div><dt>Invalid</dt><dd>{formatCount(data.invalid)} samples, {formatLength(data.invalid_ns)}</dd></div>}
    </dl>
  )
}

const totalOf = (data: HistogramData, measure: 'time' | 'samples') => (measure === 'time' ? data.time_ns : data.samples)
const amount = (bar: HistogramBar, measure: 'time' | 'samples') => (measure === 'time' ? formatLength(bar.time_ns) : formatCount(bar.samples))

/** Lists every time range with these values in the panel Events. */
function find(signal: SignalInfo, bar: HistogramBar, last: boolean) {
  findValues(signal, bar.low === bar.high ? [['=', bar.low]] : [['>=', bar.low], [last ? '<=' : '<', bar.high]])
  useLayout.setState({ bottom: 'events' })
}

/** The color of the signal, also when it is not in the graph. */
const useColor = (id: string) => useWorkspace((s) => (s.signals[id] ? colorOf(s.signals[id]) : 'var(--series-1)'))

/** The value of the signal at each probe */
function useAtProbes(measurementId: string, id: string): { probe: ProbeName; value: number }[] {
  const count = useWorkspace((s) => (s.probes ? s.probeCount : 0))
  const result = useProbeValues(measurementId, [id]).values.get(id)
  return result?.status !== 'ready' ? [] : PROBES.slice(0, count).flatMap((probe) => {
    const { value } = result[probe]
    return typeof value === 'number' ? [{ probe, value }] : []
  })
}

const STATES = listTable('states', {
  state: { title: 'Value', width: 'minmax(110px, 1.4fr)', about: 'The state, or the number of a signal without states', always: true },
  share: { title: 'Share', width: '64px', right: true },
  bar: { title: 'Bar', width: 'minmax(120px, 3fr)' },
  time: { title: 'Time', width: '84px', right: true },
  samples: { title: 'Samples', width: '84px', right: true },
  times: { title: 'Times', width: '64px', right: true, hint: 'How many times the signal changed to it' },
  longest: { title: 'Longest', width: '84px', right: true, hint: 'The longest time in one piece' },
})

function States({ measurementId, data, signal, measure }: { measurementId: string; data: HistogramData; signal: SignalInfo; measure: 'time' | 'samples' }) {
  const color = useColor(signal.id)
  const probes = useAtProbes(measurementId, signal.id)
  const total = totalOf(data, measure)
  const most = Math.max(...data.bars.map((b) => shareOf(b, measure)), 1)
  return (
    <ChosenList table={STATES} label="States" count={data.bars.length} pick={(i) => find(signal, data.bars[i]!, true)}
      cells={(i) => {
        const b = data.bars[i]!
        const name = barName(b, signal.value_table)
        return {
          state: <span title={`${name}. Click to list every time range with it`}>{name}{signal.value_table?.[b.low] !== undefined && <span className="muted small"> {b.low}</span>}{probes.map((p) => p.value === b.low && <b key={p.probe} className="probe-tag" title="The state at this probe">{p.probe.toUpperCase()}</b>)}</span>,
          share: formatShare(shareOf(b, measure), total),
          bar: <i className="share-bar" style={{ width: `${(shareOf(b, measure) / most) * 100}%`, background: color }} />,
          time: formatLength(b.time_ns), samples: formatCount(b.samples), times: formatCount(b.count!), longest: formatLength(b.longest_ns!),
        }
      }} />
  )
}

function Bars({ measurementId, data, signal, measure }: { measurementId: string; data: HistogramData; signal: SignalInfo; measure: 'time' | 'samples' }) {
  const [box, size] = useSize<HTMLDivElement>()
  const [at, setAt] = useState<number | null>(null)
  const color = useColor(signal.id)
  const { bars } = data
  const total = totalOf(data, measure) || 1
  const parts = bars.map((b) => (shareOf(b, measure) / total) * 100)
  const top = Math.max(...parts) * 1.06 || 1
  const edge = EDGE.top + TAGS
  const [w, h] = [Math.max(size.width - EDGE.left - EDGE.right, 1), Math.max(size.height - edge - EDGE.bottom, 1)]
  const [low, high] = [bars[0]!.low, bars.at(-1)!.high]
  // One value alone has no width, so its bar stands in the middle.
  const single = low === high
  const x = (v: number) => EDGE.left + (single ? w / 2 : ((v - low) / (high - low)) * w)
  const y = (v: number) => edge + h - (v / top) * h
  const slot = single ? 60 : w / bars.length
  const left = (i: number) => (single ? x(low) - slot / 2 : EDGE.left + i * slot)
  const gap = slot > 6 ? 2 : slot > 3 ? 1 : 0
  const here = at === null ? null : bars[at]
  const probes = useAtProbes(measurementId, signal.id).filter((p) => p.value >= low && p.value <= high)
  // They are weighted with the time, so they do not belong to the number of samples.
  const { median, mean, p5, p95 } = data
  const facts = measure === 'time' && !single && median !== null && mean !== null ? [{ name: 'Median', value: median }, { name: 'Mean', value: mean }].sort((a, b) => a.value - b.value) : []
  const pick = (i: number) => { if (bars[i]!.samples) find(signal, bars[i]!, i === bars.length - 1) }
  const barAt = (e: MouseEvent) => {
    const i = Math.floor((e.clientX - box.current!.getBoundingClientRect().left - left(0)) / slot)
    return i >= 0 && i < bars.length ? i : null
  }
  const keys = (e: KeyboardEvent) => {
    const to = { ArrowLeft: (at ?? bars.length) - 1, ArrowRight: (at ?? -1) + 1, Home: 0, End: bars.length - 1 }[e.key]
    if (e.key === 'Enter' && at !== null) pick(at)
    else if (to === undefined) return
    else setAt(Math.min(Math.max(to, 0), bars.length - 1))
    e.preventDefault()
    e.stopPropagation()
  }
  return (
    <div className="xy-plot value-plot" ref={box} onPointerMove={(e) => setAt(barAt(e))} onPointerLeave={() => setAt(null)} onClick={(e) => { const i = barAt(e); if (i !== null) pick(i) }}>
      {size.height > 0 && (
        <svg width={size.width} height={size.height} role="img" tabIndex={0} aria-label={`Histogram of ${signal.name}. Use the arrow keys to read the bars`} onKeyDown={keys} onBlur={() => setAt(null)}>
          {facts.length > 0 && p5 !== null && p95 !== null && <rect className="usual" x={x(p5)} y={edge} width={Math.max(x(p95) - x(p5), 1)} height={h}><title>90% of the time the signal was between these values</title></rect>}
          {ticksBetween(0, top, h, 32).map((v) => (
            <g key={v}>
              <line className="grid" x1={EDGE.left} x2={EDGE.left + w} y1={y(v)} y2={y(v)} />
              <text x={EDGE.left - 8} y={y(v) + 4} textAnchor="end">{compact(v)}%</text>
            </g>
          ))}
          {(single ? [low] : ticksBetween(low, high, w, 70)).map((v) => <text key={v} x={x(v)} y={edge + h + 16} textAnchor="middle">{compact(v)}</text>)}
          {parts.map((p, i) => p > 0 && (
            <path key={i} d={column(left(i) + gap / 2, y(p), slot - gap, edge + h)} fill={color} opacity={at === null || at === i ? 1 : 0.55} />
          ))}
          <line className="base" x1={EDGE.left} x2={EDGE.left + w} y1={edge + h + 0.5} y2={edge + h + 0.5} />
          {facts.map(({ name, value }) => <line key={name} className="fact" x1={x(value)} x2={x(value)} y1={edge - 12} y2={edge + h} />)}
          {probes.map(({ probe, value }) => <line key={probe} className="probe" x1={x(value)} x2={x(value)} y1={EDGE.top} y2={edge + h} />)}
          {/* The names stand away from each other, because the two values can be very close, and above the line of a probe. */}
          {facts.map(({ name, value }, i) => {
            const outwards = i === 0 ? (x(value) - EDGE.left > 60 ? 'end' : 'start') : (size.width - x(value) > 60 ? 'start' : 'end')
            return <text key={name} className="fact" x={x(value) + (outwards === 'end' ? -5 : 5)} y={edge - 4} textAnchor={outwards}>{name}</text>
          })}
        </svg>
      )}
      {probes.map(({ probe, value }, i) => <b key={probe} className={`value-probe${probes.length > 1 && value < probes[1 - i]!.value ? ' left' : ''}`} style={{ left: x(value) }}>{probe.toUpperCase()}</b>)}
      <span className="xy-title x">{signal.name}{signal.unit && ` (${signal.unit})`}</span>
      {here && at !== null && (
        <dl className="xy-tip" style={{ top: edge, ...(left(at) > size.width / 2 ? { right: size.width - left(at) + 8 } : { left: left(at) + slot + 8 }) }}>
          <dt>{barName(here, signal.value_table)} {signal.unit}</dt><dd><b>{formatShare(shareOf(here, measure), total)}</b></dd>
          <dt>{measure === 'time' ? 'Time' : 'Samples'}</dt><dd>{amount(here, measure)}</dd>
          {here.samples > 0 && <dd className="muted small">Click to list every time range</dd>}
        </dl>
      )}
    </div>
  )
}

/** A bar with round corners at the top. A very small one still has a pixel. */
function column(x: number, y: number, width: number, bottom: number): string {
  const w = Math.max(width, 0.5)
  const height = Math.max(bottom - y, 1)
  const r = Math.min(3, w / 2, height)
  return `M${x} ${bottom}v${-(height - r)}q0 ${-r} ${r} ${-r}h${w - 2 * r}q${r} 0 ${r} ${r}v${height - r}z`
}
