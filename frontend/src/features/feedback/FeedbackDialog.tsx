import { type FormEvent, useState } from 'react'
import { api } from '../../api/client'
import type { Feedback } from '../../api/types'
import { Dialog, Icon, Notice } from '../../shared/ui'
import { addressOf, entries, KINDS, nameOf, whereFrom } from './feedback'
import { PictureField } from './Pictures'
import { useAct, useNews } from './queries'
import { closeFeedback, forgetDraft, useFeedback, write } from './state'

/** The form for a bug, a wish or a question. It is there once, over all pages. */
export function FeedbackDialog() {
  const open = useFeedback((s) => s.open)
  return <Dialog title="Feedback" actions={<Lists />} className="feedback-dialog" open={open} onClose={closeFeedback}><Form /></Dialog>
}

function Lists() {
  const news = useNews().data
  return (
    <nav aria-label="Requests">
      <a href={addressOf(false)} onClick={closeFeedback}>Your requests</a>{!!news?.answers && <span className="news-count" title={`${news.answers} updated`}>{news.answers}<span className="sr-only"> updated</span></span>}
      {news && news.board !== null && <><a href={addressOf(true)} onClick={closeFeedback}>Board</a>{news.board > 0 && <span className="news-count" title={`${news.board} to look at`}>{news.board}<span className="sr-only"> to look at</span></span>}</>}
    </nav>
  )
}

function Form() {
  const draft = useFeedback((s) => s.draft)
  const [where] = useState(() => whereFrom(location.hash, __BUILT__, navigator.userAgent))
  const [also, setAlso] = useState(true)
  const [sent, setSent] = useState<Feedback | null>(null)
  const act = useAct()
  const send = (e: FormEvent) => {
    e.preventDefault()
    if (!draft.title.trim() || !draft.text.trim() || act.isPending) return
    const { pictures, ...text } = draft
    act.mutate(async () => {
      setSent(await api.sendFeedback({ ...text, ...(also ? where : { page: '', about: '' }) }, pictures))
      forgetDraft()
    })
  }
  if (sent) return (
    <div className="feedback-form">
      <p className="feedback-sent" role="status"><span className="good"><Icon name="check" /></span> <span><b>{nameOf(sent)} “{sent.title}” was sent.</b> You find it and the answer under <b>Your requests</b>. A number on the button <b>Feedback</b> says when there is something new.</span></p>
      <footer>
        <a href={addressOf(false, sent.number)} onClick={closeFeedback}>Show it</a>
        <button type="button" className="primary" onClick={closeFeedback}>Close</button>
      </footer>
    </div>
  )
  return (
    <form className="feedback-form" onSubmit={send}>
      <fieldset className="feedback-kinds">
        <legend className="sr-only">What is it about?</legend>
        {entries(KINDS).map(([kind, { label, icon, about }]) => (
          <label key={kind} title={about}><input type="radio" name="kind" checked={draft.kind === kind} onChange={() => write({ kind })} /><Icon name={icon} /> {label}</label>
        ))}
      </fieldset>
      <label>Title<input type="text" required maxLength={120} placeholder="In a few words" value={draft.title} onChange={(e) => write({ title: e.target.value })} /></label>
      <label>{KINDS[draft.kind].ask}<textarea required rows={5} maxLength={10_000} value={draft.text} onChange={(e) => write({ text: e.target.value })} /></label>
      <PictureField pictures={draft.pictures} change={(pictures) => write({ pictures })} />
      {act.error && <Notice tone="error">{act.error.message}</Notice>}
      <footer>
        <label className="check" title={`${where.page ? `Page: ${where.page}` : 'Page: all files'}\n${where.about}`}><input type="checkbox" checked={also} onChange={(e) => setAlso(e.target.checked)} /> Also send the page, version and browser</label>
        <button type="submit" className="primary" disabled={!draft.title.trim() || !draft.text.trim() || act.isPending}>Send</button>
      </footer>
    </form>
  )
}
