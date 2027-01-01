import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, type ReactNode, useEffect, useMemo, useRef, useState } from 'react'
import { Group as PanelGroup, Panel, Separator } from 'react-resizable-panels'
import { ApiError, api } from '../../api/client'
import type { Analysis, AnalysisRow, Cause, CodeVersion, Group, Measurement, Offer } from '../../api/types'
import { Choice } from '../../shared/Choice'
import { formatWhen } from '../../shared/format'
import type { Option } from '../../shared/options'
import { Empty, Icon, type IconName, IconButton, Notice, Spinner } from '../../shared/ui'
import { TokenNeeded } from '../account/AiToken'
import { needsToken } from '../account/tokens'
import { useAi, useAiState, useAiWhere } from '../analysis/ai'
import { AiWaiting } from '../analysis/AiWaiting'
import { AiWhere } from '../analysis/AiWhere'
import { reloadBookmarks } from '../analysis/bookmarks'
import { bringCode, byProject, chooseCode, type CodeView, leaveCode, MOST_CODES, nameOf, namesOf, openCode, type OpenCode, projectOf, useCode, useElsewhere, versionsBefore, useCodeChoice, whyNoCode } from '../code/code'
import { filesOf, Said } from '../code/CodeBlock'
import { CausePlaces, Logic, RuleCheck, WhoSet } from '../code/Logic'
import { useReadsCode, useSpaces } from '../spaces/spaces'
import { useLayout } from '../workspace/shortcuts'
import { useWorkspace } from '../workspace/store'
import { AskBackChoice, AskedBack, OpenPoints } from './AskedBack'
import { askingStep } from './back'
import { SkillChoice, useChosenSkill } from './SkillPages'
import { accept, askAssistant, askNext, canForget, conversations, forget, goTo, keep, lookingAt, OFFERS, offerText, ruledOut, setAssistantTags, stateOf, timeOf, useAnalyses, useAnalysis, useAssistant, useAssistantTags } from './assistant'
import { AskBackCard, ConfirmedCase, Lessons, SomethingElse, useConfirm } from './Collect'
import { unprovedText } from './causes'
import { EvidenceChip, Head, Likelihood, SourceCounts, SourceIcon, Tested } from './Evidence'
import { KnowledgeDialog, type KnowledgeView, TagChips } from './KnowledgeDialog'
import { ReportButton } from './ReportButton'
import { Requirements } from './Requirements'
import { reliedOn, type Source, SOURCES } from './sources'
import { type OpenKnowledge, OutcomeTag, Step } from './Step'
import { TicketBadge, TicketLinks } from './TicketBadge'
import { TicketChoice, useTickets } from './TicketChoice'

interface Place { measurementId: string; recording: Measurement; groups: Group[]; canLog: boolean; mine: boolean; workspace: string | null }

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
  const reads = useReadsCode(workspace, mine)
  const show = (id: string | null) => useAssistant.setState({ shown: id })
  const all = conversations(rows ?? [])
  const talk = all.find((x) => x.some((y) => y.id === shown))
  return (
    <>
      <PanelGroup orientation="horizontal" className="assistant">
        <Panel id="questions" defaultSize={first} minSize={160} maxSize="70%" onResize={(size, _id, before) => { if (before) list.width = size.inPixels }}>
          <div className="assistant-list">
            {available && <button type="button" aria-pressed={!shown} onClick={() => show(null)}><Icon name="plus" /> New question</button>}
            {error && <Notice tone="error">{error.message}</Notice>}
            <ul>{all.map((x) => <Row key={x[0]!.thread} all={x} shown={x === talk} show={() => show(x.at(-1)!.id)} measurementId={measurementId} mine={mine} />)}</ul>
            {workspace && <button type="button" title="Documents, solved cases, rules, terms and skills of this workspace, which the assistant can use" onClick={() => setKnowing({ show: 'list' })}><Icon name="book" /> Knowledge</button>}
            {workspace && reads && <button type="button" title="The software of the control units, which the assistant can read to find out why something has happened" onClick={() => openCode({ show: 'last' })}><Icon name="code" /> Source code</button>}
          </div>
        </Panel>
        <Separator className="separator vertical" />
        <Panel id="question" minSize={280}>
          {shown ? <Conversation key={talk?.[0]!.thread ?? shown} all={talk ?? []} shown={shown} place={place} know={workspace ? setKnowing : null} read={workspace && reads ? openCode : null} />
            : available ? <div className="assistant-new"><Question {...place} reads={reads} read={openCode} know={setKnowing} /><AskBackCard openNow={measurementId} /></div> : <Empty icon="spark">{rows?.length ? 'Choose a question on the left.' : 'The assistant needs an AI, which is not set up on this server or not available to you.'}</Empty>}
        </Panel>
      </PanelGroup>
      {workspace && <KnowledgeDialog space={{ id: workspace, name }} edit={mine} open={!!knowing} onClose={() => setKnowing(null)} start={knowing ?? undefined} recording={measurementId} groups={groups} />}
    </>
  )
}

