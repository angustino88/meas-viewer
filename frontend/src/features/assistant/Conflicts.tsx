import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { api } from '../../api/client'
import type { KnowledgeConflict } from '../../api/types'
import { Notice, Spinner } from '../../shared/ui'
import { count, date, type KnowledgeView } from './KnowledgeDialog'
import './connections.css'

type Go = (view: KnowledgeView) => void

const KIND: Record<KnowledgeConflict['kind'], { name: string; why: string }> = {
  contradiction: { name: 'Contradiction', why: 'Both cannot be true for the same vehicle' },
  unclear: { name: 'Condition missing', why: 'Both can only be correct under different conditions, which the texts do not specify' },
  possible: { name: 'Possible', why: 'Found by comparing limits and words, without an AI' },
}

export const useConflicts = (space: string) => useQuery({ queryKey: ['knowledge', space, 'conflicts'], queryFn: () => api.conflicts(space), staleTime: 0 })

/** Entries that do not fit together. A person decides, and nothing is changed by itself. */
export function Conflicts({ space, edit, go }: { space: string; edit: boolean; go: Go }) {
  const client = useQueryClient()
  const { data, error } = useConflicts(space)
  const { data: state } = useQuery({ queryKey: ['knowledge', space, 'graph', '', null], queryFn: () => api.graph(space, '', null), staleTime: 0, refetchInterval: (q) => (q.state.data?.comparing ? 5000 : false) })
  const again = useMutation({ mutationFn: () => api.compareAll(space), onSuccess: () => client.invalidateQueries({ queryKey: ['knowledge', space] }) })
  const open = data?.filter((x) => x.note === null) ?? [], decided = data?.filter((x) => x.note !== null) ?? []
  const comparing = state?.comparing ?? 0
  return (
    <div className="conflicts">
      <h3>Contradictions</h3>
      <p className="muted small">Each new or changed case, rule and term is compared with the others. Correct one of the two, mark it as outdated, or explain why both are correct. Until then, the assistant treats the contradiction as unresolved.</p>
      {(error ?? again.error) && <Notice tone="error">{(error ?? again.error)!.message}</Notice>}
      {!data && !error && <Spinner label="Loading" />}
      {data && !open.length && <p className="empty">No entries contradict each other.</p>}
      {open.map((x) => <Conflict key={x.id} space={space} of={x} edit={edit} go={go} />)}
      {decided.length > 0 && <details><summary>Both are correct · {decided.length}</summary>{decided.map((x) => <Conflict key={x.id} space={space} of={x} edit={edit} go={go} />)}</details>}
      {comparing > 0 ? <p className="muted small" role="status">{count(comparing, 'entry is', 'entries are')} still to be compared.</p>
        : edit && <p><button type="button" className="link small" title="All cases, rules and terms. With an AI, its tokens count for you" disabled={again.isPending} onClick={() => { if (confirm('Compare all cases, rules and terms again? With an AI, it reads each of them, and the tokens count for you.')) again.mutate() }}>Compare all again</button></p>}
    </div>
  )
}

function Conflict({ space, of, edit, go }: { space: string; of: KnowledgeConflict; edit: boolean; go: Go }) {
  const client = useQueryClient()
  const [note, setNote] = useState<string | null>(null) // null: it is not written now
  const refresh = () => client.invalidateQueries({ queryKey: ['knowledge', space] })
  const decide = useMutation({ mutationFn: (text: string | null) => api.decideConflict(space, of.id, text), onSuccess: () => { setNote(null); return refresh() } })
  const outdate = useMutation({ mutationFn: (id: string) => api.markKnowledge(space, { ids: [id], outdated: true }), onSuccess: refresh })
  const busy = decide.isPending || outdate.isPending, failed = decide.error ?? outdate.error
  return (
    <article className="conflict">
      <p><span className={`tag ${of.kind}`} title={KIND[of.kind].why}>{KIND[of.kind].name}</span> {of.why}</p>
      <div className="conflict-sides">
        {of.sides.map((x) => (
          <div key={x.id}>
            <button type="button" className="link" onClick={() => go({ show: 'entry', id: x.local ? x.id : `hub-${x.id}` })}>{x.title}</button>
            <span className="muted small"> {x.kind}{!x.local && ' of another team'}</span>
            <blockquote>{x.says}</blockquote>
            {edit && of.note === null && x.local && <button type="button" className="link small" title="It remains searchable, but the assistant no longer uses it" disabled={busy} onClick={() => { if (confirm(`Mark “${x.title}” as outdated? The assistant will no longer use it.`)) outdate.mutate(x.id) }}>This one is outdated</button>}
          </div>
        ))}
      </div>
      {failed && <Notice tone="error">{failed.message}</Notice>}
      {of.note !== null && <p className="small">Both are correct: {of.note} <span className="muted">{[of.by, of.decided_at && date(of.decided_at)].filter(Boolean).join(' · ')}</span>{edit && <> <button type="button" className="link" disabled={busy} onClick={() => decide.mutate(null)}>Decide again</button></>}</p>}
      {edit && of.note === null && (note === null ? <button type="button" disabled={busy} onClick={() => setNote('')}>Both are correct…</button> : (
        <form onSubmit={(e: FormEvent) => { e.preventDefault(); if (note.trim()) decide.mutate(note) }}>
          <input autoFocus aria-label="Why both are correct" placeholder="Why? For example: 11 V is for the 48 V system" maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} />
          <button type="submit" className="primary" disabled={busy || !note.trim()}>Save</button>
          <button type="button" disabled={busy} onClick={() => setNote(null)}>Cancel</button>
        </form>
      ))}
    </article>
  )
}

/** In an entry: what it does not fit to */
export function ConflictNotes({ space, entry, go }: { space: string; entry: string; go: Go }) {
  const { data } = useQuery({ queryKey: ['knowledge', space, 'conflicts', entry], queryFn: () => api.conflicts(space, entry), staleTime: 0 })
  const open = data?.filter((x) => x.note === null) ?? []
  if (!open.length) return null
  const others = open.map((x) => x.sides.find((y) => y.id !== entry)!.title)
  return <Notice tone="warning">It may not fit to {others.map((x) => `“${x}”`).join(', ')}. <button type="button" className="link" onClick={() => go({ show: 'conflicts' })}>Compare them</button></Notice>
}
