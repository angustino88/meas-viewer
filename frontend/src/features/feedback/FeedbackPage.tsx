import { useEffect } from 'react'
import { Icon, Notice, Spinner, ThemeButton } from '../../shared/ui'
import { useMe } from '../login/Login'
import { UserMenu } from '../account/UserMenu'
import { BoardView } from './BoardView'
import { FeedbackButton } from './FeedbackButton'
import { addressOf, KINDS, nameOf } from './feedback'
import { useOwn } from './queries'
import { RequestDialog, StateTag } from './RequestDialog'
import { openFeedback } from './state'

const date = (text: string) => new Date(text).toLocaleDateString('en-GB', { dateStyle: 'medium' })

/** What I have sent, and for administrators the board with the requests of everyone. */
export function FeedbackPage({ board: wanted, number }: { board: boolean; number: number | null }) {
  const admin = useMe().data?.user.role === 'admin'
  const board = wanted && admin
  const go = (address: string) => { location.hash = address }
  useEffect(() => {
    const before = document.title
    document.title = `${board ? 'Feedback board' : 'Your requests'} · Meadas`
    return () => { document.title = before }
  }, [board])
  return (
    <div className="files feedback-page">
      <header className="appbar">
        <Icon name="wave" size={20} />
        <h1>Meadas</h1>
        <span className="spacer" />
        <FeedbackButton />
        <ThemeButton />
        <UserMenu />
      </header>
      <main className={board ? 'wide' : ''}>
        <div className="files-head">
          <button type="button" onClick={() => go('#/')}><Icon name="back" /> All files</button>
          <h2>{board ? 'Feedback board' : 'Your requests'}</h2>
          {admin && <button type="button" onClick={() => go(addressOf(!board))}>{board ? 'Your requests' : <><Icon name="columns" /> Board</>}</button>}
          <span className="spacer" />
          <button type="button" className="primary" onClick={openFeedback}><Icon name="plus" /> New request</button>
        </div>
        {board ? <BoardView open={(x) => go(addressOf(true, x))} /> : <Own open={(x) => go(addressOf(false, x))} />}
      </main>
      <RequestDialog number={number} admin={admin} onClose={() => go(addressOf(board))} />
    </div>
  )
}

function Own({ open }: { open: (number: number) => void }) {
  const { data, error } = useOwn()
  if (error) return <Notice tone="error">{error.message}</Notice>
  if (!data) return <Spinner label="Loading" />
  return (
    <>
      <table className="report-table">
        <thead><tr><th>Number</th><th>Request</th><th>Kind</th><th>State</th><th className="right">Comments</th><th className="right">Sent</th><th className="right">Last change</th></tr></thead>
        <tbody>
          {data.map((x) => (
            <tr key={x.id}>
              <td className="muted">{nameOf(x)}</td>
              <td><button type="button" className="link feedback-title" onClick={() => open(x.number)}>{x.title}</button>{x.unseen && <span className="news-count" title="The state has changed, or there is an answer">Updated</span>}</td>
              <td><span className="feedback-kind"><Icon name={KINDS[x.kind].icon} /> {KINDS[x.kind].label}</span></td>
              <td><StateTag state={x.state} /></td>
              <td className="right">{x.comments || '–'}</td>
              <td className="right">{date(x.created_at)}</td>
              <td className="right">{date(x.updated_at)}</td>
            </tr>
          ))}
          {!data.length && <tr><td colSpan={7} className="empty">You have not sent anything yet. Click <b>New request</b> to report a bug, to ask for a feature, or to get help.</td></tr>}
        </tbody>
      </table>
      <p className="muted hint">Only you and the administrators can see your requests.</p>
    </>
  )
}