/** Beside the words, which say the same: a confirmed cause, a question that goes on, or one that has ended without an answer */
function StateMark({ all }: { all: AnalysisRow[] }) {
  const last = all.at(-1)!
  const [state, icon]: [string, IconName | null] = last.state === 'running' ? ['running', last.paused ? 'pause' : 'spark'] : last.state === 'asking' ? ['asking', 'question'] : last.state !== 'done' ? ['failed', 'warning'] : all.some((x) => x.outcome === 'confirmed') ? ['confirmed', 'check'] : ['', null]
  return icon && <span className={`state-mark ${state}`}><Icon name={icon} size={13} /></span>
}

/** A conversation, by its first question */
function Row({ all, shown, show, measurementId, mine }: { all: AnalysisRow[]; shown: boolean; show: () => void; measurementId: string; mine: boolean }) {
  const first = all[0]!, last = all.at(-1)!
  const title = first.begins || first.question
  const others = [...new Set(all.filter((x) => !x.mine).map((x) => x.by))].join(', ')
  const about = [stateOf(all), all.length > 1 && `${all.length} questions`, others]
  const gone = canForget(all, mine).length
  const remove = useMutation({ mutationFn: () => forget(measurementId, last, true, mine) })
  const ask = gone < 2 ? `Delete “${title}” and its answer?` : `Delete “${title}” with ${gone === all.length ? 'its' : 'your'} ${gone} questions and answers?`
  return (
    <li>
      <button type="button" aria-pressed={shown} title={title} onClick={show}>
        <span className="name">{title}</span>
        {!!first.tickets?.length && <span className="ticket-keys">{first.tickets.map((x) => <TicketBadge key={x.key} ticket={x} />)}</span>}
        <span className="muted small"><StateMark all={all} />{about.filter(Boolean).map((x) => `${x} · `)}<time dateTime={last.created_at}>{formatWhen(last.created_at)}</time></span>
      </button>
      {gone > 0 && <IconButton icon="trash" label={all.length > 1 ? 'Delete this conversation' : 'Delete this question'} disabled={remove.isPending} onClick={() => { if (confirm(ask)) remove.mutate() }} />}
      {remove.error && <Notice tone="error">{remove.error.message}</Notice>}
    </li>
  )
}

const EXAMPLES: [Source, string][] = [['recording', 'What is unusual in this recording?'], ['others', 'Did this happen in other recordings too?']]
const OF_LOGS = 'Are there problems on the bus, and what can cause them?'
const OF_FILES = 'Do both files say the same, and what is the reason for a difference?'
const OF_CODE = ['Does the software always do what it should in this recording?', 'Is this a fault in the software, and in which lines?', 'Which condition in the code has decided this?']

