import type { Frame, TraceColumn, TraceSort } from '../../api/types'
import { withoutCycle } from '../../shared/buses'
import { byteCount } from './bytes'

/** The next click on a header: one way, the other way, back to the usual order. Of times, the longest come first. */
export function nextSort(now: TraceSort, by: TraceColumn): TraceSort {
  const first = by === 'gap' || by === 'cycle'
  if (now?.by !== by) return { by, down: first }
  return now.down === first ? { by, down: !first } : null
}

const VALUES: Record<TraceColumn, (r: Frame) => (number | string | null)[]> = {
  time: (r) => [r.frame],
  gap: (r) => [r.gap_ns ?? null],
  cycle: (r) => [r.cycle_ns],
  channel: (r) => [r.channel],
  id: (r) => [r.error && !r.can_id ? null : withoutCycle(r.channel, r.can_id), Number(r.extended)],
  name: (r) => [r.name && r.name.toLowerCase()],
  direction: (r) => [Number(r.rx)],
  type: (r) => [r.error, r.remote, r.fd, r.brs, r.esi].map(Number),
  dlc: (r) => [r.dlc],
  length: (r) => [byteCount(r.data)],
  data: (r) => [r.data],
}

export const canSort = (by: unknown): by is TraceColumn => typeof by === 'string' && Object.hasOwn(VALUES, by)

/** The rows in fixed position, sorted as the server sorts all frames: rows without a value are last. */
export function sortRows<T extends Frame>(rows: T[], sort: TraceSort): T[] {
  if (!sort) return rows
  const value = VALUES[sort.by]
  const way = sort.down ? -1 : 1
  return rows.map((row) => ({ row, keys: value(row) })).sort((a, b) => {
    for (const [i, x] of a.keys.entries()) {
      const y = b.keys[i]!
      if (x === y) continue
      if (x === null || y === null) return x === null ? 1 : -1
      return x < y ? -way : way
    }
    return 0
  }).map((x) => x.row)
}
