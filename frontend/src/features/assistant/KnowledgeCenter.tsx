import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { request } from '../../api/client'
import { Notice, Spinner } from '../../shared/ui'
import { KnowledgeNumbers } from './KnowledgeNumbers'
import { RecurringProblems } from './RecurringProblems'
import { about, type Finding, partOf, stateOf, type Term, triedOf, trustOf, WORD_MODES } from './sharing'
import './knowledge-center.css'

const modes = { auto: 'Whole organization', review: 'Require approval', local: 'Workspace only' }
export type Mode = keyof typeof modes
type Rule = { labels: string[]; mode: Mode }
type Policy = { version: string; rules: Rule[]; terms: Term[]; experts: string[] }
type Item = {
  id: string; title: string; kind: string; state: string; validation: string; labels: string[]
  useful: number; failed: number; vote: boolean | null; revision: string; local: boolean
  snippet?: string; part?: number; findings?: Finding[]
  solved: number; unsolved: number; right: boolean | null; scope: string
}
type Page = {
  admin: boolean; policy: Policy | null; items: Item[]; total: number; labels: string[]
  context: Rule & { locked?: boolean }; stats: { confirmed: number; entries: number; cases: number; useful: number; failed: number }
}
type Detail = Item & {
  parts: { number: number; heading: string; text: string; state: string | null }[]
  related: { id: string; title: string; via: string[] }[]; more: boolean; reason: string
  tried: boolean | null; expert: boolean; checked: boolean | null
}
type Change = { path: string; body: unknown }
const tabs = { published: 'Organization', source: 'This workspace', review: 'Awaiting review', rejected: 'Rejected' }
/** With their own content, and not a list of entries */
const views = { issues: 'Recurring problems', numbers: 'Numbers' }
type Tab = keyof typeof tabs | keyof typeof views
function describe(item: Item) {
  const labels = item.labels.filter(x => !x.startsWith('kind=')).map(x => x.replace(/^domain=/, ''))
  return [item.kind, stateOf(item.state), trustOf(item.validation), triedOf(item), ...labels].filter(Boolean).join(' · ')
}

const statName = (name: string, n: number) => {
  if (name === 'failed') return 'did not help'
  if (name === 'entries' && n === 1) return 'entry'
  if (name === 'cases' && n === 1) return 'case'
  return name
}

const split = (value: string) => value.split(',').map(x => x.trim()).filter(Boolean)