function Question({ measurementId, canLog, workspace, mine, reads, read, know }: Place & { reads: boolean; read: (view: CodeView) => void; know: (view: KnowledgeView) => void }) {
  const question = useAssistant((s) => s.question)
  const set = (question: string) => useAssistant.setState({ question })
  const code = useChosenCode(workspace, reads)
  const versions = useCode(workspace ?? '', code.length > 0).data ?? []
  const older = code.map((x) => versionsBefore(x, versions)[0]).find(Boolean)
  const ofCode = [...OF_CODE, ...(older ? [`What has changed since version ${older.version}${code.length > 1 ? ` of ${older.project}` : ''}, and is one of the changes the reason for a problem here?`] : [])]
  const skill = useChosenSkill(workspace, code.length > 0)
  const tickets = useTickets(workspace)
  const limited = !!useAiWhere((s) => s.where).trim()
  const ask = useMutation({ mutationFn: () => askAssistant(measurementId, workspace, question, code.map((x) => x.id), skill, tickets) })
  useWorkspace((s) => s.view) // the text below follows the graph
  const { signals, beside, start_ns, end_ns } = lookingAt()
  const files = useWorkspace((s) => s.compared)
  const tokenFirst = needsToken(useAiState())
  const blocked = !question.trim() || ask.isPending || tokenFirst
  const submit = (e?: FormEvent) => { e?.preventDefault(); if (!blocked) ask.mutate() }
  const sources: Source[] = ['recording', ...(workspace ? ['team', 'others'] as const : []), ...(code.length ? ['code'] as const : [])]
  const examples: [Source, string][] = [
    ...(code.length ? ofCode.map((x): [Source, string] => ['code', x]) : canLog ? [['recording', OF_LOGS] as [Source, string]] : []),
    ...(beside ? [['recording', OF_FILES] as [Source, string]] : []), ...EXAMPLES,
  ]
  return (
    <form className="assistant-ask" onSubmit={submit}>
      <div className="ask-title">
        <span className="ask-mark"><Icon name="spark" size={20} /></span>
        <label htmlFor="assistant-question">What do you want to know about this recording?</label>
        <p className="ask-sources"><span className="muted">It can look into</span>{sources.map((x) => <span key={x} title={SOURCES[x].about}><SourceIcon source={x} /> {SOURCES[x].label}</span>)}</p>
        <TokenNeeded />
      </div>
      <div className="composer">
        <textarea id="assistant-question" rows={3} maxLength={2000} value={question} placeholder="Why does the engine stall after 12 s?" onChange={(e) => set(e.target.value)}
          onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); submit() } }} />
        <div className="ask-row">
          <p className="muted small">It starts with what you look at: {signals.length ? `${signals.length} signal${signals.length === 1 ? '' : 's'} in the graph` : 'no signals in the graph'}, {start_ns === undefined ? 'the whole time' : timeOf({ start: start_ns, end: end_ns! })}.{beside && ` It can read all files in this window: A and ${files.map((x) => x.letter).join(', ')}, as long as they are in the same workspace.`}{code.length > 0 && <b> Parts of the source code go to the AI.</b>}{tickets.length > 0 && <b> {tickets.length > 1 ? 'The tickets go' : 'The ticket goes'} to the AI, and everybody in this workspace can read {tickets.length > 1 ? 'them' : 'it'} with the answer.</b>}</p>
          <button type="submit" className="primary" disabled={blocked}>Ask the assistant</button>
        </div>
      </div>
      <div className="examples" role="group" aria-label="Examples">{examples.map(([source, x]) => <button key={x} type="button" onClick={() => set(x)}><SourceIcon source={source} /> {x}</button>)}</div>
      <div className="ask-settings" role="group" aria-label="What the assistant uses">
        <TicketChoice workspace={workspace} disabled={ask.isPending} />
        {workspace && <KnowledgeTags workspace={workspace} />}
        {workspace && reads && <CodeChoice workspace={workspace} chosen={code} mine={mine} read={read} />}
        {workspace && <SkillChoice space={workspace} code={code.length > 0} know={know} disabled={ask.isPending} />}
        <AiWhere disabled={ask.isPending} setting />
        <AskBackChoice disabled={ask.isPending} />
      </div>
      {ask.error && <Notice tone="error">{ask.error.message}</Notice>}
      <p className="muted small">The AI gets your question, the names of signals, passages of the knowledge with their titles and tags, skills, and results that Meadas calculates, such as the largest value or the time of an event. It gets no samples, no frames and no names of files.{code.length > 0 && <> <b>It also gets parts of the source code</b> that it looks for, with the names of these files.{limited && ' “Look only in” does not limit the code.'}</>}{tickets.length > 0 && <> <b>It also gets the text of the ticket{tickets.length > 1 && 's'}</b> with the history and comments. The people in it are only called Reporter, Assignee or Person 1.</>}</p>
    </form>
  )
}

/** The versions of the source code that the next question uses, one of each project */
function useChosenCode(workspace: string | null, reads: boolean): CodeVersion[] {
  const allowed = !whyNoCode(useAiState())
  const { data } = useCode(workspace ?? '', !!workspace && reads && allowed)
  const ids = useCodeChoice((x) => (workspace ? x[workspace] : undefined))
  return allowed && reads ? (ids ?? []).flatMap((id) => data?.find((x) => x.id === id) ?? []) : []
}

