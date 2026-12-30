import { useLayoutEffect, useRef } from 'react'
import type { ProbeResult } from '../../api/types'
import { formatCount, formatDelta, formatSeconds, formatValue } from '../../shared/format'
import { drawn, previewValue } from '../workspace/data'
import { Letter } from '../workspace/Letter'
import { type PlottedSignal, type ProbeName, useWorkspace } from '../workspace/store'
import { colorOf, writeValue } from '../workspace/style'
import { useHover } from './hover'
import { NOTES, short } from './LegendRow'
import { baseOf } from './numbers'
import { nearestSample } from './samples'

interface Props { values: Map<string, ProbeResult>; current: boolean }

/** Details of the one curve the pointer is on: the recorded sample at the pointer, or the value at the probe it touches. */
export function SampleTip({ values, current }: Props) {
  const { at, id } = useHover()
  const signal = useWorkspace((s) => (id ? s.signals[id] : undefined))
  const other = useWorkspace((s) => s.compared.find((c) => c.id === signal?.recording))
  const box = useRef<HTMLDivElement>(null)

  // Beside the pointer, on the side where there is room.
  useLayoutEffect(() => {
    if (!at || !box.current) return
    const { offsetWidth: w, offsetHeight: h } = box.current
    const left = at.x + 16 + w > innerWidth ? at.x - 16 - w : at.x + 16
    const top = at.y + 16 + h > innerHeight ? at.y - 16 - h : at.y + 16
    box.current.style.transform = `translate(${left}px, ${top}px)`
  })

  const data = id ? drawn.get(id) : undefined
  if (!at || !signal || !data) return null
  const name = <div className="tip-name"><i style={{ background: colorOf(signal) }} /><Letter recording={signal.recording} />{signal.name}<span>{signal.group}</span></div>
  if (at.probe) {
    const result = values.get(signal.id)
    return <div className="sample-tip" ref={box}>{name}<AtProbe name={at.probe} signal={signal} table={data.value_table} result={current ? result : undefined} /></div>
  }
  const sample = nearestSample(data, at.t)
  if (!sample) return null
  const text = sample.value === null ? undefined : data.value_table?.[sample.value]

  return (
    <div className="sample-tip" ref={box}>
      {name}
      <div className="tip-value">
        {sample.value === null ? 'invalid' : text ?? writeValue(sample.value, signal.style.format)}
        <small>{besides(sample.value, !!text, signal)}</small>
      </div>
      <dl>
        <dt>Time</dt><dd>{formatSeconds(sample.t)} s</dd>
        {!!other?.offset && <><dt>In {other.letter}</dt><dd>{formatSeconds(sample.t - other.offset)} s</dd></>}
        <dt>Index</dt><dd>{formatCount(sample.index)}</dd>
        {sample.gap !== null && <><dt>Since last</dt><dd>{formatDelta(sample.gap).replace(/\.0+ s$/, ' s')}</dd></>}
      </dl>
      {data.reduced && <p>Zoom in to see every sample</p>}
    </div>
  )
}

/** After the value: the number of a state, or the decimal number of a hexadecimal or binary one, and the unit */
function besides(value: number | string | null, state: boolean, { unit, style: { format } }: PlottedSignal) {
  if (state) return `= ${baseOf(format) === 'dec' ? formatValue(value) : writeValue(value, format)}`
  return baseOf(format) !== 'dec' && Number.isSafeInteger(value) ? `= ${value} ${unit}` : unit
}

/** The value at a probe. It follows the probe while it moves, and is exact as soon as the server has answered. */
function AtProbe({ name, signal, table, result }: { name: ProbeName; signal: PlottedSignal; table: Record<string, string> | null; result?: ProbeResult }) {
  const t = useWorkspace((s) => s.probes![name])
  const two = useWorkspace((s) => s.probeCount === 2)
  const ready = result?.status === 'ready' ? result : null
  const exact = ready?.[name]
  const value = exact ? exact.value : previewValue(signal.id, t)
  const text = exact ? exact.text : value == null ? null : table?.[value]
  const missing = exact ? NOTES[exact.quality] : value === null ? NOTES.invalid : NOTES.unavailable
  return (
    <>
      <div className="tip-value">
        {value == null ? missing : <>{!exact && '≈ '}{text ?? writeValue(value, signal.style.format)}</>}
        {value != null && <small>{besides(value, !!text, signal)}</small>}
      </div>
      <dl>
        <dt>{name.toUpperCase()}</dt><dd>{formatSeconds(t)} s</dd>
        <dt>Sample</dt><dd>{exact?.sample_t_ns == null ? '…' : `${formatSeconds(exact.sample_t_ns)} s`}</dd>
        {two && ready?.delta !== null && <><dt>P2 − P1</dt><dd>{ready ? writeValue(ready.delta, signal.style.format, short(ready.delta)) : '…'} {signal.unit}</dd></>}
      </dl>
    </>
  )
}
