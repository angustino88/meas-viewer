import type { Bookmark, Frame } from '../../api/types'
import { formatSeconds } from '../../shared/format'
import { useLayout } from '../workspace/shortcuts'
import { useWorkspace } from '../workspace/store'

export interface Marks {
  here: Bookmark[] // those that start at this row
  during: boolean // in the time range of another one
}
const NONE: Marks = { here: [], during: false }

/**
 * A bookmark is at a time, which can be between two frames. Then it is at the next one that the trace shows. In
 * fixed position, only at a frame with exactly this time: the row above is not the frame before.
 */
export function marksOf(row: Frame, bookmarks: Bookmark[] | undefined): Marks {
  if (!bookmarks?.length) return NONE
  const { t_ns: t, gap_ns: gap } = row
  const after = gap === undefined ? t - 1 : gap === null ? -Infinity : t - gap
  const here = bookmarks.filter((b) => b.start_ns > after && b.start_ns <= t)
  const during = bookmarks.some((b) => b.start_ns <= after && b.end_ns >= t && b.end_ns > b.start_ns)
  return here.length || during ? { here, during } : NONE
}

export const markText = (here: Bookmark[], mine: boolean) => [
  ...here.slice(0, 12).map((b) => `${formatSeconds(b.start_ns, 6)} s${b.end_ns > b.start_ns ? ` to ${formatSeconds(b.end_ns, 6)} s` : ''}  ${b.text}`),
  ...(here.length > 1 ? ['Double-click to see all of them in Bookmarks'] : mine ? [here.length ? 'Double-click to change it' : 'Double-click to write a comment here'] : []),
].join('\n')

export function newComment(row: Frame) {
  useWorkspace.getState().setProbe('p1', row.t_ns)
  useLayout.setState({ marking: { bookmark: null } })
}

export function openMark(row: Frame, here: Bookmark[], mine: boolean) {
  if (here.length > 1) useLayout.setState({ bottom: 'bookmarks' })
  else if (mine && here[0]) useLayout.setState({ marking: { bookmark: here[0] } })
  else if (mine) newComment(row)
}