/** The software for the next question: of this workspace, or of another one that this person can edit. `mine`: they can import more. */
function CodeChoice({ workspace, chosen, mine, read }: { workspace: string; chosen: CodeVersion[]; mine: boolean; read: (view: CodeView) => void }) {
  const why = whyNoCode(useAiState())
  const { data } = useCode(workspace, !why)
  const others = useElsewhere(workspace, mine && !why).data ?? []
  const name = useSpaces().data?.find((w) => w.id === workspace)?.name ?? 'this workspace'
  const bring = useMutation({ mutationFn: ({ x, instead }: { x: CodeVersion; instead?: string }) => bringCode(x, { id: workspace, name }, instead) })
  if (!why && !data) return null
  const pick = (id: string, instead?: string) => {
    const other = others.find((x) => x.id === id), x = data?.find((v) => v.id === id)
    if (other) bring.mutate({ x: other, instead })
    else if (x) chooseCode(workspace, x, instead)
  }
  /** By project, those of this workspace first. Not the projects that were chosen already: of each, there is one version */
  const options = (own?: CodeVersion): Option[] => {
    const taken = new Set(chosen.filter((x) => x !== own).map(projectOf))
    return [data ?? [], others].flatMap(byProject).flat().filter((x) => !taken.has(projectOf(x)))
      .map((x) => ({ id: x.id, title: x.version, about: `Imported ${formatWhen(x.created_at)} by ${x.by}`, group: x.home.id === workspace ? x.project : `${x.project}, from ${x.home.name}` }))
  }
  const some = !why && data!.length + others.length > 0
  const more = chosen.length > 0 && chosen.length < MOST_CODES ? options() : []
  const add = mine ? [{ label: 'Import other software', icon: 'upload' as const, onClick: () => read({ show: 'list' }) }] : []
  return (
    <div className="ask-setting ask-code">
      <span className="ask-label"><Icon name="code" /> Source code</span>
      <div>
        {why ? <span className="muted small">{why}</span> : (
          <>
            {some && (chosen.length ? chosen : [undefined]).map((x, i) => (
              <div key={x?.id ?? ''} className="ask-field">
                <Choice label={i ? `Source code ${i + 1}` : 'Source code'} title="The assistant looks for the reason in this software, and checks its conditions with the recording" empty="Choose the software" disabled={bring.isPending}
                  options={options(x)} chosen={x?.id} now={x && { title: x.project, about: x.version }} actions={add} onPick={(id) => pick(id, x?.id)} />
                {x && <IconButton icon="close" label={`Ask without ${nameOf(x)}`} disabled={bring.isPending} onClick={() => leaveCode(workspace, x.id)} />}
              </div>
            ))}
            {more.length > 0 && <Choice adds icon="plus" label="Add another project" title="For a problem between several control units, or when the code is in several repositories" empty="Add another project" disabled={bring.isPending} options={more} actions={add} onPick={(id) => pick(id)} />}
            {mine ? !some && <button type="button" onClick={() => read({ show: 'list' })}><Icon name="upload" /> Import the software, to look for the reason in it</button>
              : <span className="muted small">This is sample software. For your own, open a recording in a workspace that you can edit.</span>}
          </>
        )}
        {bring.error && <Notice tone="error">{bring.error.message}</Notice>}
      </div>
    </div>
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
    <div className="ask-setting" role="group" aria-label="Tags of the knowledge that is used" title="With tags, the assistant only uses knowledge that has all of them, and what has no tag at all">
      <span className="ask-label"><Icon name="book" /> Knowledge for</span>
      <div className="folder-tags">
        <button type="button" className="tag" aria-pressed={!chosen.length} onClick={() => setAssistantTags(workspace, [])}>Everything</button>
        <TagChips of={sets} chosen={chosen} set={(tags) => setAssistantTags(workspace, tags)} />
        {chosen.length > 0 && general > 0 && <span className="muted small">and {general} without a tag</span>}
      </div>
    </div>
  )
}

/** All questions that belong together, one below the other as in a chat, and the place for the next one. */
function Conversation({ all, shown, place, know, read }: { all: AnalysisRow[]; shown: string; place: Place; know: OpenKnowledge; read: OpenCode }) {
  const available = useAi()
  const box = useRef<HTMLDivElement>(null)
  const last = all.at(-1)
  const [open, setOpen] = useState<Set<string>>(new Set()) // answers before the last one, which are short at first
  // A new question, and one that was opened from somewhere else, come into view.
  useEffect(() => { box.current?.querySelector(`[data-answer="${CSS.escape(shown)}"]`)?.scrollIntoView({ block: 'start' }) }, [shown])
  return (
    <div className="conversation">
      <div className="talk-answers" ref={box}>
        {(last ? all.map((x) => x.id) : [shown]).map((id) => (
          <Answer key={id} id={id} place={place} know={know} read={read} last={!last || id === last.id} whole={!last || id === last.id || id === shown || open.has(id)} unfold={() => setOpen((now) => new Set(now).add(id))} />
        ))}
      </div>
      {available && last && <NextQuestion key={last.thread} last={last} measurementId={place.measurementId} />}
    </div>
  )
}

