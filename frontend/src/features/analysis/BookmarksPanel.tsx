import { useMutation } from '@tanstack/react-query'
import { api } from '../../api/client'
import type { Bookmark } from '../../api/types'
import { formatLength, formatSeconds } from '../../shared/format'
import { IconButton, Notice, Spinner } from '../../shared/ui'
import { hint, run, useLayout } from '../workspace/shortcuts'
import { useWorkspace } from '../workspace/store'
import { reloadBookmarks, showBookmark, useBookmarks } from './bookmarks'

/** All bookmarks of the recording. */
export function BookmarksPanel({ measurementId, mine }: { measurementId: string; mine: boolean }) {
  const { data, error } = useBookmarks(measurementId)
  const p1 = useWorkspace((s) => s.probes?.p1)
  const ready = useWorkspace((s) => !!s.probes)
  const remove = useMutation({ mutationFn: (b: Bookmark) => api.removeBookmark(measurementId, b.id), onSettled: () => reloadBookmarks(measurementId) })
  const problem = error ?? remove.error
  return (
    <div className="bookmarks">
      <div className="results-head">
        {data && <b>{data.length} bookmark{data.length === 1 ? '' : 's'}</b>}
        <span className="spacer" />
        {mine && <button type="button" title={hint('bookmark')} disabled={!ready} onClick={() => run('bookmark')}>New bookmark</button>}
      </div>
      {problem && <Notice tone="error">{problem.message}</Notice>}
      {!data && !error && <Spinner label="Loading bookmarks" />}
      {data?.length === 0 && <p className="empty">{mine ? 'Write down what happens at P1, or between P1 and P2. Everyone you share the recording with sees it.' : 'The owner has not added any bookmarks.'}</p>}
      {!!data?.length && (
        <div className="table-scroll">
          <table className="data-table">
            <thead><tr><th className="right">Start (s)</th><th className="right">Length</th><th>Comment</th><th aria-label="Actions" /></tr></thead>
            <tbody>
              {data.map((b) => (
                <tr key={b.id} className={b.start_ns === p1 ? 'active' : ''}>
                  <td className="right"><button type="button" className="link" title="Go there" onClick={() => showBookmark(b)}>{formatSeconds(b.start_ns, 6)}</button></td>
                  <td className="right">{b.end_ns > b.start_ns ? formatLength(b.end_ns - b.start_ns) : '–'}</td>
                  <td className="comment" onClick={() => showBookmark(b)}>{b.text}</td>
                  <td className="actions">
                    {mine && (
                      <>
                        <IconButton icon="edit" label="Change this bookmark" disabled={!ready} onClick={() => useLayout.setState({ marking: { bookmark: b } })} />
                        <IconButton icon="trash" label="Delete this bookmark" disabled={remove.isPending} onClick={() => { if (confirm(`Delete the bookmark “${b.text.slice(0, 80)}”?`)) remove.mutate(b) }} />
                      </>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
