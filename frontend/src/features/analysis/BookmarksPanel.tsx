import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { api } from '../../api/client'
import type { Bookmark } from '../../api/types'
import { formatCount, formatLength, formatSeconds } from '../../shared/format'
import { Empty, Icon, IconButton, Notice, Spinner } from '../../shared/ui'
import { hint, run, useLayout } from '../workspace/shortcuts'
import { useWorkspace } from '../workspace/store'
import { ColumnsButton, useColumnsMenu } from './ChosenList'
import { listTable, useListTable } from './listTable'
import { gridOf, ListHead, sheet } from './RowList'
import { reloadBookmarks, showBookmark, useBookmarks } from './bookmarks'

const BOOKMARKS = listTable('bookmarks', {
  start: { title: 'Start (s)', width: '110px', right: true, always: true },
  length: { title: 'Length', width: '84px', right: true },
  comment: { title: 'Comment', width: 'minmax(200px, 1fr)', always: true },
  change: { title: 'Change', width: '72px', about: 'Change and delete. Only for the owner of the recording' },
})

/** All bookmarks of the recording. */
export function BookmarksPanel({ measurementId, mine }: { measurementId: string; mine: boolean }) {
  const { data, error } = useBookmarks(measurementId)
  const p1 = useWorkspace((s) => s.probes?.p1)
  const ready = useWorkspace((s) => !!s.probes)
  const remove = useMutation({ mutationFn: (b: Bookmark) => api.removeBookmark(measurementId, b.id), onSettled: () => reloadBookmarks(measurementId) })
  const problem = error ?? remove.error
  const { keys, columns, resizing } = useListTable(BOOKMARKS, undefined, mine ? undefined : 'change')
  const [search, setSearch] = useState('')
  const words = search.toLowerCase().split(/\s+/)
  const shown = data?.filter((b) => words.every((word) => b.text.toLowerCase().includes(word))) ?? []
  const { menu, onHeadMenu } = useColumnsMenu(BOOKMARKS)
  return (
    <div className="bookmarks">
      <div className="results-head">
        {data && <span><b>{formatCount(data.length)} bookmark{data.length === 1 ? '' : 's'}</b>{search.trim() && <span className="muted">, {formatCount(shown.length)} found</span>}</span>}
        {!!data?.length && <label className="search"><Icon name="search" /><input type="search" placeholder="Words of a comment" aria-label="Find bookmarks by their comment" value={search} onChange={(e) => setSearch(e.target.value)} /></label>}
        <span className="spacer" />
        {mine && <button type="button" title={hint('bookmark')} disabled={!ready} onClick={() => run('bookmark')}><Icon name="plus" /> New bookmark</button>}
        {!!data?.length && <ColumnsButton of={BOOKMARKS} />}
      </div>
      {problem && <Notice tone="error">{problem.message}</Notice>}
      {!data && !error && <Spinner label="Loading bookmarks" />}
      {data?.length === 0 && <Empty icon="bookmark">{mine ? 'Write down what happens at P1, or between P1 and P2. Everyone you share the recording with sees it.' : 'The owner has not added any bookmarks.'}</Empty>}
      {!!data?.length && !shown.length && <Empty icon="search">No comment has these words.</Empty>}
      {!!shown.length && (
        <div className="row-list wide resizable" style={sheet(columns)} role="table" aria-label="Bookmarks">
          <ListHead columns={columns} resizing={resizing} onMenu={onHeadMenu} />
          {shown.map((b) => {
            const cells = {
              start: <button type="button" className="link" title="Go to this time" onClick={() => showBookmark(b)}>{formatSeconds(b.start_ns, 6)}</button>,
              length: b.end_ns > b.start_ns ? formatLength(b.end_ns - b.start_ns) : '–',
              comment: <span className="comment">{b.text}</span>,
              change: mine && (
                <>
                  <IconButton icon="edit" label="Change this bookmark" disabled={!ready} onClick={(e) => { e.stopPropagation(); useLayout.setState({ marking: { bookmark: b } }) }} />
                  <IconButton icon="trash" label="Delete this bookmark" disabled={remove.isPending} onClick={(e) => { e.stopPropagation(); if (confirm(`Delete the bookmark “${b.text.slice(0, 80)}”?`)) remove.mutate(b) }} />
                </>
              ),
            }
            return (
              <div key={b.id} role="row" className={`row ${b.start_ns === p1 ? 'active' : ''}`} style={gridOf(columns)} onClick={() => showBookmark(b)}>
                {keys.map((key, i) => <span key={key} role="cell" className={columns[i]!.right ? 'right' : ''}>{cells[key]}</span>)}
              </div>
            )
          })}
          {menu}
        </div>
      )}
    </div>
  )
}