function NextQuestion({ last, measurementId }: { last: AnalysisRow; measurementId: string }) {
  const question = useAssistant((s) => s.next[last.thread] ?? '')
  const ask = useMutation({ mutationFn: () => askNext(measurementId, last, question) })
  const asking = last.state === 'asking', running = last.state === 'running' || asking
  const tokenFirst = needsToken(useAiState())
  const blocked = !question.trim() || ask.isPending || running || tokenFirst
  const submit = (e?: FormEvent) => { e?.preventDefault(); if (!blocked) ask.mutate() }
  return (
    <form className="ask-next" onSubmit={submit}>
      <TokenNeeded />
      {ask.error && <Notice tone="error">{ask.error.message}</Notice>}
      <div className="composer">
        <textarea aria-label="Next question" rows={1} maxLength={2000} value={question} placeholder={asking ? 'First, answer what the assistant has asked above, or let it go on without' : running ? 'You can ask the next question when the answer is there' : 'Ask more about this, for example “How do you know that?”'}
        title="The assistant knows the questions and answers above, and uses the same knowledge and source code. It also sees which signals and which time you look at now"
        onChange={(e) => useAssistant.setState(({ next }) => ({ next: { ...next, [last.thread]: e.target.value } }))}
        onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); submit() } }} />
        <button type="submit" className="primary" disabled={blocked}>Ask</button>
      </div>
    </form>
  )
}

