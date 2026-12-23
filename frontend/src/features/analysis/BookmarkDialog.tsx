import { useMutation } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { api } from '../../api/client'
import type { Bookmark } from '../../api/types'
import { formatSeconds } from '../../shared/format'
import { Dialog } from '../../shared/ui'
import { useLayout } from '../workspace/shortcuts'
import { useWorkspace } from '../workspace/store'
import { reloadBookmarks } from './bookmarks'

/** Writes a comment at P1, or on the time between P1 and P2. */
export function BookmarkDialog({ measurementId, mine }: { measurementId: string; mine: boolean }) {
  const marking = useLayout((s) => s.marking)
  const close = () => useLayout.setState({ marking: null })
  return (
    <Dialog title={marking?.bookmark ? 'Change bookmark' : 'New bookmark'} open={!!marking} onClose={close} className="bookmark-dialog">
      {mine ? <Form old={marking?.bookmark ?? null} measurementId={measurementId} done={close} /> : <p>You can only view this recording, so you cannot add bookmarks.</p>}
    </Dialog>
  )
}

type Place = 'old' | 'point' | 'range'

function Form({ old, measurementId, done }: { old: Bookmark | null; measurementId: string; done: () => void }) {
  const { probes, probeCount, duration } = useWorkspace.getState()
  const [text, setText] = useState(old?.text ?? '')
  const [place, setPlace] = useState<Place>(old ? 'old' : 'point')
  const p1 = probes?.p1 ?? 0
  const p2 = probes?.p2 ?? 0
  const { start, end } = place === 'old' ? { start: old!.start_ns, end: old!.end_ns } : place === 'point' ? { start: p1, end: p1 } : { start: Math.min(p1, p2), end: Math.max(p1, p2) }
  // Next to another recording, the graph reaches further than this one.
  const outside = place !== 'old' && (start < 0 || (duration !== null && end > duration)) ? 'This time is outside of the open recording (A).' : null
  const save = useMutation({
    mutationFn: async () => {
      await api.saveBookmark(measurementId, { start_ns: start, end_ns: end, text: text.trim() }, old?.id)
      await reloadBookmarks(measurementId)
    },
    onSuccess: done,
  })
  const blocked = !text.trim() || !!outside || save.isPending
  function submit(e?: FormEvent) {
    e?.preventDefault()
    if (!blocked) save.mutate()
  }
  const Choice = ({ value, children }: { value: Place; children: string }) => <button type="button" aria-pressed={place === value} onClick={() => setPlace(value)}>{children}</button>
  return (
    <form onSubmit={submit}>
      <textarea aria-label="Comment" rows={3} maxLength={2000} placeholder="What happens here?" value={text} onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); submit() } }} />
      <div className="form-row"><span>Time</span>
        <div>
          <div className="segmented" role="group" aria-label="Time">
            {old && Choice({ value: 'old', children: 'As it is' })}
            {Choice({ value: 'point', children: 'P1' })}
            {probeCount === 2 && Choice({ value: 'range', children: 'P1 to P2' })}
          </div>
          <p className="muted small">{formatSeconds(start, 6)} s{end > start && ` to ${formatSeconds(end, 6)} s`}</p>
        </div>
      </div>
      <footer>
        <span className="error-text" role="alert">{outside ?? save.error?.message}</span>
        <button type="submit" className="primary" disabled={blocked}>Save</button>
      </footer>
    </form>
  )
}
