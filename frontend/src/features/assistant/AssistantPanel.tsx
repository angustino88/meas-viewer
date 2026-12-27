import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, type ReactNode, useEffect, useRef, useState } from 'react'
import { Group as PanelGroup, Panel, Separator } from 'react-resizable-panels'
import { api } from '../../api/client'
import type { Analysis, AnalysisRow, AnalysisStep, Cause, Group, Offer } from '../../api/types'
import { download } from '../../shared/download'
import { formatSeconds } from '../../shared/format'
import { Icon, type IconName, IconButton, Notice, Spinner } from '../../shared/ui'
import { useAi } from '../analysis/ai'
import { AiWaiting } from '../analysis/AiWaiting'
import { AiWhere } from '../analysis/AiWhere'
import { reloadBookmarks } from '../analysis/bookmarks'
import { useSpaces } from '../spaces/spaces'
import { useLayout } from '../workspace/shortcuts'
import { useWorkspace } from '../workspace/store'
import { accept, askAssistant, caseOf, draw, forget, goTo, keep, LIKELIHOOD, lookingAt, OFFERS, offerText, ruledOut, setAssistantTags, STATES, timeOf, useAnalyses, useAnalysis, useAssistant, useAssistantTags } from './assistant'
import { KnowledgeDialog, type KnowledgeView, TagChips } from './KnowledgeDialog'
import { patternsOf } from './pattern'
import { reportName, reportPage } from './report'

interface Place { measurementId: string; filename: string; groups: Group[]; canLog: boolean; mine: boolean; workspace: string | null }
type OpenKnowledge = ((view: KnowledgeView) => void) | null

const list = { width: 220 } // px. As it was before another tab was open

/** Questions about the open recording, which an AI answers with the tools of this server. */
export function AssistantPanel(place: Place) {
  const { measurementId, groups, mine, workspace } = place
  const available = useAi()
  const { shown } = useAssistant()
  const { data: rows, error } = useAnalyses(measurementId)
  const [knowing, setKnowing] = useState<KnowledgeView | null>(null)
  const [first] = useState(list.width)
  const name = useSpaces().data?.find((w) => w.id === workspace)?.name ?? 'this workspace'
  const show = (id: string | null) => useAssistant.setState({ shown: id })
  return (
    <>
      <PanelGroup orientation="horizontal" className="assistant">
        <Panel id="questions" defaultSize={first} minSize={160} maxSize="70%" onResize={(size, _id, before) => { if (before) list.width = size.inPixels }}>
          <div className="assistant-list">
            {available && <button type="button" aria-pressed={!shown} onClick={() => show(null)}><Icon name="plus" /> New question</button>}
            {error && <Notice tone="error">{error.message}</Notice>}
            <ul>{rows?.map((x) => <Row key={x.id} row={x} shown={shown === x.id} show={() => show(x.id)} />)}</ul>
            {workspace && <button type="button" title="Documents, solved cases and rules of this workspace, which the assistant can use" onClick={() => setKnowing({ show: 'list' })}><Icon name="book" /> Knowledge</button>}
          </div>
        </Panel>
        <Separator className="separator vertical" />
        <Panel id="question" minSize={280}>
          {shown ? <Answer key={shown} id={shown} place={place} know={workspace ? setKnowing : null} />
            : available ? <Question {...place} /> : <p className="empty">{rows?.length ? 'Choose a question on the left.' : 'The assistant needs an AI, which is not set up on this server or not available to you.'}</p>}
        </Panel>
      </PanelGroup>
      {workspace && <KnowledgeDialog space={{ id: workspace, name }} edit={mine} open={!!knowing} onClose={() => setKnowing(null)} start={knowing ?? undefined} recording={measurementId} groups={groups} />}
    </>
  )
}

