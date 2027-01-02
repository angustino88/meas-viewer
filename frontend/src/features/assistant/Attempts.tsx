import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { request } from '../../api/client'
import { Notice } from '../../shared/ui'
import { type Attempt, BECAME, whoOf } from './attempts'
import './connections.css'

type Attempts = { seen: string; back: boolean; shared: boolean; attempts: Attempt[] }
type Result = Attempt['result']

/** Results of the fix of a case, and a form to say it. `id`: without the “hub-” of other teams */
export function Attempts({ space, id, edit }: { space: string; id: string; edit: boolean }) {
  const client = useQueryClient()
  const [where, setWhere] = useState('')
  const [done, setDone] = useState('')
  const at = (more = '') => `/hub/${encodeURIComponent(id)}/attempts${more}?workspace=${encodeURIComponent(space)}`
  const { data: x, error } = useQuery({ queryKey: ['attempts', space, id], gcTime: 0, retry: false, queryFn: () => request<Attempts>(at()) })
  const refresh = () => Promise.all([['attempts'], ['hub'], ['knowledge', space, 'overview']].map((queryKey) => client.invalidateQueries({ queryKey })))
  const add = useMutation({
    mutationFn: (result: Result) => request<void>(at(), { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ seen: x?.seen, result, where, done }) }),
    onSuccess: () => { setWhere(''); setDone(''); return refresh() },
  })
  const takeBack = useMutation({ mutationFn: (one: string) => request<void>(at(`/${one}`), { method: 'DELETE' }), onSuccess: refresh })
  const busy = add.isPending || takeBack.isPending
  const problem = error ?? add.error ?? takeBack.error
  if (!x && !error) return null
  return (
    <section className="attempts" aria-label="Results of the fix">
      <h4 className="muted small">Results of the fix</h4>
      {problem && <Notice tone="error">{problem.message}</Notice>}
      {x?.back && <Notice tone="warning"><b>The problem came back after this fix.</b> The assistant does not propose it until the team of this case has reviewed it. Correct the case or record the result of the fix below.</Notice>}
      {!!x?.attempts.length && (
        <ul>{x.attempts.map((y) => (
          <li key={y.id}>
            <b className={y.result === 'worked' ? '' : 'error-text'}>{BECAME[y.result]}</b>{y.done && <> · another fix: {y.done}</>}{y.where && <> · {y.where}</>}
            <span className="muted small"> · {whoOf(y)}</span>
            {edit && y.mine && <> <button type="button" className="link small" disabled={busy} onClick={() => takeBack.mutate(y.id)}>Withdraw</button></>}
          </li>
        ))}</ul>
      )}
      {x && !x.attempts.length && <p className="muted small">{edit ? 'No results yet. If you have tried the fix, record the result here.' : 'No results yet.'}</p>}
      {x && edit && (
        <div className="attempts-form">
          <input aria-label="Vehicle, version and conditions" placeholder="Vehicle, version and conditions" maxLength={300} value={where} onChange={(e) => setWhere(e.target.value)} />
          <input aria-label="Your solution, if different" placeholder="Your solution, if different" maxLength={300} value={done} onChange={(e) => setDone(e.target.value)} />
          <span>{(Object.keys(BECAME) as Result[]).map((k) => <button key={k} type="button" disabled={busy} onClick={() => add.mutate(k)}>{BECAME[k]}</button>)}</span>
          {x.shared && <p className="muted small">Visible to other teams without your name.</p>}
        </div>
      )}
    </section>
  )
}
