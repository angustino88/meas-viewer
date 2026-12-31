import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { request } from '../../api/client'
import { Notice, Spinner } from '../../shared/ui'
import './knowledge-center.css'

const modes = { auto: 'Whole organization', review: 'Require approval', local: 'Workspace only' }
export type Mode = keyof typeof modes
type Rule = { labels: string[]; mode: Mode }
type Policy = { version: string; rules: Rule[] }
type Item = {
  id: string; title: string; kind: string; state: string; validation: string; labels: string[]
  useful: number; failed: number; vote: boolean | null; revision: string; local: boolean
  snippet?: string; part?: number
}
type Page = {
  admin: boolean; policy: Policy | null; items: Item[]; total: number; labels: string[]
  context: Rule & { locked?: boolean }; stats: { confirmed: number; entries: number; cases: number; useful: number; failed: number }
}
type Detail = Item & {
  parts: { number: number; heading: string; text: string; state: string | null }[]
  related: { id: string; title: string; via: string[] }[]; more: boolean
}
type Change = { path: string; body: unknown }
const tabs = { published: 'Organization', source: 'This workspace', review: 'Awaiting review', rejected: 'Rejected' }
function describe(item: Item) {
  const labels = item.labels.filter(x => !x.startsWith('kind=')).map(x => x.replace(/^domain=/, ''))
  const status = item.state === 'published' ? '' : item.state
  const trust = item.validation === 'Confirmed cause · Reported case' ? 'Confirmed cause' : item.validation
  return [item.kind, status, trust, ...labels].filter(Boolean).join(' · ')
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
      <div className="hub-row">
        <button onClick={() => setRules([...rules, { mode: 'review', text: '' }])}>Add rule</button>
        <button className="primary" disabled={busy} onClick={() => {
          if (confirm('Replace the organization policy? Existing approvals expire and eligible entries may become visible immediately.')) save({ path: '/policy', body: { version: data.policy?.version, rules: rules.map(r => ({ mode: r.mode, labels: split(r.text) })) } })
        }}>Save policy</button>
      </div>
    </details>}
  </>
}

export function KnowledgeCenter({ space, edit, initial = '', part = 0 }: { space: string; edit: boolean; initial?: string; part?: number }) {
  const client = useQueryClient()
  const [tab, setTab] = useState<keyof typeof tabs>('published')
  const [term, setTerm] = useState('')
  const [q, setQ] = useState('')
  const [label, setLabel] = useState('')
  const [offset, setOffset] = useState(0)
  const [id, setId] = useState(initial)
  const [start, setStart] = useState(part)
  const base = '/hub'
  const workspace = '?workspace=' + encodeURIComponent(space)
  const list = useQuery({ queryKey: ['hub', space, tab, q, label, offset], gcTime: 0, retry: false,
    queryFn: () => request<Page>(base + workspace + '&' + new URLSearchParams({ q, label, tab, offset: String(offset) })) })
  const detail = useQuery({ queryKey: ['hub', space, id, start], enabled: !!id, gcTime: 0, retry: false,
    queryFn: () => request<Detail>(base + '/' + encodeURIComponent(id) + workspace + '&start=' + start) })
  const change = useMutation({ mutationFn: ({ path, body }: Change) => request<void>(base + path + workspace, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
    onSuccess: async (_, action) => {
      if (!action.path.endsWith('/vote')) { setId(''); setOffset(0) }
      await client.invalidateQueries({ queryKey: ['hub'] })
    } })
  const show = (key: string, n = 0) => { setStart(n); setId(key); change.reset() }
  const data = list.data, x = detail.data
  if (list.error) return <Notice tone="error">{list.error.message}</Notice>
  if (!data) return <Spinner label="Loading knowledge" />
  const act = (path: string, value: boolean) => change.mutate({ path: '/' + id + '/' + path, body: { revision: x?.revision, value } })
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
          {x.state !== 'rejected' && <button disabled={change.isPending} onClick={() => act('decision', false)}>Reject</button>}
        </>}
        {edit && x.local && <select aria-label="Change contribution sharing" value="" disabled={change.isPending} onChange={e => {
          const mode = e.target.value
          if (mode && confirm('Change sharing for this contribution? Workspace and organization rules still apply.')) change.mutate({ path: '/' + id + '/sharing', body: { mode } })
        }}><option value="">Change sharing…</option>{Object.entries(modes).map(([k, name]) => <option key={k} value={k}>{name}</option>)}</select>}
      </div>
      {x.parts.map(p => <div key={p.number} className="hub-passage"><strong>{p.heading} {p.state}</strong><p className="lines">{p.text}</p></div>)}
      {start > 0 && <button onClick={() => setStart(Math.max(0, start - 50))}>Earlier passages</button>}
      {x.more && <button onClick={() => setStart(start + 50)}>More passages</button>}
      {x.related.length > 0 && <h4>Related knowledge</h4>}
      {x.related.map(y => <div key={y.id}><button className="link" onClick={() => show(y.id)}>{y.title}</button> · {y.via.join(', ')}</div>)}
    </> : <>
      <div className="hub-row">{(Object.keys(tabs) as (keyof typeof tabs)[]).map(k => <button key={k} aria-pressed={k === tab} onClick={() => { setTab(k); setLabel(''); setOffset(0) }}>{tabs[k]}</button>)}</div>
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
        {row.snippet && <span>{row.snippet.slice(0, 200)}</span>}
      </button>)}</div>
      {!data.items.length && <p>No matching contributions.</p>}
      <div className="hub-row">
        {offset > 0 && <button onClick={() => setOffset(offset - 30)}>Previous</button>}
        {offset + 30 < data.total && <button onClick={() => setOffset(offset + 30)}>Next</button>}
      </div>
      <Settings key={JSON.stringify([data.context,data.policy])} data={data} edit={edit} busy={change.isPending} save={change.mutate} />
    </>}
  </section>
}
