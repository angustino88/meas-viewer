import type { AnalysisStep, Cause, TestedOrder, TestedState } from '../../api/types'
import { Icon } from '../../shared/ui'
import { verdict } from './causes'
import { LEVELS, LIKELIHOOD } from './assistant'
import { counted, type Source, SOURCES, sourceOf } from './sources'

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

/** What the test of a cause says. With `show`, a click opens the step */
export function Tested({ of, order, show }: { of?: TestedState | ''; order?: TestedOrder; show?: () => void }) {
  if (!of) return null
  const { label, about, icon, tone } = verdict(of, order)
  const said = <><Icon name={icon} size={12} />{label}</>
  return show ? <button type="button" className={`tested ${tone}`} title={`Tested on the recording: ${about}`} onClick={show}>{said}</button> : <span className={`tested ${tone}`} title={about}>{said}</span>
}

/** The heading of a part of the answer. Its color tells it from the titles below, which begin at the same edge. */
export const Head = ({ children }: { children: string }) => <h4 className="part-head">{children}</h4>
