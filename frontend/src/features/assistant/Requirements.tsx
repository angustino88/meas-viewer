import type { ReactNode } from 'react'
import type { Group, RequirementCheck, Standing } from '../../api/types'
import { Icon, type IconName } from '../../shared/ui'
import { draw, goTo, timeOf } from './assistant'
import { allowed, inOrder, requirementSays, STATES } from './requirements'
import type { OpenKnowledge } from './Step'

const ICONS: Record<RequirementCheck['state'], IconName> = { met: 'check', not_met: 'close', untested: 'question', unknown: 'question' }

const STANDINGS = { rejected: ['Rejected', 'It does not count any more, as its status in the file says'], draft: ['Draft', 'Nobody has approved it yet, as its status in the file says'] } as const
export const StandingTag = ({ of }: { of?: Standing }) => (of ? <span className="tag" title={STANDINGS[of][1]}>{STANDINGS[of][0]}</span> : null)

/** Requirements of the knowledge next to what the AI has checked for them, so that people can compare both */
export const Requirements = ({ checks, groups, know, gone = false, evidence }: { checks: RequirementCheck[]; groups: Group[]; know: OpenKnowledge; gone?: boolean; evidence?: (steps: string[]) => ReactNode }) => (
  <div className="logic requirements">
    <ul>
      {inOrder(checks).map((x) => (
        <li key={x.id}>
          <span className={`logic-state ${x.state}`}><Icon name={ICONS[x.state]} size={14} /> {STATES[x.state]}</span>
          <div>
            <p>{know ? <button type="button" className="link" title={`Show it in “${x.title}”`} onClick={() => know({ show: 'entry', id: x.entry, part: x.part })}><b>{x.id}</b></button> : <b>{x.id}</b>} <StandingTag of={x.standing} /> {x.step && evidence?.([x.step])}</p>
            <p>{requirementSays(x)}</p>
            <blockquote className="lines small">{x.text}</blockquote>
            {x.must && <dl className="small">
              <dt>Checked when</dt><dd>{x.when || 'Always'}</dd>
              <dt>Must be true</dt><dd>{x.must}<span className="muted">{allowed(x)}</span></dd>
            </dl>}
            {x.times.length > 0 && <ul className="requirement-times">
              {x.times.map((t, i) => (
                <li key={i}>
                  {gone ? timeOf({ start: t.start_ns, end: t.end_ns }) : <button type="button" className="link" title="Show it in the graph" onClick={() => { draw(x.signals, groups); goTo(t) }}>{timeOf({ start: t.start_ns, end: t.end_ns })}</button>}
                  <span className="muted small"> {t.values.map((v) => `${v.name}: ${v.value}`).join(', ')}</span>
                </li>
              ))}
            </ul>}
            {x.total > x.times.length && <p className="muted small">These are the {x.times.length} longest ones.</p>}
          </div>
        </li>
      ))}
    </ul>
    {checks.some((x) => x.must) && <p className="muted small">The AI has turned the texts into conditions. Please check that they say the same.</p>}
  </div>
)