const Row = ({ row, shown, show }: { row: AnalysisRow; shown: boolean; show: () => void }) => (
  <li>
    <button type="button" aria-pressed={shown} title={row.question} onClick={show}>
      <span className="name">{row.question}</span>
      <span className="muted small">{row.state !== 'done' && `${STATES[row.state]} · `}{!row.mine && `${row.by} · `}{new Date(row.created_at).toLocaleDateString('en-GB', { dateStyle: 'medium' })}</span>
    </button>
  </li>
)

const EXAMPLES = ['What is unusual in this recording?', 'Did this happen in other recordings too?']
const OF_LOGS = 'Are there problems on the bus, and what can cause them?'

function Question({ measurementId, canLog, workspace }: Place) {
  const question = useAssistant((s) => s.question)
  const set = (question: string) => useAssistant.setState({ question })
  const ask = useMutation({ mutationFn: () => askAssistant(measurementId, workspace, question) })
  useWorkspace((s) => s.view) // the text below follows the graph
  const { signals, start_ns, end_ns } = lookingAt()
  const blocked = !question.trim() || ask.isPending
  const submit = (e?: FormEvent) => { e?.preventDefault(); if (!blocked) ask.mutate() }
  return (
    <form className="assistant-ask" onSubmit={submit}>
      <label htmlFor="assistant-question"><b>What do you want to know about this recording?</b></label>
      <textarea id="assistant-question" rows={3} maxLength={2000} value={question} placeholder="Why does the engine stall after 12 s?" onChange={(e) => set(e.target.value)}
        onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); submit() } }} />
      <div className="examples">{[...(canLog ? [OF_LOGS] : []), ...EXAMPLES].map((x) => <button key={x} type="button" className="link small" onClick={() => set(x)}>{x}</button>)}</div>
      {workspace && <KnowledgeTags workspace={workspace} />}
      <div className="ask-row">
        <AiWhere disabled={ask.isPending} />
        <button type="submit" className="primary" disabled={blocked}>Ask the assistant</button>
      </div>
      {ask.error && <Notice tone="error">{ask.error.message}</Notice>}
      <p className="muted small">It starts with what you look at: {signals.length ? `${signals.length} signal${signals.length === 1 ? '' : 's'} in the graph` : 'no signals in the graph'}, {start_ns === undefined ? 'the whole time' : timeOf({ start: start_ns, end: end_ns! })}.</p>
      <p className="muted small">The AI of this server gets your question, the names of signals, passages of the knowledge with their titles and tags, and results that Meadas calculates, such as the largest value or the time of an event. It gets no samples, no frames and no names of files.</p>
    </form>
  )
}

const NO_TAGS: string[] = []
/** Limits differ between projects and versions, so the assistant can be told which ones count. */
function KnowledgeTags({ workspace }: { workspace: string }) {
  const { data } = useQuery({ queryKey: ['knowledge', workspace, 'summary'], queryFn: () => api.knowledgeSummary(workspace), staleTime: 0 })
  const chosen = useAssistantTags((x) => x[workspace] ?? NO_TAGS)
  const sets = data?.sets ?? []
  if (!chosen.length && !sets.some((x) => x.tags.length && x.count)) return null
  const general = sets.find((x) => !x.tags.length)?.count ?? 0
  return (
    <div className="folder-tags" role="group" aria-label="Tags of the knowledge that is used" title="With tags, the assistant only uses knowledge that has all of them, and what has no tag at all">
      <span className="muted small">Knowledge for</span>
      <button type="button" className="tag" aria-pressed={!chosen.length} onClick={() => setAssistantTags(workspace, [])}>Everything</button>
      <TagChips of={sets} chosen={chosen} set={(tags) => setAssistantTags(workspace, tags)} />
      {chosen.length > 0 && general > 0 && <span className="muted small">and {general} without a tag</span>}
    </div>
  )
}

