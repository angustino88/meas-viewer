import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { api } from '../../api/client'
import type { FromTickets as From, TicketCase, TicketLink } from '../../api/types'
import { formatCount } from '../../shared/format'
import { Icon, Notice, Spinner } from '../../shared/ui'
import { openTokens } from '../account/MyTokens'
import { useAi } from '../analysis/ai'
import { CASE } from './EntryForm'
import { count, type KnowledgeView } from './KnowledgeDialog'
import { findCases, leftOut, ofFiles, stopFinding, useFinding } from './ticketCases'
import './connections.css'

type Go = (view: KnowledgeView) => void
const HOW_MANY = [5, 10, 25, 50]
const KEYS = 8

/** Solved cases that the AI finds in the tickets of an export. A person keeps them or not. */
export function TicketCases({ space, id, edit, go }: { space: string; id: string; edit: boolean; go: Go }) {
  const ai = useAi()
  const [most, setMost] = useState(10)
  const [code, setCode] = useState(true)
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
      <p className="muted small">The AI evaluates the tickets about the same problem together, starting with the most frequent problem, and proposes one solved case for them. Nothing is added to the knowledge without your confirmation.</p>
      <p className="small">{count(x.tickets, 'ticket')}, about {count(x.problems, 'problem')} to learn from. {x.waiting ? `${formatCount(x.waiting)} not read yet.` : 'All are read.'}{left && <span className="muted"> Left out: {left}.</span>}</p>
      {edit && !ai && <p className="small">Only people in a team can use the AI for this, on a server that has one.</p>}
      {edit && ai && x.waiting > 0 && !here?.running && (
        <p className="ticket-find">
          <label>Read the next <select value={most} onChange={(e) => setMost(Number(e.target.value))}>{HOW_MANY.map((n) => <option key={n} value={n}>{count(n, 'problem')}</option>)}</select></label>
          {x.code && <label className="check" title="Changes on GitHub or Bitbucket that are linked in a ticket are read with your token and sent to the AI. The case describes the change in words, and its code makes the case easier to find"><input type="checkbox" checked={code} onChange={(e) => setCode(e.target.checked)} /> Also read the changes in the source code</label>}
          <button type="button" className="primary" title="One question to the AI for each problem. The tokens count for you" disabled={finding?.running} onClick={() => void findCases(id, most, x.code && code)}><Icon name="spark" /> Find cases</button>
        </p>
      )}
      {here?.running && <p className="small" role="status"><progress max={here.most} value={here.read} /> {formatCount(here.read)} of {count(here.most, 'problem')} read, {count(here.found, 'case')} found. Keep this page open. <button type="button" className="link" onClick={stopFinding}>Stop</button></p>}
      {here && !here.running && here.read > 0 && <p className="small" role="status">{count(here.read, 'problem')} read, {count(here.found, 'case')} found.</p>}
      {here?.error && <Notice tone="error">{here.error}</Notice>}
      {open.map((y) => <Proposal key={y.id} space={space} entry={id} of={y} edit={edit} code={x.code && ai} go={go} />)}
      {decided.length > 0 && <details><summary>Decided · {formatCount(decided.length)}</summary>{decided.map((y) => <Proposal key={y.id} space={space} entry={id} of={y} edit={edit} code={false} go={go} />)}</details>}
      {x.nothing > 0 && <details><summary>No clear cause · {formatCount(x.nothing)}</summary><ul>{nothing.map((y) => <li key={y.id}>{y.title} <span className="muted small">{keysOf(y.keys, y.count)}. {y.why_not}</span><Changes entry={id} of={y} may={edit && ai && x.code} /></li>)}</ul></details>}
    </div>
  )
}

const keysOf = (keys: string[], all: number) => `${keys.slice(0, KEYS).join(', ')}${all > KEYS ? ` and ${formatCount(all - KEYS)} more` : ''}`

