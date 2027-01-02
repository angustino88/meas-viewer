import { type FormEvent, useEffect, useState } from 'react'
import { api } from '../../api/client'
import type { Feedback, FeedbackChange, FeedbackKind, FeedbackState } from '../../api/types'
import { Dialog, Icon, Notice, Spinner } from '../../shared/ui'
import { entries, KINDS, nameOf, PRIORITIES, STATES } from './feedback'
import { PictureField, Pictures } from './Pictures'
import { useAct, useBoard, useChange, useRequest } from './queries'

const time = (text: string) => new Date(text).toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short' })

export const StateTag = ({ state }: { state: FeedbackState }) => (
  <span className={`feedback-state ${state}`}>{state === 'done' && <Icon name="check" size={14} />}{STATES[state]}</span>
)

export const KindTag = ({ kind }: { kind: FeedbackKind }) => (
  <span className={`feedback-kind ${kind}`}><Icon name={KINDS[kind].icon} size={14} />{KINDS[kind].label}</span>
)

/** One request with everything that was said about it. */
export function RequestDialog({ number, admin, onClose }: { number: number | null; admin: boolean; onClose: () => void }) {
  return <Dialog title={number === null ? 'Request' : `Request ${nameOf({ number })}`} className="request-dialog" open={number !== null} onClose={onClose}>{number !== null && <Loaded key={number} number={number} admin={admin} done={onClose} />}</Dialog>
}

function Loaded({ number, admin, done }: { number: number; admin: boolean; done: () => void }) {
  const { data, error } = useRequest(number)
  if (data) return <Content x={data} admin={admin} done={done} />
  return error ? <Notice tone="error">{error.message}</Notice> : <Spinner label="Loading" />
}

function Content({ x, admin, done }: { x: Feedback; admin: boolean; done: () => void }) {
  const [text, setText] = useState('')
  const [pictures, setPictures] = useState<File[]>([])
  const act = useAct()
  const change = useChange()
  const seen = useAct()
  const { mutate: see } = seen
  useEffect(() => { if (x.unseen) see(() => api.seenFeedback(x.id)) }, [x.id, x.unseen, see])
  const empty = !text.trim() && !pictures.length
  const answer = (e: FormEvent) => {
    e.preventDefault()
    if (!empty && !act.isPending) act.mutate(() => api.answerFeedback(x.id, text, pictures), { onSuccess: () => { setText(''); setPictures([]) } })
  }
  const error = act.error ?? change.error
  return (
    <div className="request">
      <h3>{x.title}</h3>
      <p className="muted request-facts">{!admin && <KindTag kind={x.kind} />}<span>{x.mine ? 'You' : x.by}, {time(x.created_at)}</span>{!admin && <StateTag state={x.state} />}</p>
      {admin && <Work x={x} set={(what) => change.mutate({ id: x.id, change: what })} busy={change.isPending} />}
      <p className="request-text">{x.text}</p>
      <Pictures of={x.id} ids={x.pictures} />
      {(x.page || x.about) && <p className="muted small">{x.page && <><a href={x.page} target="_blank" rel="noreferrer">The page where it was written</a>. </>}{x.about}</p>}
      {x.said.length > 0 && (
        <ol aria-label="Comments">
          {x.said.map((c) => <li key={c.id}><b>{c.by}</b> <span className="muted small">{time(c.at)}</span>{c.text && <p>{c.text}</p>}<Pictures of={x.id} ids={c.pictures} /></li>)}
        </ol>
      )}
      <form onSubmit={answer}>
        <textarea rows={3} maxLength={10_000} aria-label="Comment" placeholder={x.mine ? 'Write a comment' : `Write an answer to ${x.by}`} value={text} onChange={(e) => setText(e.target.value)} />
        <PictureField pictures={pictures} change={setPictures} />
        {error && <Notice tone="error">{error.message}</Notice>}
        <footer>
          {x.can_delete ? <button type="button" className="danger" disabled={act.isPending} onClick={() => { if (confirm(`Delete ${nameOf(x)} “${x.title}” with all comments and pictures? This cannot be undone.`)) act.mutate(() => api.removeFeedback(x.id).then(done)) }}>Delete</button> : <span />}
          <button type="submit" className="primary" disabled={empty || act.isPending}>Send</button>
        </footer>
      </form>
    </div>
  )
}

/** What only administrators can change. The person sees the state, but not the priority or who works on it. */
function Work({ x, set, busy }: { x: Feedback; set: (change: FeedbackChange) => void; busy: boolean }) {
  const administrators = useBoard(true).data?.administrators ?? []
  const gone = x.assigned_to_id && !administrators.some((a) => a.id === x.assigned_to_id) // no administrator any more
  const choice = <K extends string>(label: string, value: K, options: [K, string][], change: (value: K) => void) => (
    <label>{label}<select value={value} disabled={busy} onChange={(e) => change(e.target.value as K)}>{options.map(([key, name]) => <option key={key} value={key}>{name}</option>)}</select></label>
  )
  return (
    <div className="request-work">
      {choice('State', x.state, entries(STATES), (state) => set({ state }))}
      {choice('Priority', x.priority ?? 'normal', entries(PRIORITIES), (priority) => set({ priority }))}
      {choice('Assigned to', x.assigned_to_id ?? '', [['', 'Not assigned'], ...(gone ? [[x.assigned_to_id!, 'A former administrator'] as [string, string]] : []), ...administrators.map((a): [string, string] => [a.id, a.name])], (id) => set({ assigned_to_id: id || null }))}
      {choice('Kind', x.kind, entries(KINDS).map(([kind, k]) => [kind, k.label]), (kind) => set({ kind }))}
    </div>
  )
}
