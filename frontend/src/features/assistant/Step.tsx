import type { Analysis, AnalysisStep, Group, Outcome } from '../../api/types'
import { formatSeconds } from '../../shared/format'
import { Icon } from '../../shared/ui'
import type { OpenCode } from '../code/code'
import { otherPlaces } from '../code/blocks'
import { CodeResult } from '../code/CodeBlock'
import { Logic, PlaceLinks, RuleCheck, WhoSet } from '../code/Logic'
import { draw, goTo, OUTCOMES, timeOf } from './assistant'
import { Tested } from './Evidence'
import type { KnowledgeView } from './KnowledgeDialog'
import { Requirements } from './Requirements'
import { partsOf } from './results'
import { GIVEN, SOURCES, sourceOf, sourceTitle } from './sources'
import { TicketBadge } from './TicketBadge'

export type OpenKnowledge = ((view: KnowledgeView) => void) | null

/** Whether people have confirmed an answer, always with the word. */
export const OutcomeTag = ({ outcome }: { outcome: Outcome }) => <span className={`tag outcome ${outcome}`}>{outcome === 'confirmed' && <Icon name="check" size={13} />}{OUTCOMES[outcome]}</span>

/** What the assistant did, and exactly what it has got. `used`: the answer relies on it. `gone`: the recording was deleted, so there is nothing to show in it. */
export function Step({ step: s, used = false, open, toggle, groups, know, code = null, read = null, gone = false }: { step: AnalysisStep; used?: boolean; open: boolean; toggle: (open: boolean) => void; groups: Group[]; know: OpenKnowledge; code?: Analysis['code']; read?: OpenCode; gone?: boolean }) {
  const places = open ? otherPlaces(s.places ?? [], s.text) : []
  const source = sourceOf(s)
  const few = s.signals.length > 0 && s.signals.length <= 10
  return (
    <details data-step={s.id} open={open} onToggle={(e) => { if (e.currentTarget.open !== open) toggle(e.currentTarget.open) }}>
      <summary><span className={`step-id evidence from-${source} ${used ? '' : 'unused'}`} title={`${SOURCES[source].label}${used ? ', and the answer relies on it' : ''}`}><Icon name={SOURCES[source].icon} size={12} />{s.id}</span> <span><b>{s.title}</b>{s.ticket ? <> <TicketBadge ticket={s.ticket} /></> : s.detail && ` ${s.detail}`}{s.cause && <> <Tested of={s.cause.state} order={s.cause.order} /></>}{s.earlier && <span className="muted small"> · from an earlier question</span>}{(s.given || s.why) && <span className="muted small why">{s.given ? GIVEN : s.why}</span>}</span></summary>
      {s.state === 'waiting' ? <p className="muted small">{s.questions?.length ? 'The answer is not there yet.' : 'The result is not there yet.'}</p> : open && (code && (s.places?.length || s.compared) ? <div title={EXACT}><CodeResult text={s.text} known={(s.places ?? []).map((p) => p.path)} code={code} read={read} /></div> : <Result text={s.text} />)}
      {open && !!s.logic?.length && <Logic checks={s.logic} code={code} read={read} groups={groups} gone={gone} />}
      {open && s.setters && <WhoSet setters={s.setters} code={code} read={read} groups={groups} gone={gone} />}
      {open && s.rule && <RuleCheck rule={s.rule} code={code} read={read} groups={groups} gone={gone} />}
      {open && s.requirement && <Requirements checks={[s.requirement]} groups={groups} know={know} gone={gone} />}
      {!s.logic?.length && !s.setters && !s.rule && places.length > 0 && <PlaceLinks places={places} code={code} read={read} />}
      {s.compared && code && read && <p className="code-places"><button type="button" className="link" onClick={() => read({ show: 'compare', id: s.compared!.of ?? code.id, before: s.compared!.id })}>Show all changes since {s.compared.version}</button></p>}
      {!gone && (few || !!s.ranges.length) && (
        <div className="step-links">
          {few && <button type="button" onClick={() => draw(s.signals, groups)}><Icon name="plus" size={14} /> {s.signals.length === 1 ? 'Add the signal to the graph' : `Add ${s.signals.length} signals to the graph`}</button>}
          {s.ranges.map((r, i) => <button key={i} type="button" title={`Go to ${timeOf({ start: r.start_ns, end: r.end_ns })}`} onClick={() => goTo(r)}>{formatSeconds(r.start_ns, 3)} s</button>)}
        </div>
      )}
      {!!s.sources.length && <ul>{s.sources.map((k) => <li key={k.name}><span className="muted">{k.name}</span> {know ? <button type="button" className="link" onClick={() => know(k.builtin ? { show: 'skill', id: k.id } : { show: 'entry', id: k.id, part: k.part, skill: k.kind === 'skill' })}>{sourceTitle(k)}{k.page && `, page ${k.page}`}</button> : sourceTitle(k)}</li>)}</ul>}
      {!!s.recordings.length && <ul>{s.recordings.map((r) => <li key={r.name}><span className="muted">{r.name}</span> {gone ? r.filename : <a href={`#/m/${r.id}`}>{r.filename}</a>}</li>)}</ul>}
    </details>
  )
}

const EXACT = 'Exactly this was sent to the AI'
const Result = ({ text }: { text: string }) => (
  <div title={EXACT}>
    {partsOf(text).map((p, i) => (p.kind === 'text' ? <pre key={i}>{p.text}</pre> : (
      <div key={i} className="step-table">
        <table>
          <thead><tr>{p.head.map((h) => <th key={h}>{h}</th>)}</tr></thead>
          <tbody>{p.rows.map((r, n) => <tr key={n}>{r.map((c, k) => <td key={k}>{c}</td>)}</tr>)}</tbody>
        </table>
      </div>
    )))}
  </div>
)