export function SharingSelect({ value, set }: { value: Mode; set: (mode: Mode) => void }) {
  return <select aria-label="Sharing" value={value} onChange={e => set(e.target.value as Mode)}>
    {Object.entries(modes).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
  </select>
}

function Settings({ data, edit, save, busy }: { data: Page; edit: boolean; save: (change: Change) => void; busy: boolean }) {
  const [labels, setLabels] = useState(data.context.labels.join(', '))
  const [mode, setMode] = useState(data.context.mode)
  const [locked, setLocked] = useState(!!data.context.locked)
  const [terms, setTerms] = useState<Term[]>(data.policy?.terms ?? [])
  const [experts, setExperts] = useState(data.policy?.experts.join(', ') ?? '')
  const [rules, setRules] = useState(() => data.policy?.rules.map(x => ({ mode: x.mode, text: x.labels.join(', ') })) ?? [])
  return <>
    {edit && <details><summary>Workspace context and sharing</summary>
      <p>Use comma-separated labels such as product=Commercial/Truck, component=Gateway, collection=Network. These apply to every contribution from this workspace. The choice beside them is the most that its entries can be shared. It shares nothing by itself.</p>
      {data.context.locked && !data.admin ? <p>Administrator managed · {modes[data.context.mode]} · {data.context.labels.join(', ')}</p> : <div className="hub-row">
        <input aria-label="Workspace labels" placeholder="Add labels" value={labels} onChange={e => setLabels(e.target.value)} />
        <SharingSelect value={mode} set={setMode} />
        {data.admin && <label><input type="checkbox" checked={locked} onChange={e => setLocked(e.target.checked)} /> Only administrators can change this context</label>}
        <button disabled={busy} onClick={() => { if (confirm('Apply to the whole workspace? Previous approvals will need review.')) save({ path: '/context', body: { mode, locked, labels: split(labels) } }) }}>Apply</button>
      </div>}
    </details>}
    {data.policy && <details><summary>Organization policy</summary>
      <p>Each rule matches all listed labels and their descendants. An empty field matches everything. The most restrictive rule wins. Documents and unchecked AI text always need review.</p>
      {rules.map((rule, i) => {
        const change = (update: Partial<typeof rule>) => setRules(rules.map((x, j) => i === j ? { ...x, ...update } : x))
        return <div className="hub-row" key={i}>
          <input aria-label={'Conditions ' + (i + 1)} placeholder="All entries" value={rule.text} onChange={e => change({ text: e.target.value })} />
          <SharingSelect value={rule.mode} set={mode => change({ mode })} />
          <button onClick={() => setRules(rules.filter((_, j) => i !== j))}>Remove</button>
        </div>
      })}
      <button onClick={() => setRules([...rules, { mode: 'review', text: '' }])}>Add rule</button>
      <h4>Confidential words</h4>
      <p>An entry with one of these words is not shared by itself: names of customers, code names of projects, or signals of a supplier. * stands for any letters and digits, such as PRJ-*. Meadas always looks for keys, passwords, e-mail addresses, vehicle identification numbers, internal addresses, and marks such as “confidential”.</p>
      {terms.map((term, i) => {
        const change = (update: Partial<Term>) => setTerms(terms.map((x, j) => i === j ? { ...x, ...update } : x))
        return <div className="hub-row" key={i}>
          <input aria-label={'Word ' + (i + 1)} placeholder="Such as a customer" maxLength={100} value={term.text} onChange={e => change({ text: e.target.value })} />
          <select aria-label={'Sharing with word ' + (i + 1)} value={term.mode} onChange={e => change({ mode: e.target.value as Term['mode'] })}>
            {Object.entries(WORD_MODES).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
          </select>
          <button onClick={() => setTerms(terms.filter((_, j) => i !== j))}>Remove</button>
        </div>
      })}
      <div className="hub-row">
        <button onClick={() => setTerms([...terms, { mode: 'review', text: '' }])}>Add word</button>
        <button className="primary" disabled={busy} onClick={() => {
          if (confirm('Replace the organization policy? Existing approvals expire and eligible entries may become visible immediately.')) save({ path: '/policy', body: { version: data.policy?.version, rules: rules.map(r => ({ mode: r.mode, labels: split(r.text) })), terms: terms.filter(x => x.text.trim()) } })
        }}>Save policy</button>
      </div>
      <h4>Experts</h4>
      <p>They can check an entry, and say for which vehicles and versions it is right. They can also say which cases are the same problem. Enter their user names, with commas between them. This changes no approval.</p>
      <div className="hub-row">
        <input aria-label="Experts" placeholder="User names" value={experts} onChange={e => setExperts(e.target.value)} />
        <button disabled={busy} onClick={() => save({ path: '/experts', body: { names: split(experts) } })}>Save experts</button>
      </div>
    </details>}
  </>
}

/** For who can change or approve the entry: why it is not shared by itself */
function Findings({ of, state, show }: { of: Finding[]; state: string; show: (part: number) => void }) {
  const kept = of.some(x => x.mode === 'local')
  return <Notice tone="warning">
    <b>{kept ? 'This entry stays in its workspace.' : state === 'published' ? 'Approved with this in it:' : 'Somebody has to look at this before others can read it:'}</b>
    <ul className="hub-findings">{of.map((x, i) => <li key={i}>{x.kind}{x.text && <>: <q>{x.text}</q></>}{partOf(x) !== null && <> · <button className="link" onClick={() => show(partOf(x)!)}>Passage {x.part! + 1}</button></>}</li>)}</ul>
    {kept && 'Take it out of the text to share the entry.'}
  </Notice>
}

/** What others have found out with this entry: another team that has tried the fix, and an expert who has read it */
function Said({ of: x, edit, busy, act }: { of: Detail; edit: boolean; busy: boolean; act: (path: string, value: boolean | null, why?: string) => void }) {
  const [why, setWhy] = useState(x.checked === null ? '' : x.scope)
  const can = x.kind === 'case' && !x.local && edit
  return <>
    {x.right === false && <Notice tone="warning"><b>An expert says that this is wrong:</b> {x.scope}</Notice>}
    {x.right && <p className="hub-said"><b>An expert has checked this. It is right for:</b> {x.scope}</p>}
    {can && <div className="hub-said hub-row">
      <span>Did this fix solve the problem in your workspace too?</span>
      <button aria-pressed={x.tried === true} disabled={busy} onClick={() => act('outcome', x.tried === true ? null : true)}>It helped</button>
      <button aria-pressed={x.tried === false} disabled={busy} onClick={() => act('outcome', x.tried === false ? null : false)}>It did not help</button>
    </div>}
    {x.expert && <div className="hub-said hub-row">
      <span>You are an expert. Is this right?</span>
      <input aria-label="For which vehicles and versions it is right, or what is wrong" placeholder="For which vehicles and versions, or what is wrong" maxLength={500} value={why} onChange={e => setWhy(e.target.value)} />
      <button aria-pressed={x.checked === true} disabled={busy || !why.trim()} onClick={() => act('opinion', true, why)}>Right</button>
      <button aria-pressed={x.checked === false} disabled={busy || !why.trim()} onClick={() => act('opinion', false, why)}>Wrong</button>
      {x.checked !== null && <button disabled={busy} onClick={() => act('opinion', null)}>Take back</button>}
    </div>}
  </>
}

export function KnowledgeCenter({ space, edit, initial = '', part = 0 }: { space: string; edit: boolean; initial?: string; part?: number }) {
  const client = useQueryClient()
  const [tab, setTab] = useState<Tab>('published')
  const [term, setTerm] = useState('')
  const [q, setQ] = useState('')
  const [label, setLabel] = useState('')
  const [offset, setOffset] = useState(0)
  const [id, setId] = useState(initial)
  const [start, setStart] = useState(part)
  const [reason, setReason] = useState('')
  const base = '/hub'
  const listed = tab in tabs ? tab : 'published'
  const workspace = '?workspace=' + encodeURIComponent(space)
  const list = useQuery({ queryKey: ['hub', space, listed, q, label, offset], gcTime: 0, retry: false,
    queryFn: () => request<Page>(base + workspace + '&' + new URLSearchParams({ q, label, tab: listed, offset: String(offset) })) })
  const detail = useQuery({ queryKey: ['hub', space, id, start], enabled: !!id, gcTime: 0, retry: false,
    queryFn: () => request<Detail>(base + '/' + encodeURIComponent(id) + workspace + '&start=' + start) })
  const change = useMutation({ mutationFn: ({ path, body }: Change) => request<void>(base + path + workspace, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
    onSuccess: async (_, action) => {
      if (/\/(decision|sharing|context|policy)$/.test(action.path)) { setId(''); setOffset(0) }
      await client.invalidateQueries({ queryKey: ['hub'] })
    } })
  const show = (key: string, n = 0) => { setStart(n); setId(key); setReason(''); change.reset() }
  const data = list.data, x = detail.data
  if (list.error) return <Notice tone="error">{list.error.message}</Notice>
  if (!data) return <Spinner label="Loading knowledge" />
  const act = (path: string, value: boolean) => change.mutate({ path: '/' + id + '/' + path, body: { revision: x?.revision, value, ...(path === 'decision' && !value && { reason }) } })
  const say = (path: string, value: boolean | null, why = '') => change.mutate({ path: '/' + id + '/' + path, body: { revision: x?.revision, value, ...(path === 'opinion' && { why }) } })
  return <section className="hub-panel">
    <div className="hub-row"><h3>Knowledge Center</h3>{id && <button onClick={() => show('')}>Back to results</button>}</div>
    {change.error && <Notice tone="error">{change.error.message}</Notice>}
    {change.isSuccess && <p role="status">Saved</p>}
    {id ? detail.error ? <Notice tone="error">{detail.error.message}</Notice> : !x ? <Spinner label="Loading source" /> : <>
      <h3>{x.title}</h3>
      <p>{describe(x)}</p>
      <div className="hub-row">
        {x.state === 'published' && <>
          <button aria-pressed={x.vote === true} disabled={change.isPending} onClick={() => act('vote', true)}>Useful ({x.useful})</button>
          <button aria-pressed={x.vote === false} disabled={change.isPending} onClick={() => act('vote', false)}>Did not help ({x.failed})</button>
        </>}
        {data.admin && x.state !== 'local' && <>
          {x.state !== 'published' && <button className="primary" disabled={change.isPending} onClick={() => { if (confirm('Publish all passages to the organization?')) act('decision', true) }}>Approve</button>}
          {x.state !== 'rejected' && <>
            <button disabled={change.isPending} onClick={() => act('decision', false)}>Reject</button>
            <input aria-label="Reason for the rejection" placeholder="Reason for a rejection" maxLength={500} value={reason} onChange={e => setReason(e.target.value)} />
          </>}
        </>}
        {edit && x.local && <select aria-label="Change contribution sharing" value="" disabled={change.isPending} onChange={e => {
          const mode = e.target.value
          if (mode && confirm('Change sharing for this contribution? Workspace and organization rules still apply.')) change.mutate({ path: '/' + id + '/sharing', body: { mode } })
        }}><option value="">Change sharing…</option>{Object.entries(modes).map(([k, name]) => <option key={k} value={k}>{name}</option>)}</select>}
      </div>
      {x.state === 'rejected' && x.reason && <Notice tone="warning"><b>Rejected:</b> {x.reason}</Notice>}
      {!!x.findings?.length && <Findings of={x.findings} state={x.state} show={setStart} />}
      {x.state === 'published' && <Said key={`${x.id} ${x.revision} ${x.checked}`} of={x} edit={edit} busy={change.isPending} act={say} />}
      {x.parts.map(p => <div key={p.number} className="hub-passage"><strong>{p.heading} {p.state}</strong><p className="lines">{p.text}</p></div>)}
      {start > 0 && <button onClick={() => setStart(Math.max(0, start - 50))}>Earlier passages</button>}
      {x.more && <button onClick={() => setStart(start + 50)}>More passages</button>}
      {x.related.length > 0 && <h4>Related knowledge</h4>}
      {x.related.map(y => <div key={y.id}><button className="link" onClick={() => show(y.id)}>{y.title}</button> · {y.via.join(', ')}</div>)}
    </> : <>
      <div className="hub-row">{(Object.entries({ ...tabs, ...views }) as [Tab, string][]).map(([k, name]) => <button key={k} aria-pressed={k === tab} onClick={() => { setTab(k); setLabel(''); setOffset(0); change.reset() }}>{name}</button>)}</div>
      {tab === 'issues' ? <RecurringProblems space={space} open={show} /> : tab === 'numbers' ? <KnowledgeNumbers space={space} /> : <>
      <form className="hub-row" onSubmit={e => { e.preventDefault(); setQ(term); setOffset(0) }}>
        <input type="search" placeholder="Search titles and passages" aria-label="Search contributions" maxLength={500} value={term} onChange={e => setTerm(e.target.value)} />
        <select value={label} aria-label="Filter by label" onChange={e => { setLabel(e.target.value); setOffset(0) }}>
          <option value="">All labels</option>{data.labels.map(x => <option key={x}>{x}</option>)}
        </select>
        <button type="submit" className="primary">Search</button>
      </form>
      <div className="hub-stats">{Object.entries(data.stats).map(([k,n]) => <span key={k}><b>{n}</b> {statName(k, n)}</span>)}</div>
      <p className="muted small">Totals for the selected scope and label. Votes describe usefulness, not technical validation.</p>
      <div className="hub-items">{data.items.map(row => <button key={row.id} onClick={() => show(row.id, row.part)}>
        <strong>{row.title}</strong><span>{describe(row)}</span>
        {!!row.findings?.length && <span className="hub-found">Found in it: {about(row.findings)}</span>}
        {row.snippet && <span>{row.snippet.slice(0, 200)}</span>}
      </button>)}</div>
      {!data.items.length && <p>No matching contributions.</p>}
      <div className="hub-row">
        {offset > 0 && <button onClick={() => setOffset(offset - 30)}>Previous</button>}
        {offset + 30 < data.total && <button onClick={() => setOffset(offset + 30)}>Next</button>}
      </div>
      <Settings key={JSON.stringify([data.context,data.policy])} data={data} edit={edit} busy={change.isPending} save={change.mutate} />
      </>}
    </>}
  </section>
}
