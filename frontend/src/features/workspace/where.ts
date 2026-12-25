import type { SeriesData } from '../../api/types'
import type { Range } from './store'

/** A curve narrower than this part of the graph cannot be read. */
const NARROW = 0.02
const ROOM = 0.02 // before and after the data
const ONE_SAMPLE = 10 ** 9 // ns around a signal that has only one time

/** The time with data of a signal. null: it has no samples. */
export const spanOf = ({ first_ns, last_ns }: Pick<SeriesData, 'first_ns' | 'last_ns'>): Range | null =>
  (first_ns === null || last_ns === null ? null : { start: first_ns, end: last_ns })

const isOne = (span: Range) => span.start === span.end

/** The view that shows this data, with a little room. */
export function around(span: Range): Range {
  const room = isOne(span) ? ONE_SAMPLE / 2 : (span.end - span.start) * ROOM
  return { start: span.start - room, end: span.end + room }
}

/** From the first to the last data of several signals. */
export const together = (spans: Range[]): Range | null =>
  (spans.length ? { start: Math.min(...spans.map((x) => x.start)), end: Math.max(...spans.map((x) => x.end)) } : null)

/** The part of the recording to show when all data in the graph is there. null: it can be seen in the whole recording too, or it is only one sample. */
export function onlyPart(spans: Range[], full: Range): Range | null {
  const all = together(spans)
  return all && !isOne(all) && all.end - all.start < (full.end - full.start) * NARROW ? around(all) : null
}

/** Whether a signal cannot be seen in this view, because its data is outside, or too narrow. */
export function isOutOfSight(span: Range, view: Range): boolean {
  const seen = Math.min(span.end, view.end) - Math.max(span.start, view.start)
  return isOne(span) ? seen < 0 : seen < (view.end - view.start) * NARROW
}
