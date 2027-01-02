import { type DragEvent, useState } from 'react'
import type { BoardRow, FeedbackKind, FeedbackState } from '../../api/types'
import { Icon, Notice, Spinner } from '../../shared/ui'
import { type BoardFilter, columnsOf, entries, KINDS, nameOf, NO_FILTER, numberIn, STATES } from './feedback'
import { useBoard, useChange } from './queries'
import { KindTag, StateTag } from './RequestDialog'

const TYPE = 'application/x-meadas-request' // so that nothing else can be dropped here
const SHOWN = 15 // of what is done or declined, at first
const date = (text: string) => new Date(text).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })

/** One column for each state. Dragging a card changes the state, and so does the list in the request for those who use the keyboard. */
export function BoardView({ open }: { open: (number: number) => void }) {
  const { data, error } = useBoard(true)
  const change = useChange()
  const [filter, setFilter] = useState<BoardFilter>(NO_FILTER)
  const [over, setOver] = useState<FeedbackState | null>(null)
  const [all, setAll] = useState(false)
  if (error) return <Notice tone="error">{error.message}</Notice>
  if (!data) return <Spinner label="Loading" />
  const asked = numberIn(filter.search)
  const set = (x: Partial<BoardFilter>) => setFilter({ ...filter, ...x })
  const drop = (e: DragEvent, state: FeedbackState) => {
    e.preventDefault(); setOver(null)
    const card = data.rows.find((x) => x.id === e.dataTransfer.getData(TYPE))
    if (card && card.state !== state) change.mutate({ id: card.id, change: { state } })
  }
  return (
    <>
      <div className="files-head">
        <label className="search"><Icon name="search" /><input type="search" aria-label="Search requests" placeholder="Search requests" value={filter.search} onChange={(e) => set({ search: e.target.value })} /></label>
        <label className="inline">Kind
          <select value={filter.kind} onChange={(e) => set({ kind: e.target.value as FeedbackKind | '' })}><option value="">All</option>{entries(KINDS).map(([kind, x]) => <option key={kind} value={kind}>{x.label}</option>)}</select>
        </label>
        <label className="inline">Assigned to
          <select value={filter.who} onChange={(e) => set({ who: e.target.value })}><option value="">Everyone</option><option value="nobody">Not assigned</option>{data.administrators.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</select>
        </label>
        <span className="spacer" />
        <span className="muted small">Drag a card to change its state, or click it to answer.</span>
      </div>
      {change.error && <Notice tone="error">{change.error.message}</Notice>}
      <div className="board">
        {columnsOf(data.rows, filter).map(({ state, rows }) => {
          const closed = state === 'done' || state === 'declined'
          const shown = closed && !all ? rows.slice(0, SHOWN) : rows
          return (
            <section key={state} aria-label={STATES[state]} className={over === state ? `${state} over` : state}
              onDragOver={(e) => { if (e.dataTransfer.types.includes(TYPE)) { e.preventDefault(); setOver(state) } }}
              onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node)) setOver(null) }}
              onDrop={(e) => drop(e, state)}>
              <h3><StateTag state={state} /> <span className="muted">{rows.length}</span></h3>
              <ul>{shown.map((x) => <li key={x.id}><Card x={x} open={open} /></li>)}</ul>
              {!rows.length && <p className="empty small">No requests</p>}
              {shown.length < rows.length && <button type="button" className="link small" onClick={() => setAll(true)}>Show {rows.length - shown.length} more</button>}
            </section>
          )
        })}
      </div>
      {data.older > 0 && <p className="muted hint">{data.older} older {data.older === 1 ? 'request that is' : 'requests that are'} done or declined {data.older === 1 ? 'is' : 'are'} not shown.{asked && !data.rows.some((x) => x.number === asked) && <> <button type="button" className="link" onClick={() => open(asked)}>Open {nameOf({ number: asked })}</button></>}</p>}
    </>
  )
}

function Card({ x, open }: { x: BoardRow; open: (number: number) => void }) {
  return (
    <button type="button" className="board-card" draggable onClick={() => open(x.number)}
      onDragStart={(e) => { e.dataTransfer.setData(TYPE, x.id); e.dataTransfer.effectAllowed = 'move' }}>
      <span className="board-kind"><KindTag kind={x.kind} /> <span>{nameOf(x)}</span>{x.priority !== 'normal' && <span className={x.priority}><Icon name={x.priority === 'high' ? 'up' : 'down'} size={13} /> {x.priority === 'high' ? 'High' : 'Low'}</span>}</span>
      <b>{x.title}</b>
      {x.waiting && <span className="board-waiting">Waits for an answer</span>}
      <span className="muted small">{x.by}, {date(x.created_at)}{x.comments > 0 && <span className="board-comments" title={`${x.comments} comment${x.comments === 1 ? '' : 's'}`}><Icon name="comment" size={13} /> {x.comments}</span>}</span>
      {x.assigned_to && <span className="small">Assigned to {x.assigned_to}</span>}
    </button>
  )
}
