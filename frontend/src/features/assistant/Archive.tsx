import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, useState } from 'react'
import { api } from '../../api/client'
import type { KeptAnalysis, Outcome } from '../../api/types'
import { formatCount, formatSeconds, formatStart } from '../../shared/format'
import { namesOf } from '../code/code'
import { filesOf, Said } from '../code/CodeBlock'
import { CausePlaces, Logic, RuleCheck, WhoSet } from '../code/Logic'
import { Icon, IconButton, Notice, Spinner } from '../../shared/ui'
import { useAi } from '../analysis/ai'
import { groupsOf } from './archived'
import { offerText, OUTCOMES, ruledOut, timeOf } from './assistant'
import { ConfirmedCase, Lessons, SomethingElse, useConfirm } from './Collect'
import { unprovedText } from './causes'
import { EvidenceChip, Head, Likelihood, SourceCounts, Tested } from './Evidence'
import { date, type KnowledgeView } from './KnowledgeDialog'
import { ReportButton } from './ReportButton'
import { Requirements } from './Requirements'
import { reliedOn } from './sources'
import { OutcomeTag, Step } from './Step'
import { TicketLinks } from './TicketBadge'

export interface ArchiveSearch { text: string; outcome: Outcome | null }
type Go = (view: KnowledgeView) => void