/** `last`: of its conversation. `whole`: else only what it says in short */
function Answer({ id, place, know, read, last, whole, unfold }: { id: string; place: Place; know: OpenKnowledge; read: OpenCode; last: boolean; whole: boolean; unfold: () => void }) {
  const { measurementId, recording, groups, mine } = place
  const { data: x, error } = useAnalysis(measurementId, id)
  const available = useAi()
  const problem = useAssistant((s) => s.problem)
  const [open, setOpen] = useState<Set<string>>(new Set())
  const list = useRef<HTMLDivElement>(null)
  const stop = useMutation({ mutationFn: () => api.stopAnalysis(measurementId, id), onSuccess: (now) => keep(measurementId, now) })
  const goOn = useMutation({ mutationFn: () => api.continueAnalysis(measurementId, id), onSuccess: (now) => keep(measurementId, now) })
  const remove = useMutation({ mutationFn: () => forget(measurementId, x!) })
  const running = x?.state === 'running'
  const back = x && askingStep(x)
  const busy = running || !!back
  const count = x?.steps.length
  const follows = useRef(false) // the steps as they come, and then the start of the answer
  useEffect(() => {
    const all = list.current?.closest('.talk-answers')
    if (busy && all) {
      // Not while somebody reads an earlier answer
      follows.current = all.scrollHeight - all.scrollTop - all.clientHeight < 200
      // What it asks is read from its beginning, also when the panel is low.
      const asked = list.current?.querySelector('.asked-back')
      if (follows.current && asked) asked.scrollIntoView({ block: 'start' })
      else if (follows.current) list.current?.lastElementChild?.scrollIntoView({ block: 'nearest' })
    } else if (follows.current) {
      follows.current = false
      list.current?.closest('.assistant-answer')?.scrollIntoView({ block: 'start' })
    }
  }, [busy, running, count])
  // Without a connection for a moment, what is there stays.
  if (error && (!x || (error instanceof ApiError && error.status >= 400 && error.status < 500))) return <div className="assistant-answer" data-answer={id}><Notice tone="error">{error.message}</Notice></div>
  if (!x) return <div className="assistant-answer" data-answer={id}><Spinner label="Loading" /></div>
  const toggle = (step: string, on: boolean) => setOpen((now) => { const next = new Set(now); if (on) next.add(step); else next.delete(step); return next })
  const showStep = (step: string) => {
    toggle(step, true)
    requestAnimationFrame(() => list.current?.querySelector(`[data-step="${CSS.escape(step)}"]`)?.scrollIntoView({ block: 'nearest', behavior: 'smooth' }))
  }
  const used = reliedOn(x.result?.causes ?? [], x.result?.advice)
  /** The step that a cause relies on */
  const evidence = (ids: string[]) => ids.map((step) => (
    <EvidenceChip key={step} id={step} step={x.steps.find((s) => s.id === step)} show={() => showStep(step)} />
  ))
  const waiting = x.steps.at(-1)?.state === 'waiting'
  const own = x.steps.filter((s) => !s.earlier).length
  const trouble = problem ?? error?.message
  const failed = stop.error ?? goOn.error ?? remove.error
  return (
    <div className="assistant-answer" data-answer={id}>
      <div className="answer-head">
        <h3 title={x.question}>{x.question}</h3>
        {!!x.result?.causes.length && x.outcome && <OutcomeTag outcome={x.outcome} />}
        {x.mine && busy && <button type="button" disabled={stop.isPending} onClick={() => stop.mutate()}>Stop</button>}
        {x.mine && available && last && (x.state === 'stopped' || x.state === 'failed') && <button type="button" className="primary" disabled={goOn.isPending} onClick={() => goOn.mutate()}>Continue</button>}
        {x.result && <ReportButton x={x} about={recording} groups={groups} />}
        {(x.mine || mine) && <IconButton icon="trash" label="Delete this question and its answer" disabled={remove.isPending} onClick={() => { if (confirm('Delete this question and its answer?')) remove.mutate() }} />}
      </div>
      {/* The others have the same. */}
      {!x.begins && <>
      {!!x.tickets?.length && <div className="answer-tags"><TicketLinks tickets={x.tickets} /></div>}
      {x.tags.length > 0 && <p className="muted small answer-tags">Knowledge for {x.tags.join(', ')}</p>}
      {!!x.beside?.length && <p className="muted small answer-tags">It could read this recording, A, and {x.beside.map((b) => `${b.letter}: ${b.filename ?? 'a file that is not there any more'}`).join(', ')}</p>}
      {x.code && <p className="muted small answer-tags">Source code {namesOf(x.code)}{x.code.hidden && `. ${x.code.hidden}`}</p>}
      {x.where && <p className="muted small answer-tags" title="The assistant did not see signals of other messages and channels">Look only in {x.where}</p>}
      </>}
      {failed && <Notice tone="error">{failed.message}</Notice>}
      {x.state === 'failed' && <Notice tone="error">{x.error}</Notice>}
      {busy && trouble && <Notice tone="warning">{trouble} It is tried again.</Notice>}
      {!whole ? <p className="answer-short"><span className="lines">{x.result?.summary ?? 'No answer.'}</span> <button type="button" className="link" onClick={unfold}>Show the whole answer</button></p> : <div className={`answer-body ${x.result ? '' : 'alone'}`}>
        {x.result && <Report x={x} place={place} evidence={evidence} tested={(c) => <Tested of={c.tested} order={c.order} show={() => showStep(c.test!)} />} more={last && available && !running} know={know} read={x.code?.hidden ? null : read} />}
        <section className="answer-steps" aria-label="What the assistant did">
          <Head>What the assistant did</Head>
          {x.steps.length > 0 && <SourceCounts steps={x.steps} />}
          <div ref={list} className="steps">
            {x.steps.map((s) => <Step key={s.id} step={s} used={used.has(s.id)} open={open.has(s.id)} toggle={(on) => toggle(s.id, on)} groups={groups} know={know} code={x.code} read={x.code?.hidden ? null : read} />)}
            {x.paused && !x.mine && <p className="muted">Paused. It goes on when {x.by} opens this recording.</p>}
            {back && <AskedBack key={back.id} x={x} step={back} measurementId={measurementId} />}
            {running && (x.mine || !x.paused) && <div className="next-step"><AiWaiting timed={false}>{waiting ? `Step ${own} of ${x.most_steps} at most: reading the recording` : own >= x.most_steps ? (x.corrects ? 'Correcting the report' : 'Writing the report') : x.corrects ? `Step ${own + 1} of ${x.most_steps} at most: the AI looks again, because something in its answer was not shown` : `Step ${own + 1} of ${x.most_steps} at most: the AI thinks about it`}</AiWaiting></div>}
            {running && x.mine && <p className="muted small">{x.background ? 'You can close Meadas meanwhile. The answer will be here.' : 'Leave this recording open until the answer is there. When you close it, the assistant waits for you.'}</p>}
            {!busy && !x.steps.length && <p className="muted">Nothing yet.</p>}
          </div>
        </section>
      </div>}
    </div>
  )
}

const OFFER_ICONS: Record<Offer['kind'], IconName> = { signals: 'wave', events: 'search', bookmark: 'bookmark', formula: 'formula' }