function Answer({ id, place, know }: { id: string; place: Place; know: OpenKnowledge }) {
  const { measurementId, filename, groups, mine } = place
  const { data: x, error } = useAnalysis(measurementId, id)
  const available = useAi()
  const problem = useAssistant((s) => s.problem)
  const [open, setOpen] = useState<Set<string>>(new Set())
  const list = useRef<HTMLDivElement>(null)
  const stop = useMutation({ mutationFn: () => api.stopAnalysis(measurementId, id), onSuccess: (now) => keep(measurementId, now) })
  const goOn = useMutation({ mutationFn: () => api.continueAnalysis(measurementId, id), onSuccess: (now) => keep(measurementId, now) })
  const remove = useMutation({ mutationFn: () => forget(measurementId, id) })
  const running = x?.state === 'running'
  const count = x?.steps.length
  useEffect(() => { if (running) list.current?.lastElementChild?.scrollIntoView({ block: 'nearest' }) }, [running, count])
  if (error) return <div className="assistant-answer"><Notice tone="error">{error.message}</Notice></div>
  if (!x) return <div className="assistant-answer"><Spinner label="Loading" /></div>
  const toggle = (step: string, on: boolean) => setOpen((now) => { const next = new Set(now); if (on) next.add(step); else next.delete(step); return next })
  /** The step that a cause relies on */
  const evidence = (ids: string[]) => ids.map((step) => (
    <button key={step} type="button" className="evidence" title={`Show what the assistant found in step ${step}`} onClick={() => {
      toggle(step, true)
      requestAnimationFrame(() => list.current?.querySelector(`[data-step="${CSS.escape(step)}"]`)?.scrollIntoView({ block: 'nearest', behavior: 'smooth' }))
    }}>{step}</button>
  ))
  const waiting = x.steps.at(-1)?.state === 'waiting'
  const failed = stop.error ?? goOn.error ?? remove.error
  return (
    <div className="assistant-answer">
      <div className="answer-head">
        <h3 title={x.question}>{x.question}</h3>
        {x.mine && running && <button type="button" disabled={stop.isPending} onClick={() => stop.mutate()}>Stop</button>}
        {x.mine && available && (x.state === 'stopped' || x.state === 'failed') && <button type="button" className="primary" disabled={goOn.isPending} onClick={() => goOn.mutate()}>Continue</button>}
        {x.result && <button type="button" title="A page for a ticket or an e-mail, with all results that it relies on. It can be printed" onClick={() => download(new Blob([reportPage(x, filename, groups)], { type: 'text/html' }), reportName(filename, x.question))}><Icon name="download" /> Save report</button>}
        {(x.mine || mine) && <IconButton icon="trash" label="Delete this question and its answer" disabled={remove.isPending} onClick={() => { if (confirm('Delete this question and its answer?')) remove.mutate() }} />}
      </div>
      {x.tags.length > 0 && <p className="muted small answer-tags">Knowledge for {x.tags.join(', ')}</p>}
      {x.where && <p className="muted small answer-tags" title="The assistant did not see signals of other messages and channels">Look only in {x.where}</p>}
      {failed && <Notice tone="error">{failed.message}</Notice>}
      {x.state === 'failed' && <Notice tone="error">{x.error}</Notice>}
      {running && problem && <Notice tone="warning">{problem} It is tried again.</Notice>}
      <div className={`answer-body ${x.result ? '' : 'alone'}`}>
        {x.result && <Report x={x} place={place} evidence={evidence} know={know} />}
        <section className="answer-steps" aria-label="What the assistant did">
          <h4>What the assistant did</h4>
          <div ref={list}>
            {x.steps.map((s) => <Step key={s.id} step={s} open={open.has(s.id)} toggle={(on) => toggle(s.id, on)} groups={groups} know={know} />)}
            {running && <div className="next-step"><AiWaiting timed={false}>{!x.mine ? `${x.by} has asked this, and it is not finished` : waiting ? 'Reading the recording' : x.steps.length >= x.most_steps ? 'Writing the report' : 'The AI thinks about the next step'}</AiWaiting></div>}
            {!running && !x.steps.length && <p className="muted">Nothing yet.</p>}
          </div>
        </section>
      </div>
    </div>
  )
}

