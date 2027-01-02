import { type FormEvent, useState } from 'react'
import { IconButton } from '../../shared/ui'
import { dateOf } from './review'
import type { Review } from './useReview'

/** What people say about one difference. It is always below the details, so that nobody misses it. */
export function Comments({ of, review, editable, drafts }: { of: string; review: Review; editable: boolean; drafts: Map<string, string> }) {
  const [text, setText] = useState(drafts.get(of) ?? '')
  const [problem, setProblem] = useState('')
  const [busy, setBusy] = useState(false)
  const comments = review.commentsOf(of)
  if (!comments.length && !editable) return null
  // Somebody may look at another message before the comment is finished.
  const write = (to: string) => { setText(to); drafts.set(of, to) }
  const send = async (e: FormEvent) => {
    e.preventDefault()
    if (!text.trim() || busy) return
    setBusy(true); setProblem('')
    try { await review.comment(of, text.trim()); write('') } catch (error) { setProblem((error as Error).message) } finally { setBusy(false) }
  }
  return (
    <section className="review-comments" aria-label="Comments">
      {comments.length > 0 && (
        <ol>
          {comments.map((x) => (
            <li key={x.id}>
              <div><b>{x.by}</b> <span className="muted small">{dateOf(x.at)}</span><p>{x.text}</p></div>
              {x.can_delete && <IconButton icon="trash" label="Delete this comment" onClick={() => { if (confirm('Delete this comment?')) review.remove(x.id) }} />}
            </li>
          ))}
        </ol>
      )}
      {editable && (
        <form onSubmit={send}>
          <input type="text" maxLength={2000} placeholder="Write a comment" aria-label="Comment" title="Visible with your name to everyone with access to this workspace" value={text} onChange={(e) => write(e.target.value)} />
          <button type="submit" disabled={!text.trim() || busy || !review.ready}>Comment</button>
        </form>
      )}
      {problem && <p className="error-text" role="alert">{problem}</p>}
    </section>
  )
}
