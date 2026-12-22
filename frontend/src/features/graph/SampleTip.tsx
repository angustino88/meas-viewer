import { useLayoutEffect, useRef } from 'react'
import { formatCount, formatDelta, formatSeconds, formatValue } from '../../shared/format'
import { drawn } from '../workspace/data'
import { useWorkspace } from '../workspace/store'
import { useHover } from './hover'
import { nearestSample } from './samples'

const MOST = 14

/** Details of the recorded sample next to the pointer, for every signal in the graph. */
export function SampleTip() {
  const at = useHover((s) => s.at)
  const { panes, signals, active, samples } = useWorkspace()
  const box = useRef<HTMLDivElement>(null)

  // Beside the pointer, on the side where there is room.
  useLayoutEffect(() => {
    if (!at || !box.current) return
    const { offsetWidth: w, offsetHeight: h } = box.current
    const left = at.x + 18 + w > innerWidth ? at.x - 18 - w : at.x + 18
    const top = Math.max(8, Math.min(at.y + 18, innerHeight - h - 8))
    box.current.style.transform = `translate(${left}px, ${top}px)`
  })
  if (!at || !samples) return null

  const shown = panes.flatMap((p) => p.signals).map((id) => signals[id]!).filter((s) => s.visible && drawn.has(s.id))
  if (!shown.length) return null
  const rows = shown.slice(0, MOST).map((s) => ({ s, data: drawn.get(s.id)!, sample: nearestSample(drawn.get(s.id)!, at.t) }))
  const reduced = rows.some((r) => r.data.reduced)

  return (
    <div className="sample-tip" ref={box}>
      <table>
        <thead><tr><th>Sample at pointer</th><th className="right">Value</th><th className="right">Time in s</th><th className="right">Index</th><th className="right">Since last</th></tr></thead>
        <tbody>
          {rows.map(({ s, data, sample }) => (
            <tr key={s.id} className={s.id === active ? 'active' : ''}>
              <td><i style={{ background: `var(--series-${s.color + 1})` }} />{s.name}</td>
              <td className="right value">
                {!sample || sample.value === null ? <span className="muted">invalid</span> : (
                  <>{data.value_table?.[sample.value] ?? formatValue(sample.value, 7)} <small>{s.unit}</small></>
                )}
              </td>
              <td className="right">{sample ? formatSeconds(sample.t) : '–'}</td>
              <td className="right">{sample ? formatCount(sample.index) : '–'}</td>
              <td className="right">{sample?.gap != null ? formatDelta(sample.gap).replace(/\.0+ s$/, ' s') : '–'}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {shown.length > MOST && <p>{shown.length - MOST} more signals are not listed.</p>}
      {reduced && <p>Zoom in to see every sample.</p>}
    </div>
  )
}
