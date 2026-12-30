import type { AnalysisStep, Cause } from '../../api/types'
import { Icon } from '../../shared/ui'
import { goTo, LIKELIHOOD, timeOf } from './assistant'
import { axisOf, counted, type Source, SOURCES, sourceOf, withTimes } from './sources'

/** The icon in the color of where it comes from */
export const SourceIcon = ({ source, size = 14 }: { source: Source; size?: number }) => <span className={`source-icon from-${source}`}><Icon name={SOURCES[source].icon} size={size} /></span>

/** A step that a cause relies on, to open it */
export function EvidenceChip({ id, step, show }: { id: string; step?: AnalysisStep; show: () => void }) {
  const source = step ? sourceOf(step) : 'recording'
  return (
    <button type="button" className={`evidence from-${source}`} title={`${SOURCES[source].label} · ${step?.title ?? 'Step'}: show what the assistant found`} onClick={show}>
      <Icon name={SOURCES[source].icon} size={12} />{id}
    </button>
  )
}

/** What the steps have looked into. This is also the legend of the colors. */
export const SourceCounts = ({ steps }: { steps: AnalysisStep[] }) => (
  <ul className="source-counts" aria-label="Where the assistant has looked">
    {counted(steps).map(({ source, count }) => <li key={source} className={`from-${source}`} title={SOURCES[source].about}><Icon name={SOURCES[source].icon} size={13} />{SOURCES[source].label} <b>{count}</b></li>)}
  </ul>
)

const LEVELS = { high: 3, medium: 2, low: 1 }
/** Before the title of a cause, with 1 to 3 bars as its level. `was`: people have confirmed it. `out`: they have ruled it out */
export function Likelihood({ of, was, out }: { of: Cause['likelihood']; was: boolean; out: boolean }) {
  if (was) return <span className="likelihood was"><Icon name="check" size={15} />This was it</span>
  if (out) return <span className="likelihood out"><Icon name="close" size={15} />Ruled out</span>
  return (
    <span className={`likelihood ${of}`} title="How sure the AI is. It is no calculated number">
      <span className="likelihood-bars" aria-hidden="true">{[1, 2, 3].map((n) => <i key={n} className={n <= LEVELS[of] ? 'on' : ''} />)}</span>
      {LIKELIHOOD[of]}
    </span>
  )
}

/** The heading of a part of the answer. Its color tells it from the titles below, which begin at the same edge. */
export const Head = ({ children }: { children: string }) => <h4 className="part-head">{children}</h4>

const MOST_MARKS = 60
/** On one axis: when the steps have found what the causes rely on. The steps have the same times as buttons for the keyboard. */
export function WhenChart({ steps, causes, gone = false, open }: { steps: AnalysisStep[]; causes: Cause[]; gone?: boolean; open: (id: string) => void }) {
  const rows = withTimes(steps, causes)
  if (!rows.length) return null
  const { start, end, ticks, digits } = axisOf(rows.flatMap((s) => s.ranges.slice(0, MOST_MARKS)))
  const share = (ns: number) => `${(ns / (end - start)) * 100}%`
  return (
    <section>
      <Head>When it happened</Head>
      <div className="when" role="group" aria-label="Times that the causes rely on">
        {rows.map((s) => (
          <div key={s.id} className={`when-row from-${sourceOf(s)}`}>
            <span className="when-name"><EvidenceChip id={s.id} step={s} show={() => open(s.id)} /> <span title={`${s.title} ${s.detail}`}>{s.detail || s.title}</span></span>
            <div className="when-lane">
              {ticks.map((t) => <i key={t} style={{ left: share(t - start) }} />)}
              {s.ranges.slice(0, MOST_MARKS).map((r, n) => {
                const time = timeOf({ start: r.start_ns, end: r.end_ns })
                const place = { left: share(r.start_ns - start), width: share(r.end_ns - r.start_ns) }
                return gone ? <span key={n} className="mark" style={place} title={time} /> : <button key={n} type="button" tabIndex={-1} className="mark" style={place} title={`${time}. Click to see it in the graph`} aria-label={`Go to ${time}`} onClick={() => goTo(r)} />
              })}
            </div>
          </div>
        ))}
        <div className="when-row when-axis" aria-hidden="true"><span className="muted small">Time in s</span><div className="when-lane">{ticks.map((t) => <span key={t} style={{ left: share(t - start) }}>{(t / 1e9).toFixed(digits)}</span>)}</div></div>
      </div>
      {rows.some((s) => s.ranges.length > MOST_MARKS) && <p className="muted small">Only the first {MOST_MARKS} times of each step are shown.</p>}
    </section>
  )
}
