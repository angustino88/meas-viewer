import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { request } from '../../api/client'
import { formatCount } from '../../shared/format'
import { Icon, Notice, Spinner } from '../../shared/ui'
import { AiWaiting } from '../analysis/AiWaiting'
import { Experience } from './Experience'
import type { Experience as OfCases, Point } from './experience'
import { levelOf, triedOf } from './sharing'

type Case = { id: string; title: string; local: boolean; cause: string; fix: string; level: number | null; recordings: number; solved: number; unsolved: number; own?: string | null; back?: boolean }
type Alike = Pick<Case, 'id' | 'title' | 'local' | 'cause'>
type Issue = { id: string; cases: Case[]; total: number; teams: number; recordings: number; confirmed: boolean; contradictions: number; alike: Alike[]; enough?: boolean; experiences?: OfCases[] }
type Said = { entries: string[]; same: boolean; one?: string }

const count = (n: number, one: string, many = `${one}s`) => `${formatCount(n)} ${n === 1 ? one : many}`

/** Cases that are about the same problem, over all teams. `open`: shows one of them */
export function RecurringProblems({ space, open }: { space: string; open: (id: string) => void }) {
  const client = useQueryClient()
  const path = `/hub/issues?workspace=${encodeURIComponent(space)}`
  const { data, error } = useQuery({ queryKey: ['hub', space, 'issues'], gcTime: 0, retry: false, queryFn: () => request<{ judge: boolean; ai?: boolean; issues: Issue[] }>(path) })
  const say = useMutation({
    mutationFn: (body: Said) => request<void>(path, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
    onSuccess: () => client.invalidateQueries({ queryKey: ['hub'] }),
  })
  // The AI can take a minute. The rest of the page still works meanwhile.
  const about = useMutation({
    mutationFn: ({ method, id = '', body }: { method: string; id?: string; of?: string; body?: object }) => request<void>(`/hub/experiences${id && `/${id}`}?workspace=${encodeURIComponent(space)}`, { method, ...(body && { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }) }),
    onSuccess: () => client.invalidateQueries({ queryKey: ['hub'] }),
  })
  if (error) return <Notice tone="error">{error.message}</Notice>
  if (!data) return <Spinner label="Loading" />
  return <>
    <p className="muted small">Meadas compares the causes of all cases that you can see, and puts those together that seem to be the same problem. It changes no case.{!data.judge && ' Experts and administrators can confirm it.'}</p>
    {(say.error ?? about.error) && <Notice tone="error">{(say.error ?? about.error)!.message}</Notice>}
    {!data.issues.length && <p className="empty">No two cases are about the same problem. New ones are compared within a few minutes.</p>}
    {data.issues.map((x) => {
      const ids = x.cases.map((y) => y.id)
      return <section key={x.id} className="hub-issue" aria-label={x.cases[0]!.cause}>
        <h4>{x.cases[0]!.cause}</h4>
        <p className="muted small">{[count(x.total, 'case'), count(x.teams, 'team'), x.recordings > 0 && `confirmed in ${count(x.recordings, 'recording')}`, x.confirmed ? 'A person has confirmed that it is the same problem' : 'Only proposed'].filter(Boolean).join(' · ')}</p>
        {x.contradictions > 0 && <Notice tone="warning">{x.contradictions === 1 ? 'Two of these cases do not fit together' : `${x.contradictions} pairs of these cases do not fit together`}. See <b>Contradictions</b>.</Notice>}
        <ul>
          {x.cases.map((y) => <li key={y.id}>
            <button type="button" className="link" onClick={() => open(y.id)}>{y.title}</button>
            <span className="muted small"> {[y.local ? 'this workspace' : 'another team', levelOf(y.level, y.recordings), triedOf(y)].filter(Boolean).join(' · ')}</span>
            {data.judge && x.cases.length > 1 && <button type="button" className="link small" disabled={say.isPending} aria-label={`${y.title} is another problem`} onClick={() => { if (confirm(`Remove “${y.title}” from this group because it describes a different problem?`)) say.mutate({ entries: ids, same: false, one: y.id }) }}>Another problem</button>}
            {y.fix && <div className="small">Fix: {y.fix}</div>}
          </li>)}
        </ul>
        {x.total > x.cases.length && <p className="muted small">The first {x.cases.length} of {formatCount(x.total)}.</p>}
        {x.alike.length > 0 && <>
          <p className="small"><b>Same symptoms, but another cause:</b></p>
          <ul>{x.alike.map((y) => <li key={y.id}><button type="button" className="link" onClick={() => open(y.id)}>{y.title}</button> <span className="small">{y.cause}</span></li>)}</ul>
        </>}
        {x.experiences?.map((y) => <Experience key={y.id} of={y} titles={new Map(x.cases.map((z) => [z.id, z.title]))} busy={about.isPending}
          confirm={data.judge ? (title: string, points: Point[]) => about.mutate({ method: 'PUT', id: y.id, body: { title, points } }) : null}
          remove={data.judge ? () => { if (confirm(`Delete the experience “${y.title}” for everyone? The cases are kept.`)) about.mutate({ method: 'DELETE', id: y.id }) } : null} />)}
        {data.ai && x.enough && (about.isPending && about.variables.of === x.id ? <AiWaiting>The AI reads the cases</AiWaiting>
          : <button type="button" disabled={about.isPending} title="The AI writes down what these cases have in common. You check it before others see it" onClick={() => about.mutate({ method: 'POST', of: x.id, body: { entries: ids } })}><Icon name="spark" /> {x.experiences?.length ? 'Propose the experience again' : 'Propose an experience'}</button>)}
        {data.judge && !x.confirmed && <button type="button" disabled={say.isPending} onClick={() => say.mutate({ entries: ids, same: true })}>All of these are the same problem</button>}
      </section>
    })}
  </>
}
