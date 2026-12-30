import { type QueryClient, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { api } from '../../api/client'
import type { KnowledgeEntry, StatusChoices, StatusMeaning } from '../../api/types'
import { formatCount } from '../../shared/format'
import { Notice, Spinner } from '../../shared/ui'
import { leftOut, statusProblem } from './requirements'

/** Which column of a file with requirements is their status, and what its values mean. Each project has other ones. */

const MEANINGS: Record<StatusMeaning, string> = { used: 'Use it', draft: 'Draft: approved ones come first', rejected: 'Leave it out' }

/** Also what is not open, else the old state is there for a moment */
const refresh = (client: QueryClient) => Promise.all(['knowledge', 'knowledge-entry'].map((x) => client.invalidateQueries({ queryKey: [x], refetchType: 'all' })))

/** In the entry: what the assistant does with the requirements, and why. `change`: for people who can edit */
export function StatusNote({ of, change }: { of: KnowledgeEntry; change: (() => void) | null }) {
  const status = of.details.status, problem = statusProblem(of)
  const from = status?.column ? `The status is in the column “${status.column}”.` : status && !problem ? 'This file has no status, so all its requirements count as agreed.' : ''
  const link = (name: string) => change && !!status?.columns.length && <button type="button" className="link" onClick={change}>{name}</button>
  const client = useQueryClient()
  const none = useMutation({ mutationFn: () => api.chooseStatus(of.id, { column: null, values: {} }), onSuccess: () => refresh(client) })
  return (
    <>
      {(from || leftOut(of.details)) && <p className="muted small">{[from, leftOut(of.details)].filter(Boolean).join(' ')} {!problem && link(status?.column ? 'Change' : 'Choose a column')}</p>}
      {problem && <Notice tone="warning">{problem} {link(status!.column ? 'Say what they mean' : 'Choose the column')}{change && !status!.column && <> · <button type="button" className="link" title="Only requirements that count are in this file" disabled={none.isPending} onClick={() => none.mutate()}>It has no status</button></>}{none.error && <> {none.error.message}</>}</Notice>}
    </>
  )
}

export function RequirementStatus({ id, touched, leave, done }: { id: string; touched: (on: boolean) => void; leave: () => void; done: (others: number) => void }) {
  const { data, error } = useQuery({ queryKey: ['knowledge-status', id], queryFn: () => api.requirementStatus(id), staleTime: 0, gcTime: 0 })
  if (error) return <Notice tone="error">{error.message}</Notice>
  return data ? <Form id={id} of={data} touched={touched} leave={leave} done={done} /> : <Spinner label="Loading" />
}

function Form({ id, of, touched, leave, done }: { id: string; of: StatusChoices; touched: (on: boolean) => void; leave: () => void; done: (others: number) => void }) {
  const client = useQueryClient()
  const [name, setName] = useState(of.proposed)
  const [said, setSaid] = useState<Record<string, Record<string, StatusMeaning>>>({}) // by the column
  const column = of.columns.find((x) => x.name === name)
  const mine = (name && said[name]) || {}
  const save = useMutation({
    mutationFn: () => api.chooseStatus(id, { column: name, values: Object.fromEntries((column?.values ?? []).map((x) => [x.value, mine[x.value] ?? x.meaning])) }),
    onSuccess: async ({ others }) => {
      touched(false)
      await refresh(client)
      done(others)
    },
  })
  const submit = (e: FormEvent) => { e.preventDefault(); save.mutate() }
  return (
    <form className="knowledge-form requirement-status" onSubmit={submit}>
      <h3>Status of the requirements</h3>
      <p className="muted small">The assistant should not use requirements that do not count any more. Say once how your project marks them. Meadas remembers it for this workspace, and uses it for all files with these columns.</p>
      <label>Column with the status
        <select value={name ?? ''} onChange={(e) => { setName(e.target.value || null); touched(true) }}>
          <option value="">None: use all requirements</option>
          {of.columns.map((x) => <option key={x.name} value={x.name}>{x.name}</option>)}
        </select>
      </label>
      {column && (
        <table>
          <thead><tr><th>Status</th><th className="right">Requirements</th><th>What the assistant does</th></tr></thead>
          <tbody>
            {column.values.map((x) => (
              <tr key={x.value}>
                <td>{x.value} {!x.known && !mine[x.value] && <span className="tag" title="Nobody has said yet what this means">Not known</span>}</td>
                <td className="right">{formatCount(x.count)}</td>
                <td>
                  <select aria-label={`What the assistant does with ${x.value}`} value={mine[x.value] ?? x.meaning} onChange={(e) => { setSaid({ ...said, [column.name]: { ...mine, [x.value]: e.target.value as StatusMeaning } }); touched(true) }}>
                    {(Object.keys(MEANINGS) as StatusMeaning[]).map((m) => <option key={m} value={m}>{MEANINGS[m]}</option>)}
                  </select>
                </td>
              </tr>
            ))}
            {column.empty > 0 && <tr><td className="muted">No status</td><td className="right">{formatCount(column.empty)}</td><td className="muted">Use it</td></tr>}
          </tbody>
        </table>
      )}
      <footer>
        <p className="small">{save.error && <span className="error-text" role="alert">{save.error.message}</span>}</p>
        <button type="button" onClick={leave}>Cancel</button>
        <button type="submit" className="primary" disabled={save.isPending}>Save</button>
      </footer>
    </form>
  )
}
