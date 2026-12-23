import { useMemo } from 'react'
import type { Bookmark } from '../../api/types'
import { formatSeconds } from '../../shared/format'
import { Icon } from '../../shared/ui'
import { toX } from '../graph/time'
import { type Range, useWorkspace } from '../workspace/store'
import { showBookmark, spread, toFlags, useBookmarks } from './bookmarks'

const TEXT_FROM = 60 // pixels that a text needs at least
const ICON = 22

const describe = (b: Bookmark) => `${formatSeconds(b.start_ns, 3)} s  ${b.text}`

/** The bookmarks over all lanes: a line, or a band for a time range, with a flag at the bottom. */
export function BookmarkLayer({ measurementId, left, width }: { measurementId: string; left: number; width: number }) {
  const view = useWorkspace((s) => s.view)
  const { data } = useBookmarks(measurementId)
  const flags = useMemo(() => (data && view && width > 0 ? toFlags(data, view, width) : []), [data, view, width])
  if (!view || !flags.length) return null
  return (
    <div className="bookmark-layer" style={{ left, width }}>
      {flags.flatMap((f) => f.bookmarks).map((b) => {
        const from = toX(b.start_ns, view, width)
        const to = toX(b.end_ns, view, width)
        const [a, z] = [Math.max(from, 0), Math.min(to, width)]
        return <i key={b.id} className={from < 0 ? 'open' : ''} style={{ left: a, width: Math.max(z - a, 1) }} />
      })}
      {flags.map(({ bookmarks, x, room }) => {
        const [first] = bookmarks
        const many = bookmarks.length > 1
        return (
          <button key={first!.id} type="button" className="flag" style={{ left: Math.min(x, width - ICON), maxWidth: Math.max(Math.min(room - 2, 220), ICON) }} title={bookmarks.slice(0, 12).map(describe).join('\n')} onClick={() => (many ? spread(bookmarks) : showBookmark(first!))}>
            <Icon name="bookmark" size={12} />{room >= TEXT_FROM && <span>{many ? `${bookmarks.length} bookmarks` : first!.text}</span>}
          </button>
        )
      })}
    </div>
  )
}

/** The same bookmarks in the overview of the whole recording. */
export function BookmarkStrip({ measurementId, full, width }: { measurementId: string; full: Range; width: number }) {
  const { data } = useBookmarks(measurementId)
  return data?.map((b) => <i key={b.id} className="overview-bookmark" style={{ left: toX(b.start_ns, full, width) }} />)
}
