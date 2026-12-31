import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { api } from '../../api/client'
import type { FromTickets as From, TicketCase, TicketLink } from '../../api/types'
import { formatCount } from '../../shared/format'
import { Icon, Notice, Spinner } from '../../shared/ui'
import { useAi } from '../analysis/ai'
import { CASE } from './EntryForm'
import { count, type KnowledgeView } from './KnowledgeDialog'
import { findCases, leftOut, stopFinding, useFinding } from './ticketCases'
import './connections.css'

type Go = (view: KnowledgeView) => void
const HOW_MANY = [5, 10, 25, 50]
const KEYS = 8

/** Solved cases that the AI finds in the tickets of an export. A person keeps them or not. */
export function TicketCases({ space, id, edit, go }: { space: string; id: string; edit: boolean; go: Go }) {
  const ai = useAi()
  const [most, setMost] = useState(10)
  const finding = useFinding((s) => s.now)
  const { data: x, error } = useQuery({ queryKey: ['ticket-cases', id], queryFn: () => api.ticketCases(id), staleTime: 0 })
  if (error) return <Notice tone="error">{error.message}</Notice>
  if (!x) return <Spinner label="Loading" />
  const here = finding?.entry === id ? finding : null
  const of = (...states: TicketCase['state'][]) => x.groups.filter((y) => states.includes(y.state))
  const open = of('proposed'), decided = of('kept', 'declined'), nothing = of('nothing')
  const left = leftOut(x)
  return (
    <div className="conflicts">
      <h3>Find cases in tickets</h3>
      <p className="muted small">The AI reads the tickets about the same problem together, the most frequent problem first, and proposes one solved case for them. Nothing is in the knowledge before you keep it.</p>
      <p className="small">{count(x.tickets, 'ticket')}, about {count(x.problems, 'problem')} to learn from. {x.waiting ? `${formatCount(x.waiting)} not read yet.` : 'All are read.'}{left && <span className="muted"> Left out: {left}.</span>}</p>
      {edit && !ai && <p className="small">Only members can use the AI for this, on a server that has one.</p>}
      {edit && ai && x.waiting > 0 && !here?.running && (
        <p className="ticket-find">
          <label>Read the next <select value={most} onChange={(e) => setMost(Number(e.target.value))}>{HOW_MANY.map((n) => <option key={n} value={n}>{count(n, 'problem')}</option>)}</select></label>
          <button type="button" className="primary" title="One question to the AI for each problem. The tokens count for you" disabled={finding?.running} onClick={() => void findCases(id, most)}><Icon name="spark" /> Find cases</button>
        </p>
      )}
      {here?.running && <p className="small" role="status"><progress max={here.most} value={here.read} /> {formatCount(here.read)} of {count(here.most, 'problem')} read, {count(here.found, 'case')} found. Keep this page open. <button type="button" className="link" onClick={stopFinding}>Stop</button></p>}
      {here && !here.running && here.read > 0 && <p className="small" role="status">{count(here.read, 'problem')} read, {count(here.found, 'case')} found.</p>}
      {here?.error && <Notice tone="error">{here.error}</Notice>}
      {open.map((y) => <Proposal key={y.id} space={space} entry={id} of={y} edit={edit} go={go} />)}
      {decided.length > 0 && <details><summary>Decided · {formatCount(decided.length)}</summary>{decided.map((y) => <Proposal key={y.id} space={space} entry={id} of={y} edit={edit} go={go} />)}</details>}
      {x.nothing > 0 && <details><summary>No clear cause · {formatCount(x.nothing)}</summary><ul>{nothing.map((y) => <li key={y.id}>{y.title} <span className="muted small">{keysOf(y.keys, y.count)}. {y.why_not}</span></li>)}</ul></details>}
    </div>
  )
}

const keysOf = (keys: string[], all: number) => `${keys.slice(0, KEYS).join(', ')}${all > KEYS ? ` and ${formatCount(all - KEYS)} more` : ''}`

