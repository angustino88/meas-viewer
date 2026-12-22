import type uPlot from 'uplot'
import type { SeriesData } from '../../api/types'
import { type Range, useWorkspace, yKey } from '../workspace/store'

/** Signals with the same unit share a Y axis. States always get their own. */
export function scaleKey(s: { id: string; unit: string; discrete: boolean; value_table: unknown }): string {
  return s.value_table || (s.discrete && !s.unit) ? `state:${s.id}` : `unit:${s.unit}`
}

type Series = Pick<SeriesData, 't_ns' | 'values'>

/** Values of the last sample before the view and the first one after it. */
export function neighbours({ t_ns, values }: Series, view: Range): (number | null)[] {
  const from = lowerBound(t_ns, view.start)
  const to = lowerBound(t_ns, view.end)
  return [values[Math.max(from - 1, 0)] ?? null, values[Math.min(to, values.length - 1)] ?? null]
}

function lowerBound(t: number[], value: number): number {
  let low = 0
  let high = t.length
  while (low < high) {
    const middle = (low + high) >> 1
    if (t[middle]! < value) low = middle + 1
    else high = middle
  }
  return low
}

/** Automatic range, unless the user has scaled this axis by hand. */
export function rangeFor(paneId: string, key: string, series: () => Series[]): uPlot.Range.Function {
  return (_u, low, high) => {
    const chosen = useWorkspace.getState().yRanges[yKey(paneId, key)]
    if (chosen) return chosen
    // uPlot only looks at points inside the view. A slow signal can have none there, but
    // its line still crosses the view, so the sample on each side counts as well.
    const view = useWorkspace.getState().view
    const ends = view ? series().flatMap((s) => neighbours(s, view)) : []
    const values = [low, high, ...ends].filter((v): v is number => v != null)
    if (!values.length) return [0, 1]
    const min = Math.min(...values)
    const max = Math.max(...values)
    if (key.startsWith('state:')) return [min - 0.4, max + 0.4]
    if (min === max) return [min - 1, max + 1]
    const space = (max - min) * 0.08
    return [min - space, max + space]
  }
}

export function compact(v: number): string {
  const abs = Math.abs(v)
  if (abs >= 1e6 || (abs > 0 && abs < 1e-3)) return v.toExponential(1)
  return String(Number(v.toPrecision(6)))
}