function Step({ step: s, open, toggle, groups, know }: { step: AnalysisStep; open: boolean; toggle: (open: boolean) => void; groups: Group[]; know: OpenKnowledge }) {
  const few = s.signals.length > 0 && s.signals.length <= 10
  return (
    <details data-step={s.id} open={open} onToggle={(e) => { if (e.currentTarget.open !== open) toggle(e.currentTarget.open) }}>
      <summary><span className="step-id">{s.id}</span> <span><b>{s.title}</b>{s.detail && ` ${s.detail}`}{s.why && <span className="muted small why">{s.why}</span>}</span></summary>
      {s.state === 'waiting' ? <p className="muted small">The result is not there yet.</p> : <pre title="Exactly this was sent to the AI">{s.text}</pre>}
      {(few || !!s.ranges.length) && (
        <div className="step-links">
          {few && <button type="button" onClick={() => draw(s.signals, groups)}><Icon name="plus" size={14} /> {s.signals.length === 1 ? 'Add the signal to the graph' : `Add ${s.signals.length} signals to the graph`}</button>}
          {s.ranges.map((r, i) => <button key={i} type="button" title={`Go to ${timeOf({ start: r.start_ns, end: r.end_ns })}`} onClick={() => goTo(r)}>{formatSeconds(r.start_ns, 3)} s</button>)}
        </div>
      )}
      {!!s.sources.length && <ul>{s.sources.map((k) => <li key={k.name}><span className="muted">{k.name}</span> {know ? <button type="button" className="link" onClick={() => know({ show: 'entry', id: k.id, part: k.part })}>{k.title}{k.page && `, page ${k.page}`}</button> : k.title}</li>)}</ul>}
      {!!s.recordings.length && <ul>{s.recordings.map((r) => <li key={r.name}><span className="muted">{r.name}</span> <a href={`#/m/${r.id}`}>{r.filename}</a></li>)}</ul>}
    </details>
  )
}

const OFFER_ICONS: Record<Offer['kind'], IconName> = { signals: 'wave', events: 'search', bookmark: 'bookmark', formula: 'formula' }

function Report({ x, place, evidence, know }: { x: Analysis; place: Place; evidence: (ids: string[]) => ReactNode; know: OpenKnowledge }) {
  const { groups, mine, measurementId } = place
  const { summary, causes, advice, offers, open } = x.result!
  const from = { measurement_id: measurementId, analysis_id: x.id, tags: x.tags }
  /** The pattern that proves the cause is chosen at first. */
  const writeCase = (i: number) => {
    const patterns = patternsOf(x, i, groups)
    know?.({ show: 'form', patterns, fill: { ...caseOf(x.question, x.result!, i), pattern: patterns[0]?.pattern, ...from } })
  }
  const texts = (kind: 'fix' | 'test') => advice.filter((a) => a.kind === kind)
  const list = (title: string, items: typeof advice) => !!items.length && (
    <section>
      <h4>{title}</h4>
      <ul>{items.map((a, i) => <li key={i}><b>{a.text}</b> {evidence(a.evidence)}{a.why && <p className="lines">{a.why}</p>}</li>)}</ul>
    </section>
  )
  return (
    <div className="answer-report">
      <p className="lines">{summary}</p>
      {!!causes.length && (
        <section>
          <h4>Possible causes</h4>
          <ul>
            {causes.map((c, i) => (
              <CauseRow key={i} cause={c} number={i} x={x} measurementId={measurementId} evidence={evidence(c.evidence)}
                save={mine && know ? () => writeCase(i) : null} />
            ))}
          </ul>
          {causes.every((_, i) => x.ruled_out[i]) && <p>None of these was it. Until somebody writes a case for it, the question is under <b>Open questions</b> in the knowledge.{mine && know && <> <button type="button" className="link" onClick={() => know({ show: 'form', fill: { kind: 'case', title: '', symptom: x.question, ...from } })}>I know what it was: write a case</button></>}</p>}
        </section>
      )}
      {!!offers.length && <section><h4>Next steps</h4><ul className="offers">{offers.map((o, i) => <OfferRow key={i} offer={o} groups={groups} mine={mine} measurementId={measurementId} />)}</ul></section>}
      {list('Fixes', texts('fix'))}
      {list('Further tests', texts('test'))}
      {!!open.length && <section><h4>What is still open</h4><ul>{open.map((o, i) => <li key={i}>{o}</li>)}</ul></section>}
      <p className="muted small">The AI can be wrong. Please check the steps that it relies on.</p>
    </div>
  )
}