function Proposal({ space, entry, of, edit, go }: { space: string; entry: string; of: TicketCase; edit: boolean; go: Go }) {
  const client = useQueryClient()
  const decide = useMutation({
    mutationFn: (keep: boolean | null) => api.decideCase(entry, of.id, keep),
    onSuccess: () => Promise.all([client.invalidateQueries({ queryKey: ['ticket-cases', entry] }), client.invalidateQueries({ queryKey: ['knowledge', space] })]),
  })
  const done = of.state !== 'proposed'
  return (
    <article className="conflict">
      <p><b>{of.title}</b> <span className="tag" title={keysOf(of.keys, of.count)}>{count(of.count, 'ticket')}</span></p>
      {!done && (
        <>
          <dl className="ticket-case">
            {CASE.filter(([key]) => of.case[key]).map(([key, name]) => (
              <div key={key}>
                <dt className="muted small">{name}</dt>
                <dd className="lines">{of.case[key]}{of.says.filter((y) => y.what === key).map((y) => <blockquote key={y.key} className="small">{y.key}: “{y.text}”</blockquote>)}</dd>
              </div>
            ))}
          </dl>
          {!of.case.fix && <p className="muted small">The tickets do not say what has helped.</p>}
          {of.unknown.length > 0 && <Notice tone="warning">No ticket has {of.unknown.map((y) => `“${y}”`).join(', ')}. Check the text before you use it.</Notice>}
          {of.alike.length > 0 && <Notice tone="warning">Similar in the knowledge: {of.alike.map((y, i) => <span key={y.id}>{i > 0 && ', '}<button type="button" className="link" onClick={() => go({ show: 'entry', id: y.id })}>{y.title}</button></span>)}</Notice>}
          <Sources keys={of.keys} all={of.count} links={of.links} />
        </>
      )}
      {decide.error && <Notice tone="error">{decide.error.message}</Notice>}
      {of.state === 'kept' && of.case_id ? <p className="small">In the knowledge. <button type="button" className="link" onClick={() => go({ show: 'entry', id: of.case_id! })}>Read it</button></p>
        : done ? <p className="small">{of.state === 'kept' ? 'It was kept, and deleted later.' : 'Not kept.'} {edit && <button type="button" className="link" disabled={decide.isPending} onClick={() => decide.mutate(null)}>Undo</button>}</p>
          : edit && <p className="question-actions"><button type="button" className="primary" title="It becomes a case of the knowledge, and the assistant uses it. You can correct it there" disabled={decide.isPending} onClick={() => decide.mutate(true)}>Keep</button> <button type="button" title="It is wrong, or does not help others" disabled={decide.isPending} onClick={() => decide.mutate(false)}>No</button></p>}
    </article>
  )
}

const shown = (url: string) => { const text = url.replace(/^https?:\/\//, ''); return text.length > 90 ? `${text.slice(0, 89)}…` : text }

function Sources({ keys, all, links }: { keys: string[]; all: number; links: TicketLink[] }) {
  const list = (name: string, some: TicketLink[]) => some.length > 0 && <p className="ticket-links small"><span className="muted">{name}</span>{some.map((x) => <span key={x.url}>{x.key}: <a href={x.url} target="_blank" rel="noopener noreferrer">{shown(x.url)}</a></span>)}</p>
  return (
    <>
      <p className="muted small">Tickets: {keysOf(keys, all)}</p>
      {list('Change in the source code', links.filter((x) => x.code))}
      {list('Links in the tickets', links.filter((x) => !x.code))}
    </>
  )
}

/** In a case that was kept from tickets */
export const FromTickets = ({ of }: { of: From }) => (
  <section>
    <h4 className="muted small">From old tickets</h4>
    <p className="muted small">Somebody has read this case, but no recording in Meadas has proved it.</p>
    <Sources keys={of.keys} all={of.count} links={of.links} />
  </section>
)
