import { useMutation, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { api } from '../../api/client'
import type { MembershipRow } from '../../api/types'
import { Notice } from '../../shared/ui'
import { Avatar } from '../account/UserMenu'
import { useRequests } from '../membership/state'

const date = (text: string) => new Date(text).toLocaleDateString('en-GB', { dateStyle: 'medium' })

/** Visitors who want to be members. Without one there is nothing to see. */
export function MembershipRequests() {
  const client = useQueryClient()
  const { data } = useRequests()
  const answer = useMutation({
    mutationFn: ({ id, approve, text = '' }: { id: string; approve: boolean; text?: string }) => api.answerMembership(id, approve, text),
    onSettled: () => Promise.all(['membership-requests', 'report', 'role-changes', 'notifications'].map((key) => client.invalidateQueries({ queryKey: [key] }))),
  })
  if (!data?.length && !answer.error) return null
  return (
    <section className="card asking">
      <h3>Asking for the membership</h3>
      {answer.error && <Notice tone="error">{answer.error.message}</Notice>}
      <ul>{data?.map((x) => <Row key={x.id} x={x} busy={answer.isPending} answer={(approve, text) => answer.mutate({ id: x.id, approve, text })} />)}</ul>
    </section>
  )
}

function Row({ x, busy, answer }: { x: MembershipRow; busy: boolean; answer: (approve: boolean, text?: string) => void }) {
  const [declining, setDeclining] = useState(false)
  const [text, setText] = useState('')
  const decline = (e: FormEvent) => { e.preventDefault(); answer(false, text) }
  return (
    <li>
      <div>
        <Avatar name={x.name} /><b>{x.name}</b><span className="muted small">{x.username}, {date(x.created_at)}</span>
        <span className="spacer" />
        {!declining && <><button type="button" className="primary" aria-label={`Make ${x.name} a member`} disabled={busy} onClick={() => answer(true)}>Make a member</button><button type="button" aria-label={`Decline the request of ${x.name}`} disabled={busy} onClick={() => setDeclining(true)}>Decline</button></>}
      </div>
      <blockquote>{x.reason}</blockquote>
      {x.before && <span className="muted small">{x.before.state === 'declined' ? 'Declined' : 'Was made a member'} before, by {x.before.by} on {date(x.before.at)}{x.before.answer && `: ${x.before.answer}`}</span>}
      {declining && (
        <form onSubmit={decline}>
          <input autoFocus aria-label={`Why, for ${x.name}`} placeholder="Why? The person sees this" maxLength={1000} value={text} onChange={(e) => setText(e.target.value)} />
          <button type="submit" className="danger" disabled={busy}>Decline</button>
          <button type="button" onClick={() => setDeclining(false)}>Cancel</button>
        </form>
      )}
    </li>
  )
}