/** The changes of the source code that were read for a case, and the button to read them */
function Changes({ entry, of, may }: { entry: string; of: TicketCase; may: boolean }) {
  const client = useQueryClient()
  const read = useMutation({ mutationFn: () => api.readChanges(entry, of.id), onSuccess: () => client.invalidateQueries({ queryKey: ['ticket-cases', entry] }) })
  const again = !of.changes.some((x) => x.files) && of.links.some((x) => x.code)
  return (
    <>
      {of.changes.map((x) => <p key={x.url} className="small">{x.why_not ? <>Not read: {shown(x.url)}. {x.why_not}</> : <>The AI has read the change {x.name}, {count(x.files, 'file')}.</>}</p>)}
      {read.error && <Notice tone="error">{read.error.message} <button type="button" className="link" onClick={() => openTokens()}>My tokens</button></Notice>}
      {may && again && <p><button type="button" title="Meadas reads the change on GitHub or Bitbucket with your token, and the AI reads the tickets again together with it" disabled={read.isPending} onClick={() => read.mutate()}>{read.isPending ? 'Reading…' : 'Read the change'}</button></p>}
    </>
  )
}

function Proposal({ space, entry, of, edit, code, go }: { space: string; entry: string; of: TicketCase; edit: boolean; code: boolean; go: Go }) {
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
          {!of.case.fix && <p className="muted small">The tickets do not contain a solution.</p>}
          {of.unknown.length > 0 && <Notice tone="warning">{of.changes.some((y) => y.files) ? 'No ticket and no change has' : 'No ticket has'} {of.unknown.map((y) => `“${y}”`).join(', ')}. Check the text before you use it.</Notice>}
          {of.alike.length > 0 && <Notice tone="warning">Similar in the knowledge: {of.alike.map((y, i) => <span key={y.id}>{i > 0 && ', '}<button type="button" className="link" onClick={() => go({ show: 'entry', id: y.id })}>{y.title}</button></span>)}</Notice>}
          <Sources keys={of.keys} all={of.count} links={of.links} />
          <Changes entry={entry} of={of} may={edit && code} />
        </>
      )}
      {decide.error && <Notice tone="error">{decide.error.message}</Notice>}
      {of.state === 'kept' && of.case_id ? <p className="small">In the knowledge. <button type="button" className="link" onClick={() => go({ show: 'entry', id: of.case_id! })}>Read it</button></p>
        : done ? <p className="small">{of.state === 'kept' ? 'It was kept, and deleted later.' : 'Not kept.'} {edit && <button type="button" className="link" disabled={decide.isPending} onClick={() => decide.mutate(null)}>Undo</button>}</p>
          : edit && <p className="question-actions"><button type="button" className="primary" title="Adds it to the knowledge as a case for use by the assistant. You can edit it there" disabled={decide.isPending} onClick={() => decide.mutate(true)}>Keep</button> <button type="button" title="Incorrect, or not useful to others" disabled={decide.isPending} onClick={() => decide.mutate(false)}>No</button></p>}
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
export const FromTickets = ({ id, of, edit }: { id: string; of: From; edit: boolean }) => (
  <section>
    <h4 className="muted small">From old tickets</h4>
    <p className="muted small">This case was reviewed, but is not supported by a recording in Meadas.</p>
    <Sources keys={of.keys} all={of.count} links={of.links} />
    {edit && of.files > 0 && <Fix key={id} id={id} files={of.files} />}
  </section>
)

/** What the change of the source code has changed */
function Fix({ id, files }: { id: string; files: number }) {
  const [open, setOpen] = useState(false)
  const { data, error } = useQuery({ queryKey: ['knowledge-fix', id], queryFn: () => api.readFix(id), enabled: open })
  return (
    <details onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>Code of the fix · {count(files, 'file')}</summary>
      <p className="muted small">Visible only to people who can edit this workspace. Others can find the case by it, but do not see the code.</p>
      {error ? <Notice tone="error">{error.message}</Notice> : !data ? <Spinner label="Loading" /> : ofFiles(data).map((x) => (
        <div key={`${x.name} ${x.path}`}>
          <p className="small">{x.name} · {x.path || 'messages of the commits'}</p>
          <pre className="fix-code">{x.text.split('\n').map((y, i) => <span key={i} className={x.path ? lineOf(y) : ''}>{y}{'\n'}</span>)}</pre>
        </div>
      ))}
    </details>
  )
}
const lineOf = (line: string) => (line.startsWith('+') ? 'added' : line.startsWith('-') ? 'removed' : line.startsWith('@@') ? 'muted' : '')
