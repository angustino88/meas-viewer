import { useMutation } from '@tanstack/react-query'
import { type FormEvent, type ReactNode, useState } from 'react'
import type { TeamWaiting } from '../../api/types'
import { formatMoney } from '../../shared/money'
import { Notice } from '../../shared/ui'
import { Avatar } from '../account/UserMenu'
import { useRefreshTeams } from './state'
import { date } from './teams'

interface Props { title: string; about?: ReactNode; rows: TeamWaiting[]; more?: ReactNode[]; currency?: string; yes: string; answer: (id: string, approve: boolean, text: string) => Promise<void> }

/** People who wait for an answer, and `more` rows of a <ul>. Without one there is nothing to see, except `about`. */
export function Asking({ title, about, rows, more = [], currency = '', yes, answer }: Props) {
  const act = useMutation({ mutationFn: ({ id, approve, text }: { id: string; approve: boolean; text: string }) => answer(id, approve, text), onSettled: useRefreshTeams() })
  const some = rows.length + more.length > 0
  if (!some && !act.error && !about) return null
  return (
    <section className="card asking" aria-label={title}>
      <div className="files-head"><h3>{title}</h3><span className="spacer" />{about}</div>
      {act.error && <Notice tone="error">{act.error.message}</Notice>}
      {some ? <ul>{rows.map((x) => <Row key={x.id} x={x} currency={currency} yes={yes} busy={act.isPending} answer={(approve, text = '') => act.mutate({ id: x.id, approve, text })} />)}{more}</ul> : <p className="muted">No pending requests.</p>}
    </section>
  )
}

interface Answering { name: string; about: string; yes: string; busy: boolean; answer: (approve: boolean, text?: string) => void; children: ReactNode }

/** Somebody who waits, with the buttons for the answer. Who declines can say why. */
export function AnswerRow({ name, about, yes, busy, answer, children }: Answering) {
  const [declining, setDeclining] = useState(false)
  const [text, setText] = useState('')
  const decline = (e: FormEvent) => { e.preventDefault(); answer(false, text) }
  return (
    <li>
      <div>
        <Avatar name={name} /><b>{name}</b><span className="muted small">{about}</span>
        <span className="spacer" />
        {!declining && <><button type="button" className="primary" aria-label={`${yes}: ${name}`} disabled={busy} onClick={() => answer(true)}>{yes}</button><button type="button" aria-label={`Decline the request of ${name}`} disabled={busy} onClick={() => setDeclining(true)}>Decline</button></>}
      </div>
      {children}
      {declining && (
        <form onSubmit={decline}>
          <input autoFocus aria-label={`Reason, for ${name}`} placeholder="Reason (visible to the requester)" maxLength={1000} value={text} onChange={(e) => setText(e.target.value)} />
          <button type="submit" className="danger" disabled={busy}>Decline</button>
          <button type="button" onClick={() => setDeclining(false)}>Cancel</button>
        </form>
      )}
    </li>
  )
}

function Row({ x, currency, ...rest }: { x: TeamWaiting; currency: string } & Pick<Answering, 'yes' | 'busy' | 'answer'>) {
  return (
    <AnswerRow name={x.name} about={`${x.username}, ${date(x.created_at)}`} {...rest}>
      {x.team && <span>New team: <b>{x.team.name}</b>, cost center <b>{x.team.cost_center}</b></span>}
      {x.amount !== null && <span>Additional AI budget for this month: <b>{formatMoney(x.amount, currency)}</b></span>}
      {(x.reason || x.team?.about) && <blockquote>{x.reason || x.team?.about}</blockquote>}
      {x.from_team && <span className="muted small">Current team: {x.from_team}. Approval ends this membership.</span>}
    </AnswerRow>
  )
}
