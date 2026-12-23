import { useLayoutEffect, useRef } from 'react'
import { formatCount, formatDelta, formatSeconds, formatValue } from '../../shared/format'
import { drawn } from '../workspace/data'
import { Letter } from '../workspace/Letter'
import { useWorkspace } from '../workspace/store'
import { colorOf, writeValue } from '../workspace/style'
import { useHover } from './hover'
import { nearestSample } from './samples'

/** Details of the recorded sample at the pointer, for the one curve the pointer is on. */
export function SampleTip() {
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
  const sample = at && data ? nearestSample(data, at.t) : null
  if (!signal || !data || !sample) return null
  const text = sample.value === null ? undefined : data.value_table?.[sample.value]

  return (
    <div className="sample-tip" ref={box}>
      <div className="tip-name"><i style={{ background: colorOf(signal) }} /><Letter recording={signal.recording} />{signal.name}<span>{signal.group}</span></div>
      <div className="tip-value">
        {sample.value === null ? 'invalid' : text ?? writeValue(sample.value, signal.style.format)}
        <small>{text ? `= ${formatValue(sample.value)}` : signal.unit}</small>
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
