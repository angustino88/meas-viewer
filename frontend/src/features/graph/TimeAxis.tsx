import { formatSeconds } from '../../shared/format'
import { useWorkspace } from '../workspace/store'
import { useHover } from './hover'
import { digitsFor, timeTicks, toX } from './time'

/** The one time axis below all lanes. */
export function TimeAxis({ left, width }: { left: number; width: number }) {
  const view = useWorkspace((s) => s.view)
  const hover = useHover((s) => s.at?.t ?? null)
  if (!view || width <= 0) return <div className="time-axis" />
  const { step, ticks } = timeTicks(view, width)
  const finest = Math.min(9, digitsFor(step) + 2)
  return (
    <div className="time-axis">
      <span className="time-unit" style={{ width: left - 18 }}>Time in s</span>
      <div style={{ left, width }}>
        {ticks.map((t) => <span key={t} style={{ left: toX(t, view, width) }}>{formatSeconds(t, digitsFor(step))}</span>)}
        {hover !== null && hover >= view.start && hover <= view.end && (
          <span className="time-hover" style={{ left: toX(hover, view, width) }}>{formatSeconds(hover, finest)}</span>
        )}
      </div>
    </div>
  )
}
