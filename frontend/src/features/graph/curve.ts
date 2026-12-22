import type { SeriesData } from '../../api/types'
import type { Range } from '../workspace/store'

export type Series = Pick<SeriesData, 't_ns' | 'values'>

/** Maps time and value to pixels inside the plot. */
export interface Frame { view: Range; min: number; max: number; width: number; height: number }

const xOf = (t: number, f: Frame) => ((t - f.view.start) / (f.view.end - f.view.start)) * f.width
const yOf = (v: number, f: Frame) => ((f.max - v) / (f.max - f.min)) * f.height

/** Index of the first entry that is not below `value`. */
export function lowerBound(t: number[], value: number): number {
  let low = 0
  let high = t.length
  while (low < high) {
    const middle = (low + high) >> 1
    if (t[middle]! < value) low = middle + 1
    else high = middle
  }
  return low
}

/** First and last index needed to draw a time range, with one sample on each side. */
export function span({ t_ns }: Series, view: Range): [number, number] {
  return [Math.max(lowerBound(t_ns, view.start) - 1, 0), Math.min(lowerBound(t_ns, view.end), t_ns.length - 1)]
}

/** Draws the curve. `null` values interrupt it. */
export function trace(path: Pick<Path2D, 'moveTo' | 'lineTo'>, data: Series, stepped: boolean, f: Frame, left = 0, top = 0) {
  const [from, to] = span(data, f.view)
  let y = 0
  let pen = false
  for (let i = from; i <= to; i++) {
    const v = data.values[i]
    if (v == null) { pen = false; continue }
    const x = left + xOf(data.t_ns[i]!, f)
    const next = top + yOf(v, f)
    if (!pen) path.moveTo(x, next)
    else {
      if (stepped) path.lineTo(x, y)
      path.lineTo(x, next)
    }
    y = next
    pen = true
  }
}

/** Calls back for every sample inside the view, with its position. */
export function eachPoint(data: Series, f: Frame, use: (x: number, y: number) => void) {
  const [from, to] = span(data, f.view)
  for (let i = from; i <= to; i++) {
    const v = data.values[i]
    if (v != null) use(xOf(data.t_ns[i]!, f), yOf(v, f))
  }
}

/** Pixels from a point to the curve, looking `reach` pixels to each side. */
export function distance(data: Series, stepped: boolean, f: Frame, px: number, py: number, reach: number): number {
  const perPixel = (f.view.end - f.view.start) / f.width
  const [from, to] = span(data, { start: f.view.start + (px - reach) * perPixel, end: f.view.start + (px + reach) * perPixel })
  let best = Infinity
  for (let i = from; i <= to; i++) {
    const v = data.values[i]
    if (v == null) continue
    const x = xOf(data.t_ns[i]!, f)
    const y = yOf(v, f)
    best = Math.min(best, Math.hypot(px - x, py - y))
    const after = i < to ? data.values[i + 1] : null
    if (after == null) continue
    const x2 = xOf(data.t_ns[i + 1]!, f)
    const y2 = yOf(after, f)
    best = stepped
      ? Math.min(best, toSegment(px, py, x, y, x2, y), toSegment(px, py, x2, y, x2, y2))
      : Math.min(best, toSegment(px, py, x, y, x2, y2))
  }
  return best
}

function toSegment(px: number, py: number, x1: number, y1: number, x2: number, y2: number): number {
  const dx = x2 - x1
  const dy = y2 - y1
  const length = dx * dx + dy * dy
  const part = length ? Math.min(Math.max(((px - x1) * dx + (py - y1) * dy) / length, 0), 1) : 0
  return Math.hypot(px - x1 - part * dx, py - y1 - part * dy)
}

/** Position of one sample, for the marker. */
export const place = (t: number, v: number, f: Frame) => ({ x: xOf(t, f), y: yOf(v, f) })
