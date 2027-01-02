import type { KnowledgeEntry, KnowledgeKind } from '../../api/types'
import { formatCount } from '../../shared/format'
import { Notice, Spinner } from '../../shared/ui'
import { openAnswer } from './assistant'
import { LessonRow } from './Collect'
import { count, date, factsOf, type KnowledgeView, MANY, Marks, useOverview } from './KnowledgeDialog'

type Go = (view: KnowledgeView) => void

const millions = (letters: number) => (letters > 0 && letters < 1e5 ? 'less than 0.1' : (letters / 1e6).toFixed(1))

/** What new colleagues read first, which problems happen often here, and what is still to do. `recording`: the one that is open */
export function Overview({ space, edit, recording, go, close }: { space: string; edit: boolean; recording: string; go: Go; close: () => void }) {
  const { data: x, error } = useOverview(space)
  if (error) return <Notice tone="error">{error.message}</Notice>
  if (!x) return <Spinner label="Loading" />
  const kinds = (Object.keys(MANY) as KnowledgeKind[]).filter((k) => x.counts[k])
  const row = (entry: KnowledgeEntry, facts: string, text?: string) => (
    <li key={entry.id}>
      <button type="button" className="entry" onClick={() => go({ show: 'entry', id: entry.id })}>
        <b>{entry.title}</b> <span className="muted small">{facts}</span><Marks of={{ ...entry, start_here: false }} />
        {text && <span className="small excerpt">{text}</span>}
      </button>
    </li>
  )
  return (
    <div className="knowledge-overview">
      <h3>Overview</h3>
      {kinds.length > 0 && <p className="knowledge-more">{kinds.map((k) => <button key={k} type="button" className="link" onClick={() => go({ show: 'list', kind: k })}>{MANY[k]} · {formatCount(x.counts[k]!)}</button>)}</p>}
      <section>
        <h4>Start here</h4>
        <p className="muted small">What a new colleague reads first.</p>
        {x.start.length > 0 ? <ul className="knowledge-list">{x.start.map((y) => row(y, factsOf(y), y.details.text ?? y.details.cause ?? y.details.when))}</ul>
          : <p className="empty">{edit ? 'No entries selected yet. Edit an entry and select “Start here”.' : 'No entries selected yet.'}</p>}
      </section>
      {x.back.length > 0 && (
        <section>
          <h4>Came back</h4>
          <p className="muted small">The problem reoccurred after the fix of these cases. Review them to identify what the fix did not cover.</p>
          <ul className="knowledge-list">{x.back.map((y) => row(y, `${y.by} · ${date(y.updated_at)}`, y.details.fix))}</ul>
        </section>
      )}
      <section>
        <h4>Frequent problems</h4>
        <p className="muted small">Solved cases whose pattern was found in the most recordings. Deleted recordings count too.</p>
        {x.frequent.length > 0 ? <ul className="knowledge-list">{x.frequent.map((y) => row(y.entry, `in ${count(y.recordings, 'recording')}, last checked ${date(y.last_at)}`, y.entry.details.cause))}</ul>
          : <p className="empty">No pattern of a case was found yet.</p>}
      </section>
      <section>
        <h4>Lessons learned</h4>
        <p className="muted small">From the cases that were written or changed last.</p>
        {x.lessons.length > 0 ? <ul className="knowledge-list">{x.lessons.map((y) => row(y, `${y.by} · ${date(y.updated_at)}`, y.details.lesson))}</ul>
          : <p className="empty">No case has a lesson yet.</p>}
      </section>
      {x.learned.length > 0 && (
        <section>
          <h4>Proposed by the assistant</h4>
          <p className="muted small">Rules and terms identified in its answers. They are used only after they are saved.</p>
          <ul className="lessons">{x.learned.map((y) => <LessonRow key={`${y.analysis_id}/${y.number}`} workspace={space} analysis={y.analysis_id} number={y.number} of={y} about={y.question} edit={edit} open={(id) => go({ show: 'entry', id })} />)}</ul>
          {x.learned_total > x.learned.length && <p className="muted small">The first {x.learned.length} of {formatCount(x.learned_total)}.</p>}
        </section>
      )}
      {x.unread.length > 0 && (
        <section>
          <h4>Not reviewed yet</h4>
          <p className="muted small">Cases created with one click. Please review their text.</p>
          <ul className="knowledge-list">{x.unread.map((y) => row({ ...y, unread: false }, `${y.by} · ${date(y.updated_at)}`, y.details.cause))}</ul>
          {x.unread_total > x.unread.length && <p className="muted small">The first {x.unread.length} of {formatCount(x.unread_total)}.</p>}
        </section>
      )}
      <section>
        <h4>Not confirmed yet</h4>
        <p className="muted small">The assistant proposed causes, but the actual cause has not been confirmed. Confirm it while the recording is still available.</p>
        {x.waiting.length > 0 ? (
          <ul className="knowledge-list">
            {x.waiting.map((y) => (
              <li key={y.id}>
                <button type="button" className="entry" title="Open the recording with this answer" onClick={() => { close(); openAnswer(y.measurement_id, y.id, recording) }}>
                  <b>{y.question}</b> <span className="muted small">{[y.filename, y.by, y.expires_at && `deleted on ${date(y.expires_at)}`].filter(Boolean).join(' · ')}</span>
                </button>
              </li>
            ))}
          </ul>
        ) : <p className="empty">Every answer is confirmed.</p>}
        {x.waiting_total > x.waiting.length && <p className="muted small">The first {x.waiting.length} of {formatCount(x.waiting_total)}.</p>}
        {x.archived > 0 && <p className="small">Of {count(x.archived, 'answer')} in the <button type="button" className="link" onClick={() => go({ show: 'archive' })}>Archive</button>, {formatCount(x.archived_open)} {x.archived_open === 1 ? 'is' : 'are'} not confirmed.</p>}
      </section>
      <section>
        <h4>What is saved</h4>
        <p className="small">{formatCount(kinds.reduce((n, k) => n + x.counts[k]!, 0))} of {formatCount(x.most)} entries, with {millions(x.letters)} of {formatCount(x.most_letters / 1e6)} million letters.{!!x.counts.case && ` ${formatCount(x.proved)} of the cases ${x.proved === 1 ? 'has' : 'have'} the steps and signals that prove ${x.proved === 1 ? 'it' : 'them'}.`}</p>
        <p className="muted small">The conversations with the assistant are saved too: {count(x.answers, 'answer')} with {x.answers === 1 ? 'its recording' : 'their recordings'}, and {formatCount(x.archived)} in the archive. The assistant does not use them automatically, because they have not been reviewed. A conversation is used once its cause is confirmed or a rule or term from it is saved.</p>
      </section>
      {x.solved > 0 && <p className="small">People have checked {count(x.solved, 'answer')}. In {formatCount(x.named)} of them, the assistant had named the cause.</p>}
    </div>
  )
}
