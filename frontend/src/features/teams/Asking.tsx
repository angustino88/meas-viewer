import { useMutation } from '@tanstack/react-query'
import { type FormEvent, type ReactNode, useState } from 'react'
import type { TeamWaiting } from '../../api/types'
import { Notice } from '../../shared/ui'
import { Avatar } from '../account/UserMenu'
import { useRefreshTeams } from './state'
import { date } from './teams'

interface Props { title: string; about?: ReactNode; rows: TeamWaiting[]; yes: string; answer: (id: string, approve: boolean, text: string) => Promise<void> }

/** People who wait for an answer. Without one there is nothing to see, except `about`. */
export function Asking({ title, about, rows, yes, answer }: Props) {
  const act = useMutation({ mutationFn: ({ id, approve, text }: { id: string; approve: boolean; text: string }) => answer(id, approve, text), onSettled: useRefreshTeams() })
  if (!rows.length && !act.error && !about) return null
  return (
    <section className="card asking" aria-label={title}>
      <div className="files-head"><h3>{title}</h3><span className="spacer" />{about}</div>
      {act.error && <Notice tone="error">{act.error.message}</Notice>}
      {rows.length ? <ul>{rows.map((x) => <Row key={x.id} x={x} yes={yes} busy={act.isPending} answer={(approve, text = '') => act.mutate({ id: x.id, approve, text })} />)}</ul> : <p className="muted">No pending requests.</p>}
    </section>
  )
}

function Row({ x, yes, busy, answer }: { x: TeamWaiting; yes: string; busy: boolean; answer: (approve: boolean, text?: string) => void }) {
  const [declining, setDeclining] = useState(false)
  const [text, setText] = useState('')
  const decline = (e: FormEvent) => { e.preventDefault(); answer(false, text) }
  return (
    <li>
      <div>
        <Avatar name={x.name} /><b>{x.name}</b><span className="muted small">{x.username}, {date(x.created_at)}</span>
        <span className="spacer" />
        {!declining && <><button type="button" className="primary" aria-label={`${yes}: ${x.name}`} disabled={busy} onClick={() => answer(true)}>{yes}</button><button type="button" aria-label={`Decline the request of ${x.name}`} disabled={busy} onClick={() => setDeclining(true)}>Decline</button></>}
      </div>
      {x.team && <span>New team: <b>{x.team.name}</b>, cost center <b>{x.team.cost_center}</b></span>}
      {(x.reason || x.team?.about) && <blockquote>{x.reason || x.team?.about}</blockquote>}
      {x.from_team && <span className="muted small">Current team: {x.from_team}. Approval ends this membership.</span>}
      {declining && (
        <form onSubmit={decline}>
          <input autoFocus aria-label={`Reason, for ${x.name}`} placeholder="Reason (visible to the requester)" maxLength={1000} value={text} onChange={(e) => setText(e.target.value)} />
          <button type="submit" className="danger" disabled={busy}>Decline</button>
          <button type="button" onClick={() => setDeclining(false)}>Cancel</button>
        </form>
      )}
    </li>
  )
}
