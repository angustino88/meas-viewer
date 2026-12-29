import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useEffect, useState } from 'react'
import { api } from '../../api/client'
import type { KnowledgeEntry } from '../../api/types'
import { formatCount } from '../../shared/format'
import { Icon, IconButton, Notice, Spinner } from '../../shared/ui'
import { useAi } from '../analysis/ai'
import { refresh } from './Collect'
import { byDomain, GENERAL, isUnsorted } from './documents'
import { count, factsOf, type KnowledgeView } from './KnowledgeDialog'

/** The part of the vehicle that an entry is about. The AI chooses it, and people correct what is wrong. */

const MOST = 20
const MOST_ROWS = 200 // of one domain
const FEW = 60 // entries, that are all shown at once

export const useSummary = (space: string) => useQuery({ queryKey: ['knowledge', space, 'summary'], queryFn: () => api.knowledgeSummary(space), staleTime: 0, refetchInterval: (q) => (q.state.data?.waiting ? 2000 : false) }).data
export const useDomains = (space: string) => useSummary(space)?.domains.map((x) => x.name) ?? []

/** `none`: what it means when nothing is chosen. Without it, one has to be. */
export const DomainSelect = ({ label, names, value, none, set, disabled }: { label?: string; names: string[]; value: string | null; none?: string; set: (domain: string | null) => void; disabled?: boolean }) => (
  <select aria-label={label} value={value ?? ''} disabled={disabled} onChange={(e) => set(e.target.value || null)}>
    {none !== undefined && <option value="">{none}</option>}
    {(value && !names.includes(value) ? [value, ...names] : names).map((x) => <option key={x} value={x}>{x}</option>)}
  </select>
)

/** In a form. `had`: the entry has one, which can only be changed */
export function DomainField({ space, value, set, had = false }: { space: string; value: string | null; set: (domain: string | null) => void; had?: boolean }) {
  const ai = useAi()
  return (
    <label className="domain-field" title="The part of the vehicle that it is about. The assistant looks there first, and then into the others">
      Domain<DomainSelect names={useDomains(space)} value={value} none={had ? undefined : ai ? 'Automatic: the AI chooses it after you have saved' : 'Not chosen'} set={set} />
    </label>
  )
}

/** The list of a workspace, and what has no domain yet. `sort`: begins with it at once */
export function Domains({ space, edit, sort = false, touched, go }: { space: string; edit: boolean; sort?: boolean; touched: (on: boolean) => void; go: (view: KnowledgeView) => void }) {
  const ai = useAi()
  const summary = useSummary(space)
  const { data: entries, error } = useQuery({ queryKey: ['knowledge', space, 'list'], queryFn: () => api.knowledge(space), staleTime: 0 })
  const [sorting, setSorting] = useState(sort)
  if (error) return <Notice tone="error">{error.message}</Notice>
  if (!summary || !entries) return <Spinner label="Loading" />
  const names = summary.domains.map((x) => x.name)
  const left = entries.filter(isUnsorted)
  if (sorting && edit && ai) return <Sorting space={space} entries={left} names={names} atOnce={summary.sort_at_once} touched={touched} leave={() => { touched(false); setSorting(false) }} />
  return (
    <div className="knowledge-domains">
      <h3>Domains</h3>
      <p className="muted small">The part of the vehicle that an entry is about. The assistant first looks into the domain in which a problem is noticed, and then into the others, because the cause is often somewhere else. The AI chooses the domain when it writes an entry, and after you have saved one.</p>
      {left.length > 0 && (
        <Notice tone="warning">
          {count(left.length, 'entry has', 'entries have')} no domain yet. The assistant still finds {left.length === 1 ? 'it' : 'them'}.
          {edit && ai && <> <button type="button" className="link" title="The AI proposes a domain for each of them. Nothing is saved before you do it" onClick={() => setSorting(true)}>Sort with AI</button></>}
        </Notice>
      )}
      {edit ? <Names key={names.join('|')} space={space} now={summary.domains} touched={touched} go={go} />
        : <ul className="domain-names">{summary.domains.map((x) => <li key={x.name}><span>{x.name}</span><Entries of={x} go={go} /></li>)}</ul>}
    </div>
  )
}

const Entries = ({ of, go }: { of: { name: string; count: number }; go: (view: KnowledgeView) => void }) =>
  of.count > 0 ? <button type="button" className="link small" onClick={() => go({ show: 'list', domain: of.name })}>{count(of.count, 'entry', 'entries')}</button> : <span className="muted small">No entries</span>

