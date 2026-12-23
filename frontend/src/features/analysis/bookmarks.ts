import { useQuery } from '@tanstack/react-query'
import { api } from '../../api/client'
import { queryClient } from '../../api/queryClient'
import type { Bookmark } from '../../api/types'
import { toX } from '../graph/time'
import { type Range, useWorkspace } from '../workspace/store'
import { showRange } from './events'

const key = (measurementId: string) => ['bookmarks', measurementId]
export const useBookmarks = (measurementId: string) => useQuery({ queryKey: key(measurementId), queryFn: () => api.bookmarks(measurementId) })
export const reloadBookmarks = (measurementId: string) => queryClient.invalidateQueries({ queryKey: key(measurementId) })

/** Puts P1 on a bookmark, or P1 and P2 around it, and brings it into the view. */
export function showBookmark(b: Bookmark) {
  if (b.end_ns > b.start_ns) return showRange(b)
  const { view, setProbe, rescale } = useWorkspace.getState()
  if (!view) return
  setProbe('p1', b.start_ns)
  const half = (view.end - view.start) / 2
  if (b.start_ns < view.start || b.start_ns > view.end) rescale({ view: { start: b.start_ns - half, end: b.start_ns + half } })
}

/** Zooms until the bookmarks of one flag can be told apart. */
export function spread(bookmarks: Bookmark[]) {
  const start = bookmarks[0]!.start_ns
  const length = bookmarks.at(-1)!.start_ns - start
  if (length === 0) return showBookmark(bookmarks[0]!)
  useWorkspace.getState().rescale({ view: { start: start - length * 0.25, end: start + length * 1.25 } })
}

export interface Flag { bookmarks: Bookmark[]; x: number; room: number }
const TOGETHER = 16 // pixels

/** One flag for each bookmark in the view, or for several that are too close. `room` is for the text. */
export function toFlags(bookmarks: Bookmark[], view: Range, width: number): Flag[] {
  const flags: Flag[] = []
  for (const b of bookmarks) {
    if (b.end_ns < view.start || b.start_ns > view.end) continue
    const x = Math.max(toX(b.start_ns, view, width), 0)
    const last = flags.at(-1)
    if (last && x - last.x < TOGETHER) last.bookmarks.push(b)
    else flags.push({ bookmarks: [b], x, room: 0 })
  }
  flags.forEach((f, i) => { f.room = (flags[i + 1]?.x ?? width) - f.x })
  return flags
}