/** What the assistant has found in recordings that are deleted. It does not use this itself: only what a person writes down as a case counts. */
export function Archive({ space, search, setSearch, go }: { space: string; search: ArchiveSearch; setSearch: (x: ArchiveSearch) => void; go: Go }) {
  const [wanted, setWanted] = useState(search.text.trim())
  useEffect(() => { const timer = setTimeout(() => setWanted(search.text.trim()), 250); return () => clearTimeout(timer) }, [search.text])
  const { data, error } = useQuery({ queryKey: ['knowledge', space, 'archive', wanted, search.outcome], queryFn: () => api.archive(space, wanted, search.outcome), staleTime: 0, placeholderData: keepPreviousData })
  const counts = data?.counts ?? {}
  return (
    <>
      <h3>Archive</h3>
      <p className="muted small">When a recording is deleted, the answers of the assistant stay here as text{data && (data.days ? `, for ${formatCount(data.days)} days` : ', without a limit of time')}. The assistant does not use them: it only learns from what a person has confirmed or kept.</p>
      <div className="learned-tools">
        <input type="search" aria-label="Search the archive" placeholder="Search in questions, causes, signals, file names and people" value={search.text} onChange={(e) => setSearch({ ...search, text: e.target.value })} />
      </div>
      <div className="folder-tags" role="group" aria-label="Filter">
        {(Object.keys(OUTCOMES) as Outcome[]).map((x) => (!!counts[x] || search.outcome === x) && (
          <button key={x} type="button" className="tag" aria-pressed={search.outcome === x} onClick={() => setSearch({ ...search, outcome: search.outcome === x ? null : x })}>{OUTCOMES[x]} · {formatCount(counts[x] ?? 0)}</button>
        ))}
      </div>
      {error && <Notice tone="error">{error.message}</Notice>}
      {!data && !error && <Spinner label="Loading" />}
      {data?.total === 0 && <p className="empty">{wanted || search.outcome ? 'Nothing in the archive fits to this.' : 'Nothing is here yet.'}</p>}
      {!!data?.rows.length && (
        <ul className="knowledge-list">
          {data.rows.map((x) => (
            <li key={x.id}>
              <button type="button" className="entry" onClick={() => go({ show: 'archived', id: x.id })}>
                <b>{x.begins && `${x.begins} › `}{x.question}</b> <span className="muted small">{[x.filename, x.by, date(x.created_at)].join(' · ')}</span>
                <span className="tag">{OUTCOMES[x.outcome]}</span>{x.outdated && <span className="tag outdated">Outdated</span>}{x.tags.map((t) => <span key={t} className="tag">{t}</span>)}
                <span className="small excerpt">{x.summary}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {data && data.total > data.rows.length && <p className="muted small">The first {formatCount(data.rows.length)} of {formatCount(data.total)}. Search for the others.</p>}
    </>
  )
}

/** One answer, with everything that it relies on. */
export function Archived({ space, id, edit, go }: { space: string; id: string; edit: boolean; go: Go }) {
  const client = useQueryClient()
  const ai = useAi()
  const key = ['knowledge', 'archived', id]
  const { data: x, error } = useQuery({ queryKey: key, queryFn: () => api.archived(id), staleTime: 0 })
  const refresh = () => client.invalidateQueries({ queryKey: ['knowledge'] })
  const change = useMutation({ mutationFn: (what: { outdated?: boolean; settled?: boolean }) => api.changeArchived(id, what), onSuccess: (now) => { client.setQueryData(key, now); return refresh() } })
  const remove = useMutation({ mutationFn: () => api.removeArchived(id), onSuccess: () => { go({ show: 'archive' }); client.removeQueries({ queryKey: key }); return refresh() } })
  const solve = useConfirm(space, id)
  const groups = useMemo(() => groupsOf(x?.signals ?? []), [x?.signals])
  const [open, setOpen] = useState<Set<string>>(new Set())
  if (error) return <Notice tone="error">{error.message}</Notice>
  if (!x) return <Spinner label="Loading" />
  const { recording: r, outcome } = x
  const { summary, causes, advice, offers, open: left, logic, setters, rule, requirements, said = '', learned = [] } = x.result!
  const known = filesOf(x), unproved = unprovedText(x.result!)
  const say = (text: string) => <Said text={text} known={known} code={x.code} read={null} />
  const toggle = (step: string, on: boolean) => setOpen((now) => { const next = new Set(now); if (on) next.add(step); else next.delete(step); return next })
  const showStep = (step: string) => {
    toggle(step, true)
    requestAnimationFrame(() => document.querySelector(`.archived [data-step="${CSS.escape(step)}"]`)?.scrollIntoView({ block: 'nearest', behavior: 'smooth' }))
  }
  const evidence = (ids: string[]) => ids.map((step) => <EvidenceChip key={step} id={step} step={x.steps.find((s) => s.id === step)} show={() => showStep(step)} />)
  const used = reliedOn(causes, advice)
  const readEntry = (entry: string) => go({ show: 'entry', id: entry })
  const seeCase = x.case && <ConfirmedCase entry={x.case} open={() => readEntry(x.case!.id)} undone={solve.data?.id === x.case.id ? solve.reset : null} />
  const list = (title: string, items: typeof advice) => !!items.length && <section><Head>{title}</Head><ul>{items.map((a, i) => <li key={i}><b>{say(a.text)}</b> {evidence(a.evidence)}{a.why && <p className="lines">{say(a.why)}</p>}</li>)}</ul></section>
  const failed = change.error ?? remove.error ?? solve.error
  return (
    <article className="knowledge-entry archived">
      <header>
        <h3 className="lines">{x.question}</h3>
        {x.outdated && <span className="tag outdated">Outdated</span>}
        <OutcomeTag outcome={outcome} />
        <ReportButton x={x} about={r} groups={groups} gone />
        {(edit || x.mine) && <IconButton icon="trash" label="Delete this answer" disabled={remove.isPending} onClick={() => { if (confirm('Delete this answer from the archive for everyone? It cannot be restored.')) remove.mutate() }} />}
      </header>
      <p className="muted small">{factsOf(x)}</p>
      {x.begins && <p className="muted small">Goes on with the question: {x.begins}</p>}
      {!!x.tickets?.length && <TicketLinks tickets={x.tickets} />}
      {x.code && <p className="muted small">Source code {namesOf(x.code)}</p>}
      {x.tags.length > 0 && <p className="knowledge-marks">{x.tags.map((t) => <span key={t} className="tag">{t}</span>)}</p>}
      {failed && <Notice tone="error">{failed.message}</Notice>}
      {x.again && <p className="small">The same file is here again: <a href={`#/m/${x.again.id}`}>{x.again.filename}</a></p>}
      <div className="text answer-report">
        <p className="lines summary">{say(summary)}</p>
        {unproved && <Notice tone="warning">{unproved}</Notice>}
        {!!causes.length && (
          <section>
            <Head>Possible causes</Head>
            <ul className="causes">
              {causes.map((c, i) => {
                const out = x.ruled_out[i], was = outcome === 'confirmed' && x.cause === i
                return (
                  <li key={i} className={out && !was ? 'ruled-out' : ''}>
                    <div>
                      <Likelihood of={c.likelihood} was={was} out={!!out} /> <b>{say(c.title)}</b> {evidence(c.evidence)}<Tested of={c.tested} order={c.order} show={() => showStep(c.test!)} /><CausePlaces cause={c} code={x.code} read={null} />
                      {out && <p className="lines">{ruledOut(out)}</p>}
                      {c.why && <p className="lines">{say(c.why)}</p>}
                      {was && seeCase && <p className="see-case">{seeCase}</p>}
                      {edit && !out && outcome !== 'confirmed' && <span className="cause-links"><button type="button" title="Saves a case with everything that the assistant has found, so that the next analysis finds it" disabled={solve.isPending} onClick={() => solve.mutate({ cause: i, said })}><Icon name="check" size={14} /> This was it</button></span>}
                    </div>
                  </li>
                )
              })}
            </ul>
            {outcome === 'confirmed' && x.cause === null && <p className="answer-outcome"><Icon name="check" size={14} /> <b>It was something else.</b> {seeCase}</p>}
            {edit && (outcome === 'open' || outcome === 'wrong') && <SomethingElse label="It was something else" said={said} busy={solve.isPending} save={(text) => solve.mutate({ cause: null, said: text })} />}
          </section>
        )}
        {!!requirements?.length && <section><Head>Requirements</Head><Requirements checks={requirements} groups={groups} know={go} evidence={evidence} gone /></section>}
        {rule && <section><Head>Rule and recording</Head><RuleCheck rule={rule} code={x.code} read={null} groups={groups} gone /></section>}
        {setters && <section><Head>Who has set it</Head><WhoSet setters={setters} code={x.code} read={null} groups={groups} gone /></section>}
        {!!logic?.length && <section><Head>Logic in the code</Head><Logic checks={logic} code={x.code} read={null} groups={groups} gone /></section>}
        {list('Fixes', advice.filter((a) => a.kind === 'fix'))}
        {list('Further tests', advice.filter((a) => a.kind === 'test'))}
        {!!offers.length && <section><Head>What it wanted to show</Head><ul>{offers.map((o, i) => <li key={i}><b>{o.title}</b> <span className="muted small">{offerText(o, groups)}</span></li>)}</ul></section>}
        {!!x.result!.assumed?.length && <section><Head>What it has assumed</Head><ul>{x.result!.assumed.map((o, i) => <li key={i}>{say(o)}</li>)}</ul></section>}
        {!!left.length && <section><Head>What is still open</Head><ul>{left.map((o, i) => <li key={i}>{say(o)}</li>)}</ul></section>}
        {learned.length > 0 && <section><Head>For the next time</Head><Lessons workspace={space} x={x} edit={edit} open={readEntry} /></section>}
        <section className="answer-steps">
          <Head>What the assistant did</Head>
          {x.steps.length > 0 && <SourceCounts steps={x.steps} />}
          <div className="steps">{x.steps.map((s) => <Step key={s.id} step={s} used={used.has(s.id)} open={open.has(s.id)} toggle={(on) => toggle(s.id, on)} groups={groups} know={go} code={x.code} gone />)}</div>
        </section>
        {!!x.signals.length && (
          <details>
            <summary>{formatCount(x.signals.length)} signal{x.signals.length === 1 ? '' : 's'} that it speaks of</summary>
            <table className="standard-tests">
              <thead><tr><th>In the steps</th><th>Signal</th><th>Unit</th><th>Message</th><th>From</th></tr></thead>
              <tbody>{x.signals.map((s) => <tr key={s.id}><td>{s.short || '–'}</td><td>{s.name}</td><td>{s.unit || '–'}</td><td>{s.group}</td><td>{s.source}</td></tr>)}</tbody>
            </table>
          </details>
        )}
        <p className="muted small">The AI can be wrong. Please check the steps that it relies on.</p>
      </div>
      {edit && (
        <p className="question-actions">
          {ai && x.steps.length > 0 && <button type="button" title="The AI proposes from the whole conversation what may help with other recordings too. You choose what is saved" onClick={() => go({ show: 'learn', from: { analysis_id: x.id }, tags: x.tags })}><Icon name="spark" /> Find rules and terms</button>}
          {(outcome === 'open' || (outcome === 'settled' && causes.length > 0)) && <button type="button" title="For an answer that is not about a problem" disabled={change.isPending} onClick={() => change.mutate({ settled: outcome === 'open' })}>{outcome === 'open' ? 'No case needed' : 'Not confirmed yet'}</button>}
          <button type="button" title={x.outdated ? undefined : 'It stays here, but at the end of the list'} disabled={change.isPending} onClick={() => change.mutate({ outdated: !x.outdated })}>{x.outdated ? 'Not outdated' : 'Mark as outdated'}</button>
        </p>
      )}
    </article>
  )
}

function factsOf({ recording: r, by, created_at, kept_at, where, start_ns, end_ns }: KeptAnalysis): string {
  const canLog = r.format === 'blf' || r.format === 'asc'
  return [
    `${r.filename}, deleted ${date(kept_at)}`,
    r.start_time_ns && `measured ${formatStart(r.start_time_ns, !canLog)}`,
    r.duration_ns !== null && `${formatSeconds(r.duration_ns, 1)} s long`,
    `asked by ${by} on ${date(created_at)}`,
    start_ns !== null && end_ns !== null && `about ${timeOf({ start: start_ns, end: end_ns })}`,
    where && `look only in ${where}`,
  ].filter(Boolean).join(' · ')
}