/** `more`: the next question can be asked */
function Report({ x, place, evidence, tested, more, know, read }: { x: Analysis; place: Place; tested: (cause: Cause) => ReactNode; evidence: (ids: string[]) => ReactNode; more: boolean; know: OpenKnowledge; read: OpenCode }) {
  const { groups, mine, measurementId, workspace } = place
  const { summary, causes, advice, offers, open, logic, setters, rule, requirements, said = '', learned = [], assumed = [] } = x.result!
  const unproved = unprovedText(x.result!)
  const edit = mine && know && workspace
  const solve = useConfirm(workspace ?? '', x.id)
  const readEntry = (id: string) => know?.({ show: 'entry', id })
  const client = useQueryClient()
  const ai = useAi()
  const settle = useMutation({
    mutationFn: (on: boolean) => api.settle(measurementId, x.id, on),
    onSuccess: (now) => { keep(measurementId, now); for (const key of ['knowledge', 'measurements', 'ask-back']) void client.invalidateQueries({ queryKey: [key] }) },
  })
  const confirmed = x.outcome === 'confirmed'
  const known = useMemo(() => filesOf(x), [x])
  const say = (text: string) => <Said text={text} known={known} code={x.code} read={read} />
  const seeCase = x.case && <ConfirmedCase entry={x.case} open={know && (() => readEntry(x.case!.id))} undone={solve.data?.id === x.case.id ? solve.reset : null} />
  const texts = (kind: 'fix' | 'test') => advice.filter((a) => a.kind === kind)
  const list = (title: string, items: typeof advice) => !!items.length && (
    <section>
      <Head>{title}</Head>
      <ul>{items.map((a, i) => <li key={i}><b>{say(a.text)}</b> {evidence(a.evidence)}{a.why && <p className="lines">{say(a.why)}</p>}</li>)}</ul>
    </section>
  )
  return (
    <div className="answer-report">
      <p className="lines summary">{say(summary)}</p>
      {unproved && <Notice tone="warning">{unproved}</Notice>}
      {!!causes.length && (
        <section>
          <Head>Possible causes</Head>
          {edit && x.outcome === 'open' && <p className="answer-outcome">Do you know which one it was? One click is enough, and everybody learns from it. <button type="button" className="link" title="For an answer that is not about a problem. It is not shown as “Not confirmed” any more" disabled={settle.isPending || solve.isPending} onClick={() => settle.mutate(true)}>No case needed</button></p>}
          {x.outcome === 'settled' && <p className="answer-outcome muted">No case is needed for this answer. {mine && <button type="button" className="link" disabled={settle.isPending} onClick={() => settle.mutate(false)}>Undo</button>}</p>}
          {(settle.error ?? solve.error) && <Notice tone="error">{(settle.error ?? solve.error)!.message}</Notice>}
          <ul className="causes">
            {causes.map((c, i) => (
              <CauseRow key={i} cause={c} words={say} number={i} x={x} measurementId={measurementId} evidence={<>{evidence(c.evidence)}<CausePlaces cause={c} code={x.code} read={read} /></>} test={tested(c)}
                was={confirmed && x.cause === i ? (seeCase ?? true) : false} busy={solve.isPending} save={edit && !confirmed ? () => solve.mutate({ cause: i, said }) : null} />
            ))}
          </ul>
          {x.outcome === 'wrong' && <p>None of these was it. Until somebody says what it was, the question is under <b>Open questions</b> in the knowledge.</p>}
          {confirmed && x.cause === null && <p className="answer-outcome"><Icon name="check" size={14} /> <b>It was something else.</b> {seeCase}</p>}
          {edit && (x.outcome === 'open' || x.outcome === 'wrong') && <SomethingElse label="It was something else" said={said} busy={solve.isPending} save={(text) => solve.mutate({ cause: null, said: text })} />}
        </section>
      )}
      {!!requirements?.length && <section><Head>Requirements</Head><Requirements checks={requirements} groups={groups} know={know} evidence={evidence} /></section>}
      {rule && <section><Head>Rule and recording</Head><RuleCheck rule={rule} code={x.code} read={read} groups={groups} /></section>}
      {setters && <section><Head>Who has set it</Head><WhoSet setters={setters} code={x.code} read={read} groups={groups} /></section>}
      {!!logic?.length && <section><Head>Logic in the code</Head><Logic checks={logic} code={x.code} read={read} groups={groups} /></section>}
      {!!offers.length && <section><Head>Next steps</Head><ul className="offers">{offers.map((o, i) => <OfferRow key={i} offer={o} groups={groups} mine={mine} measurementId={measurementId} />)}</ul></section>}
      {list('Fixes', texts('fix'))}
      {list('Further tests', texts('test'))}
      {assumed.length + open.length > 0 && <OpenPoints x={x} assumed={assumed} open={open} say={say} ask={!!more} measurementId={measurementId} head={Head} />}
      {(learned.length > 0 || (edit && ai && x.steps.length > 0)) && workspace && (
        <section>
          <Head>For the next time</Head>
          {learned.length > 0 && <p>The assistant proposes this for the knowledge. It only uses what somebody keeps.</p>}
          <Lessons workspace={workspace} x={x} edit={!!edit} open={know && readEntry} />
          {edit && ai && <p>{learned.length > 0 ? 'Is there more in this conversation?' : 'Has this shown a limit, a normal value or a name that others should know?'} <button type="button" className="link" title="The AI proposes them from the whole conversation. You choose what is saved in the knowledge" onClick={() => know({ show: 'learn', from: { analysis_id: x.id, measurement_id: measurementId }, tags: x.tags })}>Find rules and terms</button></p>}
        </section>
      )}
      {more && <Suggestions thread={x.thread} code={!!x.code} causes={causes.length > 0} />}
      <p className="muted small">The AI can be wrong. Please check the steps that it relies on.</p>
    </div>
  )
}