function Names({ space, now, touched, go }: { space: string; now: { name: string; count: number }[]; touched: (on: boolean) => void; go: (view: KnowledgeView) => void }) {
  const client = useQueryClient()
  const atFirst = now.filter((x) => x.name !== GENERAL)
  const [rows, setRows] = useState(() => atFirst.map((x, id) => ({ id, name: x.name, was: x.name as string | null })))
  const change = (to: typeof rows) => { touched(true); setRows(to) }
  const save = useMutation({
    mutationFn: () => api.changeDomains(space, rows.map(({ name, was }) => ({ name, was }))),
    onSuccess: () => { touched(false); return refresh(client) },
  })
  const same = rows.length === atFirst.length && rows.every((x, i) => x.name === atFirst[i]!.name)
  const gone = atFirst.filter((x) => x.count > 0 && !rows.some((y) => y.was === x.name))
  return (
    <form className="knowledge-form" onSubmit={(e: FormEvent) => { e.preventDefault(); save.mutate() }}>
      <ul className="domain-names">
        {rows.map((x, i) => (
          <li key={x.id}>
            <input aria-label={x.was ? `Name of the domain ${x.was}` : 'Name of the new domain'} autoFocus={x.was === null} maxLength={40} value={x.name} onChange={(e) => change(rows.map((y) => (y === x ? { ...y, name: e.target.value } : y)))} />
            {x.was ? <Entries of={atFirst.find((y) => y.name === x.was)!} go={go} /> : <span className="muted small">New</span>}
            <IconButton icon="trash" label={`Remove ${x.name || 'this domain'}`} onClick={() => change(rows.filter((_, j) => j !== i))} />
          </li>
        ))}
        <li><span>{GENERAL}<span className="muted small"> · for all parts of the vehicle, or not clear. It is always there</span></span><Entries of={now.at(-1)!} go={go} /></li>
      </ul>
      {gone.length > 0 && <p className="small">{gone.map((x) => `${count(x.count, 'entry', 'entries')} of “${x.name}”`).join(' and ')} will have no domain then. You can sort them with AI afterwards.</p>}
      {save.error && <Notice tone="error">{save.error.message}</Notice>}
      <footer>
        <button type="button" disabled={rows.length >= MOST} onClick={() => change([...rows, { id: Math.max(0, ...rows.map((x) => x.id)) + 1 + atFirst.length, name: '', was: null }])}><Icon name="plus" /> Add a domain</button>
        <button type="submit" className="primary" disabled={same || save.isPending || rows.some((x) => !x.name.trim())}>Save</button>
      </footer>
    </form>
  )
}

/** The AI proposes a domain for each entry, some of them at once. A person looks at the whole list, and saves it with one click. */
function Sorting({ space, entries, names, atOnce, touched, leave }: { space: string; entries: KnowledgeEntry[]; names: string[]; atOnce: number; touched: (on: boolean) => void; leave: () => void }) {
  const client = useQueryClient()
  const [all] = useState(entries) // others can sort some of them meanwhile
  const [chosen, setChosen] = useState<Record<string, string>>({}) // corrected by this person
  const ids = all.map((x) => x.id)
  const { data, error, isFetching, hasNextPage, fetchNextPage } = useInfiniteQuery({
    queryKey: ['knowledge-sort', space, ids], enabled: ids.length > 0, initialPageParam: 0,
    queryFn: ({ pageParam }) => api.proposeDomains(space, ids.slice(pageParam, pageParam + atOnce)),
    getNextPageParam: (_, pages) => (pages.length * atOnce < ids.length ? pages.length * atOnce : undefined),
    staleTime: Infinity, retry: false, refetchOnWindowFocus: false, refetchOnReconnect: false, // each time costs tokens
  })
  const answers = data?.pages.length ?? 0
  useEffect(() => { if (answers && hasNextPage && !isFetching && !error) void fetchNextPage() }, [answers, hasNextPage, isFetching, error, fetchNextPage])
  const asked = all.slice(0, answers * atOnce)
  const proposed: Record<string, string> = Object.assign({}, ...(data?.pages ?? []))
  const groups = byDomain(asked, (x) => proposed[x.id] ?? GENERAL, names)
  const save = useMutation({
    mutationFn: async () => {
      for (const { domain, of } of byDomain(asked, (x) => chosen[x.id] ?? proposed[x.id] ?? GENERAL, names)) await api.markKnowledge(space, { ids: of.map((x) => x.id), domain })
    },
    onSuccess: async () => { await refresh(client); leave() },
  })
  const working = isFetching || (hasNextPage && !error)
  return (
    <form className="knowledge-form sorting" onSubmit={(e: FormEvent) => { e.preventDefault(); save.mutate() }}>
      <h3>Sort with AI</h3>
      {!all.length ? <p className="empty">Every entry has a domain.</p> : working ? (
        <>
          <Spinner label={`The AI sorts ${count(all.length, 'entry', 'entries')}. Keep this window open until then`} />
          {all.length > atOnce && <progress aria-label="Sorted" max={all.length} value={asked.length} />}
        </>
      ) : <p className="muted small">This is what the AI proposes. Correct what is wrong, and save all of them with one click. You can still change each one later.</p>}
      {error && !isFetching && <Notice tone="error">{error.message} <button type="button" className="link" onClick={() => void fetchNextPage()}>Try again</button></Notice>}
      {!working && groups.map(({ domain, of }) => (
        <details key={domain} open={all.length <= FEW}>
          <summary><b>{domain}</b> <span className="muted">· {formatCount(of.length)}</span></summary>
          <ul className="domain-names">
            {of.slice(0, MOST_ROWS).map((x) => (
              <li key={x.id}>
                <span><b>{x.title}</b> <span className="muted small">{factsOf(x)}</span></span>
                <DomainSelect label={`Domain of ${x.title}`} names={names} value={chosen[x.id] ?? domain} disabled={save.isPending} set={(to) => { touched(true); setChosen((now) => ({ ...now, [x.id]: to! })) }} />
              </li>
            ))}
          </ul>
          {of.length > MOST_ROWS && <p className="muted small">and {formatCount(of.length - MOST_ROWS)} more</p>}
        </details>
      ))}
      {save.error && <Notice tone="error">{save.error.message}</Notice>}
      <footer>
        <button type="button" disabled={save.isPending} onClick={leave}>{all.length ? 'Cancel' : 'Back'}</button>
        {all.length > 0 && <button type="submit" className="primary" disabled={working || !asked.length || save.isPending}>Save {count(asked.length, 'domain')}</button>}
      </footer>
    </form>
  )
}
