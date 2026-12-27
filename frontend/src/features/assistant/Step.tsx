import type { AnalysisStep, Group } from '../../api/types'
import { formatSeconds } from '../../shared/format'
import { Icon } from '../../shared/ui'
import { draw, goTo, timeOf } from './assistant'
import type { KnowledgeView } from './KnowledgeDialog'

export type OpenKnowledge = ((view: KnowledgeView) => void) | null

/** What the assistant did, and exactly what it has got. `gone`: the recording was deleted, so there is nothing to show in it. */
export function Step({ step: s, open, toggle, groups, know, gone = false }: { step: AnalysisStep; open: boolean; toggle: (open: boolean) => void; groups: Group[]; know: OpenKnowledge; gone?: boolean }) {
  const few = s.signals.length > 0 && s.signals.length <= 10
  return (
    <details data-step={s.id} open={open} onToggle={(e) => { if (e.currentTarget.open !== open) toggle(e.currentTarget.open) }}>
      <summary><span className="step-id">{s.id}</span> <span><b>{s.title}</b>{s.detail && ` ${s.detail}`}{s.why && <span className="muted small why">{s.why}</span>}</span></summary>
      {s.state === 'waiting' ? <p className="muted small">The result is not there yet.</p> : <pre title="Exactly this was sent to the AI">{s.text}</pre>}
      {!gone && (few || !!s.ranges.length) && (
        <div className="step-links">
          {few && <button type="button" onClick={() => draw(s.signals, groups)}><Icon name="plus" size={14} /> {s.signals.length === 1 ? 'Add the signal to the graph' : `Add ${s.signals.length} signals to the graph`}</button>}
          {s.ranges.map((r, i) => <button key={i} type="button" title={`Go to ${timeOf({ start: r.start_ns, end: r.end_ns })}`} onClick={() => goTo(r)}>{formatSeconds(r.start_ns, 3)} s</button>)}
        </div>
      )}
      {!!s.sources.length && <ul>{s.sources.map((k) => <li key={k.name}><span className="muted">{k.name}</span> {know ? <button type="button" className="link" onClick={() => know({ show: 'entry', id: k.id, part: k.part })}>{k.title}{k.page && `, page ${k.page}`}</button> : k.title}</li>)}</ul>}
      {!!s.recordings.length && <ul>{s.recordings.map((r) => <li key={r.name}><span className="muted">{r.name}</span> {gone ? r.filename : <a href={`#/m/${r.id}`}>{r.filename}</a>}</li>)}</ul>}
    </details>
  )
}