/** What people often ask next. A click only writes it into the field, so that they can change it. */
function Suggestions({ thread, code, causes }: { thread: string; code: boolean; causes: boolean }) {
  const ask = ['How do you know that?', causes ? 'What else can be the cause?' : 'Is there anything else that is unusual?', code ? 'Which lines of the code decide this?' : 'What should I measure next?']
  return (
    <div className="suggestions" role="group" aria-label="Ask more">
      {ask.map((q) => <button key={q} type="button" onClick={(e) => {
        const field = e.currentTarget.closest('.conversation')?.querySelector<HTMLTextAreaElement>('.ask-next textarea')
        useAssistant.setState(({ next }) => ({ next: { ...next, [thread]: q } }))
        field?.focus()
      }}><Icon name="comment" size={14} /> {q}</button>)}
    </div>
  )
}

/** `was`: a case says that it was this one, and here is the way to it. `save`: makes this case, for people who can edit the workspace. They can also say that it was wrong. */
function CauseRow({ cause: c, words, number, x, measurementId, evidence, test, was, busy, save }: { was: ReactNode; busy: boolean; cause: Cause; words: (text: string) => ReactNode; number: number; x: Analysis; measurementId: string; evidence: ReactNode; test: ReactNode; save: (() => void) | null }) {
  const client = useQueryClient()
  const [note, setNote] = useState<string | null>(null) // null: the form is closed
  const out = x.ruled_out[number]
  const say = useMutation({
    mutationFn: (ruled_out: boolean) => api.ruleOut(measurementId, x.id, number, { ruled_out, note: note ?? '' }),
    onSuccess: (now) => { setNote(null); keep(measurementId, now); for (const key of ['knowledge', 'measurements', 'ask-back']) void client.invalidateQueries({ queryKey: [key] }) },
  })
  return (
    <li className={out && !was ? 'ruled-out' : ''}>
      <div>
        <Likelihood of={c.likelihood} was={!!was} out={!!out} /> <b>{words(c.title)}</b> {evidence}{test}
        {out && <p className="lines">{ruledOut(out)}</p>}
        {c.why && <p className="lines">{words(c.why)}</p>}
        {!c.evidence.length && <p className="muted small">Nothing in this recording shows it.</p>}
        {was && was !== true && <p className="see-case">{was}</p>}
        {save && (out ? <button type="button" className="link small" disabled={say.isPending} onClick={() => say.mutate(false)}>Undo</button> : note === null ? (
          <span className="cause-links">
            <button type="button" title="Saves a case with everything that the assistant has found, so that the next analysis finds it" disabled={busy} onClick={save}><Icon name="check" size={14} /> This was it</button>
            <button type="button" title="The next question about this recording looks for other causes" onClick={() => setNote('')}><Icon name="close" size={14} /> This was not it</button>
          </span>
        ) : (
          <form className="cause-wrong" onSubmit={(e) => { e.preventDefault(); say.mutate(true) }}>
            <input autoFocus aria-label="How do you know?" placeholder="How do you know? For example: the tire is new" maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} onKeyDown={(e) => { if (e.key === 'Escape') { e.stopPropagation(); setNote(null) } }} />
            <button type="submit" className="primary" disabled={say.isPending}>Rule out</button>
            <button type="button" onClick={() => setNote(null)}>Cancel</button>
          </form>
        ))}
        {say.error && <Notice tone="error">{say.error.message}</Notice>}
      </div>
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