/** `save`: writes it down as a case, for people who can edit the workspace. They can also say that it was wrong. */
function CauseRow({ cause: c, number, x, measurementId, evidence, save }: { cause: Cause; number: number; x: Analysis; measurementId: string; evidence: ReactNode; save: (() => void) | null }) {
  const client = useQueryClient()
  const [note, setNote] = useState<string | null>(null) // null: the form is closed
  const out = x.ruled_out[number]
  const say = useMutation({
    mutationFn: (ruled_out: boolean) => api.ruleOut(measurementId, x.id, number, { ruled_out, note: note ?? '' }),
    onSuccess: (now) => { setNote(null); keep(measurementId, now); void client.invalidateQueries({ queryKey: ['knowledge'] }) },
  })
  return (
    <li className={out ? 'ruled-out' : ''}>
      <span className={`likelihood ${out ? 'low' : c.likelihood}`}>{out ? 'Ruled out' : LIKELIHOOD[c.likelihood]}</span> <b>{c.title}</b> {evidence}
      {out && <p className="lines">{ruledOut(out)}</p>}
      {c.why && <p className="lines">{c.why}</p>}
      {!c.evidence.length && <p className="muted small">Nothing in this recording shows it.</p>}
      {save && (out ? <button type="button" className="link small" disabled={say.isPending} onClick={() => say.mutate(false)}>Undo</button> : note === null ? (
        <span className="cause-links">
          <button type="button" className="link small" title="Write it into the knowledge, so that the next analysis finds it" onClick={save}>This was it: save as case</button>
          <button type="button" className="link small" title="The next question about this recording looks for other causes" onClick={() => setNote('')}>This was not it</button>
        </span>
      ) : (
        <form className="cause-wrong" onSubmit={(e) => { e.preventDefault(); say.mutate(true) }}>
          <input autoFocus aria-label="How do you know?" placeholder="How do you know? For example: the tire is new" maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} onKeyDown={(e) => { if (e.key === 'Escape') { e.stopPropagation(); setNote(null) } }} />
          <button type="submit" className="primary" disabled={say.isPending}>Rule out</button>
          <button type="button" onClick={() => setNote(null)}>Cancel</button>
        </form>
      ))}
      {say.error && <Notice tone="error">{say.error.message}</Notice>}
    </li>
  )
}

function OfferRow({ offer, groups, mine, measurementId }: { offer: Offer; groups: Group[]; mine: boolean; measurementId: string }) {
  const save = useMutation({
    mutationFn: async ({ title, start_ns, end_ns }: Extract<Offer, { kind: 'bookmark' }>) => {
      await api.saveBookmark(measurementId, { start_ns, end_ns, text: title })
      await reloadBookmarks(measurementId)
    },
    onSuccess: () => useLayout.setState({ toast: 'Bookmark added' }),
  })
  const writes = offer.kind === 'bookmark' || offer.kind === 'formula'
  return (
    <li>
      <button type="button" disabled={(writes && !mine) || save.isPending || save.isSuccess} title={writes && !mine ? 'You can only view this recording' : undefined}
        onClick={() => { if (offer.kind === 'bookmark') { goTo(offer); save.mutate(offer) } else accept(offer, groups) }}>
        <Icon name={save.isSuccess ? 'check' : OFFER_ICONS[offer.kind]} /> {OFFERS[offer.kind]}
      </button>
      <span><b>{offer.title}</b> <span className="muted small">{offerText(offer, groups)}</span>{save.error && <span className="error-text"> {save.error.message}</span>}</span>
    </li>
  )
}
